"""Browser sign-in for ChatGPT accounts (OAuth 2.0 + PKCE, loopback redirect).

Uses OpenAI's public PKCE client that the official Codex CLI uses. Its only
registered redirect is http://localhost:1455/auth/callback, so:

* Gateway and browser on the same machine: the gateway listens on port 1455
  and finishes the sign-in by itself.
* Gateway on a server: the browser lands on a "cannot connect" page after
  sign-in. Copy that page's URL from the address bar and paste it into the
  dashboard; the gateway completes the exchange with it.

Tokens stay on this machine. Nothing is sent anywhere except auth.openai.com.
"""

import base64
import hashlib
import json
import secrets
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer
from socketserver import ThreadingMixIn

from .chatgpt import cffi_requests, iso_time
from .logs import log

CLIENT_ID = "app_EMoamEEZ73f0CkXaXp7hrann"
ISSUER = "https://auth.openai.com"
AUTHORIZE_URL = ISSUER + "/oauth/authorize"
TOKEN_URL = ISSUER + "/oauth/token"
REDIRECT_PATH = "/auth/callback"
SCOPE = "openid profile email offline_access"
FLOW_TTL_SEC = 15 * 60


class OAuthError(RuntimeError):
    def __init__(self, code, message, status=400):
        super().__init__(message)
        self.code = code
        self.status = status


# ─── JWT helpers (claims only, no signature check: tokens come from OpenAI) ──

def jwt_claims(token):
    try:
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        return json.loads(base64.urlsafe_b64decode(payload.encode()).decode("utf-8"))
    except Exception:
        return {}


def identity_from_tokens(access_token=None, id_token=None):
    """Email, plan, ChatGPT account id and expiry from token claims."""
    out = {}
    for token in (id_token, access_token):
        if not token:
            continue
        c = jwt_claims(token)
        if not c:
            continue
        auth = c.get("https://api.openai.com/auth") or {}
        profile = c.get("https://api.openai.com/profile") or {}
        out.setdefault("email", c.get("email") or profile.get("email"))
        out.setdefault("name", c.get("name"))
        out.setdefault("plan", auth.get("chatgpt_plan_type"))
        out.setdefault("chatgptAccountId", auth.get("chatgpt_account_id"))
        out.setdefault("userId", auth.get("chatgpt_user_id") or auth.get("user_id"))
        until = auth.get("chatgpt_subscription_active_until")
        if until:
            out.setdefault("subscriptionUntil", iso_time(until))
    if access_token:
        exp = jwt_claims(access_token).get("exp")
        if exp:
            out["expiresAt"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(int(exp)))
    return {k: v for k, v in out.items() if v}


# ─── Token endpoint ──────────────────────────────────────────────────────────

def _session(settings):
    return cffi_requests.Session(impersonate=settings.get("impersonate") or "chrome",
                                 proxy=settings.get("proxy") or None)


