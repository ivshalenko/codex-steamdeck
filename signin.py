"""Browser-only sign-in for every Deck AI service. No terminal, ever.

One `SignIn` object per process. `status()` says what each service needs next,
`start()` does that one step, `submit_code()` and `cancel()` finish or drop it.
Results are plain dicts for the UI. They never contain keys, tokens, account
details, installer output or CLI output; the only URL is the sign-in page the
official flow needs. Nothing here writes logs.
"""
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import backend
import providers

# https://code.claude.com/docs/en/setup - the official native installer. The docs
# publish no checksum for this script; it checks the SHA-256 of the binary itself.
CLAUDE_INSTALLER = 'https://claude.ai/install.sh'
CLAUDE_INSTALLER_HOSTS = ('claude.ai', 'downloads.claude.ai')
CLAUDE_LOGIN_DOMAINS = ('claude.ai', 'claude.com', 'anthropic.com')
# https://openrouter.ai/docs/guides/overview/auth/oauth
OPENROUTER_AUTH = 'https://openrouter.ai/auth'
OPENROUTER_EXCHANGE = 'https://openrouter.ai/api/v1/auth/keys'
TOKENHARBOR_SITE = 'https://tokenharbor.ai'

# `claude auth login` wraps its link in terminal escapes even when piped.
_ESCAPES = re.compile(r'\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b\[[0-9;?]*[A-Za-z]')

ACTIONS = {
    'install': ('Установить и войти', 'Install and sign in'),
    'sign_in': ('Войти через браузер', 'Sign in with the browser'),
    'finish_in_browser': ('Завершите вход в браузере', 'Finish signing in in the browser'),
    'wait': ('Подождите', 'Please wait'),
    'add_key': ('Добавить ключ', 'Add a key'),
    'add_connection': ('Подключить сервис', 'Connect a service'),
    'unlock_storage': ('Разблокировать KWallet', 'Unlock KWallet'),
    'retry': ('Проверить снова', 'Check again'),
}
MESSAGES = {
    'ready': ('Вход выполнен, можно пользоваться.', 'Signed in and ready.'),
    'missing': ('Программа ещё не установлена. Нажмите одну кнопку — всё сделается само.',
                'Not installed yet. One press does the rest.'),
    'signed_out': ('Нужно войти в аккаунт.', 'You need to sign in.'),
    'installing': ('Устанавливаю. Это может занять несколько минут.', 'Installing. This can take a few minutes.'),
    'starting': ('Открываю вход…', 'Opening sign-in…'),
    'waiting': ('Войдите на открывшейся странице.', 'Sign in on the page that opened.'),
    'waiting_claude': ('Войдите на открывшейся странице. Если она покажет код, вставьте его сюда.',
                       'Sign in on the page that opened. If it shows a code, paste it here.'),
    'verifying': ('Проверяю вход…', 'Checking your sign-in…'),
    'no_key': ('Нужен API-ключ этого сервиса.', 'This service needs an API key.'),
    'no_connection': ('Можно добавить любой облачный ИИ по его API-ключу.', 'Add any cloud AI with its API key.'),
    'storage': ('Хранилище паролей заблокировано или недоступно.', 'The password store is locked or unavailable.'),
    'unknown': ('Не удалось проверить вход.', 'Could not check sign-in.'),
}
ERRORS = {
    'claude_install': ('Не удалось установить Claude Code. Проверьте интернет и свободное место.',
                       'Could not install Claude Code. Check the internet connection and free space.'),
    'codex_install': ('Не удалось установить Codex. Проверьте интернет и свободное место.',
                      'Could not install Codex. Check the internet connection and free space.'),
    'claude_login': ('Вход в Claude не завершён. Попробуйте ещё раз.', 'Claude sign-in did not finish. Try again.'),
    'codex_login': ('Не удалось начать вход в ChatGPT. Попробуйте ещё раз.', 'Could not start ChatGPT sign-in. Try again.'),
    'openrouter_login': ('OpenRouter не выдал ключ. Попробуйте ещё раз.', 'OpenRouter did not issue a key. Try again.'),
    'openrouter_save': ('Не удалось сохранить ключ. Разблокируйте KWallet и войдите ещё раз.',
                        'Could not save the key. Unlock KWallet and sign in again.'),
    'timeout': ('Время входа истекло. Нажмите кнопку ещё раз.', 'Sign-in timed out. Press the button again.'),
}


