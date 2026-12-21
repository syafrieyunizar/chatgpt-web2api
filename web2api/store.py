"""Private gateway state: accounts, API keys, settings, admin password.

Stored as one JSON file (mode 0600) inside a 0700 data directory. Writes are
atomic (temp file + rename). Credentials never leave this module except
through `credentials()`.
"""

import copy
import hashlib
import json
import os
import secrets
import threading
import time
import uuid

from .logs import now_iso

DEFAULT_SETTINGS = {
    "defaultModel": "gpt-6.2",
    "routingStrategy": "round_robin",   # round_robin | least_used | fill_first
    "maxFailover": 3,                   # other accounts tried after a failure
    "retryAttempts": 2,                 # retries on the same account for transient errors
    "retryDelaySec": 2,
    "requestTimeoutSec": 120,
    "maxConcurrent": 16,                # gateway-wide active generations
    "maxConcurrentPerAccount": 2,
    "rateLimitCooldownSec": 600,
    "blockedCooldownSec": 1800,
    "transientCooldownSec": 60,
    "autoRefresh": True,                # refresh tokens before they expire
    "refreshBeforeSec": 86400,
    "historyDisabled": True,
    "fileMode": "parse",                # parse | upload
    "allowRemoteFiles": True,
    "impersonate": "safari15_3",
    "proxy": "",
    "logBodies": False,                 # keep prompt/reply previews in the request log
    "logRetention": 1000,
    "requireApiKey": True,
    "oauthCallbackHost": "127.0.0.1",
    "oauthCallbackPort": 1455,
    "extraModels": [],
    "usageRefreshSec": 900,             # 0 disables background usage polling
}

SETTING_RULES = {
    "defaultModel": str,
    "routingStrategy": ("round_robin", "least_used", "fill_first"),
    "maxFailover": (0, 20),
    "retryAttempts": (1, 10),
    "retryDelaySec": (0, 60),
    "requestTimeoutSec": (10, 900),
    "maxConcurrent": (1, 512),
    "maxConcurrentPerAccount": (1, 32),
    "rateLimitCooldownSec": (0, 86400),
    "blockedCooldownSec": (0, 86400),
    "transientCooldownSec": (0, 3600),
    "autoRefresh": bool,
    "refreshBeforeSec": (300, 864000),
    "historyDisabled": bool,
    "fileMode": ("parse", "upload"),
    "allowRemoteFiles": bool,
    "impersonate": str,
    "proxy": str,
    "logBodies": bool,
    "logRetention": (100, 20000),
    "requireApiKey": bool,
    "oauthCallbackHost": ("127.0.0.1", "0.0.0.0"),
    "oauthCallbackPort": (1, 65535),
    "extraModels": list,
    "usageRefreshSec": (0, 86400),
}

SECRET_FIELDS = ("accessToken", "refreshToken", "sessionToken", "idToken")
PUBLIC_ACCOUNT_FIELDS = (
    "id", "label", "email", "name", "plan", "chatgptAccountId", "source", "enabled",
    "status", "statusReason", "lastError", "lastErrorAt", "createdAt", "updatedAt",
    "lastRefreshAt", "lastUsedAt", "expiresAt", "cooldownUntil", "cooldownReason",
    "requests", "successes", "failures", "priority", "models",
    "usage", "subscription", "subscriptionUntil", "usageCheckedAt", "usageError",
)


class StoreError(ValueError):
    def __init__(self, code, message, status=400):
        super().__init__(message)
        self.code = code
        self.status = status


