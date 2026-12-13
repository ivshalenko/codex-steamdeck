"""Opt-in phone companion served from the Deck on the local network (stdlib only).

The phone can put a message into the Deck's chat draft, send it only while the
Deck has switched sending on, and see whether the current task finished. It
cannot approve agent actions, run commands or read files.

This is PLAIN HTTP. Anyone who can observe or tamper with traffic on the same
network can read the pairing code, the session cookie and every message, change
the page, and act as the paired phone. Use it on a trusted home network only.

Wiring:

    remote = PhoneRemote(put_draft, send, get_status, lang="ru")
    remote.start()                # -> info dict with "url" and "code"
    remote.info()                 # poll this for the Deck UI
    remote.set_send_enabled(True) # explicit, Deck-side only
    remote.new_code()             # revoke the phone and pair again
    remote.stop()

Callbacks run on server threads and must be thread safe:

    put_draft(text)  place text into the draft; nothing is sent
    send(text)       send exactly this text as a chat message
    get_status()     {"active": bool, "label": str, "seq": int,
                      "sendBlocked": bool}; all keys optional. "seq" grows each
                     time a task finishes. Return sendBlocked=True whenever a
                     sent message could act without review (auto-approve).
"""
import hmac
import ipaddress
import json
import re
import secrets
import socket
import socketserver
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = 18755
COOKIE = "deck_ai_phone"
MAX_BODY = 16384
MAX_TEXT = 4000
CODE_TTL = 180
MAX_FAILS = 5
LOCKOUT = 300
ATTEMPT_GAP = 1.0
ACTION_GAP = 1.0
REQUEST_DEADLINE = 10
WARNING = ("Plain HTTP on the local network: other devices on it may read or alter the pairing code, "
           "session and messages. Use only on a network you trust.")

# RFC 1918 only: no public, link-local, CGNAT/VPN overlay or wildcard addresses.
LAN_NETWORKS = tuple(ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
# Bidirectional overrides could make a draft read differently from what is sent.
UNSAFE_TEXT = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f‪-‮⁦-⁩\ud800-\udfff]")
HEADERS = (
    ("Cache-Control", "no-store"),
    ("Content-Security-Policy",
     "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
     "frame-ancestors 'none'; base-uri 'none'; form-action 'none'"),
    ("X-Content-Type-Options", "nosniff"),
    ("X-Frame-Options", "DENY"),
    ("Referrer-Policy", "no-referrer"),
    ("Cross-Origin-Resource-Policy", "same-origin"),
)

PAGE = """<!doctype html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Deck AI</title>
<link rel="stylesheet" href="/style.css">
</head>
<body>
<h1>Deck AI</h1>
<p class="warn" data-t="warn"></p>
<p id="note" role="status"></p>
<section id="pair" hidden>
<label for="code" data-t="code"></label>
<input id="code" inputmode="numeric" autocomplete="off" maxlength="6">
<button id="join" type="button" data-t="join"></button>
</section>
<section id="chat" hidden>
<p id="task"></p>
<label for="text" data-t="message"></label>
<textarea id="text" rows="7" maxlength="4000"></textarea>
<button id="draft" type="button" data-t="draft"></button>
<button id="send" type="button" data-t="send" hidden></button>
</section>
<script src="/app.js"></script>
</body>
</html>
"""

STYLE = """body{font:17px system-ui,sans-serif;margin:0 auto;max-width:36em;padding:1em;background:#111820;color:#eef}
input,textarea,button{box-sizing:border-box;width:100%;font:inherit;margin:.4em 0;padding:.7em;border-radius:.5em;border:1px solid #567}
input,textarea{background:#0b1016;color:#eef}
button{background:#2a6fdb;color:#fff}
button:disabled{opacity:.5}
.warn{color:#fc6;font-size:.85em}
[hidden]{display:none}
"""

