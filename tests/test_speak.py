import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import speak


class PlainTextTests(unittest.TestCase):
    def test_code_and_markdown_are_removed(self):
        text = speak.plain_text(
            '## Итог\n\n- **Готово**: [сайт](https://example.com) `steam_tools`\n'
            '```bash\nrm -rf /tmp/x\n```\n> цитата _важно_ https://a.example/b.\n'
            '| a | b |\n|---|---|\n| 1 | 2 |\n~~~\nsecret code\n')
        for gone in ('rm -rf', 'secret code', '```', '**', '##', 'https', '---', '|', '>'):
            self.assertNotIn(gone, text)
        for kept in ('Итог', 'Готово: сайт steam_tools', 'цитата важно', 'a , b'):
            self.assertIn(kept, text)

    def test_length_is_bounded(self):
        self.assertLessEqual(len(speak.plain_text('Предложение. ' * 2000)), speak.TEXT_LIMIT)


class SpeakerTests(unittest.TestCase):
    """Real engine module with fake espeak-ng and paplay programs."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.bin = self.root / 'bin'
        self.bin.mkdir()
        self.played = self.root / 'played'
        patcher = patch.dict(os.environ, {'PATH': str(self.bin)})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.speaker = speak.Speaker(app_dir=self.root, state_dir=self.root)
        self.addCleanup(self.speaker.stop)

    def program(self, name, body):
        path = self.bin / name
        path.write_text('#!%s\nimport sys, time, pathlib\n%s\n' % (sys.executable, body))
        path.chmod(0o755)

    def engines(self, player_body=None):
        self.program('espeak-ng', 'a=sys.argv; pathlib.Path(a[a.index("-w")+1]).write_bytes(sys.stdin.buffer.read())')
        self.program('paplay', player_body or
                     'pathlib.Path(%r).write_bytes(pathlib.Path(sys.argv[1]).read_bytes())' % str(self.played))

    def wait(self):
        deadline = time.monotonic() + 20
        while self.speaker.status()['speaking'] and time.monotonic() < deadline:
            time.sleep(.05)
        return self.speaker.status()

    def test_speaks_cleaned_text(self):
        self.engines()
        self.assertTrue(self.speaker.start('**Привет**\n```\nкод\n```')['speaking'])
        self.assertEqual(self.wait(), {'speaking': False, 'error': ''})
        self.assertEqual(self.played.read_text(encoding='utf-8'), 'Привет')

    def test_stop_ends_the_player(self):
        started = self.root / 'started'
        self.engines('pathlib.Path(%r).write_text("1"); time.sleep(60)' % str(started))
        self.speaker.start('hello')
        deadline = time.monotonic() + 20
        while not started.exists() and time.monotonic() < deadline:
            time.sleep(.05)
        self.assertTrue(started.exists())
        begin = time.monotonic()
        self.assertEqual(self.speaker.stop(), {'speaking': False, 'error': ''})
        self.assertFalse(self.speaker._thread.is_alive())
        self.assertLess(time.monotonic() - begin, 8)

    def test_player_failure_is_reported_in_russian(self):
        self.engines('sys.exit(1)')
        self.speaker.start('hello')
        self.assertIn('Не удалось озвучить', self.wait()['error'])

    def test_missing_engine_and_player(self):
        with self.assertRaisesRegex(speak.SpeechUnavailable, 'Нет движка озвучки'):
            self.speaker.start('привет')
        self.program('espeak-ng', '')
        with self.assertRaisesRegex(speak.SpeechUnavailable, 'проигрыватель'):
            self.speaker.start('привет')

    def test_saved_voice_preference_is_used(self):
        self.engines()
        preferences = self.root / 'runtime-preferences.json'
        preferences.write_text(json.dumps({'ttsVoice': 'none'}))
        with self.assertRaisesRegex(speak.SpeechUnavailable, 'выключена'):
            self.speaker.start('привет')
        preferences.write_text(json.dumps({'ttsVoice': 'piper:ru_RU-test-medium'}))
        with self.assertRaisesRegex(speak.SpeechUnavailable, 'Голос не загружен'):
            self.speaker.start('привет')
        model = self.root / 'models/voices/ru_RU-test-medium'
        model.mkdir(parents=True)
        (model / 'ru_RU-test-medium.onnx').write_bytes(b'x')
        with patch.object(speak.importlib.util, 'find_spec', return_value=None):
            speak.load_engine(self.root)
            with self.assertRaisesRegex(speak.SpeechUnavailable, 'Piper не установлен'):
                self.speaker.start('привет')

    def test_nothing_to_read(self):
        with self.assertRaisesRegex(speak.SpeechUnavailable, 'нет текста'):
            self.speaker.start('```\nonly code\n```')


if __name__ == '__main__':
    unittest.main()