class SignInError(RuntimeError):
    pass


def _text(pair):
    return {'ru': pair[0], 'en': pair[1]}


def codex_login_params(remote_host='', browser_on_this_device=True):
    """`account/login/start` parameters. The browser flow needs no code to retype;
    the device code is only for a browser on another device than the Codex server."""
    local = browser_on_this_device and not remote_host
    return {'type': 'chatgpt' if local else 'chatgptDeviceCode'}


def desktop_environment():
    env = backend.clean_subprocess_environment()
    if hasattr(os, 'getuid'):
        env.setdefault('XDG_RUNTIME_DIR', f'/run/user/{os.getuid()}')
    return env


def open_in_browser(url):
    tool = shutil.which('xdg-open')
    if not tool:
        return False
    try:
        subprocess.Popen([tool, url], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True, env=desktop_environment())
    except OSError:
        return False
    return True


def _https_host(url):
    try:
        parts = urllib.parse.urlsplit(url)
        if parts.scheme != 'https' or parts.username or parts.password:
            return ''
        return (parts.hostname or '').lower()
    except ValueError:
        return ''


def claude_login_url(output):
    """The complete Anthropic sign-in link from the CLI output, or ''."""
    clean = _ESCAPES.sub('', output)
    for match in re.finditer(r'https://[^\s\x00-\x1f"\'<>]+(?=\s)', clean):
        host = _https_host(match.group(0))
        if any(host == domain or host.endswith('.' + domain) for domain in CLAUDE_LOGIN_DOMAINS):
            return match.group(0)
    return ''


def download_claude_installer(destination):
    request = urllib.request.Request(CLAUDE_INSTALLER, headers={'User-Agent': 'Deck-AI-for-Steam-Deck'})
    with urllib.request.urlopen(request, timeout=60) as response:
        if _https_host(response.geturl()) not in CLAUDE_INSTALLER_HOSTS:
            raise SignInError('installer redirected away from Anthropic')
        data = response.read(1_000_001)
    # A block page or captive portal must not be handed to the shell.
    if len(data) > 1_000_000 or not data.startswith(b'#!'):
        raise SignInError('not the installer script')
    Path(destination).write_bytes(data)


def exchange_openrouter_code(code, verifier):
    body = json.dumps({'code': code, 'code_verifier': verifier, 'code_challenge_method': 'S256'}).encode()
    request = urllib.request.Request(OPENROUTER_EXCHANGE, data=body, headers={
        'Content-Type': 'application/json', 'User-Agent': 'Deck-AI-for-Steam-Deck'})
    with urllib.request.urlopen(request, timeout=30) as response:
        if _https_host(response.geturl()) != 'openrouter.ai':
            raise SignInError('unexpected redirect')
        key = json.load(response).get('key')
    if not isinstance(key, str) or not key:
        raise SignInError('no key in the reply')
    return key


class _CallbackServer(ThreadingHTTPServer):
    daemon_threads = True
    block_on_close = False
    allow_reuse_address = False

    def handle_error(self, request, client_address):
        pass  # the default prints a traceback that could quote the request


class _Flow:
    """One pending step of one service."""

    def __init__(self, state):
        self.state = state
        self.url = ''
        self.browser_opened = False
        self.user_code = ''
        self.process = None
        self.server = None
        self.timer = None
        self.cancelled = False

    def stop(self):
        self.cancelled = True
        if self.timer:
            self.timer.cancel()
        process = self.process
        if process and process.poll() is None:
            try:  # own session: also stop what the installer started
                os.killpg(process.pid, signal.SIGTERM)
            except (OSError, AttributeError):
                process.terminate()
        server, self.server = self.server, None
        if server:
            # shutdown() blocks until the serve loop ends; never call it from a request.
            threading.Thread(target=lambda: (server.shutdown(), server.server_close()), daemon=True).start()


