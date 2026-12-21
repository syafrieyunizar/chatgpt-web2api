"""ChatGPT web backend client (chatgpt.com/backend-api).

Flow per request:
    1. GET chatgpt.com/ for cookies and the current build id (DPL)
    2. POST /backend-api/sentinel/chat-requirements (+ proof-of-work)
    3. POST /backend-api/conversation (SSE)
    4. Parse SSE into text deltas

Every function receives the account's access token and the gateway settings
explicitly, so many accounts can run side by side in one process.
"""

import hashlib
import io
import json
import os
import random
import re
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone

try:
    from curl_cffi import requests as cffi_requests
    HAS_CFFI = True
except ImportError:  # pragma: no cover - checked at startup
    cffi_requests = None
    HAS_CFFI = False

try:
    import pybase64
except ImportError:  # pragma: no cover
    import base64 as pybase64

try:
    from PIL import Image
    HAS_PIL = True
except ImportError:  # pragma: no cover
    Image = None
    HAS_PIL = False

from .logs import log

HOST_URL = "https://chatgpt.com"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
      "(KHTML, like Gecko) Version/17.0 Safari/605.1.15")
FALLBACK_DPL = "prod-f501fe933b3edf57aea882da888e1a544df99840"

# ─── Models ──────────────────────────────────────────────────────────────────

MODELS = {
    "gpt-6.2": {"slug": "gpt-6-2", "desc": "GPT-6.2 (default)"},
    "gpt-6.2-instant": {"slug": "gpt-6-2-instant", "desc": "GPT-6.2 Instant"},
    "gpt-6.2-thinking": {"slug": "gpt-6-2-thinking", "desc": "GPT-6.2 Thinking"},
    "gpt-6": {"slug": "gpt-6", "desc": "GPT-6"},
    "gpt-6-instant": {"slug": "gpt-6-instant", "desc": "GPT-6 Instant"},
    "gpt-6-thinking": {"slug": "gpt-6-thinking", "desc": "GPT-6 Thinking"},
    "gpt-6-mini": {"slug": "gpt-6-mini", "desc": "GPT-6 Mini"},
    "gpt-6-t-mini": {"slug": "gpt-6-t-mini", "desc": "GPT-6 Thinking Mini"},
    "gpt-6.3-astra-wm": {"slug": "gpt-6.3-astra-wm", "desc": "GPT-6.3 Astra (work mode)"},
    "gpt-6.2-astra-wm": {"slug": "gpt-6.2-astra-wm", "desc": "GPT-6.2 Astra (work mode)"},
    "gpt-6.2-sol-wm": {"slug": "gpt-6.2-sol-wm", "desc": "GPT-6.2 Sol (work mode)"},
    "gpt-6.1-terra-wm": {"slug": "gpt-6.1-terra-wm", "desc": "GPT-6.1 Terra (work mode)"},
    "gpt-6.1-sol-wm": {"slug": "gpt-6.1-sol-wm", "desc": "GPT-6.1 Sol (work mode)"},
    "gpt-6-astra-wm": {"slug": "gpt-6-astra-wm", "desc": "GPT-6 Astra (work mode)"},
    "gpt-6-luna-wm": {"slug": "gpt-6-luna-wm", "desc": "GPT-6 Luna (work mode)"},
    "gpt-6-sol-wm": {"slug": "gpt-6-sol-wm", "desc": "GPT-6 Sol (work mode)"},
    "research": {"slug": "research", "desc": "Deep Research (plain chat)"},
}

# Old names keep working; they are not advertised in /v1/models.
MODEL_ALIASES = {
    "gpt-6-2": "gpt-6.2",
    "gpt-6-2-instant": "gpt-6.2-instant",
    "gpt-6-2-thinking": "gpt-6.2-thinking",
}


def resolve_model(name, extra_slugs=()):
    """Model name from a client -> (public name, upstream slug) or (None, None)."""
    if not name:
        return None, None
    name = str(name).strip()
    name = MODEL_ALIASES.get(name, name)
    if name in MODELS:
        return name, MODELS[name]["slug"]
    if name in extra_slugs:
        return name, name
    for public, spec in MODELS.items():
        if spec["slug"] == name:
            return public, spec["slug"]
    return None, None


