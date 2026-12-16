"""Account pool: credentials lifecycle, routing, cooldown and failover state."""

import json
import threading
import time

from . import oauth
from .chatgpt import ChatGPTClient, UpstreamError
from .logs import log, now_iso
from .store import StoreError, _parse_iso


class NoAccountError(RuntimeError):
    def __init__(self, code, message, status=503):
        super().__init__(message)
        self.code = code
        self.status = status


class Pool:
    def __init__(self, store, events):
        self.store = store
        self.events = events
        self.lock = threading.Lock()
        self.active = {}            # account_id -> in-flight generations
        self.refresh_locks = {}     # account_id -> Lock
        self.rr = 0
        self._stop = threading.Event()

    # ── credentials ─────────────────────────────────────────────────────
    def add_from_oauth(self, tokens, flow):
        access, refresh, id_token = tokens.get("access_token"), tokens.get("refresh_token"), tokens.get("id_token")
        ident = oauth.identity_from_tokens(access, id_token)
        fields = {
            "source": "oauth", "accessToken": access, "refreshToken": refresh, "idToken": id_token,
            "status": "ready", "statusReason": None, "lastError": None, "cooldownUntil": None,
            "lastRefreshAt": now_iso(), **ident,
        }
        if flow.get("label"):
            fields["label"] = flow["label"]
        target = flow.get("reauthAccountId") or self.store.find_by_identity(
            ident.get("email"), ident.get("chatgptAccountId"), ident.get("userId"))
        account_id = self.store.upsert_account(fields, target)
        self.events.add("account.login.completed",
                        f"Signed in {ident.get('email') or 'account'} ({ident.get('plan') or 'plan unknown'})",
                        account_id=account_id)
        return account_id

    def import_session(self, raw, label=None):
        """Manual fallback: JSON from chatgpt.com/api/auth/session, or a bare access token."""
        if not isinstance(raw, str) or not raw.strip() or len(raw) > 64 * 1024:
            raise StoreError("INVALID_IMPORT", "paste the JSON from chatgpt.com/api/auth/session")
        raw = raw.strip()
        access = session_token = None
        if raw.startswith("{"):
            try:
                data = json.loads(raw)
            except ValueError:
                raise StoreError("INVALID_IMPORT", "the pasted text is not valid JSON")
            access = data.get("accessToken") or data.get("access_token")
            session_token = data.get("sessionToken")
        else:
            access = raw.split()[0].strip('"')
        if not access or access.count(".") != 2:
            raise StoreError("INVALID_IMPORT", "no accessToken found in the pasted text")
        ident = oauth.identity_from_tokens(access)
        fields = {"source": "session" if session_token else "token", "accessToken": access,
                  "sessionToken": session_token, "status": "ready", "statusReason": None,
                  "lastError": None, "cooldownUntil": None, "lastRefreshAt": now_iso(), **ident}
        if label and str(label).strip():
            fields["label"] = str(label).strip()[:80]
        target = self.store.find_by_identity(ident.get("email"), ident.get("chatgptAccountId"), ident.get("userId"))
        account_id = self.store.upsert_account(fields, target)
        self.events.add("account.imported", f"Imported {ident.get('email') or 'account'} from session JSON",
                        account_id=account_id)
        return account_id

    def refresh(self, account_id, reason="manual"):
        """Get a fresh access token. Returns True on success."""
        with self.lock:
            lk = self.refresh_locks.setdefault(account_id, threading.Lock())
        with lk:
            acc = self.store.account(account_id, public=False)
            settings = self.store.settings()
            try:
                if acc.get("refreshToken"):
                    data = oauth.refresh_oauth(settings, acc["refreshToken"])
                    fields = {"accessToken": data["access_token"],
                              "refreshToken": data.get("refresh_token") or acc["refreshToken"]}
                    if data.get("id_token"):
                        fields["idToken"] = data["id_token"]
                elif acc.get("sessionToken"):
                    data = oauth.refresh_session_cookie(settings, acc["sessionToken"])
                    fields = {"accessToken": data["access_token"]}
                    if data.get("session_token"):
                        fields["sessionToken"] = data["session_token"]
                else:
                    raise oauth.OAuthError("NO_REFRESH_CREDENTIAL", "no refresh credential; sign in again")
            except oauth.OAuthError as e:
                permanent = e.code not in ("OAUTH_NETWORK", "SESSION_NETWORK")
                self.store.mark_account(account_id, lastError=str(e), lastErrorAt=now_iso(),
                                        **({"status": "reauth_required", "statusReason": e.code} if permanent else {}))
                self.events.add("account.refresh.failed", f"Token refresh failed ({reason}): {e}",
                                level="error" if permanent else "warn", account_id=account_id)
                return False
            ident = oauth.identity_from_tokens(fields["accessToken"], fields.get("idToken"))
            self.store.mark_account(account_id, **fields, **ident, lastRefreshAt=now_iso(),
                                    status="ready", statusReason=None, lastError=None)
            self.events.add("account.refresh.ok", f"Access token refreshed ({reason})", account_id=account_id)
            return True

    # ── routing ─────────────────────────────────────────────────────────
    def _eligible(self, acc, now):
        if not acc.get("enabled", True) or not acc.get("accessToken"):
            return False
        if acc.get("status") in ("reauth_required", "disabled"):
            return False
        until = acc.get("cooldownUntil")
        return not (until and _parse_iso(until) > now)

    def availability(self):
        now = time.time()
        accounts = self.store.accounts(public=False)
        eligible = [a for a in accounts if self._eligible(a, now)]
        cooling = [a for a in accounts if a.get("cooldownUntil") and _parse_iso(a["cooldownUntil"]) > now]
        return {"total": len(accounts), "eligible": len(eligible), "coolingDown": len(cooling),
                "reauthRequired": sum(1 for a in accounts if a.get("status") == "reauth_required"),
                "disabled": sum(1 for a in accounts if not a.get("enabled", True))}

    def acquire(self, exclude=(), only=None):
        """Pick an account and reserve a slot. Returns the full account record."""
        settings = self.store.settings()
        per_account = int(settings.get("maxConcurrentPerAccount") or 2)
        now = time.time()
        accounts = self.store.accounts(public=False)
        if only:
            accounts = [a for a in accounts if a["id"] == only]
            if not accounts:
                raise NoAccountError("ACCOUNT_NOT_FOUND", "account not found", 404)
        if not accounts:
            raise NoAccountError("NO_ACCOUNTS", "no ChatGPT account yet: open the dashboard and sign in")
        candidates = [a for a in accounts if a["id"] not in exclude and (only or self._eligible(a, now))]
        if only and candidates and not candidates[0].get("accessToken"):
            raise NoAccountError("ACCOUNT_UNAVAILABLE", "account has no access token")
        if not candidates:
            raise NoAccountError("NO_ELIGIBLE_ACCOUNTS",
                                 "all accounts are disabled, cooling down or need sign-in")
        with self.lock:
            free = [a for a in candidates if self.active.get(a["id"], 0) < per_account] or ([] if not only else candidates)
            if not free:
                raise NoAccountError("ACCOUNTS_BUSY", "all accounts are busy; retry shortly", 429)
            strategy = settings.get("routingStrategy") or "round_robin"
            top = max(a.get("priority", 0) for a in free)
            free = [a for a in free if a.get("priority", 0) == top]
            if strategy == "least_used":
                free.sort(key=lambda a: (self.active.get(a["id"], 0), a.get("lastUsedAt") or ""))
                chosen = free[0]
            elif strategy == "fill_first":
                chosen = free[0]
            else:
                self.rr = (self.rr + 1) % (1 << 30)
                chosen = free[self.rr % len(free)]
            self.active[chosen["id"]] = self.active.get(chosen["id"], 0) + 1
        return chosen

    def release(self, account_id):
        with self.lock:
            n = self.active.get(account_id, 0) - 1
            if n <= 0:
                self.active.pop(account_id, None)
            else:
                self.active[account_id] = n

    def report_failure(self, account_id, err):
        settings = self.store.settings()
        seconds = {"rate_limit": settings.get("rateLimitCooldownSec"),
                   "blocked": settings.get("blockedCooldownSec"),
                   "transient": settings.get("transientCooldownSec")}.get(err.kind)
        fields = {"lastError": str(err), "lastErrorAt": now_iso()}
        if seconds:
            fields["cooldownUntil"] = now_iso(time.time() + int(seconds))
            fields["cooldownReason"] = err.code
            self.events.add("account.cooldown", f"Cooling down {int(seconds)}s after {err.code}",
                            level="warn", account_id=account_id)
        if err.code == "ACCOUNT_DEACTIVATED":
            fields.update(status="reauth_required", statusReason=err.code)
        self.store.mark_account(account_id, **fields)

    def clear_cooldown(self, account_id):
        self.store.mark_account(account_id, cooldownUntil=None, cooldownReason=None)
        self.events.add("account.cooldown.cleared", "Cooldown cleared by admin", account_id=account_id)

    def report_success(self, account_id):
        self.store.count_account(account_id, True)

    def active_counts(self):
        with self.lock:
            return dict(self.active)

    # ── upstream helpers ────────────────────────────────────────────────
    def client_for(self, acc):
        return ChatGPTClient(self.store.settings(), acc.get("accessToken"), acc.get("chatgptAccountId"))

    def check(self, account_id):
        """Lightweight check without a generation: /backend-api/me and /models."""
        acc = self.store.account(account_id, public=False)
        client = self.client_for(acc)
        try:
            try:
                me = client.me()
            except UpstreamError as e:
                if e.kind != "auth" or not self.refresh(account_id, "check"):
                    raise
                client.close()
                client = self.client_for(self.store.account(account_id, public=False))
                me = client.me()
            models = []
            try:
                models = client.list_models()
            except UpstreamError:
                pass
            fields = {"status": "ready", "statusReason": None, "lastError": None}
            if me.get("email"):
                fields["email"] = me["email"]
            if me.get("name"):
                fields["name"] = me["name"]
            if models:
                fields["models"] = models
            self.store.mark_account(account_id, **fields)
            self.events.add("account.check.ok", f"Account check passed ({len(models)} models)", account_id=account_id)
            return {"ok": True, "email": me.get("email"), "models": models}
        except UpstreamError as e:
            self.store.mark_account(account_id, lastError=str(e), lastErrorAt=now_iso(),
                                    **({"status": "reauth_required", "statusReason": e.code} if e.kind == "auth" else {}))
            self.events.add("account.check.failed", f"Account check failed: {e}", level="warn", account_id=account_id)
            return {"ok": False, "code": e.code, "error": str(e)}
        finally:
            client.close()

    # ── background refresh ──────────────────────────────────────────────
    def start_background(self):
        threading.Thread(target=self._loop, name="token-refresh", daemon=True).start()

    def stop(self):
        self._stop.set()

    def _loop(self):
        while not self._stop.wait(300):
            try:
                self.refresh_due()
            except Exception as e:  # pragma: no cover - defensive
                log(f"background refresh error: {e}")

    def refresh_due(self):
        settings = self.store.settings()
        if not settings.get("autoRefresh", True):
            return
        horizon = time.time() + int(settings.get("refreshBeforeSec") or 86400)
        for acc in self.store.accounts(public=False):
            if not acc.get("enabled", True) or acc.get("status") == "reauth_required":
                continue
            if not (acc.get("refreshToken") or acc.get("sessionToken")):
                continue
            exp = _parse_iso(acc.get("expiresAt")) if acc.get("expiresAt") else 0
            if exp and exp < horizon:
                self.refresh(acc["id"], "scheduled")
