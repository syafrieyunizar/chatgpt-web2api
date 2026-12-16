"""Process log, system events and the request log.

Request entries never hold credentials. Prompt and reply previews are only
kept when the `logBodies` setting is on.
"""

import calendar
import collections
import json
import os
import sys
import threading
import time
import uuid

_lock = threading.Lock()


def now_iso(ts=None):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts if ts is not None else time.time()))


def log(msg):
    sys.stderr.write(f"[{time.strftime('%H:%M:%S')}] {msg}\n")
    sys.stderr.flush()


class JsonlRing:
    """Bounded in-memory list mirrored to a JSONL file that is compacted on growth."""

    def __init__(self, path, limit):
        self.path = path
        self.limit = max(50, int(limit))
        self.items = collections.deque(maxlen=self.limit)
        self.lock = threading.Lock()
        self._lines_on_disk = 0
        self._load()

    def _load(self):
        if not self.path or not os.path.exists(self.path):
            return
        try:
            with open(self.path, encoding="utf-8") as f:
                lines = f.readlines()
        except OSError:
            return
        for line in lines[-self.limit:]:
            try:
                self.items.append(json.loads(line))
            except ValueError:
                continue
        self._lines_on_disk = len(lines)

    def resize(self, limit):
        limit = max(50, int(limit))
        with self.lock:
            if limit != self.limit:
                self.limit = limit
                self.items = collections.deque(self.items, maxlen=limit)
                self._compact()

    def _compact(self):
        if not self.path:
            return
        tmp = self.path + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            for item in self.items:
                f.write(json.dumps(item, ensure_ascii=False) + "\n")
        os.replace(tmp, self.path)
        self._lines_on_disk = len(self.items)

    def append(self, item):
        with self.lock:
            self.items.append(item)
            if not self.path:
                return
            try:
                if self._lines_on_disk >= self.limit * 2:
                    self._compact()
                else:
                    fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
                    with os.fdopen(fd, "a", encoding="utf-8") as f:
                        f.write(json.dumps(item, ensure_ascii=False) + "\n")
                    self._lines_on_disk += 1
            except OSError as e:
                log(f"log write failed: {e}")

    def update(self, item_id, changes):
        """Patch an entry that is still in memory (disk copy is the final append)."""
        with self.lock:
            for item in self.items:
                if item.get("id") == item_id:
                    item.update(changes)
                    return item
        return None

    def clear(self):
        with self.lock:
            self.items.clear()
            if self.path:
                self._compact()

    def list(self):
        with self.lock:
            return list(self.items)


class Events:
    """System event log: account sign-in, refresh, cooldown, admin actions."""

    def __init__(self, path, limit=1000):
        self.ring = JsonlRing(path, limit)

    def add(self, kind, message, level="info", account_id=None, **extra):
        entry = {"id": uuid.uuid4().hex[:12], "ts": now_iso(), "level": level, "kind": kind,
                 "message": message}
        if account_id:
            entry["accountId"] = account_id
        if extra:
            entry["data"] = extra
        self.ring.append(entry)
        log(f"[{level}] {kind}: {message}")
        return entry

    def list(self, limit=200, level=None, kind=None):
        items = self.ring.list()
        if level:
            items = [e for e in items if e.get("level") == level]
        if kind:
            items = [e for e in items if str(e.get("kind", "")).startswith(kind)]
        return list(reversed(items))[:limit]


class Requests:
    """Request log with live (in-flight) entries and aggregate metrics."""

    def __init__(self, path, limit=1000):
        self.ring = JsonlRing(path, limit)
        self.live = {}
        self.lock = threading.Lock()
        self.started = time.time()
        self.totals = collections.Counter()
        for item in self.ring.list():
            self._count(item)

    def _count(self, item):
        self.totals["requests"] += 1
        if 200 <= int(item.get("status") or 0) < 300 and not item.get("errorCode"):
            self.totals["success"] += 1
        else:
            self.totals["errors"] += 1
        if item.get("failovers"):
            self.totals["failovers"] += int(item["failovers"])

    def start(self, **fields):
        entry = {"id": "req_" + uuid.uuid4().hex[:16], "ts": now_iso(), "startedAt": time.time(),
                 "status": 0, "state": "running", "attempts": [], "failovers": 0}
        entry.update(fields)
        with self.lock:
            self.live[entry["id"]] = entry
        return entry

    def finish(self, entry, status, error_code=None, error_message=None, **fields):
        entry.update(fields)
        entry["status"] = int(status)
        entry["state"] = "ok" if 200 <= int(status) < 300 and not error_code else "error"
        if error_code:
            entry["errorCode"] = error_code
        if error_message:
            entry["errorMessage"] = str(error_message)[:500]
        entry["durationMs"] = int((time.time() - entry.pop("startedAt", time.time())) * 1000)
        with self.lock:
            self.live.pop(entry["id"], None)
            self._count(entry)
        self.ring.append(entry)
        return entry

    def running(self):
        with self.lock:
            out = []
            for e in self.live.values():
                item = dict(e)
                item["durationMs"] = int((time.time() - item.pop("startedAt", time.time())) * 1000)
                out.append(item)
            return out

    def list(self, limit=200, status=None, account=None, model=None, query=None):
        items = list(reversed(self.ring.list()))
        if status == "ok":
            items = [i for i in items if i.get("state") == "ok"]
        elif status == "error":
            items = [i for i in items if i.get("state") == "error"]
        if account:
            items = [i for i in items if i.get("accountId") == account
                     or any(a.get("accountId") == account for a in i.get("attempts") or [])]
        if model:
            items = [i for i in items if i.get("model") == model]
        if query:
            q = query.lower()
            items = [i for i in items if q in json.dumps(i, ensure_ascii=False).lower()]
        return items[:limit]

    def get(self, request_id):
        with self.lock:
            if request_id in self.live:
                return dict(self.live[request_id])
        for item in self.ring.list():
            if item.get("id") == request_id:
                return item
        return None

    def clear(self):
        self.ring.clear()
        with self.lock:
            self.totals = collections.Counter()

    def metrics(self):
        items = self.ring.list()
        now = time.time()
        hours = []
        for h in range(23, -1, -1):
            start = now - (h + 1) * 3600
            end = now - h * 3600
            bucket = [i for i in items if start <= _ts(i) < end]
            hours.append({"start": now_iso(start), "requests": len(bucket),
                          "errors": sum(1 for i in bucket if i.get("state") == "error")})
        durations = sorted(int(i.get("durationMs") or 0) for i in items if i.get("state") == "ok")
        per_model = collections.Counter(i.get("model") or "?" for i in items)
        per_account = collections.Counter(i.get("accountId") for i in items if i.get("accountId"))
        errors = collections.Counter(i.get("errorCode") for i in items if i.get("errorCode"))
        return {
            "totalRequests": self.totals["requests"],
            "success": self.totals["success"],
            "errors": self.totals["errors"],
            "failovers": self.totals["failovers"],
            "running": len(self.live),
            "latencyP50Ms": durations[len(durations) // 2] if durations else None,
            "latencyP95Ms": durations[int(len(durations) * 0.95)] if durations else None,
            "hourly": hours,
            "perModel": per_model.most_common(10),
            "perAccount": dict(per_account),
            "errorCodes": errors.most_common(10),
        }


def _ts(item):
    try:
        return calendar.timegm(time.strptime(item.get("ts", ""), "%Y-%m-%dT%H:%M:%SZ"))
    except (ValueError, TypeError):
        return 0