# ─── Errors ──────────────────────────────────────────────────────────────────

class UpstreamError(RuntimeError):
    """Upstream failure. `kind` drives the pool: auth, rate_limit, blocked,
    transient or fatal."""

    def __init__(self, kind, status, message, code=None):
        super().__init__(message)
        self.kind = kind
        self.status = status
        self.code = code or kind.upper()


def classify(status, body_text, where):
    text = (body_text or "")[:400]
    low = text.lower()
    if status == 401:
        return UpstreamError("auth", 401, f"{where}: token rejected (401)", "TOKEN_REJECTED")
    if status == 429:
        return UpstreamError("rate_limit", 429, f"{where}: rate limited (429)", "RATE_LIMITED")
    if status == 403:
        if "unusual activity" in low or "cf-" in low or "challenge" in low:
            return UpstreamError("blocked", 403, f"{where}: blocked by anti-bot (403)", "UPSTREAM_BLOCKED")
        if "deactivated" in low or "banned" in low:
            return UpstreamError("auth", 403, f"{where}: account deactivated (403)", "ACCOUNT_DEACTIVATED")
        return UpstreamError("blocked", 403, f"{where}: forbidden (403)", "UPSTREAM_FORBIDDEN")
    if 500 <= status <= 599:
        return UpstreamError("transient", status, f"{where}: upstream HTTP {status}", "UPSTREAM_UNAVAILABLE")
    if status == 404 and "model" in low:
        return UpstreamError("fatal", 400, f"{where}: model not available for this account", "MODEL_UNAVAILABLE")
    return UpstreamError("fatal", status, f"{where}: HTTP {status} {text[:200]}", "UPSTREAM_ERROR")


# ─── Session / headers ───────────────────────────────────────────────────────

def make_session(settings):
    return cffi_requests.Session(
        impersonate=settings.get("impersonate") or "safari15_3",
        proxy=settings.get("proxy") or None,
    )


def base_headers(access_token, account_id=None):
    h = {
        "accept": "*/*",
        "accept-language": "en-US,en;q=0.9",
        "content-type": "application/json",
        "origin": HOST_URL,
        "referer": HOST_URL + "/",
        "user-agent": UA,
    }
    if access_token:
        h["authorization"] = f"Bearer {access_token}"
    if account_id:
        h["chatgpt-account-id"] = account_id
    return h


# ─── Proof of work ───────────────────────────────────────────────────────────

POW_CORES = [8, 16, 24, 32]
POW_NAVIGATOR_KEYS = [
    "webdriver−false", "vendor−Google Inc.", "cookieEnabled−true",
    "product−Gecko", "hardwareConcurrency−32", "pdfViewerEnabled−true",
]
POW_DOCUMENT_KEYS = ["location"]
POW_WINDOW_KEYS = ["0", "window", "self", "document", "name", "location",
                   "navigator", "crypto", "localStorage", "performance"]

_dpl_lock = threading.Lock()
_dpl = {"scripts": [], "dpl": "", "time": 0}


def _parse_time():
    now = datetime.now(timezone(timedelta(hours=-5)))
    return now.strftime("%a %b %d %Y %H:%M:%S") + " GMT-0500 (Eastern Standard Time)"


def _update_dpl_from_html(html):
    scripts = re.findall(r'<script[^>]+src="([^"]+)"', html or "")
    found = ""
    for src in scripts:
        m = re.search(r"/_next/static/([^/]+)/", src)
        if m:
            found = m.group(1)
            break
    if not found:
        m = re.search(r'data-build="([^"]+)"', html or "")
        if m:
            found = m.group(1)
    with _dpl_lock:
        if scripts:
            _dpl["scripts"] = scripts
        if found:
            _dpl["dpl"] = found
            _dpl["time"] = int(time.time())


