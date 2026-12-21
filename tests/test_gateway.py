"""Offline gateway tests: a fake upstream replaces chatgpt.com.

Run: python3 -m unittest discover -s tests
"""

import base64
import http.client
import json
import os
import shutil
import tempfile
import threading
import time
import unittest
from unittest import mock

from web2api import chatgpt, server
from web2api.chatgpt import UpstreamError
from web2api.security import hash_password, verify_password


def fake_jwt(email, exp_in=86400 * 5, account="acc-1"):
    b = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=")
    return b({"alg": "none"}) + "." + b({
        "exp": int(time.time()) + exp_in,
        "https://api.openai.com/profile": {"email": email},
        "https://api.openai.com/auth": {"chatgpt_plan_type": "plus", "chatgpt_account_id": account},
    }) + ".sig"


def sse(*texts, mid="m1"):
    lines = []
    acc = ""
    for t in texts:
        acc += t
        msg = {"message": {"id": mid, "author": {"role": "assistant"}, "recipient": "all", "status": "in_progress",
                           "content": {"content_type": "text", "parts": [acc]}}}
        lines.append(b"data: " + json.dumps(msg).encode())
    lines.append(b"data: [DONE]")
    return lines


class FakeResp:
    def __init__(self, lines):
        self.lines = lines

    def iter_lines(self):
        return iter(self.lines)

    def close(self):
        pass


# behaviour per access token: list of outcomes consumed per call
BEHAVIOUR = {}
CALLS = []

USAGE_PAYLOAD = {
    "plan_type": "plus",
    "rate_limit": {"allowed": True, "limit_reached": False,
                   "primary_window": {"used_percent": 30, "limit_window_seconds": 18000,
                                      "reset_after_seconds": 3600, "reset_at": 1893456000},
                   "secondary_window": {"used_percent": 85, "limit_window_seconds": 604800,
                                        "reset_after_seconds": 86400, "reset_at": 1893542400}},
    "credits": {"has_credits": True, "unlimited": False, "balance": "12.5"},
    "additional_rate_limits": [{"limit_name": "deep_research", "metered_feature": "dr",
                                "rate_limit": {"allowed": True, "limit_reached": False,
                                               "primary_window": {"used_percent": 50, "limit_window_seconds": 2592000,
                                                                  "reset_after_seconds": 10, "reset_at": 0}}}],
}
ACCOUNTS_CHECK_PAYLOAD = {
    "accounts": {
        "a1": {"account": {"account_id": "a1", "plan_type": "plus"},
               "entitlement": {"subscription_plan": "chatgptplusplan", "has_active_subscription": True,
                               "expires_at": "2030-01-15T10:00:00+00:00", "billing_period": "monthly"},
               "last_active_subscription": {"will_renew": True, "purchase_origin_platform": "chatgpt_web"}},
        "default": {"account": {"plan_type": "free"}, "entitlement": {"has_active_subscription": False}},
    },
    "account_ordering": ["a1"],
}


class FakeClient:
    def __init__(self, settings, access_token, account_id=None):
        self.token = access_token

    def open_conversation(self, messages, slug):
        CALLS.append((self.token, slug, messages))
        plan = BEHAVIOUR.get(self.token, ["ok"])
        outcome = plan.pop(0) if len(plan) > 1 else plan[0]
        if outcome == "ok":
            return FakeResp(sse("Hal", "o ", "dunia"))
        if outcome == "429":
            raise UpstreamError("rate_limit", 429, "rate limited", "RATE_LIMITED")
        if outcome == "401":
            raise UpstreamError("auth", 401, "token rejected", "TOKEN_REJECTED")
        if outcome == "bad":
            raise UpstreamError("fatal", 400, "bad attachment", "INVALID_ATTACHMENT")
        raise AssertionError(outcome)

    def usage(self):
        if BEHAVIOUR.get("usage") == "500":
            raise UpstreamError("transient", 500, "upstream 500", "UPSTREAM_ERROR")
        return USAGE_PAYLOAD

    def accounts_check(self):
        return ACCOUNTS_CHECK_PAYLOAD

    def me(self):
        return {"email": "x@example.com"}

    def list_models(self):
        return ["gpt-6-2"]

    def close(self):
        pass


class GatewayTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        cls.patch = mock.patch("web2api.pool.ChatGPTClient", FakeClient)
        cls.patch.start()
        cls.gw = server.Gateway(cls.dir)
        cls.httpd = server.ThreadedServer(("127.0.0.1", 0), server.make_handler(cls.gw))
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        cls.key = cls.gw.store.create_key("test")["key"]
        cls.a1 = cls.gw.pool.import_session(json.dumps({"accessToken": fake_jwt("one@example.com", account="a1")}), "one")
        cls.a2 = cls.gw.pool.import_session(json.dumps({"accessToken": fake_jwt("two@example.com", account="a2")}), "two")

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.patch.stop()
        shutil.rmtree(cls.dir, ignore_errors=True)

    def setUp(self):
        BEHAVIOUR.clear()
        CALLS.clear()
        for aid in (self.a1, self.a2):
            self.gw.store.mark_account(aid, cooldownUntil=None, status="ready", enabled=True)

    def req(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {"Content-Type": "application/json", **(headers or {})}
        conn.request(method, path, json.dumps(body) if body is not None else None, h)
        r = conn.getresponse()
        data = r.read()
        conn.close()
        return r.status, dict(r.getheaders()), data

    def api(self, path, body):
        return self.req("POST", path, body, {"Authorization": f"Bearer {self.key}"})

    def token(self, aid):
        return self.gw.store.account(aid, public=False)["accessToken"]

    def test_models_and_auth(self):
        st, _, data = self.req("GET", "/v1/models", headers={"Authorization": f"Bearer {self.key}"})
        self.assertEqual(st, 200)
        self.assertIn("gpt-6.2", [m["id"] for m in json.loads(data)["data"]])
        st, _, data = self.req("GET", "/v1/models", headers={"Authorization": "Bearer nope"})
        self.assertEqual(st, 401)
        self.assertEqual(json.loads(data)["error"]["code"], "INVALID_API_KEY")

    def test_chat_non_stream(self):
        st, _, data = self.api("/v1/chat/completions", {"model": "gpt-6.2", "messages": [{"role": "user", "content": "hi"}]})
        self.assertEqual(st, 200, data)
        body = json.loads(data)
        self.assertEqual(body["choices"][0]["message"]["content"], "Halo dunia")
        self.assertEqual(CALLS[0][1], "gpt-6-2")

    def test_chat_stream(self):
        st, h, data = self.api("/v1/chat/completions", {"model": "gpt-6.2", "stream": True,
                                                       "stream_options": {"include_usage": True},
                                                       "messages": [{"role": "user", "content": "hi"}]})
        self.assertEqual(st, 200)
        text = data.decode()
        chunks = [json.loads(l[6:]) for l in text.split("\n") if l.startswith("data: {")]
        content = "".join(c["choices"][0]["delta"].get("content", "") for c in chunks if c["choices"])
        self.assertEqual(content, "Halo dunia")
        self.assertTrue(text.rstrip().endswith("data: [DONE]"))
        self.assertIn("usage", chunks[-1])

    def test_responses_api(self):
        st, _, data = self.api("/v1/responses", {"model": "gpt-6.2", "instructions": "be brief", "input": "hi"})
        self.assertEqual(st, 200, data)
        body = json.loads(data)
        self.assertEqual(body["output"][0]["content"][0]["text"], "Halo dunia")
        self.assertEqual(CALLS[0][2][0]["role"], "system")
        st, _, data = self.api("/v1/responses", {"model": "gpt-6.2", "input": "hi", "stream": True})
        events = [l[7:] for l in data.decode().split("\n") if l.startswith("event: ")]
        self.assertEqual(events[0], "response.created")
        self.assertEqual(events[-1], "response.completed")
        self.assertIn("response.output_text.delta", events)

    def test_failover_on_rate_limit(self):
        # Whichever account goes first is rate limited; the other must serve.
        BEHAVIOUR[self.token(self.a1)] = ["429"]
        BEHAVIOUR[self.token(self.a2)] = ["429"]
        st, _, data = self.api("/v1/chat/completions", {"messages": [{"role": "user", "content": "x"}]})
        self.assertEqual(st, 429)  # both limited -> last error surfaces
        self.assertEqual(json.loads(data)["error"]["code"], "RATE_LIMITED")
        entry = self.gw.requests.list(1)[0]
        self.assertEqual(len(entry["attempts"]), 2)
        self.assertEqual(entry["failovers"], 1)
        # both now cooling down
        st, _, data = self.api("/v1/chat/completions", {"messages": [{"role": "user", "content": "x"}]})
        self.assertEqual(json.loads(data)["error"]["code"], "NO_ELIGIBLE_ACCOUNTS")

    def test_failover_success(self):
        BEHAVIOUR[self.token(self.a1)] = ["429"]
        BEHAVIOUR[self.token(self.a2)] = ["ok"]
        for _ in range(2):
            st, _, data = self.api("/v1/chat/completions", {"messages": [{"role": "user", "content": "x"}]})
            self.assertEqual(st, 200, data)
        self.assertIsNotNone(self.gw.store.account(self.a1)["cooldownUntil"])

    def test_fatal_error_no_failover(self):
        BEHAVIOUR[self.token(self.a1)] = ["bad"]
        BEHAVIOUR[self.token(self.a2)] = ["bad"]
        st, _, data = self.api("/v1/chat/completions", {"messages": [{"role": "user", "content": "x"}]})
        self.assertEqual(st, 400)
        self.assertEqual(len(CALLS), 1)

    def test_auth_error_marks_reauth(self):
        BEHAVIOUR[self.token(self.a1)] = ["401"]
        BEHAVIOUR[self.token(self.a2)] = ["401"]
        st, _, _ = self.api("/v1/chat/completions", {"messages": [{"role": "user", "content": "x"}]})
        self.assertIn(st, (502, 503))
        self.assertEqual(self.gw.store.account(self.a1)["status"], "reauth_required")

    def test_unknown_model(self):
        st, _, data = self.api("/v1/chat/completions", {"model": "nope", "messages": [{"role": "user", "content": "x"}]})
        self.assertEqual(st, 400)
        self.assertEqual(json.loads(data)["error"]["code"], "UNSUPPORTED_MODEL")

    def test_admin_session_and_csrf(self):
        st, h, data = self.req("GET", "/admin/api/session")
        self.assertEqual(st, 200)
        cookie = h["Set-Cookie"].split(";")[0]
        csrf = json.loads(data)["csrf"]
        st, _, _ = self.req("GET", "/admin/api/overview", headers={"Cookie": cookie})
        self.assertEqual(st, 200)
        st, _, data = self.req("POST", "/admin/api/keys", {"label": "x"}, {"Cookie": cookie})
        self.assertEqual(json.loads(data)["error"]["code"], "CSRF_REJECTED")
        st, _, data = self.req("POST", "/admin/api/keys", {"label": "x"}, {"Cookie": cookie, "X-CSRF-Token": csrf,
                                                                          "Origin": "http://evil.example"})
        self.assertEqual(json.loads(data)["error"]["code"], "ORIGIN_REJECTED")
        st, _, data = self.req("PATCH", "/admin/api/settings", {"maxFailover": 99}, {"Cookie": cookie, "X-CSRF-Token": csrf})
        self.assertEqual(st, 400)
        st, _, data = self.req("PATCH", "/admin/api/settings", {"maxFailover": 2}, {"Cookie": cookie, "X-CSRF-Token": csrf})
        self.assertEqual(json.loads(data)["maxFailover"], 2)
        # Behind a reverse proxy the bootstrap session is refused.
        st, _, data = self.req("GET", "/admin/api/session", headers={"X-Forwarded-For": "1.2.3.4"})
        self.assertEqual(st, 403)
        st, _, data = self.req("GET", "/admin/api/requests", headers={"Cookie": cookie})
        self.assertIn("requests", json.loads(data))

    def test_usage_and_billing(self):
        st, h, data = self.req("GET", "/admin/api/session")
        cookie, csrf = h["Set-Cookie"].split(";")[0], json.loads(data)["csrf"]
        auth = {"Cookie": cookie, "X-CSRF-Token": csrf}
        st, _, data = self.req("POST", f"/admin/api/accounts/{self.a1}/usage", {}, auth)
        self.assertEqual(st, 200)
        body = json.loads(data)
        self.assertTrue(body["ok"])
        acc = body["account"]
        self.assertEqual([w["remainingPercent"] for w in acc["usage"]["windows"][:2]], [70.0, 15.0])
        self.assertEqual(acc["usage"]["credits"]["balance"], "12.5")
        self.assertEqual(acc["subscription"]["expiresAt"], "2030-01-15T10:00:00Z")
        self.assertTrue(acc["subscription"]["willRenew"])
        self.assertNotIn("accessToken", acc)
        # A failing usage endpoint keeps billing and reports the partial error.
        BEHAVIOUR["usage"] = "500"
        st, _, data = self.req("POST", "/admin/api/accounts/usage-all", {}, auth)
        results = json.loads(data)["results"]
        self.assertFalse(results[self.a1]["ok"])
        acc = self.gw.store.account(self.a1)
        self.assertIn("usage:", acc["usageError"])
        self.assertEqual(acc["subscription"]["plan"], "chatgptplusplan")

    def test_sse_parser_multi_message(self):
        lines = sse("A", "B", mid="x") + []
        lines = lines[:-1] + sse("C", mid="y")
        self.assertEqual("".join(chatgpt.iter_text_deltas(lines)), "AB\n\nC")


class UnitTest(unittest.TestCase):
    def test_password(self):
        enc = hash_password("correct horse battery")
        self.assertTrue(verify_password("correct horse battery", enc))
        self.assertFalse(verify_password("wrong", enc))

    def test_parse_usage_defensive(self):
        self.assertIsNone(chatgpt.parse_usage(None))
        u = chatgpt.parse_usage(USAGE_PAYLOAD)
        self.assertEqual(u["windows"][0]["windowSec"], 18000)
        self.assertEqual(u["windows"][2]["label"], "deep_research")
        self.assertTrue(u["windows"][2]["resetAt"])  # falls back to reset_after_seconds
        self.assertEqual(chatgpt.parse_usage({"rate_limit": {"primary_window": {"used_percent": "x"}}})["windows"], [])
        # Unknown workspace id falls back to the "default" entry.
        self.assertFalse(chatgpt.parse_subscription(ACCOUNTS_CHECK_PAYLOAD, "zzz")["active"])
        self.assertIsNone(chatgpt.parse_subscription({"accounts": []}))
        self.assertEqual(chatgpt.iso_time(1893456000000), "2030-01-01T00:00:00Z")

    def test_identity_subscription_claim(self):
        from web2api import oauth
        b = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=")
        tok = b({}) + "." + b({"https://api.openai.com/auth": {"chatgpt_subscription_active_until": "2031-02-03T04:05:06+00:00"}}) + ".s"
        self.assertEqual(oauth.identity_from_tokens(None, tok)["subscriptionUntil"], "2031-02-03T04:05:06Z")

    def test_resolve_model(self):
        self.assertEqual(chatgpt.resolve_model("gpt-6-2"), ("gpt-6.2", "gpt-6-2"))
        self.assertEqual(chatgpt.resolve_model("custom", ["custom"]), ("custom", "custom"))
        self.assertEqual(chatgpt.resolve_model("nope"), (None, None))


if __name__ == "__main__":
    unittest.main()