class SignIn:
    def __init__(self, state_dir, codex_account=None, codex_start=None, codex_cancel=None,
                 codex_pending=None, codex_path=None, opener=open_in_browser,
                 login_timeout=600, openrouter_timeout=300, install_timeout=900):
        """codex_account() returns the signed-in account or None and raises if unknown.
        codex_start() is the existing browser login: {'opened','url','userCode'}."""
        self.state_dir = Path(state_dir)
        self.codex_account = codex_account
        self.codex_start = codex_start
        self.codex_cancel = codex_cancel
        self.codex_pending = codex_pending
        self.codex_path = codex_path
        self.opener = opener
        self.login_timeout = login_timeout
        self.openrouter_timeout = openrouter_timeout
        self.install_timeout = install_timeout
        self._flows = {}
        self._errors = {}
        self._lock = threading.RLock()
        self._changed = threading.Condition(self._lock)

    # --- status ---------------------------------------------------------

    def status(self):
        ids = ['codex', 'claude', 'openrouter', 'tokenharbor']
        ids += [item['id'] for item in providers.load_custom(self.state_dir)]
        return {'services': [self.service(ident) for ident in [*ids, 'custom']]}

    def service(self, ident):
        with self._lock:
            flow = self._flows.get(ident)
            if flow:
                return self._pending(ident, flow)
        if ident == 'codex':
            entry = self._codex_status()
        elif ident == 'claude':
            entry = self._claude_status()
        elif ident in ('openrouter', 'tokenharbor') or ident.startswith('custom:'):
            entry = self._key_status(ident)
        elif ident == 'custom':
            entry = self._entry(ident, True, False, 'add_connection', 'no_connection')
        else:
            raise SignInError('Неизвестный сервис.')
        with self._lock:
            error = self._errors.get(ident)
        if error and entry['signedIn'] is not True:
            entry['message'] = _text(ERRORS[error])
            entry['error'] = error
        return entry

    def _name(self, ident):
        names = {'codex': 'Codex · ChatGPT', 'claude': 'Claude Code', 'openrouter': 'OpenRouter',
                 'tokenharbor': 'TokenHarbor', 'custom': 'Другой облачный ИИ'}
        if ident in names:
            return names[ident]
        return next((item['name'] for item in providers.load_custom(self.state_dir) if item['id'] == ident), ident)

    def _entry(self, ident, installed, signed, action, message, **extra):
        return {'id': ident, 'name': self._name(ident), 'installed': installed, 'signedIn': signed,
                'state': 'idle', 'message': _text(MESSAGES[message]),
                'action': {'id': action, **_text(ACTIONS[action])} if action else None, **extra}

    def _pending(self, ident, flow):
        installing = flow.state == 'installing'
        key = 'waiting_claude' if ident == 'claude' and flow.state == 'waiting' else flow.state
        action = 'finish_in_browser' if flow.state == 'waiting' else 'wait'
        entry = self._entry(ident, not installing, False, action, key)
        entry['state'] = flow.state
        if flow.state in ('waiting', 'verifying') and flow.url:
            entry['url'] = flow.url
            entry['browserOpened'] = flow.browser_opened
            entry['acceptsCode'] = ident == 'claude'
            if flow.user_code:
                entry['userCode'] = flow.user_code
        return entry

    def _codex_installed(self):
        path = self.codex_path or backend.find_codex()
        return os.path.isfile(path) and os.access(path, os.X_OK)

    def _codex_status(self):
        if not self._codex_installed():
            return self._entry('codex', False, False, 'install', 'missing')
        try:
            if self.codex_account is None:
                raise SignInError('not wired')
            account = self.codex_account()
        except Exception:
            return self._entry('codex', True, None, 'retry', 'unknown')
        if account:
            return self._entry('codex', True, True, None, 'ready')
        entry = self._entry('codex', True, False, 'sign_in', 'signed_out')
        if self.codex_pending and self.codex_pending():
            entry.update(state='waiting', message=_text(MESSAGES['waiting']))
        return entry

    def _claude_status(self):
        binary = providers.claude_code_available()
        if not binary:
            return self._entry('claude', False, False, 'install', 'missing')
        auth = providers.claude_auth_status(binary)
        if auth['loggedIn']:
            return self._entry('claude', True, True, None, 'ready')
        if auth['method'] == 'unknown':
            return self._entry('claude', True, None, 'retry', 'unknown')
        return self._entry('claude', True, False, 'sign_in', 'signed_out')

    def _key_status(self, ident):
        try:
            if ident == 'openrouter':
                key = providers.read_openrouter_key()
            elif ident == 'tokenharbor':
                key = providers.read_tokenharbor_key()
            else:  # read_custom_key() hides a locked store, so ask the store itself
                key = providers._secret_tool('lookup', account=ident.replace(':', '-'))
        except providers.ProviderError:
            return self._entry(ident, True, None, 'unlock_storage', 'storage')
        if key:
            return self._entry(ident, True, True, None, 'ready')
        if ident == 'openrouter':
            return self._entry(ident, True, False, 'sign_in', 'signed_out')
        extra = {'helpUrl': TOKENHARBOR_SITE} if ident == 'tokenharbor' else {}
        return self._entry(ident, True, False, 'add_key', 'no_key', **extra)

    # --- actions --------------------------------------------------------

    def start(self, ident, console=False, switch_account=False):
        """Do the next step: install if needed, then open sign-in."""
        if ident not in ('codex', 'claude', 'openrouter'):
            raise SignInError('Для этого сервиса нужен API-ключ, а не вход через браузер.')
        with self._lock:
            if ident in self._flows:
                return self._pending(ident, self._flows[ident])
        current = self.service(ident)
        if current['signedIn'] is True and not switch_account:
            return current
        if current['action'] and current['action']['id'] == 'unlock_storage':
            return current  # never create a key that cannot be stored
        with self._lock:
            if ident in self._flows:
                return self._pending(ident, self._flows[ident])
            self._errors.pop(ident, None)
            flow = _Flow('starting' if current['installed'] else 'installing')
            self._flows[ident] = flow
        if ident == 'openrouter':
            self._openrouter(flow)
        else:
            target = self._claude if ident == 'claude' else self._codex
            threading.Thread(target=target, args=(flow, console), daemon=True).start()
            with self._changed:  # usually the link is ready within a few seconds
                self._changed.wait_for(lambda: flow.state != 'starting' or self._flows.get(ident) is not flow,
                                       timeout=20)
        return self.service(ident)

    def cancel(self, ident):
        with self._lock:
            flow = self._flows.pop(ident, None)
            self._errors.pop(ident, None)
            self._changed.notify_all()
        if flow:
            flow.stop()
        if ident == 'codex' and self.codex_cancel:
            try:
                self.codex_cancel()
            except Exception:
                pass
        return {'cancelled': bool(flow)}

    def close(self):
        with self._lock:
            flows, self._flows = list(self._flows.values()), {}
            self._changed.notify_all()
        for flow in flows:
            flow.stop()

    def submit_code(self, code):
        """Feed the code from Anthropic's page to the waiting `claude auth login`."""
        code = str(code or '').strip()
        if not code or len(code) > 4096 or not code.isprintable() or any(ch.isspace() for ch in code):
            raise SignInError('Скопируйте код со страницы входа целиком, без пробелов.')
        with self._lock:
            flow = self._flows.get('claude')
            if not flow or not flow.url or not flow.process or flow.process.poll() is not None:
                raise SignInError('Вход уже не ожидает код. Начните вход заново.')
            try:
                flow.process.stdin.write((code + '\n').encode())
                flow.process.stdin.flush()
            except (OSError, ValueError):
                raise SignInError('Не удалось передать код. Начните вход заново.') from None
            flow.state = 'verifying'
        return self.service('claude')

    def _set(self, flow, **values):
        with self._lock:
            for name, value in values.items():
                setattr(flow, name, value)
            self._changed.notify_all()

    def _finish(self, ident, flow, error=None):
        with self._lock:
            if self._flows.get(ident) is not flow:
                return  # cancelled or replaced
            del self._flows[ident]
            if error:
                self._errors[ident] = error
            else:
                self._errors.pop(ident, None)
            self._changed.notify_all()
        flow.stop()

    def _spawn(self, flow, command, **options):
        with self._lock:  # cancel() must either see the process or prevent it
            if flow.cancelled:
                raise SignInError('cancelled')
            flow.process = subprocess.Popen(command, start_new_session=True, **options)
        return flow.process

    def _run_installer(self, flow, command, env):
        process = self._spawn(flow, command, env=env, cwd=str(Path.home()), stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            code = process.wait(timeout=self.install_timeout)
        except subprocess.TimeoutExpired:
            flow.stop()
            raise SignInError('installer timed out') from None
        if code or flow.cancelled:
            raise SignInError('installer failed')

    # --- Claude Code ----------------------------------------------------

    def install_claude(self, flow):
        env = desktop_environment()
        with tempfile.TemporaryDirectory(prefix='deck-ai-claude-') as directory:
            script = Path(directory) / 'install.sh'
            download_claude_installer(script)
            self._run_installer(flow, [shutil.which('bash') or '/bin/bash', str(script)], env)
        if not providers.claude_code_available():
            raise SignInError('claude is missing after installation')

    def _claude(self, flow, console):
        stage = 'claude_install'
        try:
            if not providers.claude_code_available():
                self.install_claude(flow)
                self._set(flow, state='starting')
            stage = 'claude_login'
            self._claude_login(flow, console)
        except Exception:  # details may quote CLI output, so they are dropped
            self._finish('claude', flow, stage)

    def _claude_login(self, flow, console):
        binary = providers.claude_code_available()
        env = {**desktop_environment(), **{'NO_COLOR': '1'}}
        command = [binary, 'auth', 'login'] + (['--console'] if console else [])
        process = self._spawn(flow, command, env=env, cwd=str(Path.home()), stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        expired = threading.Event()

        def expire():
            expired.set()
            flow.stop()

        timer = threading.Timer(self.login_timeout, expire)
        timer.daemon = True
        timer.start()
        output = b''
        try:
            # The last prompt has no newline, so read whatever is there.
            while True:
                chunk = os.read(process.stdout.fileno(), 4096)
                if not chunk:
                    break
                if flow.url:
                    continue  # drain only; keep nothing
                output = (output + chunk)[-16384:]
                url = claude_login_url(output.decode('utf-8', 'replace'))
                if url:
                    output = b''
                    # The CLI opens its own tab (which needs no code) when it has a display.
                    opened = any(env.get(name) for name in ('BROWSER', 'DISPLAY', 'WAYLAND_DISPLAY'))
                    self._set(flow, url=url, browser_opened=bool(opened), state='waiting')
            code = process.wait(timeout=30)
        finally:
            timer.cancel()
            for stream in (process.stdin, process.stdout):
                try:
                    stream.close()
                except OSError:
                    pass
            if process.poll() is None:
                process.kill()
                process.wait()
        ok = code == 0 and providers.claude_auth_status(binary)['loggedIn']
        self._finish('claude', flow, None if ok else 'timeout' if expired.is_set() else 'claude_login')

    # --- Codex ----------------------------------------------------------

    def install_codex(self, flow):
        """The checksum-pinned installer already in the repository; it needs no terminal."""
        roots = (Path(__file__).resolve().parent, Path.home() / '.local/share/deck-ai')
        script = next((root / 'scripts/install-codex.py' for root in roots
                       if (root / 'scripts/install-codex.py').is_file()), None)
        if not script:
            raise SignInError('Codex installer is not packaged')
        self._run_installer(flow, [sys.executable, str(script)], desktop_environment())
        if not self._codex_installed():
            raise SignInError('codex is missing after installation')

    def _codex(self, flow, console=False):
        stage = 'codex_install'
        try:
            if not self._codex_installed():
                self.install_codex(flow)
                self._set(flow, state='starting')
            stage = 'codex_login'
            if flow.cancelled:
                return
            # When switching accounts the old one is still readable, so only the
            # server's "login completed" (pending turns False) means success.
            try:
                switching = bool(self.codex_pending and self.codex_account and self.codex_account())
            except Exception:
                switching = False
            result = self.codex_start()
            url = result.get('url') or ''
            if not _https_host(url):
                raise SignInError('no sign-in link')
            self._set(flow, url=url, browser_opened=bool(result.get('opened')),
                      user_code=str(result.get('userCode') or ''), state='waiting')
            # The app server finishes the login; watch the account until it appears.
            deadline = threading.Event()
            for _ in range(int(self.login_timeout / 2) or 1):
                if flow.cancelled:
                    return
                try:
                    done = not self.codex_pending() if switching else True
                    if done and self.codex_account and self.codex_account():
                        return self._finish('codex', flow)
                except Exception:
                    pass
                deadline.wait(min(2, self.login_timeout))
            if self.codex_cancel:
                self.codex_cancel()
            self._finish('codex', flow, 'timeout')
        except Exception:
            self._finish('codex', flow, stage)

    # --- OpenRouter -----------------------------------------------------

    def _openrouter(self, flow):
        """OAuth PKCE with a one-time callback on this computer only."""
        verifier = secrets.token_urlsafe(64)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
        state = secrets.token_urlsafe(32)
        used = threading.Lock()
        owner = self

        class Handler(BaseHTTPRequestHandler):
            timeout = 10

            def log_message(self, *args):
                pass  # request lines carry the one-time code

            def reply(self, status, message):
                body = ('<!doctype html><meta charset="utf-8"><title>Deck AI</title>'
                        '<body style="font:20px sans-serif;text-align:center;margin-top:15vh">'
                        + message + '</body>').encode()
                self.send_response(status)
                self.send_header('Content-Type', 'text/html; charset=utf-8')
                self.send_header('Content-Length', str(len(body)))
                self.send_header('Cache-Control', 'no-store')
                self.send_header('Referrer-Policy', 'no-referrer')
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                parts = urllib.parse.urlsplit(self.path)
                query = urllib.parse.parse_qs(parts.query)
                port = self.server.server_address[1]
                code = query.get('code', [''])[0]
                if (self.headers.get('Host') not in (f'localhost:{port}', f'127.0.0.1:{port}')
                        or parts.path != '/callback'):
                    return self.reply(404, 'Not found')
                if not hmac.compare_digest(query.get('state', [''])[0].encode(), state.encode()) or not code:
                    return self.reply(400, 'Ссылка входа не подходит. / This sign-in link does not match.')
                if flow.cancelled or not used.acquire(blocking=False):
                    return self.reply(410, 'Ссылка уже использована. / This link was already used.')
                owner._set(flow, state='verifying')
                error = None
                try:
                    key = exchange_openrouter_code(code, verifier)
                except Exception:
                    error = 'openrouter_login'
                else:
                    if flow.cancelled:
                        return self.reply(410, 'Вход отменён. / Sign-in was cancelled.')
                    try:
                        providers.save_openrouter_key(key)
                    except Exception:
                        error = 'openrouter_save'
                try:
                    self.reply(502 if error else 200,
                               'Не получилось. Вернитесь в Deck AI. / Something went wrong. Return to Deck AI.'
                               if error else 'Готово! Вернитесь в Deck AI. / Done! Return to Deck AI.')
                finally:
                    owner._finish('openrouter', flow, error)

        try:
            server = _CallbackServer(('127.0.0.1', 0), Handler)
        except OSError:
            return self._finish('openrouter', flow, 'openrouter_login')
        # The documentation allows localhost on any port; it does not mention 127.0.0.1.
        callback = f'http://localhost:{server.server_address[1]}/callback'
        url = OPENROUTER_AUTH + '?' + urllib.parse.urlencode({
            'callback_url': callback, 'code_challenge': challenge,
            'code_challenge_method': 'S256', 'state': state, 'key_label': 'Deck AI'})
        threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.1}, daemon=True).start()
        timer = threading.Timer(self.openrouter_timeout, self._finish, ('openrouter', flow, 'timeout'))
        timer.daemon = True
        with self._lock:
            if flow.cancelled:
                flow.server = server
                flow.stop()
                return
            flow.server, flow.timer = server, timer
        timer.start()
        self._set(flow, url=url, state='waiting')
        try:
            opened = bool(self.opener(url))
        except Exception:
            opened = False
        self._set(flow, browser_opened=opened)
