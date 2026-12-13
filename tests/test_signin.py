"""Sign-in flows with fake CLIs, fake installers and a fake OpenRouter exchange."""
import base64, hashlib, json, os, sys, tempfile, time, unittest, urllib.error, urllib.parse, urllib.request
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import providers
import signin

LINK = 'https://claude.ai/oauth/authorize?fixture=1'
# Mirrors `claude auth login`: escaped link, prompt without newline, code on stdin.
FAKE_CLAUDE = '''#!{python}
import sys, pathlib
done = pathlib.Path({done!r})
if sys.argv[1:3] == ['auth', 'status']:
    ok = done.exists()
    print('{{"loggedIn": %s, "authMethod": "%s"}}' % (('true', 'claude.ai') if ok else ('false', 'none')))
    sys.exit(0 if ok else 1)
sys.stdout.write("Opening browser to sign in\\n If the browser didn't open, visit:\\n")
sys.stdout.write('\\x1b]8;;{link}\\x07{link}\\x1b]8;;\\x07\\n')
sys.stdout.write('Paste code here if prompted > '); sys.stdout.flush()
if sys.stdin.readline().strip() != 'good#code':
    print('Login failed: fixture-secret'); sys.exit(1)
done.write_text('yes'); print('Login successful.')
'''


def until(condition):
    end = time.time() + 10
    while time.time() < end:
        if condition():
            return True
        time.sleep(0.02)
    return False