def _pow_config():
    with _dpl_lock:
        scripts, dpl = list(_dpl["scripts"]), _dpl["dpl"] or FALLBACK_DPL
    return [
        random.choice([1920 + 1080, 2560 + 1440, 1920 + 1200]),
        _parse_time(),
        4294705152,
        0,
        UA,
        random.choice(scripts) if scripts else "",
        dpl,
        "en-US",
        "en-US,es-US,en,es",
        0,
        random.choice(POW_NAVIGATOR_KEYS),
        random.choice(POW_DOCUMENT_KEYS),
        random.choice(POW_WINDOW_KEYS),
        time.perf_counter() * 1000,
        str(uuid.uuid4()),
        "",
        random.choice(POW_CORES),
        time.time() * 1000 - (time.perf_counter() * 1000),
    ]


def _pow_answer(seed, diff, config):
    diff_len = len(diff)
    seed_enc = seed.encode()
    p1 = (json.dumps(config[:3], separators=(",", ":"), ensure_ascii=False)[:-1] + ",").encode()
    p2 = ("," + json.dumps(config[4:9], separators=(",", ":"), ensure_ascii=False)[1:-1] + ",").encode()
    p3 = ("," + json.dumps(config[10:], separators=(",", ":"), ensure_ascii=False)[1:]).encode()
    target = bytes.fromhex(diff)
    for i in range(500000):
        final = p1 + str(i).encode() + p2 + str(i >> 1).encode() + p3
        base = pybase64.b64encode(final)
        if hashlib.sha3_512(seed_enc + base).digest()[:diff_len] <= target:
            return base.decode(), True
    return "wQ8Lk5FbGpA2NcR9dShT6gYjU7VxZ4D" + pybase64.b64encode(f'"{seed}"'.encode()).decode(), False


def _requirements_token(config):
    answer, _ = _pow_answer(format(random.random()), "0fffff", config)
    return "gAAAAAC" + answer


# ─── Files ───────────────────────────────────────────────────────────────────

MULTIMODAL_MIMES = {"image/jpeg", "image/webp", "image/png", "image/gif"}
MY_FILES_MIMES = {
    "text/x-php", "application/msword", "text/x-c", "text/html",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/json", "text/javascript", "application/pdf",
    "text/x-java", "text/x-tex", "text/x-typescript", "text/x-sh",
    "text/x-csharp", "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "text/x-c++", "application/x-latex", "text/markdown", "text/plain",
    "text/x-ruby", "text/x-script.python",
}
MIME_EXT_MAP = {
    "image/jpeg": ".jpg", "image/png": ".png", "image/gif": ".gif",
    "image/webp": ".webp", "application/pdf": ".pdf", "text/plain": ".txt",
    "text/markdown": ".md", "application/json": ".json", "text/html": ".html",
    "text/css": ".css", "text/xml": ".xml", "application/xml": ".xml",
    "application/msword": ".doc",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": ".pptx",
    "text/x-python": ".py", "text/x-script.python": ".py", "text/x-sh": ".sh",
    "text/javascript": ".js", "text/x-java": ".java", "text/x-c": ".c",
    "text/x-c++": ".cpp", "text/x-csharp": ".cs", "text/x-ruby": ".rb",
    "text/x-tex": ".tex", "application/x-latex": ".latex",
    "application/zip": ".zip", "text/csv": ".csv", "application/rtf": ".rtf",
}
TEXT_EXTENSIONS = {".txt", ".md", ".csv", ".json", ".xml", ".html", ".htm", ".css", ".js",
                   ".py", ".sh", ".log", ".ini", ".yaml", ".yml", ".tex", ".rtf"}
MAX_FILE_BYTES = 25 * 1024 * 1024


def _parse_data_url(data_url):
    m = re.match(r"data:([^;,]+)?(;base64)?,(.*)", data_url, re.S)
    if not m:
        return None, None
    mime, is_b64, payload = m.group(1), m.group(2), m.group(3)
    if is_b64:
        return pybase64.b64decode(payload), (mime or "application/octet-stream")
    return payload.encode("utf-8"), (mime or "text/plain")


