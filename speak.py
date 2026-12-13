"""Read an answer aloud from the plugin backend with the desktop app's engine.

The engine is language_support.SpeechPlayer (espeak-ng/espeak or a downloaded
Piper voice, played by paplay/aplay). The voice is the one chosen in the desktop
language settings (runtime-preferences.json, key ttsVoice).
"""
import importlib.util
import json
import re
import shutil
import sys
import threading
from pathlib import Path

TEXT_LIMIT = 4000
_load_lock = threading.Lock()


class SpeechUnavailable(RuntimeError):
    """Speech cannot start; the message is Russian and safe to show."""


def plain_text(markdown, limit=TEXT_LIMIT):
    """Drop code blocks and markdown marks so only readable prose is spoken."""
    text = str(markdown or '').replace('\r\n', '\n')[:limit * 10]
    # Fenced blocks, including one left open at the end.
    text = re.sub(r'(?ms)^[ \t>]*(`{3,}|~{3,}).*?(?:^[ \t>]*\1[`~]*[ \t]*$|\Z)', ' ', text)
    text = re.sub(r'(?s)```.*?(?:```|\Z)', ' ', text)
    text = re.sub(r'(?m)^(?: {4}|\t)(?![ \t]*(?:[-*+]|\d+\.)\s).*$', ' ', text)
    text = re.sub(r'<!--.*?-->|</?[A-Za-z][^<>\n]*>', ' ', text, flags=re.S)
    text = re.sub(r'!\[[^\]\n]*\]\([^)\n]*\)', ' ', text)
    text = re.sub(r'\[([^\]\n]*)\]\([^)\n]*\)', r'\1', text)
    text = re.sub(r'\bhttps?://\S+?(?=[.,;:!?)\]]*(?:\s|$))', ' ', text)
    text = re.sub(r'(?m)^[ \t]*\|?[ \t]*:?-{3,}.*$', ' ', text)
    text = re.sub(r'(?m)^[ \t]*(?:[-*_][ \t]*){3,}$', ' ', text)
    text = re.sub(r'(?m)^[ \t]*(?:>[ \t]*)+', '', text)
    text = re.sub(r'(?m)^[ \t]*#{1,6}[ \t]*', '', text)
    text = re.sub(r'(?m)^[ \t]*(?:[-*+]|\d+[.)])[ \t]+(?:\[[ xX]\][ \t]+)?', '', text)
    text = re.sub(r'`+([^`\n]*)`+', r'\1', text)
    text = re.sub(r'(\*\*|__|~~)(?=\S)(.+?)(?<=\S)\1', r'\2', text)
    text = re.sub(r'(?<![\w*])\*(?=\S)([^*\n]+?)(?<=\S)\*(?![\w*])', r'\1', text)
    text = re.sub(r'(?<!\w)_(?=\S)([^_\n]+?)(?<=\S)_(?!\w)', r'\1', text)
    text = re.sub(r'(?m)^[ \t]*\||\|[ \t]*$', '', text)
    text = text.replace('|', ', ').replace('`', '')
    lines = [' '.join(line.split()) for line in text.split('\n')]
    text = '\n'.join(line for line in lines if line)
    if len(text) <= limit:
        return text
    cut = text[:limit]
    end = max(cut.rfind(mark) for mark in ('. ', '! ', '? ', '\n'))
    if end < limit // 2:
        end = cut.rfind(' ')
    return cut[:end + 1].strip() if end > 0 else cut


def default_app_dir():
    """Same lookup as decky/runtime_paths.resolve_app_dir: where the desktop app keeps its voices."""
    base = Path.home() / '.local/share'
    candidates = [base / name for name in ('deck-ai', 'deck-voice', 'codex-steamdeck')]
    installed = next((path for path in candidates if (path / 'app.py').is_file()), None)
    return installed or next((path for path in candidates
                              if (path / 'models').is_dir() or (path / 'venv').is_dir()), candidates[0])


def default_state_dir():
    base = Path.home() / '.local/state'
    candidates = [base / name for name in ('deck-ai', 'deck-voice', 'codex-steamdeck')]
    return next((path for path in candidates if path.is_dir()), candidates[0])