SCRIPT = """'use strict';
const T = {
  en: {warn:'Unencrypted connection. Use only on a network you trust.', code:'Code shown on the Deck', join:'Connect',
       message:'Message (keyboard dictation works)', draft:'Put into Deck draft', send:'Send now',
       busy:'Task is running', idle:'No task running', done:'Task finished', drafted:'Added to the draft on the Deck',
       sent:'Sent', failed:'Not accepted', badcode:'Wrong or expired code', wait:'Too many attempts, wait',
       lost:'Deck is not reachable'},
  ru: {warn:'Соединение не зашифровано. Только для доверенной сети.', code:'Код с экрана Deck', join:'Подключить',
       message:'Сообщение (можно диктовать с клавиатуры)', draft:'В черновик на Deck', send:'Отправить',
       busy:'Задача выполняется', idle:'Нет активной задачи', done:'Задача завершена', drafted:'Добавлено в черновик на Deck',
       sent:'Отправлено', failed:'Не принято', badcode:'Код неверен или устарел', wait:'Слишком много попыток, подождите',
       lost:'Deck недоступен'}
}[document.documentElement.lang];
const $ = id => document.getElementById(id);
for (const node of document.querySelectorAll('[data-t]')) node.textContent = T[node.dataset.t];
let wasActive = false, lastSeq = null;

function show(paired) { $('pair').hidden = paired; $('chat').hidden = !paired; }
function note(text) { $('note').textContent = text; }

async function api(path, body) {
  const options = {cache: 'no-store', credentials: 'same-origin'};
  if (body) {
    options.method = 'POST';
    options.headers = {'Content-Type': 'application/json', 'X-Deck-Remote': '1'};
    options.body = JSON.stringify(body);
  }
  const reply = await fetch(path, options);
  return {code: reply.status, data: await reply.json()};
}

async function poll() {
  try {
    const {code, data} = await api('/api/status');
    if (code === 401) { show(false); return; }
    if (code !== 200) return;
    show(true);
    $('send').hidden = !data.sendEnabled;
    $('task').textContent = (data.active ? T.busy : T.idle) + (data.label ? ': ' + data.label : '');
    const finished = (wasActive && !data.active) || (lastSeq !== null && data.seq > lastSeq);
    wasActive = data.active;
    lastSeq = data.seq;
    if (finished) {
      document.title = '\\u2713 ' + T.done;
      note(T.done);
      if (navigator.vibrate) navigator.vibrate([200, 100, 200]);
    } else if (data.active) {
      document.title = 'Deck AI';
    }
  } catch (error) {
    note(T.lost);
  }
}

async function act(button, path, body, success) {
  button.disabled = true;
  try {
    const {code} = await api(path, body);
    if (code === 200) {
      note(success);
      if (path !== '/api/pair') $('text').value = '';
      $('code').value = '';
      await poll();
    } else if (code === 429) note(T.wait);
    else if (path === '/api/pair') note(T.badcode);
    else note(T.failed);
  } catch (error) {
    note(T.lost);
  }
  button.disabled = false;
}

$('join').onclick = () => act($('join'), '/api/pair', {code: $('code').value.trim()}, '');
for (const kind of ['draft', 'send']) {
  $(kind).onclick = () => {
    const text = $('text').value;
    if (text.trim()) act($(kind), '/api/' + kind, {text: text}, kind === 'send' ? T.sent : T.drafted);
  };
}
document.onvisibilitychange = () => { if (!document.hidden) poll(); };
(async function loop() { await poll(); setTimeout(loop, 3000); })();
"""


def _in_lan(address):
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    return any(ip in network for network in LAN_NETWORKS)