def fetch_file(source, session, allow_remote=True):
    if isinstance(source, str) and source.startswith("data:"):
        content, mime = _parse_data_url(source)
        if content is None:
            raise UpstreamError("fatal", 400, "invalid data: URL", "INVALID_ATTACHMENT")
        return content, mime
    if not allow_remote:
        raise UpstreamError("fatal", 403, "remote file URLs are disabled in Settings", "REMOTE_FILES_DISABLED")
    if not re.match(r"^https?://", str(source or ""), re.I):
        raise UpstreamError("fatal", 400, "unsupported attachment URL", "INVALID_ATTACHMENT")
    r = session.get(source, timeout=60)
    if r.status_code != 200:
        raise UpstreamError("fatal", 400, f"attachment URL returned HTTP {r.status_code}", "ATTACHMENT_FETCH_FAILED")
    if len(r.content) > MAX_FILE_BYTES:
        raise UpstreamError("fatal", 413, "attachment larger than 25 MiB", "ATTACHMENT_TOO_LARGE")
    mime = r.headers.get("Content-Type", "").split(";")[0].strip() or "application/octet-stream"
    return r.content, mime


def _decode_bytes(content):
    for enc in ("utf-8", "latin-1", "cp1252"):
        try:
            return content.decode(enc)
        except (UnicodeDecodeError, ValueError):
            continue
    return content.decode("utf-8", errors="replace")


def _extract_pdf(content):
    try:
        from pypdf import PdfReader
    except ImportError:
        return None, "PDF parsing needs pypdf"
    try:
        pages = [(p.extract_text() or "").strip() for p in PdfReader(io.BytesIO(content)).pages]
    except Exception as e:
        return None, f"PDF parse error: {e}"
    pages = [p for p in pages if p]
    return ("\n\n".join(pages), None) if pages else (None, "PDF has no extractable text")


def _extract_docx(content):
    try:
        from docx import Document
    except ImportError:
        return None, "DOCX parsing needs python-docx"
    try:
        doc = Document(io.BytesIO(content))
        parts = [p.text for p in doc.paragraphs if p.text.strip()]
        for tbl in doc.tables:
            for row in tbl.rows:
                cells = [c.text.strip() for c in row.cells]
                if any(cells):
                    parts.append(" | ".join(cells))
    except Exception as e:
        return None, f"DOCX parse error: {e}"
    return ("\n".join(parts), None) if parts else (None, "DOCX has no extractable text")


def _extract_xlsx(content):
    try:
        import openpyxl
    except ImportError:
        return None, "XLSX parsing needs openpyxl"
    try:
        wb = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        parts = []
        for ws in wb.worksheets:
            rows = []
            for row in ws.iter_rows(values_only=True):
                cells = ["" if c is None else str(c) for c in row]
                if any(x.strip() for x in cells):
                    rows.append("\t".join(cells))
            if rows:
                parts.append(f"[Sheet: {ws.title}]\n" + "\n".join(rows))
    except Exception as e:
        return None, f"XLSX parse error: {e}"
    return ("\n\n".join(parts), None) if parts else (None, "XLSX has no readable rows")


def parse_file_text(content, mime, filename):
    """Extract text locally -> (text, error). Images return (None, None)."""
    if not content:
        return None, "empty file"
    mime = (mime or "").lower()
    ext = os.path.splitext(filename or "")[1].lower()
    if mime.startswith("image/"):
        return None, None
    if mime.startswith("text/") or ext in TEXT_EXTENSIONS:
        return _decode_bytes(content), None
    if mime == "application/pdf" or ext == ".pdf":
        return _extract_pdf(content)
    if ext == ".docx" or mime.endswith("wordprocessingml.document"):
        return _extract_docx(content)
    if ext == ".xlsx" or mime.endswith("spreadsheetml.sheet"):
        return _extract_xlsx(content)
    if mime == "application/msword" or ext == ".doc":
        return None, ".doc is not supported; convert to .docx or .pdf"
    decoded = _decode_bytes(content)
    sample = decoded[:2000]
    if sample and sum(1 for ch in sample if ch.isprintable() or ch in "\n\t\r") / len(sample) > 0.9:
        return decoded, None
    return None, f"unsupported file type: {mime or ext or 'unknown'}"