def load_engine(app_dir):
    """Import language_support from beside this file, else from the desktop installation."""
    with _load_lock:
        if 'language_support' in sys.modules:
            return sys.modules['language_support']
        for folder in (Path(__file__).resolve().parent, Path(app_dir)):
            source = folder / 'language_support.py'
            if not source.is_file():
                continue
            try:
                spec = importlib.util.spec_from_file_location('language_support', str(source))
                module = importlib.util.module_from_spec(spec)
                sys.modules['language_support'] = module
                spec.loader.exec_module(module)
                return module
            except Exception:
                sys.modules.pop('language_support', None)
        raise SpeechUnavailable('Озвучка недоступна: не найден модуль голоса настольного приложения Deck AI. '
                                'Установите или обновите приложение.')


class Speaker:
    """One read-aloud at a time; start() replaces the current one."""

    def __init__(self, app_dir=None, state_dir=None):
        self.app_dir = Path(app_dir) if app_dir else None
        self.state_dir = Path(state_dir) if state_dir else None
        self._lock = threading.RLock()
        self._thread = None
        self._cancel = None
        self._error = ''

    def _preferred_voice(self, text):
        try:
            path = (self.state_dir or default_state_dir()) / 'runtime-preferences.json'
            voice = json.loads(path.read_text(encoding='utf-8')).get('ttsVoice')
        except (OSError, ValueError, AttributeError):
            voice = None
        if voice == 'none':
            raise SpeechUnavailable('Озвучка выключена. Выберите голос в настройках языка настольного приложения.')
        if isinstance(voice, str) and voice:
            return voice
        # Nothing chosen yet: use the system engine for the answer's script.
        return 'system:ru' if re.search('[А-Яа-яЁё]', text) else 'system:en'

    def _check(self, voice, root):
        if voice.startswith('system:'):
            if not (shutil.which('espeak-ng') or shutil.which('espeak')):
                raise SpeechUnavailable('Нет движка озвучки: системный синтезатор (espeak-ng) не установлен. '
                                        'Выберите и загрузите голос Piper в настройках языка настольного приложения.')
            if not re.fullmatch(r'system:[A-Za-z0-9_+-]+', voice):
                raise SpeechUnavailable('Неверный голос. Выберите голос в настройках языка.')
        elif re.fullmatch(r'piper:[A-Za-z0-9_-]+', voice):
            key = voice.split(':', 1)[1]
            if not (root / 'models' / 'voices' / key / (key + '.onnx')).is_file():
                raise SpeechUnavailable('Голос не загружен. Загрузите его в настройках языка настольного приложения.')
            if importlib.util.find_spec('piper') is None:
                raise SpeechUnavailable('Нет движка озвучки: Piper не установлен. Подготовьте голос заново '
                                        'в настройках языка настольного приложения.')
        else:
            raise SpeechUnavailable('Выберите голос в настройках языка настольного приложения.')
        if not (shutil.which('paplay') or shutil.which('aplay')):
            raise SpeechUnavailable('Не найден проигрыватель звука (paplay или aplay).')

    def start(self, text, voice_id=None):
        """Begin speaking in the background. Raises SpeechUnavailable with a Russian message."""
        spoken = plain_text(text)
        if not re.search(r'\w', spoken):
            raise SpeechUnavailable('В ответе нет текста для озвучки.')
        root = self.app_dir or default_app_dir()
        voice = str(voice_id) if voice_id and voice_id != 'none' else self._preferred_voice(spoken)
        engine = load_engine(root)
        self._check(voice, root)
        with self._lock:
            self.stop()
            cancel = threading.Event()
            self._cancel, self._error = cancel, ''
            self._thread = threading.Thread(target=self._run, args=(engine, spoken, voice, root, cancel), daemon=True)
            self._thread.start()
        return self.status()

    def _run(self, engine, text, voice, root, cancel):
        try:
            engine.SpeechPlayer().speak(text, voice, root, cancel)
        except engine.Cancelled:
            pass
        except Exception as exc:
            if cancel.is_set():
                return
            message = str(exc) if isinstance(exc, (RuntimeError, ValueError)) else ''
            # The engine's process runner words its failures for model downloads.
            if not message or message.startswith(('Не удалось подготовить', 'Превышено время подготовки')):
                message = 'Не удалось озвучить ответ. Проверьте выбранный голос и звуковое устройство.'
            with self._lock:
                if self._cancel is cancel:
                    self._error = message[:300]

    def stop(self):
        """Stop speech and wait until the synthesizer or player process has ended."""
        with self._lock:
            thread, cancel = self._thread, self._cancel
            if cancel:
                cancel.set()
        if thread and thread is not threading.current_thread():
            thread.join(timeout=8)
        return self.status()

    def status(self):
        with self._lock:
            speaking = bool(self._thread and self._thread.is_alive() and not self._cancel.is_set())
            return {'speaking': speaking, 'error': self._error}
