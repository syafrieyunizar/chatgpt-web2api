"""HTTP server: OpenAI-compatible API (/v1), admin console (/admin) and probes."""

import argparse
import getpass
import json
import mimetypes
import os
import random
import string
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer
from socketserver import ThreadingMixIn

from . import __version__
from .chatgpt import HAS_CFFI, MODELS, UpstreamError, iter_text_deltas, resolve_model
from .logs import Events, Requests, log, now_iso
from .oauth import LoginFlows, OAuthError
from .pool import NoAccountError, Pool
from .security import LOOPBACK, AuthError, Security, hash_password, MIN_PASSWORD
from .store import Store, StoreError

ADMIN_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "admin")
ADMIN_ASSETS = {"/admin/": "index.html", "/admin/index.html": "index.html", "/admin/app.js": "app.js",
                "/admin/styles.css": "styles.css", "/admin/logo.svg": "logo.svg"}
ADMIN_CSP = ("default-src 'self'; script-src 'self'; style-src 'self' https://fonts.googleapis.com; "
             "font-src 'self' https://fonts.gstatic.com; img-src 'self' data:; connect-src 'self'; "
             "frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
MAX_BODY = 32 * 1024 * 1024


class HttpError(RuntimeError):
    def __init__(self, status, code, message, headers=None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.headers = headers or {}


def _rand_id(prefix, n=24):
    return prefix + "".join(random.choice(string.ascii_letters + string.digits) for _ in range(n))


def _est_tokens(chars):
    return max(1, int(chars) // 4) if chars else 0


def _content_text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(str(c.get("text", "")) for c in content
                         if isinstance(c, dict) and c.get("type") in ("text", "input_text", "output_text"))
    return ""


# ─── request normalisation ───────────────────────────────────────────────────

def normalize_chat_messages(messages):
    if not isinstance(messages, list) or not messages:
        raise HttpError(400, "INVALID_MESSAGES", "messages must be a non-empty array")
    out = []
    for m in messages:
        if not isinstance(m, dict):
            raise HttpError(400, "INVALID_MESSAGES", "each message must be an object")
        role = m.get("role") or "user"
        content = m.get("content")
        if role == "tool":
            out.append({"role": "user", "content": f"[Tool result {m.get('tool_call_id') or ''}]\n{_content_text(content)}"})
            continue
        if role == "assistant" and m.get("tool_calls"):
            calls = "\n".join(f"[Tool call {c.get('function', {}).get('name')}] {c.get('function', {}).get('arguments')}"
                              for c in m["tool_calls"] if isinstance(c, dict))
            content = ((_content_text(content) + "\n") if content else "") + calls
        if content is None:
            content = ""
        out.append({"role": role, "content": content})
    return out


def normalize_responses_input(body):
    msgs = []
    if body.get("instructions"):
        msgs.append({"role": "system", "content": str(body["instructions"])})
    inp = body.get("input")
    if isinstance(inp, str):
        msgs.append({"role": "user", "content": inp})
    elif isinstance(inp, list):
        for item in inp:
            if not isinstance(item, dict):
                continue
            itype = item.get("type", "message")
            if itype == "message" or "role" in item:
                content = item.get("content")
                if isinstance(content, list):
                    parts = []
                    for c in content:
                        if not isinstance(c, dict):
                            continue
                        t = c.get("type")
                        if t in ("input_text", "output_text", "text"):
                            parts.append({"type": "text", "text": c.get("text", "")})
                        elif t == "input_image":
                            url = c.get("image_url") or c.get("file_data")
                            if url:
                                parts.append({"type": "image_url", "image_url": {"url": url}})
                        elif t == "input_file":
                            parts.append({"type": "file", "file": {"file_data": c.get("file_data"),
                                                                   "file_url": c.get("file_url"),
                                                                   "filename": c.get("filename")}})
                    content = parts
                msgs.append({"role": item.get("role", "user"), "content": content if content is not None else ""})
            elif itype == "function_call_output":
                msgs.append({"role": "user", "content": f"[Tool result {item.get('call_id', '')}]\n{item.get('output', '')}"})
            elif itype == "function_call":
                msgs.append({"role": "assistant", "content": f"[Tool call {item.get('name')}] {item.get('arguments')}"})
    if not msgs or all(m["role"] == "system" for m in msgs):
        raise HttpError(400, "INVALID_INPUT", "input must be a string or a non-empty list of messages")
    return msgs


def last_user_text(messages):
    for m in reversed(messages):
        if m.get("role") == "user":
            return _content_text(m.get("content"))
    return ""


def prompt_chars(messages):
    return sum(len(_content_text(m.get("content"))) for m in messages)


# ─── gateway core ────────────────────────────────────────────────────────────

class Gateway:
    def __init__(self, data_dir):
        self.store = Store(data_dir)
        settings = self.store.settings()
        self.events = Events(self.store.file_path("events.jsonl"), 2000)
        self.requests = Requests(self.store.file_path("requests.jsonl"), settings.get("logRetention", 1000))
        self.pool = Pool(self.store, self.events)
        self.security = Security(self.store, self.events)
        self.logins = LoginFlows(self.store.settings, self.pool.add_from_oauth, self.events)
        self.started = time.time()
        self.active = 0
        self.lock = threading.Lock()

    # Concurrency gate
    def enter(self):
        limit = int(self.store.settings().get("maxConcurrent") or 16)
        with self.lock:
            if self.active >= limit:
                raise HttpError(429, "GATEWAY_BUSY", "gateway is at max concurrency; retry shortly",
                                {"Retry-After": "2"})
            self.active += 1

    def leave(self):
        with self.lock:
            self.active -= 1

    def model_names(self):
        extra = [m for m in self.store.settings().get("extraModels") or [] if m not in MODELS]
        return list(MODELS.keys()) + extra

    def resolve(self, name):
        settings = self.store.settings()
        public, slug = resolve_model(name or settings.get("defaultModel") or "gpt-6.2",
                                     settings.get("extraModels") or [])
        if not slug:
            raise HttpError(400, "UNSUPPORTED_MODEL", f"unknown model: {name}. See GET /v1/models")
        return public, slug

    def open_upstream(self, messages, slug, entry, only=None):
        """Open an SSE stream with retry, token refresh and account failover.

        Returns (account, client, response). Caller must close and release.
        """
        settings = self.store.settings()
        max_accounts = 1 if only else 1 + int(settings.get("maxFailover") or 0)
        retries = max(1, int(settings.get("retryAttempts") or 1))
        delay = float(settings.get("retryDelaySec") or 0)
        tried, last = [], None
        while len(tried) < max_accounts:
            try:
                acc = self.pool.acquire(exclude=tried, only=only)
            except NoAccountError as e:
                if last:
                    raise last
                raise HttpError(e.status, e.code, str(e))
            if tried:
                entry["failovers"] = entry.get("failovers", 0) + 1
                self.events.add("request.failover", f"Failover to {acc.get('label')} after {getattr(last, 'code', 'error')}",
                                level="warn", account_id=acc["id"], requestId=entry["id"])
            tried.append(acc["id"])
            refreshed = False
            attempt = 0
            failover = False
            while attempt < retries:
                attempt += 1
                t0 = time.time()
                client = self.pool.client_for(acc)
                record = {"accountId": acc["id"], "label": acc.get("label"), "ts": now_iso()}
                try:
                    resp = client.open_conversation(messages, slug)
                    record.update(outcome="ok", ms=int((time.time() - t0) * 1000))
                    entry["attempts"].append(record)
                    return acc, client, resp
                except UpstreamError as e:
                    client.close()
                    record.update(outcome=e.kind, code=e.code, status=e.status, ms=int((time.time() - t0) * 1000),
                                  message=str(e)[:200])
                    entry["attempts"].append(record)
                    last = e
                    if e.kind == "auth" and not refreshed and e.code == "TOKEN_REJECTED":
                        refreshed = True
                        if self.pool.refresh(acc["id"], "401"):
                            acc = self.store.account(acc["id"], public=False)
                            attempt -= 1
                            continue
                        failover = True
                        break
                    if e.kind == "transient" and attempt < retries:
                        time.sleep(delay)
                        continue
                    if e.kind == "fatal" and e.code != "MODEL_UNAVAILABLE":
                        self.pool.release(acc["id"])
                        self.store.count_account(acc["id"], False)
                        raise
                    failover = True
                    break
                except Exception as e:  # transport errors
                    client.close()
                    record.update(outcome="network", code="UPSTREAM_NETWORK", ms=int((time.time() - t0) * 1000),
                                  message=str(e)[:200])
                    entry["attempts"].append(record)
                    last = UpstreamError("transient", 502, f"network error: {e}", "UPSTREAM_NETWORK")
                    if attempt < retries:
                        time.sleep(delay)
                        continue
                    failover = True
                    break
            self.pool.release(acc["id"])
            self.store.count_account(acc["id"], False)
            if last is not None and isinstance(last, UpstreamError):
                self.pool.report_failure(acc["id"], last)
            if not failover:
                break
        raise last or HttpError(503, "NO_ELIGIBLE_ACCOUNTS", "no account could serve the request")

    def stream_text(self, messages, slug, entry, only=None):
        """Generator of text deltas, with entry bookkeeping. Opening errors raise
        before the first yield, so callers can still send a JSON error."""
        acc, client, resp = self.open_upstream(messages, slug, entry, only)
        entry["accountId"], entry["accountLabel"] = acc["id"], acc.get("label")
        entry["ttfbMs"] = int((time.time() - entry["startedAt"]) * 1000)

        def gen():
            ok = False
            try:
                for delta in iter_text_deltas(resp.iter_lines()):
                    yield delta
                ok = True
            finally:
                try:
                    resp.close()
                except Exception:
                    pass
                client.close()
                self.pool.release(acc["id"])
                if ok:
                    self.pool.report_success(acc["id"])
                else:
                    self.store.count_account(acc["id"], False)
        return gen()


# ─── HTTP handler ────────────────────────────────────────────────────────────

def make_handler(gw):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = f"chatgpt-web2api/{__version__}"

        def log_message(self, fmt, *args):
            pass

        # ── plumbing ─────────────────────────────────────────────────
        def client_ip(self):
            return self.client_address[0] if self.client_address else "-"

        def is_loopback(self):
            return self.client_ip() in LOOPBACK and not self.headers.get("X-Forwarded-For") \
                and not self.headers.get("Forwarded")

        def send_json(self, data, status=200, headers=None):
            body = json.dumps(data, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            if self.path.startswith("/v1/"):
                self.send_header("Access-Control-Allow-Origin", "*")
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def send_error_json(self, status, code, message, headers=None):
            etype = "invalid_request_error" if status < 500 else "server_error"
            if status in (401, 403):
                etype = "authentication_error" if status == 401 else "permission_error"
            if status == 429:
                etype = "rate_limit_error"
            self.send_json({"error": {"message": message, "type": etype, "code": code}}, status, headers)

        def read_body(self, limit=MAX_BODY):
            length = int(self.headers.get("Content-Length") or 0)
            if length > limit:
                raise HttpError(413, "BODY_TOO_LARGE", "request body too large")
            raw = self.rfile.read(length) if length else b""
            if not raw:
                return {}
            try:
                data = json.loads(raw)
            except ValueError:
                raise HttpError(400, "INVALID_JSON", "body is not valid JSON")
            if not isinstance(data, dict):
                raise HttpError(400, "INVALID_JSON", "body must be a JSON object")
            return data

        def start_sse(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.send_header("X-Accel-Buffering", "no")
            if self.path.startswith("/v1/"):
                self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.close_connection = True

        def sse(self, data, event=None):
            chunk = (f"event: {event}\n" if event else "") + f"data: {data if isinstance(data, str) else json.dumps(data, ensure_ascii=False)}\n\n"
            self.wfile.write(chunk.encode())
            self.wfile.flush()

        def dispatch(self, method):
            path = urllib.parse.urlsplit(self.path).path
            try:
                if method == "OPTIONS":
                    self.send_response(204)
                    self.send_header("Access-Control-Allow-Origin", "*")
                    self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                    self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type, x-api-key")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                if path in ("/health", "/ready") and method == "GET":
                    return self.probe(path)
                if path in ("/", "/admin") and method == "GET":
                    self.send_response(302)
                    self.send_header("Location", "/admin/")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                if path in ADMIN_ASSETS and method == "GET":
                    return self.asset(ADMIN_ASSETS[path])
                if path.startswith("/admin/api/"):
                    return self.admin(method, path)
                if path.startswith("/v1/"):
                    return self.api(method, path)
                raise HttpError(404, "NOT_FOUND", "not found")
            except HttpError as e:
                self.safe_error(e.status, e.code, str(e), e.headers)
            except (StoreError, AuthError, OAuthError) as e:
                self.safe_error(e.status, e.code, str(e))
            except UpstreamError as e:
                status = e.status if 400 <= e.status < 600 and e.status != 401 else 502
                self.safe_error(status, e.code, str(e))
            except (BrokenPipeError, ConnectionResetError):
                pass
            except Exception as e:  # pragma: no cover - defensive
                log(f"unhandled error on {method} {path}: {e!r}")
                self.safe_error(500, "INTERNAL_ERROR", "internal error; see server log")

        def safe_error(self, status, code, message, headers=None):
            try:
                self.send_error_json(status, code, message, headers)
            except Exception:
                pass

        def do_GET(self):
            self.dispatch("GET")

        def do_POST(self):
            self.dispatch("POST")

        def do_PATCH(self):
            self.dispatch("PATCH")

        def do_DELETE(self):
            self.dispatch("DELETE")

        def do_OPTIONS(self):
            self.dispatch("OPTIONS")

        # ── probes / assets ──────────────────────────────────────────
        def probe(self, path):
            avail = gw.pool.availability()
            if path == "/health":
                return self.send_json({"status": "ok", "version": __version__, "accounts": avail["total"],
                                       "eligibleAccounts": avail["eligible"]})
            ready = avail["eligible"] > 0
            return self.send_json({"ready": ready, **avail,
                                   "reason": None if ready else ("NO_ACCOUNTS" if not avail["total"] else "NO_ELIGIBLE_ACCOUNTS")},
                                  200 if ready else 503)

        def asset(self, name):
            try:
                with open(os.path.join(ADMIN_DIR, name), "rb") as f:
                    data = f.read()
            except OSError:
                raise HttpError(503, "ADMIN_ASSET_UNAVAILABLE", "admin asset missing")
            ctype = mimetypes.guess_type(name)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype.endswith("javascript"):
                ctype += "; charset=utf-8"
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Content-Security-Policy", ADMIN_CSP)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Frame-Options", "DENY")
            self.end_headers()
            self.wfile.write(data)

        # ── OpenAI-compatible API ────────────────────────────────────
        def api_key(self):
            auth = self.headers.get("Authorization", "")
            raw = auth[7:].strip() if auth.lower().startswith("bearer ") else self.headers.get("x-api-key", "").strip()
            key = gw.store.verify_key(raw)
            if key:
                return key
            if not gw.store.settings().get("requireApiKey", True):
                return {"id": None, "label": "anonymous"}
            if gw.store.key_count() == 0:
                raise HttpError(401, "NO_API_KEYS", "no API key exists yet: create one in the dashboard (API keys)")
            raise HttpError(401, "INVALID_API_KEY", "invalid or missing API key")

        def api(self, method, path):
            key = self.api_key()
            if path == "/v1/models" and method == "GET":
                names = gw.model_names()
                return self.send_json({"object": "list", "data": [
                    {"id": n, "object": "model", "created": 1700000000, "owned_by": "openai",
                     **({"description": MODELS[n]["desc"]} if n in MODELS else {})} for n in names]})
            if path in ("/v1/chat/completions", "/v1/responses") and method == "POST":
                body = self.read_body()
                route = "responses" if path.endswith("responses") else "chat"
                return self.generate(body, route, key)
            raise HttpError(404, "ENDPOINT_NOT_FOUND", f"{method} {path} is not supported")

        def generate(self, body, route, key, owner="api", only=None):
            settings = gw.store.settings()
            model, slug = gw.resolve(body.get("model"))
            messages = normalize_responses_input(body) if route == "responses" \
                else normalize_chat_messages(body.get("messages"))
            stream = bool(body.get("stream"))
            entry = gw.requests.start(route=route, owner=owner, model=model, slug=slug, stream=stream,
                                      keyId=key.get("id"), keyLabel=key.get("label"), clientIp=self.client_ip(),
                                      userAgent=(self.headers.get("User-Agent") or "")[:120],
                                      messages=len(messages), promptChars=prompt_chars(messages))
            if settings.get("logBodies"):
                entry["promptPreview"] = last_user_text(messages)[:2000]
            text_parts = []
            gw.enter()
            try:
                try:
                    deltas = gw.stream_text(messages, slug, entry, only)
                except (UpstreamError, HttpError) as e:
                    status = getattr(e, "status", 502)
                    status = status if 400 <= status < 600 and status != 401 else 502
                    gw.requests.finish(entry, status, e.code, str(e))
                    raise HttpError(status, e.code, str(e))
                if stream:
                    self.start_sse()
                    try:
                        if route == "responses":
                            self.stream_responses(deltas, model, entry, text_parts)
                        else:
                            self.stream_chat(deltas, model, entry, text_parts, body)
                    except (BrokenPipeError, ConnectionResetError):
                        self.finish_entry(entry, 499, text_parts, "CLIENT_DISCONNECTED", "client closed the stream")
                        return
                    except UpstreamError as e:
                        try:
                            self.sse({"error": {"message": str(e), "code": e.code, "type": "server_error"}})
                            self.sse("[DONE]")
                        except Exception:
                            pass
                        self.finish_entry(entry, 502, text_parts, e.code, str(e))
                        return
                    self.finish_entry(entry, 200, text_parts)
                    return
                try:
                    for d in deltas:
                        text_parts.append(d)
                except UpstreamError as e:
                    self.finish_entry(entry, 502, text_parts, e.code, str(e))
                    raise HttpError(502, e.code, str(e))
                text = "".join(text_parts)
                if not text.strip():
                    self.finish_entry(entry, 502, text_parts, "EMPTY_RESPONSE", "upstream returned no text")
                    raise HttpError(502, "EMPTY_RESPONSE", "ChatGPT returned an empty reply")
                usage = self.usage(entry, text)
                self.finish_entry(entry, 200, text_parts)
                if route == "responses":
                    return self.send_json(self.response_object(entry, model, text, usage))
                return self.send_json({
                    "id": _rand_id("chatcmpl-", 29), "object": "chat.completion", "created": int(time.time()),
                    "model": model, "choices": [{"index": 0, "message": {"role": "assistant", "content": text},
                                                 "logprobs": None, "finish_reason": "stop"}],
                    "usage": usage}, headers={"X-Request-Id": entry["id"]})
            finally:
                gw.leave()

        def usage(self, entry, text):
            p, c = _est_tokens(entry.get("promptChars")), _est_tokens(len(text))
            return {"prompt_tokens": p, "completion_tokens": c, "total_tokens": p + c}

        def finish_entry(self, entry, status, parts, code=None, message=None):
            text = "".join(parts)
            extra = {"completionChars": len(text)}
            u = self.usage(entry, text)
            extra["usage"] = u
            if gw.store.settings().get("logBodies"):
                extra["replyPreview"] = text[:4000]
            gw.requests.finish(entry, status, code, message, **extra)

        def stream_chat(self, deltas, model, entry, parts, body):
            cid, created = _rand_id("chatcmpl-", 29), int(time.time())

            def chunk(delta, finish=None):
                return {"id": cid, "object": "chat.completion.chunk", "created": created, "model": model,
                        "choices": [{"index": 0, "delta": delta, "logprobs": None, "finish_reason": finish}]}
            self.sse(chunk({"role": "assistant", "content": ""}))
            for d in deltas:
                parts.append(d)
                self.sse(chunk({"content": d}))
            self.sse(chunk({}, "stop"))
            if (body.get("stream_options") or {}).get("include_usage"):
                self.sse({"id": cid, "object": "chat.completion.chunk", "created": created, "model": model,
                          "choices": [], "usage": self.usage(entry, "".join(parts))})
            self.sse("[DONE]")

        def response_object(self, entry, model, text, usage, status="completed", rid=None, mid=None):
            return {
                "id": rid or _rand_id("resp_", 24), "object": "response", "created_at": int(time.time()),
                "status": status, "model": model, "error": None, "incomplete_details": None,
                "output": [] if text is None else [{
                    "type": "message", "id": mid or _rand_id("msg_", 24), "status": "completed",
                    "role": "assistant", "content": [{"type": "output_text", "text": text, "annotations": []}]}],
                "usage": None if usage is None else {"input_tokens": usage["prompt_tokens"],
                                                     "output_tokens": usage["completion_tokens"],
                                                     "total_tokens": usage["total_tokens"]},
            }

        def stream_responses(self, deltas, model, entry, parts):
            rid, mid, seq = _rand_id("resp_", 24), _rand_id("msg_", 24), [0]

            def ev(kind, payload):
                payload = {"type": kind, "sequence_number": seq[0], **payload}
                seq[0] += 1
                self.sse(payload, event=kind)
            base = self.response_object(entry, model, None, None, "in_progress", rid)
            ev("response.created", {"response": base})
            ev("response.in_progress", {"response": base})
            item = {"type": "message", "id": mid, "status": "in_progress", "role": "assistant", "content": []}
            ev("response.output_item.added", {"output_index": 0, "item": item})
            ev("response.content_part.added", {"item_id": mid, "output_index": 0, "content_index": 0,
                                               "part": {"type": "output_text", "text": "", "annotations": []}})
            for d in deltas:
                parts.append(d)
                ev("response.output_text.delta", {"item_id": mid, "output_index": 0, "content_index": 0, "delta": d})
            text = "".join(parts)
            ev("response.output_text.done", {"item_id": mid, "output_index": 0, "content_index": 0, "text": text})
            part = {"type": "output_text", "text": text, "annotations": []}
            ev("response.content_part.done", {"item_id": mid, "output_index": 0, "content_index": 0, "part": part})
            ev("response.output_item.done", {"output_index": 0, "item": {**item, "status": "completed", "content": [part]}})
            ev("response.completed", {"response": self.response_object(entry, model, text, self.usage(entry, text),
                                                                       "completed", rid, mid)})

        # ── admin API ────────────────────────────────────────────────
        def check_origin(self):
            origin = self.headers.get("Origin")
            host = self.headers.get("Host", "")
            if origin and urllib.parse.urlsplit(origin).netloc != host:
                raise HttpError(403, "ORIGIN_REJECTED", "cross-origin admin request rejected")
            if self.headers.get("Sec-Fetch-Site") == "cross-site":
                raise HttpError(403, "ORIGIN_REJECTED", "cross-site admin request rejected")

        def admin(self, method, path):
            sec = gw.security
            if path == "/admin/api/session" and method == "GET":
                token, s = sec.session(self.headers.get("Cookie"))
                if s:
                    return self.send_json(self.session_payload(s["csrf"]))
                if not sec.auth_required:
                    if not self.is_loopback():
                        raise HttpError(403, "ADMIN_PASSWORD_REQUIRED",
                                        "set an admin password first (GATEWAY_ADMIN_PASSWORD or the set-password command)")
                    self.check_origin()
                    token, csrf = sec.issue(self.client_ip())
                    return self.send_json(self.session_payload(csrf), headers={"Set-Cookie": sec.cookie(token, self.secure())})
                return self.send_json({"authenticated": False, "authRequired": True, "version": __version__}, 401)
            if path == "/admin/api/login" and method == "POST":
                self.check_origin()
                body = self.read_body(4096)
                token, csrf = sec.login(body.get("password"), self.client_ip())
                gw.events.add("admin.login", f"Admin signed in from {self.client_ip()}")
                return self.send_json(self.session_payload(csrf), headers={"Set-Cookie": sec.cookie(token, self.secure())})

            token, s = sec.session(self.headers.get("Cookie"))
            if not s:
                raise HttpError(401, "ADMIN_LOGIN_REQUIRED", "sign in to the dashboard")
            if method != "GET":
                self.check_origin()
                if self.headers.get("X-CSRF-Token") != s["csrf"]:
                    raise HttpError(403, "CSRF_REJECTED", "missing or stale CSRF token; reload the page")

            store, pool = gw.store, gw.pool
            parts = path[len("/admin/api/"):].strip("/").split("/")
            q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            qv = lambda k, d=None: (q.get(k) or [d])[0]

            if parts == ["logout"] and method == "POST":
                sec.logout(token)
                return self.send_json({"ok": True}, headers={"Set-Cookie": sec.cookie("", clear=True)})
            if parts == ["password"] and method == "POST":
                body = self.read_body(4096)
                sec.set_password(body.get("password"), body.get("currentPassword"))
                gw.events.add("admin.password", "Admin password changed")
                token, csrf = sec.issue(self.client_ip())
                return self.send_json(self.session_payload(csrf), headers={"Set-Cookie": sec.cookie(token, self.secure())})
            if parts == ["overview"] and method == "GET":
                return self.send_json(self.overview())
            if parts == ["models"] and method == "GET":
                return self.send_json({"models": [{"id": n, "slug": resolve_model(n, store.settings().get("extraModels") or [])[1],
                                                   "description": MODELS.get(n, {}).get("desc", "Custom slug")}
                                                  for n in gw.model_names()],
                                       "defaultModel": store.settings().get("defaultModel")})

            # accounts
            if parts == ["accounts"] and method == "GET":
                return self.send_json({"accounts": self.accounts_payload()})
            if parts == ["accounts", "login"] and method == "POST":
                body = self.read_body(4096)
                reauth = body.get("accountId")
                if reauth:
                    store.account(reauth)
                return self.send_json(gw.logins.begin(body.get("label"), reauth), 201)
            if len(parts) == 3 and parts[:2] == ["accounts", "login"]:
                if method == "GET":
                    return self.send_json(gw.logins.get(parts[2]))
                if method == "DELETE":
                    gw.logins.cancel(parts[2])
                    return self.send_json({"ok": True})
            if len(parts) == 4 and parts[:2] == ["accounts", "login"] and parts[3] == "callback" and method == "POST":
                body = self.read_body(16384)
                return self.send_json(gw.logins.complete_callback_url(parts[2], body.get("callbackUrl")))
            if parts == ["accounts", "import"] and method == "POST":
                body = self.read_body(128 * 1024)
                account_id = pool.import_session(body.get("session"), body.get("label"))
                return self.send_json({"account": store.account(account_id)}, 201)
            if parts == ["accounts", "refresh-all"] and method == "POST":
                results = {}
                for a in store.accounts(public=False):
                    if a.get("enabled", True) and (a.get("refreshToken") or a.get("sessionToken")):
                        results[a["id"]] = pool.refresh(a["id"], "manual")
                return self.send_json({"results": results, "accounts": self.accounts_payload()})
            if parts == ["accounts", "usage-all"] and method == "POST":
                results = pool.refresh_usage_due(force=True)
                return self.send_json({"results": results, "accounts": self.accounts_payload()})
            if len(parts) >= 2 and parts[0] == "accounts":
                aid = parts[1]
                if len(parts) == 2 and method == "PATCH":
                    acc = store.update_account(aid, self.read_body(4096))
                    gw.events.add("account.updated", f"Account settings changed: {acc['label']}", account_id=aid)
                    return self.send_json({"account": acc})
                if len(parts) == 2 and method == "DELETE":
                    acc = store.account(aid)
                    store.remove_account(aid)
                    gw.events.add("account.removed", f"Account removed: {acc['label']}", level="warn")
                    return self.send_json({"ok": True})
                if len(parts) == 2 and method == "GET":
                    return self.send_json({"account": store.account(aid),
                                           "requests": gw.requests.list(20, account=aid),
                                           "events": [e for e in gw.events.list(500) if e.get("accountId") == aid][:20]})
                if parts[2:] == ["refresh"] and method == "POST":
                    ok = pool.refresh(aid, "manual")
                    return self.send_json({"ok": ok, "account": store.account(aid)}, 200 if ok else 400)
                if parts[2:] == ["check"] and method == "POST":
                    result = pool.check(aid)
                    return self.send_json({**result, "account": store.account(aid)})
                if parts[2:] == ["usage"] and method == "POST":
                    result = pool.refresh_usage(aid)
                    return self.send_json({**result, "account": store.account(aid)})
                if parts[2:] == ["cooldown"] and method == "DELETE":
                    pool.clear_cooldown(aid)
                    return self.send_json({"account": store.account(aid)})
                if parts[2:] == ["test"] and method == "POST":
                    body = self.read_body(4096)
                    return self.generate({"model": body.get("model"), "messages": [
                        {"role": "user", "content": "Reply with exactly: OK"}]}, "account-test",
                        {"id": None, "label": "dashboard"}, owner="admin-test", only=aid)

            # keys
            if parts == ["keys"] and method == "GET":
                return self.send_json({"keys": store.keys()})
            if parts == ["keys"] and method == "POST":
                body = self.read_body(4096)
                key = store.create_key(body.get("label"))
                gw.events.add("key.created", f"API key created: {key['label']}")
                return self.send_json(key, 201)
            if len(parts) == 2 and parts[0] == "keys":
                if method == "PATCH":
                    key = store.update_key(parts[1], self.read_body(4096))
                    gw.events.add("key.updated", f"API key changed: {key['label']}")
                    return self.send_json({"key": key})
                if method == "DELETE":
                    store.revoke_key(parts[1])
                    gw.events.add("key.revoked", "API key revoked", level="warn")
                    return self.send_json({"ok": True})

            # settings
            if parts == ["settings"] and method == "GET":
                return self.send_json(self.settings_payload())
            if parts == ["settings"] and method == "PATCH":
                body = self.read_body(8192)
                if "defaultModel" in body:
                    public, slug = resolve_model(body["defaultModel"], body.get("extraModels") or store.settings().get("extraModels") or [])
                    if not slug:
                        raise HttpError(400, "UNSUPPORTED_MODEL", "default model is not in the catalog")
                    body["defaultModel"] = public
                store.update_settings(body)
                gw.requests.ring.resize(store.settings().get("logRetention", 1000))
                gw.events.add("settings.updated", "Settings saved: " + ", ".join(sorted(body)))
                return self.send_json(self.settings_payload())

            # logs
            if parts == ["requests"] and method == "GET":
                limit = max(1, min(1000, int(qv("limit", "200") or 200)))
                return self.send_json({"running": gw.requests.running(),
                                       "requests": gw.requests.list(limit, qv("status"), qv("account"), qv("model"), qv("q"))})
            if parts == ["requests"] and method == "DELETE":
                gw.requests.clear()
                gw.events.add("requests.cleared", "Request log cleared", level="warn")
                return self.send_json({"ok": True})
            if len(parts) == 2 and parts[0] == "requests" and method == "GET":
                item = gw.requests.get(parts[1])
                if not item:
                    raise HttpError(404, "REQUEST_NOT_FOUND", "request not in the log")
                return self.send_json({"request": item})
            if parts == ["events"] and method == "GET":
                limit = max(1, min(2000, int(qv("limit", "300") or 300)))
                return self.send_json({"events": gw.events.list(limit, qv("level"), qv("kind"))})

            # playground
            if parts == ["playground"] and method == "POST":
                body = self.read_body()
                only = body.pop("accountId", None) or None
                body = {"model": body.get("model"), "messages": body.get("messages"), "stream": True}
                return self.generate(body, "playground", {"id": None, "label": "playground"}, owner="playground", only=only)

            raise HttpError(404, "ENDPOINT_NOT_FOUND", "admin endpoint not found")

        def secure(self):
            return self.headers.get("X-Forwarded-Proto") == "https"

        def session_payload(self, csrf):
            sec = gw.security
            return {"authenticated": True, "csrf": csrf, "authRequired": sec.auth_required,
                    "passwordFromEnv": sec.password_from_env, "version": __version__}

        def accounts_payload(self):
            active = gw.pool.active_counts()
            return [{**a, "active": active.get(a["id"], 0)} for a in gw.store.accounts()]

        def settings_payload(self):
            s = gw.store.settings()
            return {**s, "_meta": {"passwordSet": gw.security.auth_required,
                                   "passwordFromEnv": gw.security.password_from_env,
                                   "dataDir": gw.store.data_dir}}

        def overview(self):
            host = self.headers.get("Host") or "127.0.0.1"
            scheme = "https" if self.secure() else "http"
            return {
                "version": __version__, "uptimeSeconds": int(time.time() - gw.started),
                "availability": gw.pool.availability(), "active": gw.active,
                "metrics": gw.requests.metrics(), "accounts": self.accounts_payload(),
                "running": gw.requests.running(),
                "recentRequests": gw.requests.list(8), "recentEvents": gw.events.list(8),
                "keyCount": gw.store.key_count(), "authRequired": gw.security.auth_required,
                "baseUrl": f"{scheme}://{host}/v1", "defaultModel": gw.store.settings().get("defaultModel"),
                "requireApiKey": gw.store.settings().get("requireApiKey", True),
            }

    return Handler


class ThreadedServer(ThreadingMixIn, HTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def handle_error(self, request, client_address):
        exc = sys.exc_info()[1]
        if isinstance(exc, (BrokenPipeError, ConnectionResetError, TimeoutError)):
            return
        log(f"connection error from {client_address[0]}: {exc!r}")


# ─── CLI ─────────────────────────────────────────────────────────────────────

def import_legacy_config(gw, path):
    """Bring a v1 config.json (access_token/refresh_token/api_keys) into the pool."""
    with open(path, encoding="utf-8") as f:
        cfg = json.load(f)
    acc = cfg.get("account") if isinstance(cfg.get("account"), dict) else {}
    access = cfg.get("access_token") or acc.get("access_token")
    session_token = cfg.get("refresh_token") or acc.get("refresh_token")
    if access:
        raw = json.dumps({"accessToken": access, "sessionToken": session_token})
        aid = gw.pool.import_session(raw, cfg.get("account_name") or acc.get("name"))
        print(f"  imported account {aid}")
    keys = cfg.get("api_keys") or ([cfg["api_key"]] if isinstance(cfg.get("api_key"), str) and cfg["api_key"] else [])
    for k in keys:
        try:
            gw.store.create_key("Imported from config", raw=k)
            print(f"  imported API key {k[:6]}…")
        except StoreError as e:
            print(f"  skipped API key {k[:6]}…: {e}")
    mapping = {"default_model": "defaultModel", "proxy": "proxy", "impersonate": "impersonate",
               "history_disabled": "historyDisabled", "file_mode": "fileMode",
               "request_timeout_sec": "requestTimeoutSec", "retry_attempts": "retryAttempts"}
    patch = {new: cfg[old] for old, new in mapping.items() if cfg.get(old) not in (None, "")}
    if "defaultModel" in patch and not resolve_model(patch["defaultModel"])[1]:
        patch.pop("defaultModel")
    if patch:
        gw.store.update_settings(patch)
        print(f"  imported settings: {', '.join(sorted(patch))}")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="chatgpt_web2api.py",
                                     description="ChatGPT Web2API gateway with multi-account pool and dashboard")
    parser.add_argument("command", nargs="?", default="serve", choices=["serve", "set-password", "import-config"],
                        help="serve (default), set-password, or import-config <path>")
    parser.add_argument("path", nargs="?", help="config.json path for import-config")
    parser.add_argument("--host", default=os.environ.get("GATEWAY_HOST", "0.0.0.0"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("GATEWAY_PORT", os.environ.get("PORT", "6970"))))
    parser.add_argument("--data-dir", default=os.environ.get("GATEWAY_DATA_DIR", "./data"))
    parser.add_argument("--config", help="v1 config.json to import on start (one-time migration)")
    parser.add_argument("--version", action="version", version=f"chatgpt-web2api {__version__}")
    args = parser.parse_args(argv)

    if not HAS_CFFI:
        sys.exit("curl_cffi is required: pip install -r requirements.txt")
    gw = Gateway(args.data_dir)

    if args.command == "set-password":
        pw = os.environ.get("NEW_ADMIN_PASSWORD") or getpass.getpass(f"New admin password (>= {MIN_PASSWORD} chars): ")
        if len(pw) < MIN_PASSWORD:
            sys.exit(f"password must be at least {MIN_PASSWORD} characters")
        gw.store.set_admin(passwordHash=hash_password(pw), passwordSetAt=now_iso())
        print("Admin password saved. Restart the gateway if it is running.")
        return
    if args.command == "import-config":
        if not args.path:
            sys.exit("usage: chatgpt_web2api.py import-config config.json")
        import_legacy_config(gw, args.path)
        return
    if args.config and os.path.exists(args.config) and not gw.store.accounts():
        print(f"Migrating {args.config} …")
        import_legacy_config(gw, args.config)

    gw.pool.start_background()
    server = ThreadedServer((args.host, args.port), make_handler(gw))
    shown = "127.0.0.1" if args.host in ("0.0.0.0", "::") else args.host
    gw.events.add("gateway.started", f"Gateway v{__version__} listening on {args.host}:{args.port}")
    print(f"chatgpt-web2api v{__version__}")
    print(f"  Dashboard: http://{shown}:{args.port}/admin/")
    print(f"  Base URL:  http://{shown}:{args.port}/v1")
    print(f"  Data dir:  {gw.store.data_dir}")
    print(f"  Accounts:  {len(gw.store.accounts())}  ·  API keys: {gw.store.key_count()}")
    if not gw.security.auth_required:
        print("  Admin:     no password yet — open the dashboard from this machine, or run set-password")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        gw.pool.stop()
        server.server_close()