# ─── Client ──────────────────────────────────────────────────────────────────

class ChatGPTClient:
    """One upstream exchange for one account. Not thread-safe; create per request."""

    def __init__(self, settings, access_token, account_id=None):
        self.settings = settings
        self.access_token = access_token
        self.account_id = account_id
        self.session = make_session(settings)
        self.device_id = str(uuid.uuid4())

    def close(self):
        try:
            self.session.close()
        except Exception:
            pass

    def _headers(self, extra=None):
        h = base_headers(self.access_token, self.account_id)
        h["oai-device-id"] = self.device_id
        if extra:
            h.update(extra)
        return h

    def _timeout(self):
        return int(self.settings.get("requestTimeoutSec") or 120)

    # Step 1
    def warmup(self):
        try:
            r = self.session.get(HOST_URL + "/", headers={"user-agent": UA}, timeout=15)
            _update_dpl_from_html(r.text)
            return r.status_code
        except Exception as e:
            log(f"page warmup failed: {e}")
            return 0

    # Step 2 + 3
    def chat_requirements(self):
        config = _pow_config()
        r = self.session.post(HOST_URL + "/backend-api/sentinel/chat-requirements",
                              headers=self._headers(), json={"p": _requirements_token(config)}, timeout=20)
        if r.status_code != 200:
            raise classify(r.status_code, r.text, "chat-requirements")
        data = r.json()
        chat_token = data.get("token")
        if not chat_token:
            raise UpstreamError("transient", 502, "chat-requirements returned no token", "SENTINEL_FAILED")
        proof = None
        pow_data = data.get("proofofwork") or {}
        if pow_data.get("required"):
            answer, solved = _pow_answer(pow_data.get("seed", ""), pow_data.get("difficulty", "0fffff"), config)
            proof = "gAAAAAB" + answer
            if not solved:
                log("proof-of-work not solved within budget; sending fallback answer")
        return chat_token, proof

    # Files
    def _upload(self, content, mime):
        width = height = None
        if mime.startswith("image/"):
            if not HAS_PIL:
                raise UpstreamError("fatal", 400, "Pillow is required for image uploads", "IMAGE_UNSUPPORTED")
            with Image.open(io.BytesIO(content)) as img:
                width, height = img.width, img.height
        name = f"{uuid.uuid4()}{MIME_EXT_MAP.get(mime, '')}"
        use_case = "multimodal" if mime in MULTIMODAL_MIMES else "my_files" if mime in MY_FILES_MIMES else "ace_upload"
        r = self.session.post(HOST_URL + "/backend-api/files", headers=self._headers(), json={
            "file_name": name, "file_size": len(content), "reset_rate_limits": False,
            "timezone_offset_min": -480, "use_case": use_case}, timeout=20)
        if r.status_code != 200:
            raise classify(r.status_code, r.text, "files")
        res = r.json()
        file_id, upload_url = res.get("file_id"), res.get("upload_url")
        if not file_id or not upload_url:
            raise UpstreamError("transient", 502, "files: no upload url", "UPLOAD_FAILED")
        put = self.session.put(upload_url, data=content, timeout=60, headers={
            "accept": "application/json, text/plain, */*", "content-type": mime,
            "x-ms-blob-type": "BlockBlob", "x-ms-version": "2020-04-08"})
        if put.status_code != 201:
            raise UpstreamError("transient", 502, f"blob upload HTTP {put.status_code}", "UPLOAD_FAILED")
        r = self.session.post(HOST_URL + f"/backend-api/files/{file_id}/uploaded",
                              headers=self._headers(), json={}, timeout=15)
        if r.status_code != 200:
            raise classify(r.status_code, r.text, "files/uploaded")
        if use_case != "ace_upload":
            deadline = time.time() + 30
            while time.time() < deadline:
                try:
                    s = self.session.get(HOST_URL + f"/backend-api/files/{file_id}", headers=self._headers(), timeout=10)
                    if s.status_code == 200 and s.json().get("retrieval_index_status") in ("success", "failed"):
                        break
                except Exception:
                    pass
                time.sleep(1)
        return {"file_id": file_id, "file_name": name, "size": len(content), "mime_type": mime,
                "width": width, "height": height}

    def _build_messages(self, messages):
        file_mode = self.settings.get("fileMode") or "parse"
        allow_remote = self.settings.get("allowRemoteFiles", True)
        out = []
        for msg in messages:
            role = msg.get("role", "user")
            if role == "developer":
                role = "system"
            if role not in ("system", "user", "assistant"):
                role = "user"
            content = msg.get("content", "")
            if not isinstance(content, list):
                out.append({"id": str(uuid.uuid4()), "author": {"role": role},
                            "content": {"content_type": "text", "parts": [str(content or "")]}, "metadata": {}})
                continue
            parts, attachments = [], []
            for c in content:
                if not isinstance(c, dict):
                    continue
                ctype = c.get("type")
                if ctype in ("text", "input_text", "output_text"):
                    parts.append(c.get("text", ""))
                    continue
                if ctype in ("image_url", "input_image"):
                    src = c.get("image_url")
                    src = src.get("url") if isinstance(src, dict) else src
                    fname = ""
                elif ctype in ("file", "input_file"):
                    info = c.get("file") if isinstance(c.get("file"), dict) else c
                    src = info.get("file_data") or info.get("file_url") or info.get("url")
                    fname = info.get("filename") or ""
                else:
                    continue
                if not src:
                    continue
                data, mime = fetch_file(src, self.session, allow_remote)
                mime = mime or "application/octet-stream"
                if file_mode == "parse" and not mime.startswith("image/"):
                    text, err = parse_file_text(data, mime, fname)
                    if text is not None:
                        parts.append(f"[File: {fname or 'attachment'}]\n{text.strip()}")
                        continue
                    if err:
                        log(f"attachment parse failed ({fname or mime}): {err}")
                meta = self._upload(data, mime)
                att = {"id": meta["file_id"], "size": meta["size"], "name": fname or meta["file_name"],
                       "mime_type": meta["mime_type"]}
                if meta["width"] is not None:
                    att["width"], att["height"] = meta["width"], meta["height"]
                    parts.append({"content_type": "image_asset_pointer",
                                  "asset_pointer": f"file-service://{meta['file_id']}",
                                  "size_bytes": meta["size"], "width": meta["width"], "height": meta["height"]})
                attachments.append(att)
            out.append({
                "id": str(uuid.uuid4()), "author": {"role": role},
                "content": {"content_type": "multimodal_text" if attachments else "text", "parts": parts or [""]},
                "metadata": {"attachments": attachments} if attachments else {},
            })
        return out

    # Step 4
    def open_conversation(self, messages, model_slug):
        """Open the SSE stream. Raises UpstreamError before any byte is read."""
        self.warmup()
        chat_token, proof = self.chat_requirements()
        headers = self._headers({"accept": "text/event-stream",
                                 "openai-sentinel-chat-requirements-token": chat_token})
        if proof:
            headers["openai-sentinel-proof-token"] = proof
        body = {
            "action": "next",
            "client_contextual_info": {
                "is_dark_mode": False, "time_since_loaded": random.randint(50, 500),
                "page_height": random.randint(500, 1000), "page_width": random.randint(1000, 2000),
                "pixel_ratio": 1.5, "screen_height": random.randint(800, 1200),
                "screen_width": random.randint(1200, 2200),
            },
            "conversation_mode": {"kind": "primary_assistant"},
            "conversation_origin": None,
            "force_paragen": False,
            "force_paragen_model_slug": "",
            "force_rate_limit": False,
            "force_use_sse": True,
            "history_and_training_disabled": bool(self.settings.get("historyDisabled", True)),
            "messages": self._build_messages(messages),
            "model": model_slug,
            "paragen_cot_summary_display_override": "allow",
            "paragen_stream_type_override": None,
            "parent_message_id": str(uuid.uuid4()),
            "reset_rate_limits": False,
            "suggestions": [],
            "supported_encodings": [],
            "system_hints": [],
            "timezone": "America/Los_Angeles",
            "timezone_offset_min": -480,
            "variant_purpose": "comparison_implicit",
            "websocket_request_id": str(uuid.uuid4()),
        }
        resp = self.session.post(HOST_URL + "/backend-api/conversation", headers=headers, json=body,
                                 timeout=self._timeout(), stream=True)
        if resp.status_code != 200:
            try:
                text = resp.text
            except Exception:
                text = ""
            resp.close()
            raise classify(resp.status_code, text, "conversation")
        return resp

    # Account info
    def me(self):
        r = self.session.get(HOST_URL + "/backend-api/me", headers=self._headers(), timeout=20)
        if r.status_code != 200:
            raise classify(r.status_code, r.text, "me")
        return r.json()

    def list_models(self):
        r = self.session.get(HOST_URL + "/backend-api/models", headers=self._headers(), timeout=20)
        if r.status_code != 200:
            raise classify(r.status_code, r.text, "models")
        return [m.get("slug") for m in (r.json().get("models") or []) if m.get("slug")]

    def usage(self):
        """Usage limits, the same payload the Codex CLI reads (/wham/usage)."""
        r = self.session.get(HOST_URL + "/backend-api/wham/usage", headers=self._headers(), timeout=20)
        if r.status_code != 200:
            raise classify(r.status_code, r.text, "usage")
        return r.json()

    def accounts_check(self):
        """Workspaces and their subscription entitlement (billing expiry)."""
        r = self.session.get(HOST_URL + "/backend-api/accounts/check/v4-2023-04-27",
                             headers=self._headers(), timeout=20)
        if r.status_code != 200:
            raise classify(r.status_code, r.text, "accounts_check")
        return r.json()


