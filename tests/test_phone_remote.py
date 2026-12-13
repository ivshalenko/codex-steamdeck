"""Phone remote: pairing, request checks, limits and lifetime. Loopback only."""
import http.client
import json
import socket
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import phone_remote as pr


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


class Base(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.drafts, self.sent = [], []
        self.status = {"active": False, "label": "", "seq": 0}
        self.remote = pr.PhoneRemote(self.drafts.append, self.sent.append, lambda: dict(self.status),
                                     host="127.0.0.1", port=0, clock=self.clock, allow_loopback=True)
        self.addCleanup(self.remote.stop)
        self.info = self.remote.start()
        self.origin = self.info["url"].rstrip("/")
        self.authority = self.origin[len("http://"):]
        self.cookie = ""

    def request(self, path, body=None, headers=None, raw=None, method=None):
        connection = http.client.HTTPConnection(*self.authority.split(":"), timeout=5)
        self.addCleanup(connection.close)
        send = {"Host": self.authority}
        if self.cookie:
            send["Cookie"] = self.cookie
        if body is not None or raw is not None:
            send.update({"Origin": self.origin, "Content-Type": "application/json", "X-Deck-Remote": "1"})
            raw = json.dumps(body).encode() if raw is None else raw
        send.update(headers or {})
        connection.request(method or ("GET" if raw is None else "POST"), path, raw,
                           {k: v for k, v in send.items() if v is not None})
        reply = connection.getresponse()
        data = reply.read()
        return reply.status, data, reply

    def pair(self, code=None):
        self.clock.now += 2
        status, _, reply = self.request("/api/pair", {"code": code or self.remote.info()["code"]})
        if status == 200:
            self.cookie = reply.headers["Set-Cookie"].split(";")[0]
        return status, reply

    def message(self, kind, text="hello"):
        self.clock.now += 2
        return self.request("/api/" + kind, {"text": text})[0]

    def wrong(self):
        return "000000" if self.remote.info()["code"] != "000000" else "111111"


class Pairing(Base):
    def test_one_time_code_and_cookie(self):
        code = self.info["code"]
        self.assertRegex(code, r"^\d{6}$")
        status, reply = self.pair(code)
        self.assertEqual(status, 200)
        cookie = reply.headers["Set-Cookie"]
        for part in ("HttpOnly", "SameSite=Strict", "Path=/"):
            self.assertIn(part, cookie)
        self.assertGreaterEqual(len(self.cookie.split("=")[1]), 43)
        self.assertIsNone(self.remote.info()["code"])
        self.assertEqual(self.pair(code)[0], 403)

    def test_rate_limit_lockout_survives_restart(self):
        code = self.info["code"]
        wrong = self.wrong()
        self.assertEqual(self.pair(wrong)[0], 403)
        self.assertEqual(self.request("/api/pair", {"code": code})[0], 429)
        for _ in range(pr.MAX_FAILS - 1):
            self.assertEqual(self.pair(wrong)[0], 403)
        self.assertEqual(self.pair(code)[0], 429)
        self.assertTrue(self.remote.info()["locked"])
        with self.assertRaises(ValueError):
            self.remote.new_code()
        self.remote.stop()
        with self.assertRaises(ValueError):
            self.remote.start()
        self.clock.now += pr.LOCKOUT
        self.assertTrue(self.remote.start()["code"])

    def test_code_expires(self):
        code = self.info["code"]
        self.clock.now += pr.CODE_TTL
        self.assertEqual(self.pair(code)[0], 403)

    def test_new_code_revokes_phone(self):
        self.pair()
        self.remote.set_send_enabled(True)
        info = self.remote.new_code()
        self.assertFalse(info["sendEnabled"])
        self.assertEqual(self.request("/api/status")[0], 401)


class Messages(Base):
    def test_requires_session(self):
        self.assertEqual(self.message("draft"), 401)
        self.cookie = pr.COOKIE + "=forged"
        self.assertEqual(self.message("draft"), 401)
        self.assertEqual(self.drafts, [])

    def test_draft_and_send_switch(self):
        self.pair()
        self.assertEqual(self.message("draft", " Привет\r\n‮мир\x00 "), 200)
        self.assertEqual(self.drafts, ["Привет\nмир"])
        self.assertEqual(self.message("send"), 403)
        self.remote.set_send_enabled(True)
        self.assertEqual(self.message("send"), 200)
        self.assertEqual(self.sent, ["hello"])

    def test_send_blocked_or_unknown_status(self):
        self.pair()
        self.remote.set_send_enabled(True)
        self.status["sendBlocked"] = True
        self.assertEqual(self.message("send"), 403)
        self.assertFalse(json.loads(self.request("/api/status")[1])["sendEnabled"])
        self.remote.get_status = lambda: 1 / 0
        self.assertEqual(self.message("send"), 503)
        self.assertEqual(self.sent, [])

    def test_action_rate_limit_and_hidden_errors(self):
        self.pair()
        self.assertEqual(self.message("draft"), 200)
        self.assertEqual(self.request("/api/draft", {"text": "again"})[0], 429)

        def fail(text):
            raise RuntimeError("/home/deck/secret")

        self.remote.put_draft = fail
        self.clock.now += 2
        status, data, _ = self.request("/api/draft", {"text": "x"})
        self.assertEqual(status, 409)
        self.assertNotIn(b"secret", data)

    def test_body_limits(self):
        self.pair()
        self.clock.now += 2
        for raw, expected in ((b"x" * (pr.MAX_BODY + 1), 413), (b"[" * pr.MAX_BODY, 400),
                              (b"[]", 400), (b"\xff", 400)):
            # The server may close before an oversized body is fully written.
            try:
                self.assertEqual(self.request("/api/draft", raw=raw)[0], expected)
            except ConnectionError:
                self.assertEqual(expected, 413)
        for text in ("", "a" * (pr.MAX_TEXT + 1), 5):
            self.assertEqual(self.message("draft", text), 400)
        self.assertEqual(self.request("/api/draft", raw=b"{}", headers={"Content-Type": "text/plain"})[0], 415)
        self.assertEqual(self.drafts, [])


class Web(Base):
    def test_host_origin_and_header_checks(self):
        self.pair()
        for host in ("evil.example", "localhost:" + self.authority.split(":")[1], "127.0.0.1"):
            for path in ("/", "/api/status"):
                self.assertEqual(self.request(path, headers={"Host": host})[0], 403)
        for headers in ({"Origin": "http://evil.example"}, {"Origin": "null"}, {"Origin": None},
                        {"X-Deck-Remote": None}, {"Host": "evil.example"}):
            self.assertEqual(self.request("/api/draft", {"text": "x"}, headers)[0], 403)
        self.assertEqual(self.drafts, [])

    def test_static_pages_headers_and_no_other_routes(self):
        for path in ("/", "/app.js", "/style.css"):
            status, _, reply = self.request(path)
            self.assertEqual(status, 200)
            self.assertIn("default-src 'none'", reply.headers["Content-Security-Policy"])
            self.assertEqual(reply.headers["X-Frame-Options"], "DENY")
            self.assertIsNone(reply.headers["Server"])
        for path in ("/../phone_remote.py", "/api/approve", "/?a=1"):
            self.assertEqual(self.request(path)[0], 404)
        self.assertEqual(self.request("/api/approve", {})[0], 404)
        for method in ("OPTIONS", "PUT", "<script>"):
            status, data, reply = self.request("/", method=method)
            self.assertEqual(status, 501)
            self.assertNotIn(b"script", data)
            self.assertIsNone(reply.headers["Access-Control-Allow-Origin"])

    def test_status_is_filtered(self):
        self.pair()
        self.status = {"active": True, "label": "a" * 500, "seq": 3, "token": "secret"}
        data = json.loads(self.request("/api/status")[1])
        self.assertEqual(set(data), {"active", "label", "seq", "sendEnabled"})
        self.assertEqual(len(data["label"]), 120)

    def test_slow_request_is_cut(self):
        with patch.object(pr, "REQUEST_DEADLINE", 0.3):
            host, port = self.authority.split(":")
            with socket.create_connection((host, int(port)), timeout=3) as client:
                client.sendall(b"GET / HTTP/1.1\r\n")
                started = time.monotonic()
                try:
                    while client.recv(100):
                        pass
                except ConnectionError:
                    pass
                self.assertLess(time.monotonic() - started, 2)


class Lifetime(Base):
    def test_off_until_started_and_after_stop(self):
        idle = pr.PhoneRemote(print, print, dict)
        self.assertEqual(idle.info(), {"running": False})
        with self.assertRaises(ValueError):
            idle.set_send_enabled(True)
        self.remote.stop()
        with self.assertRaises(OSError):
            self.request("/")

    def test_binds_only_lan_addresses(self):
        for host in ("0.0.0.0", "8.8.8.8", "127.0.0.1", "100.64.0.1", "169.254.1.1", "::", "example.com"):
            with self.assertRaises(ValueError):
                pr.PhoneRemote(print, print, dict, host=host, port=0).start()

    def test_watchdog_stops_idle_server(self):
        self.pair()
        self.clock.now += self.remote.idle_timeout
        limit = time.monotonic() + 3
        while self.remote._server and time.monotonic() < limit:
            time.sleep(0.05)
        self.assertIsNone(self.remote._server)

    def test_only_running_task_polls_keep_alive_up_to_cap(self):
        self.pair()
        self.clock.now += 600
        self.assertEqual(self.request("/api/status")[0], 200)
        self.assertLessEqual(self.remote.info()["stopsIn"], 300)
        self.status["active"] = True
        self.assertEqual(self.request("/api/status")[0], 200)
        while self.remote.info()["running"]:
            self.clock.now += 600
            if self.remote.info()["running"]:
                self.assertEqual(self.request("/api/status")[0], 200)
        self.assertGreaterEqual(self.clock.now - 1000, self.remote.max_lifetime)


if __name__ == "__main__":
    unittest.main()