class Base(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name)
        self.keys = {}
        for patcher in (patch.object(signin.Path, 'home', return_value=self.home),
                        patch.object(providers, '_secret_tool', self.secret_tool)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def secret_tool(self, *args, secret=None, account='openrouter'):
        if args[0] == 'store':
            self.keys[account] = secret
        return self.keys.get(account, '')

    def make(self, **options):
        options.setdefault('opener', lambda url: True)
        options.setdefault('codex_path', str(self.home / 'no-codex'))
        flows = signin.SignIn(self.home / 'state', **options)
        self.addCleanup(flows.close)
        return flows

    def program(self, name, text):
        path = self.home / name
        path.write_text(text)
        path.chmod(0o700)
        return str(path)


class StatusTests(Base):
    def test_every_service_has_one_action_in_both_languages(self):
        providers.save_custom(self.home / 'state', 'Groq', 'https://api.groq.com/openai/v1', key='fixture-key')
        with patch.object(providers, 'claude_code_available', return_value=None):
            report = self.make().status()
        services = {item['id']: item for item in report['services']}
        self.assertEqual(list(services), ['codex', 'claude', 'openrouter', 'tokenharbor', 'custom:groq', 'custom'])
        actions = {name: item['action'] and item['action']['id'] for name, item in services.items()}
        self.assertEqual(actions, {'codex': 'install', 'claude': 'install', 'openrouter': 'sign_in',
                                   'tokenharbor': 'add_key', 'custom:groq': None, 'custom': 'add_connection'})
        for item in services.values():
            self.assertTrue(item['message']['ru'] and item['message']['en'])
        self.assertNotIn('fixture-key', json.dumps(report))

    def test_locked_store_and_codex_account(self):
        def locked(*args, **kwargs):
            raise providers.ProviderError('locked')
        binary = self.program('codex', '#!/bin/sh\n')
        with patch.object(providers, '_secret_tool', locked):
            flows = self.make(codex_path=binary, codex_account=lambda: {'email': 'private@example.invalid'})
            self.assertEqual(flows.start('openrouter')['action']['id'], 'unlock_storage')
            self.assertFalse(flows._flows)
        entry = flows.service('codex')
        self.assertIs(entry['signedIn'], True)
        self.assertNotIn('private@', json.dumps(entry))

    def test_codex_login_type(self):
        self.assertEqual(signin.codex_login_params()['type'], 'chatgpt')
        self.assertEqual(signin.codex_login_params('deck')['type'], 'chatgptDeviceCode')
        self.assertEqual(signin.codex_login_params(browser_on_this_device=False)['type'], 'chatgptDeviceCode')


class ClaudeTests(Base):
    def setUp(self):
        super().setUp()
        self.binary = self.program('claude', FAKE_CLAUDE.format(
            python=sys.executable, done=str(self.home / 'signed-in'), link=LINK))
        self.installed = True
        patcher = patch.object(providers, 'claude_code_available',
                               lambda: self.binary if self.installed else None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_link_then_pasted_code(self):
        flows = self.make()
        entry = flows.start('claude')
        self.assertEqual((entry['state'], entry['url'], entry['acceptsCode']), ('waiting', LINK, True))
        flows.submit_code('  good#code \n')
        self.assertTrue(until(lambda: not flows._flows))
        self.assertIs(flows.service('claude')['signedIn'], True)

    def test_wrong_code_reports_error_without_cli_output(self):
        flows = self.make()
        flows.start('claude')
        flows.submit_code('bad')
        self.assertTrue(until(lambda: not flows._flows))
        entry = flows.service('claude')
        self.assertEqual(entry['error'], 'claude_login')
        self.assertNotIn('fixture-secret', json.dumps(entry))

    def test_code_is_validated_and_cancel_stops_the_cli(self):
        flows = self.make()
        with self.assertRaises(signin.SignInError):
            flows.submit_code('abc')
        flows.start('claude')
        for bad in ('', 'two words', 'a\nb', 'x' * 5000):
            with self.assertRaises(signin.SignInError):
                flows.submit_code(bad)
        process = flows._flows['claude'].process
        self.assertTrue(flows.cancel('claude')['cancelled'])
        self.assertTrue(until(lambda: process.poll() is not None))
        self.assertNotIn('error', flows.service('claude'))

    def test_login_times_out(self):
        flows = self.make(login_timeout=1.5)
        flows.start('claude')
        self.assertTrue(until(lambda: not flows._flows))
        self.assertEqual(flows.service('claude')['error'], 'timeout')

    def test_one_press_installs_then_signs_in(self):
        self.installed = False

        def fake_download(path):
            Path(path).write_text('#!/bin/bash\ntouch "$FAKE_MARK"\n')

        flows = self.make()
        mark = self.home / 'installed'
        real = flows._run_installer

        def run(flow, command, env):
            real(flow, command, {**env, 'FAKE_MARK': str(mark)})
            self.installed = mark.exists()

        with patch.object(signin, 'download_claude_installer', fake_download), patch.object(flows, '_run_installer', run):
            flows.start('claude')
            self.assertTrue(until(lambda: flows.service('claude').get('url') == LINK))

    def test_failed_download_runs_nothing(self):
        self.installed = False
        flows = self.make()
        with patch.object(signin, 'download_claude_installer', side_effect=signin.SignInError('x')), \
                patch.object(flows, '_run_installer') as run:
            flows.start('claude')
            self.assertTrue(until(lambda: not flows._flows))
        run.assert_not_called()
        self.assertEqual(flows.service('claude')['error'], 'claude_install')

    def test_installer_must_be_a_script_from_anthropic(self):
        class Reply:
            def __init__(self, url, body):
                self.url, self.body = url, body
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def geturl(self): return self.url
            def read(self, size): return self.body[:size]
        good = 'https://downloads.claude.ai/claude-code-releases/bootstrap.sh'
        target = self.home / 'install.sh'
        for url, body in ((good, b'<html>blocked'), ('https://evil.example/x.sh', b'#!/bin/sh'),
                          ('http://claude.ai/install.sh', b'#!/bin/sh')):
            with patch.object(signin.urllib.request, 'urlopen', return_value=Reply(url, body)):
                with self.assertRaises(signin.SignInError):
                    signin.download_claude_installer(target)
            self.assertFalse(target.exists())
        with patch.object(signin.urllib.request, 'urlopen', return_value=Reply(good, b'#!/bin/bash\n')):
            signin.download_claude_installer(target)
        self.assertTrue(target.exists())

    def test_only_complete_anthropic_links_are_accepted(self):
        self.assertEqual(signin.claude_login_url('visit:\nhttps://claude.ai/oauth/auth'), '')
        self.assertEqual(signin.claude_login_url('https://claude.ai.evil.example/x\n'), '')
        self.assertEqual(signin.claude_login_url('https://platform.claude.com/o?a=1\n'),
                         'https://platform.claude.com/o?a=1')


class OpenRouterTests(Base):
    def begin(self, **options):
        opened = []
        flows = self.make(opener=lambda url: opened.append(url) or True, **options)
        entry = flows.start('openrouter')
        self.assertEqual(opened, [entry['url']])
        query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(entry['url']).query))
        return flows, query

    def get(self, url, headers=None):
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(urllib.request.Request(url, headers=headers or {}), timeout=5) as response:
                return response.status, response.read().decode()
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read().decode()

    def test_pkce_callback_stores_key_once(self):
        flows, query = self.begin()
        self.assertEqual(query['code_challenge_method'], 'S256')
        callback = query['callback_url']
        self.assertTrue(callback.startswith('http://localhost:'))
        self.assertEqual(flows._flows['openrouter'].server.server_address[0], '127.0.0.1')
        local = callback.replace('localhost', '127.0.0.1')
        calls = []

        def exchange(code, verifier):
            calls.append((code, verifier))
            return 'sk-or-fixture'

        with patch.object(signin, 'exchange_openrouter_code', exchange):
            self.assertEqual(self.get(local + '?code=c&state=wrong')[0], 400)
            self.assertEqual(self.get(local + '?code=c')[0], 400)
            good = local + '?' + urllib.parse.urlencode({'code': 'c1', 'state': query['state']})
            self.assertEqual(self.get(good, {'Host': 'evil.example'})[0], 404)
            self.assertFalse(calls)
            status, page = self.get(good)
            self.assertEqual(status, 200)
            self.assertNotIn('sk-or-fixture', page)
            self.assertTrue(until(lambda: not flows._flows))
            time.sleep(0.5)  # the listener closes right after its one use
            with self.assertRaises(OSError):
                self.get(good)
        code, verifier = calls[0]
        expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
        self.assertEqual((len(calls), code, query['code_challenge']), (1, 'c1', expected))
        self.assertEqual(self.keys['openrouter'], 'sk-or-fixture')
        self.assertNotIn(verifier, json.dumps(query))
        self.assertNotIn('sk-or-fixture', json.dumps(flows.status()))

    def test_failed_exchange_and_timeout(self):
        flows, query = self.begin()
        url = query['callback_url'].replace('localhost', '127.0.0.1') + '?code=c&state=' + query['state']
        with patch.object(signin, 'exchange_openrouter_code', side_effect=ValueError('secret detail')):
            status, page = self.get(url)
        self.assertEqual(status, 502)
        self.assertNotIn('secret detail', page)
        self.assertTrue(until(lambda: not flows._flows))
        self.assertEqual(flows.service('openrouter')['error'], 'openrouter_login')
        flows, _ = self.begin(openrouter_timeout=0.2)
        self.assertTrue(until(lambda: not flows._flows))
        self.assertEqual(flows.service('openrouter')['error'], 'timeout')
        self.assertFalse(self.keys)

    def test_exchange_request_matches_documentation(self):
        class Reply:
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def geturl(self): return signin.OPENROUTER_EXCHANGE
            def read(self, *args): return b'{"key": "sk-or-fixture"}'
        with patch.object(signin.urllib.request, 'urlopen', return_value=Reply()) as send:
            self.assertEqual(signin.exchange_openrouter_code('c', 'v'), 'sk-or-fixture')
        request = send.call_args.args[0]
        self.assertEqual((request.get_method(), request.full_url), ('POST', signin.OPENROUTER_EXCHANGE))
        self.assertEqual(json.loads(request.data),
                         {'code': 'c', 'code_verifier': 'v', 'code_challenge_method': 'S256'})


class CodexTests(Base):
    def test_one_press_uses_existing_login_and_finishes_on_account(self):
        account = []
        flows = self.make(codex_path=self.program('codex', '#!/bin/sh\n'),
                          codex_account=lambda: account[0] if account else None,
                          codex_start=lambda: {'opened': True, 'url': 'https://auth.openai.com/a', 'userCode': None,
                                               'loginId': 'private-id'})
        entry = flows.start('codex')
        self.assertEqual((entry['state'], entry['url']), ('waiting', 'https://auth.openai.com/a'))
        self.assertNotIn('private-id', json.dumps(entry))
        account.append({'type': 'chatgpt'})
        self.assertTrue(until(lambda: not flows._flows))
        self.assertIs(flows.service('codex')['signedIn'], True)


if __name__ == '__main__':
    unittest.main()