# ─── Usage / subscription parsing (defensive: fields are undocumented) ──────

def iso_time(value):
    """Epoch seconds/ms or an ISO string -> ISO 8601 UTC string, else None."""
    if value in (None, "", 0):
        return None
    if isinstance(value, (int, float)) or (isinstance(value, str) and value.replace(".", "", 1).isdigit()):
        num = float(value)
        if num > 1e12:
            num /= 1000
        return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(num))
    if isinstance(value, str):
        text = value.strip().replace(" ", "T")
        if text.endswith("+00:00"):
            text = text[:-6] + "Z"
        if len(text) >= 19:
            return text[:19] + "Z"
    return None


def _window(name, snap, label=None):
    if not isinstance(snap, dict):
        return None
    try:
        used = float(snap.get("used_percent") or 0)
    except (TypeError, ValueError):
        return None
    used = max(0.0, min(100.0, used))
    reset_at = iso_time(snap.get("reset_at"))
    if not reset_at and snap.get("reset_after_seconds") is not None:
        try:
            reset_at = iso_time(time.time() + float(snap["reset_after_seconds"]))
        except (TypeError, ValueError):
            reset_at = None
    try:
        window_sec = int(snap.get("limit_window_seconds") or 0) or None
    except (TypeError, ValueError):
        window_sec = None
    return {"name": name, "label": label, "usedPercent": round(used, 1),
            "remainingPercent": round(100.0 - used, 1), "windowSec": window_sec, "resetAt": reset_at}