def hash_key(raw):
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class Store:
    def __init__(self, data_dir):
        self.data_dir = os.path.abspath(data_dir)
        os.makedirs(self.data_dir, mode=0o700, exist_ok=True)
        try:
            os.chmod(self.data_dir, 0o700)
        except OSError:
            pass
        self.path = os.path.join(self.data_dir, "state.json")
        self.lock = threading.RLock()
        self.data = {"version": 1, "admin": {}, "settings": {}, "accounts": [], "keys": []}
        if os.path.exists(self.path):
            with open(self.path, encoding="utf-8") as f:
                loaded = json.load(f)
            self.data.update(loaded)
        self.data["settings"] = {**DEFAULT_SETTINGS, **(self.data.get("settings") or {})}
        cb_host = os.environ.get("GATEWAY_CALLBACK_HOST")
        if cb_host in ("127.0.0.1", "0.0.0.0"):
            # Containers must bind 0.0.0.0 for the published callback port to work.
            self.data["settings"]["oauthCallbackHost"] = cb_host
        self.save()

    # ── persistence ─────────────────────────────────────────────────────
    def save(self):
        with self.lock:
            tmp = self.path + ".tmp"
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, indent=2)
            os.replace(tmp, self.path)

    def file_path(self, name):
        return os.path.join(self.data_dir, name)

    # ── settings ────────────────────────────────────────────────────────
    def settings(self):
        with self.lock:
            return copy.deepcopy(self.data["settings"])

    def update_settings(self, patch):
        if not isinstance(patch, dict):
            raise StoreError("INVALID_SETTINGS", "settings must be an object")
        clean = {}
        for key, value in patch.items():
            rule = SETTING_RULES.get(key)
            if rule is None:
                raise StoreError("UNKNOWN_SETTING", f"unknown setting: {key}")
            if rule is bool:
                if not isinstance(value, bool):
                    raise StoreError("INVALID_SETTING", f"{key} must be true or false")
            elif rule is str:
                if not isinstance(value, str) or len(value) > 300:
                    raise StoreError("INVALID_SETTING", f"{key} must be text")
                value = value.strip()
            elif rule is list:
                if not isinstance(value, list) or not all(isinstance(v, str) and 0 < len(v) < 80 for v in value):
                    raise StoreError("INVALID_SETTING", f"{key} must be a list of names")
                value = sorted(set(v.strip() for v in value))[:100]
            elif isinstance(rule, tuple) and rule and isinstance(rule[0], str):
                if value not in rule:
                    raise StoreError("INVALID_SETTING", f"{key} must be one of {', '.join(rule)}")
            else:
                lo, hi = rule
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not lo <= value <= hi:
                    raise StoreError("INVALID_SETTING", f"{key} must be between {lo} and {hi}")
                value = int(value)
            clean[key] = value
        if "proxy" in clean and clean["proxy"] and not clean["proxy"].split("://")[0] in ("http", "https", "socks5", "socks5h", "socks4"):
            raise StoreError("INVALID_SETTING", "proxy must start with http://, https:// or socks5://")
        with self.lock:
            self.data["settings"].update(clean)
            self.save()
            return self.settings()

    # ── admin ───────────────────────────────────────────────────────────
    def admin(self):
        with self.lock:
            return dict(self.data.get("admin") or {})

    def set_admin(self, **fields):
        with self.lock:
            self.data.setdefault("admin", {}).update(fields)
            self.save()

    # ── accounts ────────────────────────────────────────────────────────
    def _find(self, account_id):
        for acc in self.data["accounts"]:
            if acc["id"] == account_id:
                return acc
        raise StoreError("ACCOUNT_NOT_FOUND", "account not found", 404)

    @staticmethod
    def public_account(acc):
        out = {k: acc.get(k) for k in PUBLIC_ACCOUNT_FIELDS}
        out["hasRefreshToken"] = bool(acc.get("refreshToken") or acc.get("sessionToken"))
        out["hasAccessToken"] = bool(acc.get("accessToken"))
        return out

    def accounts(self, public=True):
        with self.lock:
            items = sorted(self.data["accounts"], key=lambda a: (a.get("priority", 0), a.get("createdAt", "")))
            return [self.public_account(a) if public else copy.deepcopy(a) for a in items]

    def account(self, account_id, public=True):
        with self.lock:
            acc = self._find(account_id)
            return self.public_account(acc) if public else copy.deepcopy(acc)

    def find_by_identity(self, email=None, chatgpt_account_id=None, user_id=None):
        with self.lock:
            for acc in self.data["accounts"]:
                if user_id and acc.get("userId") == user_id and acc.get("chatgptAccountId") == chatgpt_account_id:
                    return acc["id"]
                if email and acc.get("email") == email and acc.get("chatgptAccountId") == chatgpt_account_id:
                    return acc["id"]
        return None

    def upsert_account(self, fields, account_id=None):
        now = now_iso()
        with self.lock:
            if account_id:
                acc = self._find(account_id)
            else:
                acc = {"id": "acc_" + uuid.uuid4().hex[:10], "createdAt": now, "enabled": True,
                       "requests": 0, "successes": 0, "failures": 0, "priority": 0}
                self.data["accounts"].append(acc)
            acc.update({k: v for k, v in fields.items()})
            acc["updatedAt"] = now
            if not acc.get("label"):
                acc["label"] = acc.get("email") or f"Account {len(self.data['accounts'])}"
            self.save()
            return acc["id"]

    def update_account(self, account_id, patch):
        allowed = {"label", "enabled", "priority"}
        if not isinstance(patch, dict) or set(patch) - allowed:
            raise StoreError("INVALID_ACCOUNT_PATCH", "only label, enabled and priority can be changed")
        if "label" in patch and (not isinstance(patch["label"], str) or not 0 < len(patch["label"].strip()) <= 80):
            raise StoreError("INVALID_LABEL", "label must be 1-80 characters")
        if "enabled" in patch and not isinstance(patch["enabled"], bool):
            raise StoreError("INVALID_ACCOUNT_PATCH", "enabled must be true or false")
        if "priority" in patch and (isinstance(patch["priority"], bool) or not isinstance(patch["priority"], int) or not -100 <= patch["priority"] <= 100):
            raise StoreError("INVALID_ACCOUNT_PATCH", "priority must be -100..100")
        with self.lock:
            acc = self._find(account_id)
            if "label" in patch:
                patch = {**patch, "label": patch["label"].strip()}
            acc.update(patch)
            if patch.get("enabled") is True and acc.get("status") == "disabled":
                acc["status"] = "ready"
            acc["updatedAt"] = now_iso()
            self.save()
            return self.public_account(acc)

    def mark_account(self, account_id, save=True, **fields):
        with self.lock:
            try:
                acc = self._find(account_id)
            except StoreError:
                return
            acc.update(fields)
            if save:
                self.save()

    def count_account(self, account_id, ok):
        with self.lock:
            try:
                acc = self._find(account_id)
            except StoreError:
                return
            acc["requests"] = int(acc.get("requests") or 0) + 1
            acc["successes" if ok else "failures"] = int(acc.get("successes" if ok else "failures") or 0) + 1
            acc["lastUsedAt"] = now_iso()
            self.save()

    def remove_account(self, account_id):
        with self.lock:
            acc = self._find(account_id)
            self.data["accounts"].remove(acc)
            self.save()

    # ── API keys ────────────────────────────────────────────────────────
    def keys(self):
        with self.lock:
            return [{k: v for k, v in key.items() if k != "hash"} for key in self.data["keys"]]

    def create_key(self, label, raw=None):
        label = (label or "").strip() or "Client key"
        if len(label) > 80:
            raise StoreError("INVALID_LABEL", "label must be at most 80 characters")
        raw = raw or ("sk-c2a-" + secrets.token_urlsafe(32))
        with self.lock:
            if any(k["hash"] == hash_key(raw) for k in self.data["keys"]):
                raise StoreError("KEY_EXISTS", "this key already exists")
            key = {"id": "key_" + uuid.uuid4().hex[:10], "label": label, "hash": hash_key(raw),
                   "prefix": raw[:10], "suffix": raw[-4:], "enabled": True, "createdAt": now_iso(),
                   "lastUsedAt": None, "requests": 0}
            self.data["keys"].append(key)
            self.save()
            public = {k: v for k, v in key.items() if k != "hash"}
            public["key"] = raw
            return public

    def update_key(self, key_id, patch):
        if not isinstance(patch, dict) or set(patch) - {"label", "enabled"}:
            raise StoreError("INVALID_KEY_PATCH", "only label and enabled can be changed")
        with self.lock:
            for key in self.data["keys"]:
                if key["id"] == key_id:
                    if "label" in patch:
                        label = str(patch["label"]).strip()
                        if not 0 < len(label) <= 80:
                            raise StoreError("INVALID_LABEL", "label must be 1-80 characters")
                        key["label"] = label
                    if "enabled" in patch:
                        key["enabled"] = bool(patch["enabled"])
                    self.save()
                    return {k: v for k, v in key.items() if k != "hash"}
        raise StoreError("KEY_NOT_FOUND", "key not found", 404)

    def revoke_key(self, key_id):
        with self.lock:
            before = len(self.data["keys"])
            self.data["keys"] = [k for k in self.data["keys"] if k["id"] != key_id]
            if len(self.data["keys"]) == before:
                raise StoreError("KEY_NOT_FOUND", "key not found", 404)
            self.save()

    def verify_key(self, raw):
        if not raw:
            return None
        digest = hash_key(raw)
        with self.lock:
            for key in self.data["keys"]:
                if secrets.compare_digest(key["hash"], digest) and key.get("enabled", True):
                    key["requests"] = int(key.get("requests") or 0) + 1
                    last = key.get("lastUsedAt")
                    key["lastUsedAt"] = now_iso()
                    # Avoid a disk write on every request: persist at most once a minute.
                    if not last or time.time() - _parse_iso(last) > 60:
                        self.save()
                    return {"id": key["id"], "label": key["label"]}
        return None

    def key_count(self):
        with self.lock:
            return len(self.data["keys"])


def _parse_iso(value):
    import calendar
    try:
        return calendar.timegm(time.strptime(value, "%Y-%m-%dT%H:%M:%SZ"))
    except (TypeError, ValueError):
        return 0