def _token_request(settings, *, form=None, json_body=None):
    s = _session(settings)
    try:
        if form is not None:
            r = s.post(TOKEN_URL, data=form, timeout=30,
                       headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"})
        else:
            r = s.post(TOKEN_URL, json=json_body, timeout=30,
                       headers={"Content-Type": "application/json", "Accept": "application/json"})
    except Exception as e:
        raise OAuthError("OAUTH_NETWORK", f"cannot reach auth.openai.com: {e}", 502)
    finally:
        s.close()
    try:
        data = r.json()
    except ValueError:
        data = {}
    if r.status_code != 200 or not data.get("access_token"):
        # Never echo token endpoint bodies: they may carry credentials.
        err = data.get("error") if isinstance(data.get("error"), str) else None
        code = {"invalid_grant": "OAUTH_INVALID_GRANT", "refresh_token_reused": "OAUTH_REFRESH_REUSED",
                "refresh_token_expired": "OAUTH_REFRESH_EXPIRED"}.get(err or "", "OAUTH_REJECTED")
        raise OAuthError(code, f"OAuth token request rejected (HTTP {r.status_code}{', ' + err if err else ''})", 400)
    return data


def exchange_code(settings, code, verifier, redirect_uri):
    return _token_request(settings, form={
        "grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri,
        "client_id": CLIENT_ID, "code_verifier": verifier})


def refresh_oauth(settings, refresh_token):
    return _token_request(settings, json_body={
        "client_id": CLIENT_ID, "grant_type": "refresh_token", "refresh_token": refresh_token,
        "scope": "openid profile email"})


def refresh_session_cookie(settings, session_token):
    """Exchange a chatgpt.com session cookie for a fresh accessToken."""
    s = _session(settings)
    try:
        r = s.get("https://chatgpt.com/api/auth/session",
                  cookies={"__Secure-next-auth.session-token": session_token}, timeout=30)
        data = r.json() if r.status_code == 200 else {}
    except Exception as e:
        raise OAuthError("SESSION_NETWORK", f"cannot reach chatgpt.com: {e}", 502)
    finally:
        s.close()
    if not data.get("accessToken"):
        raise OAuthError("SESSION_EXPIRED", "session cookie expired; sign in again", 400)
    new_cookie = None
    try:
        new_cookie = r.cookies.get("__Secure-next-auth.session-token")
    except Exception:
        pass
    return {"access_token": data["accessToken"], "session_token": new_cookie or data.get("sessionToken")}


# ─── Login flows ─────────────────────────────────────────────────────────────

def _pkce():
    verifier = secrets.token_urlsafe(64)[:96]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    return verifier, challenge


DONE_PAGE = ("<!doctype html><html lang=\"en\"><meta charset=\"utf-8\"><meta name=\"viewport\" "
             "content=\"width=device-width\"><title>{title}</title>"
             "<body style=\"font-family:Outfit,system-ui,sans-serif;max-width:32rem;margin:15vh auto;padding:0 1rem\">"
             "<h1>{title}</h1><p>{body}</p></body></html>")


class LoginFlows:
    """Pending browser sign-ins. One shared loopback listener serves them all."""

    def __init__(self, get_settings, on_tokens, events):
        self.get_settings = get_settings
        self.on_tokens = on_tokens      # callable(tokens: dict, flow: dict) -> account_id
        self.events = events
        self.flows = {}
        self.by_state = {}
        self.lock = threading.Lock()
        self.server = None
        self.server_error = None
        self.server_addr = None

    # loopback listener
    def _ensure_listener(self):
        settings = self.get_settings()
        addr = (settings.get("oauthCallbackHost") or "127.0.0.1", int(settings.get("oauthCallbackPort") or 1455))
        if self.server and self.server_addr == addr:
            return True
        self._stop_listener()
        flows = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                url = urllib.parse.urlsplit(self.path)
                if url.path != REDIRECT_PATH:
                    self.send_response(404)
                    self.end_headers()
                    return
                ok, title, body = flows._complete_from_query(url.query)
                page = DONE_PAGE.format(title=title, body=body).encode()
                self.send_response(200 if ok else 400)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'")
                self.send_header("Content-Length", str(len(page)))
                self.end_headers()
                self.wfile.write(page)

        class Server(ThreadingMixIn, HTTPServer):
            daemon_threads = True
            allow_reuse_address = True

            def handle_error(self, request, client_address):
                pass

        try:
            self.server = Server(addr, Handler)
        except OSError as e:
            self.server = None
            self.server_error = f"port {addr[1]} unavailable ({e.strerror or e})"
            log(f"OAuth loopback listener not started: {self.server_error}")
            return False
        self.server_addr = addr
        self.server_error = None
        threading.Thread(target=self.server.serve_forever, name="oauth-callback", daemon=True).start()
        log(f"OAuth callback listening on http://{addr[0]}:{addr[1]}{REDIRECT_PATH}")
        return True

    def _stop_listener(self):
        if self.server:
            try:
                self.server.shutdown()
                self.server.server_close()
            except Exception:
                pass
        self.server = None
        self.server_addr = None

    def _maybe_stop_listener(self):
        with self.lock:
            pending = any(f["status"] == "pending" for f in self.flows.values())
        if not pending:
            self._stop_listener()

    def _expire(self):
        now = time.time()
        with self.lock:
            for fid, f in list(self.flows.items()):
                if f["status"] == "pending" and now - f["createdTs"] > FLOW_TTL_SEC:
                    f["status"], f["error"], f["errorCode"] = "failed", "Sign-in timed out", "LOGIN_TIMEOUT"
                    self.by_state.pop(f["state"], None)
                if now - f["createdTs"] > FLOW_TTL_SEC * 2:
                    self.flows.pop(fid, None)

    @staticmethod
    def public(flow):
        return {k: flow.get(k) for k in ("id", "status", "label", "authorizationUrl", "redirectUri",
                                          "loopback", "loopbackError", "accountId", "error", "errorCode",
                                          "createdAt", "reauthAccountId")}

    def begin(self, label=None, reauth_account_id=None):
        self._expire()
        settings = self.get_settings()
        verifier, challenge = _pkce()
        state = secrets.token_urlsafe(32)
        redirect_uri = f"http://localhost:{int(settings.get('oauthCallbackPort') or 1455)}{REDIRECT_PATH}"
        params = {
            "response_type": "code", "client_id": CLIENT_ID, "redirect_uri": redirect_uri,
            "scope": SCOPE, "code_challenge": challenge, "code_challenge_method": "S256",
            "id_token_add_organizations": "true", "codex_cli_simplified_flow": "true",
            "state": state, "originator": "codex_cli_rs",
        }
        loopback = self._ensure_listener()
        flow = {
            "id": "login_" + secrets.token_hex(8), "status": "pending", "state": state,
            "verifier": verifier, "redirectUri": redirect_uri, "label": (label or "").strip()[:80] or None,
            "authorizationUrl": AUTHORIZE_URL + "?" + urllib.parse.urlencode(params),
            "loopback": loopback, "loopbackError": None if loopback else self.server_error,
            "createdTs": time.time(), "createdAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "reauthAccountId": reauth_account_id, "accountId": None, "error": None, "errorCode": None,
        }
        with self.lock:
            self.flows[flow["id"]] = flow
            self.by_state[state] = flow["id"]
        self.events.add("account.login.started", "Browser sign-in started", account_id=reauth_account_id)
        return self.public(flow)

    def get(self, flow_id):
        self._expire()
        with self.lock:
            flow = self.flows.get(flow_id)
        if not flow:
            raise OAuthError("LOGIN_FLOW_NOT_FOUND", "sign-in flow not found or expired", 404)
        return self.public(flow)

    def cancel(self, flow_id):
        with self.lock:
            flow = self.flows.get(flow_id)
            if flow and flow["status"] == "pending":
                flow["status"], flow["error"], flow["errorCode"] = "cancelled", "Cancelled", "LOGIN_CANCELLED"
                self.by_state.pop(flow["state"], None)
        self._maybe_stop_listener()

    def complete_callback_url(self, flow_id, raw):
        if not isinstance(raw, str) or not raw.strip() or len(raw) > 8192:
            raise OAuthError("INVALID_CALLBACK_URL", "paste the full URL from the browser address bar")
        raw = raw.strip()
        query = urllib.parse.urlsplit(raw).query if "://" in raw else raw.split("?", 1)[-1]
        params = urllib.parse.parse_qs(query)
        state = (params.get("state") or [""])[0]
        with self.lock:
            flow = self.flows.get(flow_id)
        if not flow:
            raise OAuthError("LOGIN_FLOW_NOT_FOUND", "sign-in flow not found or expired", 404)
        if flow["status"] != "pending":
            raise OAuthError("LOGIN_ALREADY_USED", "this sign-in already finished; start a new one", 409)
        if not state or not secrets.compare_digest(state, flow["state"]):
            raise OAuthError("INVALID_LOGIN_STATE", "this URL belongs to another sign-in; use the latest tab")
        ok, _, body = self._complete_from_query(query)
        if not ok:
            raise OAuthError(flow.get("errorCode") or "LOGIN_FAILED", body)
        return self.public(flow)

    def _complete_from_query(self, query):
        params = urllib.parse.parse_qs(query)
        state = (params.get("state") or [""])[0]
        with self.lock:
            fid = self.by_state.pop(state, None) if state else None
            flow = self.flows.get(fid) if fid else None
            if flow and flow["status"] != "pending":
                flow = None
            if flow:
                flow["status"] = "exchanging"
        if not flow:
            return False, "Sign-in link expired", "Start a new sign-in from the dashboard."
        if params.get("error"):
            return self._fail(flow, "LOGIN_DECLINED", "Sign-in was declined or cancelled.")
        code = (params.get("code") or [""])[0]
        if not code:
            return self._fail(flow, "INVALID_CALLBACK_URL", "The URL has no authorization code.")
        try:
            tokens = exchange_code(self.get_settings(), code, flow["verifier"], flow["redirectUri"])
            account_id = self.on_tokens(tokens, flow)
        except OAuthError as e:
            return self._fail(flow, e.code, str(e))
        except Exception as e:  # pragma: no cover - defensive
            return self._fail(flow, "LOGIN_FAILED", f"Sign-in failed: {e}")
        with self.lock:
            flow["status"], flow["accountId"] = "completed", account_id
        self._maybe_stop_listener()
        return True, "ChatGPT sign-in complete", "Return to the ChatGPT Web2API dashboard. You can close this tab."

    def _fail(self, flow, code, message):
        with self.lock:
            flow["status"], flow["errorCode"], flow["error"] = "failed", code, message
        self.events.add("account.login.failed", f"Browser sign-in failed: {message}", level="warn")
        self._maybe_stop_listener()
        return False, "Sign-in not completed", message