def parse_usage(raw):
    """/wham/usage payload -> compact summary stored on the account."""
    if not isinstance(raw, dict):
        return None
    out = {"plan": raw.get("plan_type"), "windows": [], "allowed": None, "limitReached": None,
           "credits": None, "reachedType": None}
    rl = raw.get("rate_limit")
    if isinstance(rl, dict):
        out["allowed"] = rl.get("allowed")
        out["limitReached"] = rl.get("limit_reached")
        for key in ("primary_window", "secondary_window"):
            w = _window(key.split("_")[0], rl.get(key))
            if w:
                out["windows"].append(w)
    for extra in raw.get("additional_rate_limits") or []:
        if not isinstance(extra, dict):
            continue
        name = extra.get("limit_name") or extra.get("metered_feature") or "extra"
        details = extra.get("rate_limit") or {}
        for key in ("primary_window", "secondary_window"):
            w = _window(f"{name}:{key.split('_')[0]}", details.get(key), name)
            if w:
                out["windows"].append(w)
    credits = raw.get("credits")
    if isinstance(credits, dict):
        out["credits"] = {"hasCredits": bool(credits.get("has_credits")),
                          "unlimited": bool(credits.get("unlimited")),
                          "balance": credits.get("balance")}
    reached = raw.get("rate_limit_reached_type")
    if isinstance(reached, dict):
        out["reachedType"] = reached.get("type")
    return out


