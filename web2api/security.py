"""Admin authentication: scrypt password, cookie sessions, CSRF and login throttling.

* No password set: only loopback browsers get an admin session (bootstrap),
  and the dashboard asks them to set one.
* Password set (dashboard, `set-password` command or GATEWAY_ADMIN_PASSWORD):
  every admin browser must sign in.
"""

import hashlib
import hmac
import os
import secrets
import threading
import time

COOKIE = "c2a_admin"
SESSION_TTL = 12 * 3600
LOOPBACK = {"127.0.0.1", "::1", "::ffff:127.0.0.1"}
MIN_PASSWORD = 12


class AuthError(RuntimeError):
    def __init__(self, code, message, status=401):
        super().__init__(message)
        self.code = code
        self.status = status


def hash_password(password, salt=None):
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
    return f"scrypt$16384$8$1${salt.hex()}${digest.hex()}"


def verify_password(password, encoded):
    try:
        _, n, r, p, salt, digest = encoded.split("$")
        test = hashlib.scrypt(password.encode("utf-8"), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p),
                              dklen=len(bytes.fromhex(digest)))
        return hmac.compare_digest(test.hex(), digest)
    except (ValueError, TypeError):
        return False


class Security:
    def __init__(self, store, events):
        self.store = store
        self.events = events
        self.sessions = {}
        self.failures = {}
        self.lock = threading.Lock()
        env = os.environ.get("GATEWAY_ADMIN_PASSWORD")
        self.env_hash = None
        if env:
            if len(env) < MIN_PASSWORD:
                raise SystemExit(f"GATEWAY_ADMIN_PASSWORD must be at least {MIN_PASSWORD} characters")
            self.env_hash = hash_password(env)

    # ── password ────────────────────────────────────────────────────────
    def password_hash(self):
        return self.env_hash or self.store.admin().get("passwordHash")

    @property
    def auth_required(self):
        return bool(self.password_hash())

    @property
    def password_from_env(self):
        return bool(self.env_hash)

    def set_password(self, new, current=None):
        if self.env_hash:
            raise AuthError("PASSWORD_FROM_ENV", "password is set by GATEWAY_ADMIN_PASSWORD; change it there", 409)
        if not isinstance(new, str) or len(new) < MIN_PASSWORD or len(new) > 256:
            raise AuthError("WEAK_PASSWORD", f"password must be {MIN_PASSWORD}-256 characters", 400)
        existing = self.password_hash()
        if existing and not (isinstance(current, str) and verify_password(current, existing)):
            raise AuthError("WRONG_PASSWORD", "current password is wrong", 403)
        self.store.set_admin(passwordHash=hash_password(new), passwordSetAt=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
        with self.lock:
            self.sessions.clear()

    # ── sessions ────────────────────────────────────────────────────────
    def _throttle(self, ip):
        now = time.time()
        with self.lock:
            fails = [t for t in self.failures.get(ip, []) if now - t < 300]
            self.failures[ip] = fails
            if len(fails) >= 8:
                raise AuthError("LOGIN_THROTTLED", "too many attempts; wait 5 minutes", 429)

    def login(self, password, ip):
        self._throttle(ip)
        encoded = self.password_hash()
        if not encoded:
            raise AuthError("PASSWORD_NOT_SET", "no admin password set yet", 409)
        if not isinstance(password, str) or not verify_password(password, encoded):
            with self.lock:
                self.failures.setdefault(ip, []).append(time.time())
            self.events.add("admin.login.failed", f"Failed admin sign-in from {ip}", level="warn")
            raise AuthError("WRONG_PASSWORD", "wrong password", 401)
        return self.issue(ip)

    def issue(self, ip):
        token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(24)
        with self.lock:
            now = time.time()
            self.sessions = {k: v for k, v in self.sessions.items() if v["expires"] > now}
            self.sessions[token] = {"csrf": csrf, "expires": now + SESSION_TTL, "ip": ip}
        return token, csrf

    def session(self, cookie_header):
        token = parse_cookie(cookie_header).get(COOKIE)
        if not token:
            return None, None
        with self.lock:
            s = self.sessions.get(token)
            if not s or s["expires"] < time.time():
                self.sessions.pop(token, None)
                return None, None
            s["expires"] = time.time() + SESSION_TTL
            return token, s

    def logout(self, token):
        with self.lock:
            self.sessions.pop(token, None)

    @staticmethod
    def cookie(token, secure=False, clear=False):
        parts = [f"{COOKIE}={'' if clear else token}", "Path=/", "HttpOnly", "SameSite=Strict"]
        parts.append("Max-Age=0" if clear else f"Max-Age={SESSION_TTL}")
        if secure:
            parts.append("Secure")
        return "; ".join(parts)


def parse_cookie(header):
    out = {}
    for part in (header or "").split(";"):
        if "=" in part:
            k, v = part.strip().split("=", 1)
            out[k] = v
    return out