def lan_address():
    """Address of the default-route interface. A UDP connect sends no packets."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("192.0.2.1", 9))
            address = probe.getsockname()[0]
        except OSError:
            address = ""
    if not _in_lan(address):
        raise ValueError("No private LAN address found. Connect to a home network and turn any VPN off.")
    return address


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    block_on_close = False

    def __init__(self, address, remote):
        self.remote = remote
        self.slots = threading.BoundedSemaphore(8)
        super().__init__(address, _Handler)

    def server_bind(self):
        # HTTPServer.server_bind does a reverse DNS lookup that can stall.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    def verify_request(self, request, client_address):
        peer = client_address[0]
        if ipaddress.ip_address(self.server_name).is_loopback:
            return ipaddress.ip_address(peer).is_loopback
        return _in_lan(peer)

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        # A socket timeout alone lets a client trickle bytes forever.
        def abort():
            try:
                request.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

        deadline = threading.Timer(REQUEST_DEADLINE, abort)
        deadline.daemon = True
        deadline.start()
        try:
            super().process_request_thread(request, client_address)
        finally:
            deadline.cancel()
            self.slots.release()

    def handle_error(self, request, client_address):
        pass  # Never write request data to the host process's output.


class _Handler(BaseHTTPRequestHandler):
    timeout = 4

    def log_message(self, *args):
        pass  # Codes, cookies and messages stay out of logs.

    def respond(self, status, body, mime="application/json; charset=utf-8", cookie=""):
        if isinstance(body, dict):
            body = json.dumps(body).encode("ascii")
        self.send_response_only(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        for name, value in HEADERS:
            self.send_header(name, value)
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(body)

    def send_error(self, code, message=None, explain=None):
        # The stock error page echoes request text and omits the headers above.
        self.close_connection = True
        self.respond(code, {"error": "rejected"})

    def allowed(self, post):
        """Exact Host defeats DNS rebinding; exact Origin defeats cross-site posts."""
        authority = "%s:%d" % (self.server.server_name, self.server.server_port)
        hosts = self.headers.get_all("Host", [])
        origins = self.headers.get_all("Origin", [])
        if hosts != [authority]:
            return False
        if origins and origins != ["http://" + authority]:
            return False
        return not post or (bool(origins) and self.headers.get("X-Deck-Remote") == "1")

    def token(self):
        for part in ";".join(self.headers.get_all("Cookie", [])).split(";"):
            name, _, value = part.strip().partition("=")
            if name == COOKIE:
                return value
        return ""

    def do_GET(self):
        if not self.allowed(False):
            self.respond(403, {"error": "forbidden"})
        elif self.path == "/":
            self.respond(200, PAGE.format(lang=self.server.remote.lang).encode(), "text/html; charset=utf-8")
        elif self.path == "/app.js":
            self.respond(200, SCRIPT.encode(), "text/javascript; charset=utf-8")
        elif self.path == "/style.css":
            self.respond(200, STYLE.encode(), "text/css; charset=utf-8")
        elif self.path == "/api/status":
            self.respond(*self.server.remote._status(self.server, self.token()))
        else:
            self.respond(404, {"error": "not found"})

    def do_POST(self):
        if not self.allowed(True):
            self.respond(403, {"error": "forbidden"})
            return
        if self.path not in ("/api/pair", "/api/draft", "/api/send"):
            self.respond(404, {"error": "not found"})
            return
        lengths = self.headers.get_all("Content-Length", [])
        if (len(lengths) != 1 or not re.fullmatch("[0-9]{1,7}", lengths[0])
                or self.headers.get("Transfer-Encoding") is not None):
            self.respond(400, {"error": "bad request"})
            return
        length = int(lengths[0])
        if length > MAX_BODY:
            self.respond(413, {"error": "too large"})
            return
        if self.headers.get_content_type() != "application/json":
            self.respond(415, {"error": "bad type"})
            return
        try:
            data = self.rfile.read(length)
            if len(data) != length:
                raise ValueError()
            body = json.loads(data.decode("utf-8"))
            if not isinstance(body, dict):
                raise ValueError()
        except (OSError, ValueError, RecursionError):
            self.respond(400, {"error": "bad request"})
            return
        remote = self.server.remote
        if self.path == "/api/pair":
            self.respond(*remote._pair(self.server, body.get("code")))
        else:
            self.respond(*remote._message(self.server, self.token(), self.path == "/api/send", body.get("text")))


class PhoneRemote:
    """Off until start(); stops itself after idle_timeout or max_lifetime seconds.

    Pairing and messages count as activity. Status polls count only while a task
    is running. host defaults to the detected LAN address; loopback is accepted
    only with allow_loopback=True (tests).
    """

    def __init__(self, put_draft, send, get_status, host=None, port=PORT, lang="en",
                 idle_timeout=900, max_lifetime=7200, clock=time.monotonic, allow_loopback=False):
        self.put_draft, self.send, self.get_status = put_draft, send, get_status
        self.host, self.port = host, port
        self.lang = "ru" if lang == "ru" else "en"
        self.idle_timeout, self.max_lifetime = idle_timeout, max_lifetime
        self.clock = clock
        self.allow_loopback = allow_loopback
        self.lock = threading.RLock()
        # Lockout state outlives stop()/start() so restarting does not reset it.
        self._fails = 0
        self._locked_until = 0.0
        self._server = None
        self._reset()

    def _reset(self):
        self._code = None
        self._code_until = 0.0
        self._session = None
        self._send_enabled = False
        self._started = self._activity = 0.0
        self._attempt = self._action = float("-inf")
        self._stopping = None

    # Deck-side control -------------------------------------------------

    def start(self):
        with self.lock:
            self._expire()
            if self._server:
                return self.info()
            self._check_lock()
            host = self.host or lan_address()
            if not (_in_lan(host) or (self.allow_loopback and host == "127.0.0.1")):
                raise ValueError("The phone remote only binds to a private LAN IPv4 address.")
            try:
                server = _Server((host, self.port), self)
            except OSError:
                raise ValueError("Cannot open the phone remote port. It may be in use.") from None
            self._reset()
            self._server = server
            self._started = self._activity = self.clock()
            self._issue_code()
            stopping = self._stopping = threading.Event()
            threading.Thread(target=server.serve_forever, args=(0.2,), daemon=True).start()
            threading.Thread(target=self._watch, args=(stopping,), daemon=True).start()
            return self.info()

    def stop(self):
        with self.lock:
            server, stopping = self._server, self._stopping
            self._server = None
            self._reset()
        if server:
            stopping.set()
            server.shutdown()
            server.server_close()
        return {"running": False}

    def new_code(self):
        """Drop the paired phone, turn sending off and issue a fresh code."""
        with self.lock:
            self._expire()
            if not self._server:
                raise ValueError("The phone remote is off.")
            self._check_lock()
            self._session = None
            self._send_enabled = False
            self._activity = self.clock()
            self._issue_code()
            return self.info()

    def set_send_enabled(self, enabled):
        with self.lock:
            self._expire()
            if not self._server:
                raise ValueError("The phone remote is off.")
            self._send_enabled = enabled is True
            return self.info()

    def info(self):
        """For the Deck screen only: it contains the pairing code."""
        self._stop_if_expired()
        with self.lock:
            if not self._server:
                return {"running": False}
            now = self.clock()
            code = self._code if now < self._code_until else None
            left = min(self._activity + self.idle_timeout, self._started + self.max_lifetime) - now
            return {"running": True,
                    "url": "http://%s:%d/" % (self._server.server_name, self._server.server_port),
                    "code": code, "codeSeconds": int(self._code_until - now) if code else 0,
                    "paired": bool(self._session), "sendEnabled": self._send_enabled,
                    "locked": now < self._locked_until, "stopsIn": max(0, int(left)), "warning": WARNING}

    # Internals ---------------------------------------------------------

    def _issue_code(self):
        self._code = "%06d" % secrets.randbelow(1_000_000)
        self._code_until = self.clock() + CODE_TTL

    def _check_lock(self):
        if self.clock() < self._locked_until:
            raise ValueError("Too many wrong codes. Wait a few minutes before pairing again.")

    def _expired(self):
        now = self.clock()
        return bool(self._server) and (now - self._activity >= self.idle_timeout
                                       or now - self._started >= self.max_lifetime)

    def _expire(self):
        # Safe under the lock: shutdown() waits only for the accept loop, which never takes it.
        if self._expired():
            self.stop()

    def _stop_if_expired(self):
        with self.lock:
            expired = self._expired()
        if expired:
            self.stop()

    def _watch(self, stopping):
        while not stopping.wait(0.5):
            self._stop_if_expired()

    def _live(self, server):
        return self._server is server and not self._expired()

    def _authorized(self, token):
        return bool(self._session) and token.isascii() and hmac.compare_digest(token, self._session)

    def _read_status(self):
        raw = self.get_status()
        seq = raw.get("seq")
        label = raw.get("label")
        return {"active": bool(raw.get("active")),
                "label": UNSAFE_TEXT.sub("", label)[:120] if isinstance(label, str) else "",
                "seq": seq if type(seq) is int else 0,
                "sendBlocked": bool(raw.get("sendBlocked"))}

    def _status(self, server, token):
        with self.lock:
            if not self._live(server) or not self._authorized(token):
                return 401, {"error": "not paired"}
        try:
            status = self._read_status()
        except Exception:
            return 503, {"error": "unavailable"}
        with self.lock:
            if not self._live(server) or not self._authorized(token):
                return 401, {"error": "not paired"}
            if status["active"]:
                self._activity = self.clock()
            allow = self._send_enabled and not status.pop("sendBlocked")
            status.pop("sendBlocked", None)
            return 200, dict(status, sendEnabled=allow)

    def _pair(self, server, code):
        with self.lock:
            if not self._live(server):
                return 401, {"error": "off"}
            now = self.clock()
            if now < self._locked_until or now - self._attempt < ATTEMPT_GAP:
                return 429, {"error": "slow down"}
            self._attempt = now
            valid = (self._code is not None and now < self._code_until and isinstance(code, str)
                     and bool(re.fullmatch("[0-9]{6}", code)) and hmac.compare_digest(code, self._code))
            if not valid:
                self._fails += 1
                if self._fails >= MAX_FAILS:
                    self._fails = 0
                    self._locked_until = now + LOCKOUT
                    self._code = None
                return 403, {"error": "wrong code"}
            self._fails = 0
            self._code = None
            self._session = secrets.token_urlsafe(32)
            self._activity = now
            # No Secure attribute: the transport is plain HTTP.
            cookie = "%s=%s; Path=/; HttpOnly; SameSite=Strict; Max-Age=%d" % (
                COOKIE, self._session, int(self.max_lifetime))
            return 200, {"paired": True}, "application/json; charset=utf-8", cookie

    def _message(self, server, token, sending, text):
        with self.lock:
            if not self._live(server) or not self._authorized(token):
                return 401, {"error": "not paired"}
            if sending and not self._send_enabled:
                return 403, {"error": "sending is off"}
        if not isinstance(text, str):
            return 400, {"error": "bad text"}
        text = UNSAFE_TEXT.sub("", text.replace("\r\n", "\n")).strip()
        if not text or len(text) > MAX_TEXT:
            return 400, {"error": "bad text"}
        if sending:
            # Fail closed: an unreadable status must not allow a send.
            try:
                blocked = self._read_status()["sendBlocked"]
            except Exception:
                return 503, {"error": "unavailable"}
            if blocked:
                return 403, {"error": "sending is blocked"}
        with self.lock:
            # Recheck: the Deck may have revoked access meanwhile.
            if not self._live(server) or not self._authorized(token):
                return 401, {"error": "not paired"}
            if sending and not self._send_enabled:
                return 403, {"error": "sending is off"}
            now = self.clock()
            if now - self._action < ACTION_GAP:
                return 429, {"error": "slow down"}
            self._action = self._activity = now
        try:
            (self.send if sending else self.put_draft)(text)
        except Exception:
            # Exception text may hold paths or host details.
            return 409, {"error": "not accepted"}
        return 200, {"ok": True}