def parse_subscription(raw, account_id=None):
    """/accounts/check payload -> {plan, active, expiresAt, willRenew, ...} for one workspace."""
    if not isinstance(raw, dict):
        return None
    accounts = raw.get("accounts")
    entry = None
    if isinstance(accounts, dict):
        entry = accounts.get(account_id) if account_id else None
        if entry is None:
            entry = accounts.get("default")
        if entry is None:
            ordering = raw.get("account_ordering") or list(accounts)
            entry = accounts.get(ordering[0]) if ordering else None
    elif isinstance(accounts, list):
        entry = next((a for a in accounts if isinstance(a, dict) and
                      (a.get("id") == account_id or (a.get("account") or {}).get("account_id") == account_id)), None)
        entry = entry or (accounts[0] if accounts else None)
    if not isinstance(entry, dict):
        return None
    ent = entry.get("entitlement") or {}
    last = entry.get("last_active_subscription") or {}
    acct = entry.get("account") or {}
    out = {
        "plan": ent.get("subscription_plan") or acct.get("plan_type") or entry.get("plan_type"),
        "active": ent.get("has_active_subscription"),
        "expiresAt": iso_time(ent.get("expires_at") or ent.get("active_until")),
        "renewsAt": iso_time(ent.get("renews_at")),
        "cancelsAt": iso_time(ent.get("cancels_at")),
        "willRenew": last.get("will_renew") if "will_renew" in last else ent.get("will_renew"),
        "billingPeriod": ent.get("billing_period"),
        "billingCurrency": ent.get("billing_currency"),
        "origin": last.get("purchase_origin_platform"),
        "delinquent": ent.get("is_delinquent"),
    }
    out = {k: v for k, v in out.items() if v is not None}
    return out or None


# ─── SSE parsing ─────────────────────────────────────────────────────────────

def iter_text_deltas(lines):
    """ChatGPT SSE lines -> text deltas (str). Raises UpstreamError on stream error.

    Only assistant text addressed to the user is emitted. When a new assistant
    message starts, its text is appended after the previous one.
    """
    current_id, current_text = None, ""
    for raw in lines:
        line = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else (raw or "")
        if not line.startswith("data: "):
            continue
        payload = line[6:]
        if payload == "[DONE]":
            return
        try:
            data = json.loads(payload)
        except json.JSONDecodeError:
            continue
        if not isinstance(data, dict):
            continue
        if data.get("error") and not data.get("message"):
            err = data["error"]
            msg = err if isinstance(err, str) else json.dumps(err)[:300]
            raise UpstreamError("transient", 502, f"stream error: {msg}", "STREAM_ERROR")
        message = data.get("message") or {}
        if not message or (message.get("author") or {}).get("role") != "assistant":
            continue
        if message.get("recipient", "all") != "all":
            continue
        content = message.get("content") or {}
        if content.get("content_type") != "text":
            continue
        parts = content.get("parts") or []
        if not parts or not isinstance(parts[0], str):
            continue
        text = parts[0]
        mid = message.get("id")
        if mid != current_id:
            if current_id is not None and current_text and text:
                yield "\n\n"
            current_id, current_text = mid, ""
        if len(text) > len(current_text):
            yield text[len(current_text):]
            current_text = text
