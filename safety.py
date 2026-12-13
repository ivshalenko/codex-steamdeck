"""Safety net for auto-approve mode: journal, expiry, manual-only actions, save backups.

Stdlib only, Python 3.9+. Nothing here talks to the network or runs game code.

What the classifier CANNOT catch (it reads the approval request, it is not a sandbox):
  * the content of scripts and programs the command merely runs (``bash x.sh``,
    ``python3 tool.py``, ``./setup``, ``make``, Windows installers under Proton);
  * destructive behaviour of an installer's or uninstaller's own options;
  * obfuscation: encoded strings, names built inside another language, aliases
    and shell functions defined earlier, symlinks that point somewhere else;
  * anything Codex runs inside its sandbox without asking for approval;
  * Claude Code in ``bypassPermissions`` mode sends no approval requests at all,
    so neither the classifier nor the journal sees its individual commands.
It errs toward asking, but a ``None`` answer is not a proof of safety.
"""
import fcntl
import json
import os
import posixpath
import re
import secrets
import shlex
import shutil
import stat
import subprocess
import sys
import tarfile
import time
from contextlib import contextmanager
from pathlib import Path

_NOFOLLOW = getattr(os, 'O_NOFOLLOW', 0)


def _private_dir(path):
    Path(path).mkdir(parents=True, exist_ok=True, mode=0o700)


def _read_small(path, limit):
    """Read a regular file without following a final symlink."""
    fd = os.open(str(path), os.O_RDONLY | _NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise OSError('not a regular file')
        return stream.read(limit)


def _write_private(path, data):
    path = Path(path)
    _private_dir(path.parent)
    temp = path.with_name(path.name + '.tmp-' + secrets.token_hex(8))
    fd = os.open(str(temp), os.O_WRONLY | os.O_CREAT | os.O_EXCL | _NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
        os.replace(str(temp), str(path))
    finally:
        try:
            os.unlink(str(temp))
        except FileNotFoundError:
            pass


# --------------------------------------------------------------------------
# Redaction
_SECRET_NAME = (r'(?:pass(?:word|wd|phrase)?|pwd|secret|token|api[_-]?key|access[_-]?key|'
                r'private[_-]?key|client[_-]?secret|credentials?|auth[_-]?key|cookie|session[_-]?id)')
_VALUE = r'''(?:"(?:[^"\\\n]|\\.){0,4000}"|'[^'\n]{0,4000}'|[^\s'";&|<>]{1,4000})'''
_MASK = '[скрыто]'
_REDACTIONS = [
    (re.compile(r'-----BEGIN [A-Z ]{0,30}PRIVATE KEY-----.*?(?:-----END [A-Z ]{0,30}PRIVATE KEY-----|\Z)', re.S), _MASK),
    (re.compile(r'(?i)\b((?:authorization|proxy-authorization|x-api-key|cookie|set-cookie)\s*:\s*)[^\'"\n]{1,4000}'), r'\1' + _MASK),
    (re.compile(r'(?i)\b(bearer\s+)[A-Za-z0-9._~+/=-]{8,}'), r'\1' + _MASK),
    (re.compile(r'\b(?:sk-[A-Za-z0-9_-]{12,}|gh[pousr]_[A-Za-z0-9]{16,}|github_pat_[A-Za-z0-9_]{20,}|'
                r'xox[abprs]-[A-Za-z0-9-]{10,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{30,}|'
                r'eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{4,})'), _MASK),
    (re.compile(r'(\b[a-zA-Z][a-zA-Z0-9+.-]{1,20}://)[^/\s:@\'"]{0,200}:[^/\s@\'"]{1,500}@'), r'\1' + _MASK + '@'),
    # NAME=value, "name": "value", name: value, ?name=value
    (re.compile(r'(?i)([A-Za-z0-9_.-]{0,60}' + _SECRET_NAME + r'[A-Za-z0-9_-]{0,40}["\']?\s*[=:]\s*)' + _VALUE), r'\1' + _MASK),
    # --password value, --api-key=value
    (re.compile(r'(?i)(--[A-Za-z0-9-]{0,40}' + _SECRET_NAME + r'[A-Za-z0-9-]{0,40}[ \t=]+)' + _VALUE), r'\1' + _MASK),
    (re.compile(r'(\bsshpass\s+-p\s*)' + _VALUE), r'\1' + _MASK),
    (re.compile(r'(\bcurl\b[^\n;|&]{0,500}?\s(?:-u|--user)[ \t=]*)' + _VALUE), r'\1' + _MASK),
    (re.compile(r'(\bmysql(?:dump|admin)?\b[^\n;|&]{0,500}?\s-p)(?=\S)' + _VALUE), r'\1' + _MASK),
    (re.compile(r'((?:\becho|\bprintf)\s+)' + _VALUE + r'(?=\s*\|\s*sudo\s+(?:-\S+\s+){0,5}-\S*S)'), r'\1' + _MASK),
]


def redact(text):
    """Hide obvious secrets. Best effort: an unlabelled password stays visible."""
    for pattern, replacement in _REDACTIONS:
        text = pattern.sub(replacement, text)
    return text


def _redact_value(value, depth=0):
    if depth > 8:
        return '…'
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, dict):
        return {str(k): (_MASK if isinstance(v, str) and re.search(_SECRET_NAME, str(k), re.I)
                         else _redact_value(v, depth + 1)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_redact_value(v, depth + 1) for v in value]
    return value


# --------------------------------------------------------------------------
# Journal
JOURNAL_NAME = 'auto-journal.jsonl'
JOURNAL_MAX_BYTES = 1024 * 1024
_FIELD_LIMIT = 64 * 1024


@contextmanager
def _journal_lock(state):
    _private_dir(state)
    fd = os.open(str(Path(state) / (JOURNAL_NAME + '.lock')), os.O_WRONLY | os.O_CREAT | _NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def command_text(command):
    if isinstance(command, (list, tuple)):
        return ' '.join(shlex.quote(str(part)) for part in command)
    return command if isinstance(command, str) else ''


def _clip(text):
    return text if len(text) <= _FIELD_LIMIT else text[:_FIELD_LIMIT] + '…[обрезано %d]' % (len(text) - _FIELD_LIMIT)


def journal_append(state, params, host='', thread='', kind='', source='auto',
                   decision='accept', changes=None, max_bytes=JOURNAL_MAX_BYTES, now=None):
    """Record one approval (or run). Returns the stored entry; raises OSError on failure."""
    params = params if isinstance(params, dict) else {}
    item = params.get('item') or {}
    command = command_text(params.get('command') or item.get('command'))
    entry = {
        'time': round(time.time() if now is None else now, 3), 'host': str(host or ''),
        'thread': str(thread or params.get('threadId') or (params.get('thread') or {}).get('id') or ''),
        'kind': str(kind or ''), 'source': source, 'decision': decision,
        'command': _clip(redact(command)),
    }
    for key in ('cwd', 'reason', 'grantRoot'):
        if params.get(key):
            entry[key] = _clip(redact(str(params[key])))
    paths = [redact('%s %s' % (verb, path)) for verb, path in _changes(params, changes)]
    if paths:
        entry['files'] = paths[:200]
        if len(paths) > 200:
            entry['filesOmitted'] = len(paths) - 200
    for key in ('permissions', 'additionalPermissions'):
        if params.get(key):
            text = json.dumps(_redact_value(params[key]), ensure_ascii=False, default=str)
            entry[key] = _clip(text)
    line = (json.dumps(entry, ensure_ascii=False) + '\n').encode('utf-8', 'replace')
    path = Path(state) / JOURNAL_NAME
    with _journal_lock(state):
        try:
            size = os.lstat(str(path)).st_size
        except FileNotFoundError:
            size = 0
        if size and size + len(line) > max_bytes:
            os.replace(str(path), str(path) + '.1')  # one old generation is kept
        fd = os.open(str(path), os.O_WRONLY | os.O_APPEND | os.O_CREAT | _NOFOLLOW, 0o600)
        with os.fdopen(fd, 'ab') as stream:
            os.fchmod(stream.fileno(), 0o600)
            stream.write(line)
    return entry


def journal_read(state, limit=50):
    """Latest entries, newest first. Damaged lines are skipped."""
    found = []
    limit = max(0, limit)
    for name in (JOURNAL_NAME, JOURNAL_NAME + '.1'):
        if len(found) >= limit:
            break
        try:
            data = _read_small(Path(state) / name, 4 * JOURNAL_MAX_BYTES)
        except OSError:
            continue
        for line in reversed(data.split(b'\n')):
            if len(found) >= limit:
                break
            try:
                entry = json.loads(line.decode('utf-8'))
            except (ValueError, UnicodeError):
                continue
            if isinstance(entry, dict):
                found.append(entry)
    return found


# --------------------------------------------------------------------------
# Auto-approve expiry
FLAG_NAME = 'auto-approve'
MINUTES_NAME = 'auto-approve-minutes'
DEFAULT_MINUTES = 0  # 0: stays on until the box is unticked
FULL_NAME = 'auto-approve-full'
CHOSEN_NAME = 'auto-approve-chosen'  # present once the defaults or the owner have set the boxes
MAX_MINUTES = 24 * 60
_boot_cache = None


def boot_id():
    """Identifier that changes on every reboot; '' when it cannot be determined."""
    global _boot_cache
    if _boot_cache is None:
        value = ''
        try:
            value = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
        except OSError:
            if sys.platform == 'darwin':  # development machines only
                try:
                    out = subprocess.run(['/usr/sbin/sysctl', '-n', 'kern.bootsessionuuid'],
                                         capture_output=True, text=True, timeout=5)
                    value = out.stdout.strip()
                except (OSError, subprocess.SubprocessError):
                    pass
        _boot_cache = value
    return _boot_cache


def _uptime():
    # CLOCK_BOOTTIME keeps counting while the Deck sleeps; wall-clock changes do not affect it.
    clock = getattr(time, 'CLOCK_BOOTTIME', None)
    return time.clock_gettime(clock) if clock is not None else time.monotonic()


def auto_approve_minutes(state, minutes=None):
    if minutes is None:
        try:
            minutes = int(_read_small(Path(state) / MINUTES_NAME, 32).decode().strip())
        except (OSError, ValueError):
            minutes = DEFAULT_MINUTES
    return max(0, min(MAX_MINUTES, int(minutes)))


def enable_auto_approve(state, minutes=None, now=None, uptime=None, boot=None):
    """Tick the box (or restart its timer). The first line stays 'on' for old readers."""
    minutes = auto_approve_minutes(state, minutes)
    now = time.time() if now is None else now
    uptime = _uptime() if uptime is None else uptime
    if not (Path(state) / FLAG_NAME).exists():
        set_full_approve(state, False)  # a fresh tick starts with the ordinary mode
    data = {'v': 2, 'boot': boot_id() if boot is None else boot,
            'seconds': minutes * 60, 'created': now, 'uptime': uptime}
    _write_private(Path(state) / FLAG_NAME, ('on\n' + json.dumps(data) + '\n').encode())
    _remember_choice(state)
    return auto_approve_status(state, now=now, uptime=uptime, boot=boot)


def set_auto_approve_minutes(state, minutes):
    _write_private(Path(state) / MINUTES_NAME, str(auto_approve_minutes(state, int(minutes))).encode())


def full_approve(state):
    """The owner also waved through deleting and formatting."""
    return (Path(state) / FULL_NAME).exists()


def _drop(path):
    try:
        os.unlink(str(path))
    except FileNotFoundError:
        pass


def _remember_choice(state):
    if not (Path(state) / CHOSEN_NAME).exists():
        _write_private(Path(state) / CHOSEN_NAME, b'1\n')


def full_approve_explicit(state):
    """Ticked by the owner through the warning, not merely the factory default."""
    try:
        return _read_small(Path(state) / FULL_NAME, 32).decode('utf-8', 'replace').startswith('on')
    except OSError:
        return False


def full_approve_is_default(state):
    return full_approve(state) and not full_approve_explicit(state)


def set_full_approve(state, value, default=False):
    if value:
        _write_private(Path(state) / FULL_NAME, b'default\n' if default else b'on\n')
    else:
        _drop(Path(state) / FULL_NAME)
    _remember_choice(state)


def disable_auto_approve(state):
    _drop(Path(state) / FULL_NAME)
    _drop(Path(state) / FLAG_NAME)
    _remember_choice(state)


def apply_default_approval(state):
    """First start: both boxes are ticked, unless the owner has already decided. True if applied."""
    state = Path(state)
    if (state / CHOSEN_NAME).exists() or (state / 'read-only').exists():
        return False
    if (state / FLAG_NAME).exists():  # ticked in an earlier build: leave it as it was
        _remember_choice(state)
        return False
    enable_auto_approve(state)
    set_full_approve(state, True, default=True)
    return True


def auto_approve_status(state, now=None, uptime=None, boot=None):
    """{'enabled', 'remaining' (seconds), 'reason'}; an expired flag file is removed.

    reason: 'on', 'off', 'read-only', 'expired', 'reboot', 'legacy' (old "on" content with
    no start time: age unknown, so treated as expired), 'invalid', 'unknown-boot'.
    Removing the file keeps older code, which only tests existence, switched off too.
    """
    path = Path(state) / FLAG_NAME

    def off(reason, remove=True):
        if remove:
            try:
                disable_auto_approve(state)
            except OSError:
                pass
        return {'enabled': False, 'remaining': 0, 'reason': reason}

    try:
        raw = _read_small(path, 4096)
    except FileNotFoundError:
        return off('off', remove=False)
    except OSError:
        return off('invalid')
    lines = raw.decode('utf-8', 'replace').split('\n')
    if len(lines) < 2 or not lines[1].strip():
        return off('legacy' if lines[0].strip() == 'on' else 'invalid')
    try:
        data = json.loads(lines[1])
        seconds = float(data['seconds'])
        created, started = float(data['created']), float(data['uptime'])
        stored = data['boot']
        if lines[0] != 'on' or data['v'] != 2 or not 0 <= seconds <= MAX_MINUTES * 60:
            return off('invalid')
    except (ValueError, KeyError, TypeError):
        return off('invalid')
    if not seconds:  # no time limit: it survives reboots too
        if (Path(state) / 'read-only').exists():
            return {'enabled': False, 'remaining': 0, 'reason': 'read-only'}
        return {'enabled': True, 'remaining': None, 'reason': 'on'}
    current = boot_id() if boot is None else boot
    if not current or not stored:
        return off('unknown-boot')
    if stored != current:
        return off('reboot')
    now = time.time() if now is None else now
    uptime = _uptime() if uptime is None else uptime
    elapsed = max(uptime - started, now - created)
    if uptime < started or not elapsed < seconds:
        return off('expired')
    if (Path(state) / 'read-only').exists():
        return {'enabled': False, 'remaining': 0, 'reason': 'read-only'}
    return {'enabled': True, 'remaining': int(seconds - max(0, elapsed)), 'reason': 'on'}


# --------------------------------------------------------------------------
# Classifier of actions that stay manual
_R_DELETE = 'Рекурсивное удаление: подтвердите вручную.'
_R_SAVES = 'Удаление или изменение файлов игр или сохранений.'
_R_DISK = 'Форматирование, разметка или прямая запись на диск.'
_R_UNINSTALL = 'Удаление установленной игры или программы.'
_R_OPAQUE = 'Команду нельзя проверить заранее.'
_R_SYSTEM = 'Изменение защищённых системных файлов или настроек Deck AI.'
_R_ACCESS = 'Запрошен широкий доступ на запись.'
_R_NOPATHS = 'Неизвестно, какие файлы будут изменены.'

_DISK_COMMANDS = {'wipefs', 'fdisk', 'sfdisk', 'cfdisk', 'gdisk', 'sgdisk', 'cgdisk', 'parted',
                  'blkdiscard', 'cryptsetup', 'shred', 'badblocks', 'mkswap', 'mke2fs', 'sg_format',
                  'format', 'format.com', 'diskpart', 'pvcreate', 'vgremove', 'lvremove', 'zpool',
                  'steamos-format-device', 'steamos-format-sdcard', 'steamos-factory-reset-config'}
_SHELLS = {'sh', 'bash', 'zsh', 'dash', 'ksh', 'fish'}
_WRAPPERS = {'sudo', 'doas', 'pkexec', 'env', 'nice', 'nohup', 'timeout', 'ionice', 'setsid', 'stdbuf',
             'command', 'exec', 'builtin', 'time', 'chrt', 'taskset', 'flatpak-spawn', 'systemd-run',
             'systemd-inhibit', 'xargs', 'parallel', 'busybox', 'flock', 'su', 'runuser', 'watch'}
_KEYWORDS = {'if', 'then', 'else', 'elif', 'fi', 'do', 'done', 'while', 'until', '!', '{', '}', 'coproc'}
_DELETERS = {'rm', 'unlink', 'srm', 'trash', 'trash-put', 'gtrash'}
_INTERESTING = (_DISK_COMMANDS | _SHELLS | _DELETERS |
                {'dd', 'mv', 'cp', 'rsync', 'find', 'truncate', 'tee', 'ssh', 'eval', 'flatpak', 'pacman',
                 'git', 'gio', 'sed', 'perl', 'touch', 'chmod', 'chown', 'steam', 'steamcmd', 'nvme', 'hdparm', 'rmdir', 'ln'})
_SAVE_RE = re.compile(r'(?i)(?:^|/)(?:compatdata|userdata|steamapps|saves?|savegames?|savedata|saved games|'
                      r'my games)(?:/|$)|\.(?:sav|save|srm|sl2|savegame|mcr)$|appmanifest_')
_GAMES_RE = re.compile(r'(?i)(?:^|/)(?:games|emulation)(?:/|$)')
_CODE_DELETE_RE = re.compile(r'\b(?:rmtree|rmSync|rmdirSync|unlinkSync|remove_tree|removedirs|rm_rf|'
                             r'rm_r|os\.remove|os\.unlink|fs\.rm|fs\.unlink|send2trash)\b|\.unlink\s*\(|'
                             r'steam://uninstall')
_INTERPRETER_RE = re.compile(r'^(?:python[0-9.]*|node|nodejs|deno|perl|ruby|lua[0-9.]*)$')


class _Word(str):
    dynamic = False   # value depends on something we cannot evaluate
    glob = False


def _word(text, dynamic=False, glob=False):
    word = _Word(text)
    word.dynamic, word.glob = dynamic, glob
    return word


def _substitution(text, start):
    """Index just past the ')' closing a '$(' whose body starts at ``start``."""
    depth, i, quote = 1, start, ''
    while i < len(text):
        char = text[i]
        if char == '\\' and quote != "'":
            i += 2
            continue
        if quote:
            if char == quote:
                quote = ''
        elif char in '\'"':
            quote = char
        elif char == '(':
            depth += 1
        elif char == ')':
            depth -= 1
            if not depth:
                return i + 1
        i += 1
    raise ValueError('unterminated substitution')


def _parse(text, home):
    """Split shell text into (words, redirect_targets, after_pipe) plus nested substitutions."""
    segments, nested = [], []
    words, redirects = [], []
    piped = redirect = False
    chars, started, dynamic, glob, quote = [], False, False, False, ''
    i, length = 0, len(text)

    def end_word():
        nonlocal chars, started, dynamic, glob, redirect
        if started:
            (redirects if redirect else words).append(_word(''.join(chars), dynamic, glob))
            redirect = False
        chars, started, dynamic, glob = [], False, False, False

    def end_segment(pipe=False):
        nonlocal words, redirects, piped
        end_word()
        if words or redirects:
            segments.append((words, redirects, piped))
            words, redirects = [], []
        piped = pipe

    while i < length:
        char = text[i]
        if quote == "'":
            if char == "'":
                quote = ''
            else:
                chars.append(char)
            i += 1
        elif char == '\\':
            if i + 1 < length and text[i + 1] != '\n':
                chars.append(text[i + 1])
                started = True
            i += 2
        elif char == '`':
            end = text.find('`', i + 1)
            if end < 0:
                raise ValueError('unterminated backtick')
            nested.append(text[i + 1:end])
            started = dynamic = True
            i = end + 1
        elif char == '$':
            started = True
            match = re.match(r'\$(?:HOME(?![A-Za-z0-9_])|\{HOME\})', text[i:])
            if match:
                chars.append(home)
                i += match.end()
            elif text.startswith('$(', i):
                end = _substitution(text, i + 2)
                nested.append(text[i + 2:end - 1])
                dynamic = True
                i = end
            else:
                dynamic = True
                chars.append(char)
                i += 1
        elif quote == '"':
            if char == '"':
                quote = ''
            else:
                chars.append(char)
            i += 1
        elif char in '\'"':
            quote, started = char, True
            i += 1
        elif char in ' \t\r':
            end_word()
            i += 1
        elif char == '#' and not started:
            end = text.find('\n', i)
            i = length if end < 0 else end
        elif char in '<>' or text.startswith('&>', i):
            if started and ''.join(chars).isdigit():
                chars, started = [], False
            end_word()
            operator = re.match(r'&>>?|>>|>\||>&|<<<|<<-?|<>|<&|>|<', text[i:]).group()
            i += len(operator)
            if operator in ('>&', '<&') and re.match(r'[0-9-]', text[i:]):
                i += 1
            else:
                redirect = '>' in operator
        elif char in ';\n&|()':
            pipe = char == '|' and not text.startswith('||', i)
            end_segment(pipe)
            i += 2 if text[i:i + 2] in ('&&', '||', '|&', ';;') else 1
        else:
            if char == '~' and not started and (i + 1 == length or text[i + 1] in '/ \t\n;&|)'):
                chars.append(home)
            else:
                if char in '*?[':
                    glob = True
                elif char == '{' and re.match(r'\{[^\s{}]*(?:,|\.\.)[^\s{}]*\}', text[i:]):
                    dynamic = True
                elif char == '~' and not started:
                    dynamic = True
                chars.append(char)
            started = True
            i += 1
    if quote:
        raise ValueError('unterminated quote')
    end_segment()
    return segments, nested


class _Context:
    def __init__(self, home, protected):
        self.home = posixpath.normpath(str(home))
        # Always guard Deck AI's own code: it is the checker itself.
        own = os.path.dirname(os.path.abspath(__file__))
        self.protected = [posixpath.normpath(str(p)) for p in [*protected, own]]
        self.protected += [os.path.realpath(p) for p in self.protected if os.path.realpath(p) != p]

    def resolve(self, path, cwd):
        """Absolute normalised path, or None when it cannot be known."""
        path = str(path)
        if path == '~' or path.startswith('~/'):
            path = self.home + path[1:]
        if not posixpath.isabs(path):
            if not cwd:
                return None
            path = posixpath.join(cwd, path)
        return '/' + posixpath.normpath(path).lstrip('/')

    @staticmethod
    def under(path, root):
        return path == root or path.startswith(root.rstrip('/') + '/')

    def scratch(self, path):
        return any(path != root and self.under(path, root) for root in ('/tmp', '/var/tmp', '/private/tmp'))

    def save_data(self, path):
        """Saves and Steam's own data: even overwriting these asks."""
        roots = [self.home + suffix for suffix in
                 ('/.steam', '/.local/share/Steam', '/.var/app/com.valvesoftware.Steam',
                  '/.config/unity3d', '/.config/StardewValley')]
        return bool(_SAVE_RE.search(path)) or any(self.under(path, root) for root in roots)

    def game_data(self, path):
        """Also installed games and the SD card: removing these asks (installing there does not)."""
        return (self.save_data(path) or bool(_GAMES_RE.search(path))
                or self.under(path, '/run/media'))

    def system(self, path):
        # Follow symlinks too, so a link cannot smuggle a write into a protected place.
        real = os.path.realpath(path)
        if real != path and self._system(real):
            return True
        return self._system(path)

    def _system(self, path):
        if path.startswith('/dev/') and path not in ('/dev/null', '/dev/stdout', '/dev/stderr', '/dev/tty'):
            return True
        if re.search(r'(?:^|/)(?:auto-approve(?:-minutes|-full|-chosen)?|auto-journal\.jsonl[.\w]*|read-only|save-backups)(?:/|$)', path) \
                and re.search(r'/(?:deck-ai|deck-voice|codex-steamdeck)/', path):
            return True
        if any(self.under(path, root) for root in self.protected):
            return True
        return any(self.under(path, root) for root in
                   ('/etc', '/boot', '/usr', '/sys', '/proc', self.home + '/.ssh',
                    self.home + '/.claude', self.home + '/.codex'))

    def broad(self, path):
        """A whole home, card, or filesystem root (or something containing one)."""
        return (self.under(self.home, path) or any(self.under(root, path) for root in self.protected) or path in ('/', '/run', '/run/media', '/mnt', '/media', '/home', '/var')
                or bool(re.match(r'/run/media/[^/]+(?:/[^/]+)?$', path)) or self.game_data(path))


def _operands(args):
    """Non-option arguments, honouring '--'."""
    result, literal = [], False
    for arg in args:
        if literal or not arg.startswith('-') or arg == '-':
            result.append(arg)
        elif arg == '--':
            literal = True
    return result


def _short_flag(args, letters):
    return any(re.match(r'-[A-Za-z0-9]*[%s]' % letters, arg) for arg in args)


def _reads_stdin(args):
    """An interpreter at the end of a pipe that takes its program from the pipe."""
    operands = _operands(args)
    return not operands or operands[0] == '-' or '-s' in args


def _delete_risk(ctx, targets, cwd, recursive):
    for target in targets:
        if getattr(target, 'dynamic', False):
            return _R_DELETE if recursive else _R_OPAQUE
        path = ctx.resolve(target, cwd)
        if path is None:
            return _R_DELETE if recursive else _R_SAVES
        if ctx.system(path):
            return _R_SYSTEM
        if ctx.scratch(path):
            continue
        if recursive:
            return _R_DELETE
        if ctx.game_data(path) or (target.glob and (ctx.under(path, ctx.home) or ctx.broad(posixpath.dirname(path)))):
            return _R_SAVES
    return None


def _write_risk(ctx, target, cwd):
    """Overwriting a file through a redirect, tee, cp and friends."""
    path = ctx.resolve(target, cwd)
    if path is None:
        return _R_SAVES if _SAVE_RE.search(str(target)) else None
    if ctx.system(path):
        return _R_DISK if path.startswith('/dev/') else _R_SYSTEM
    if ctx.save_data(path) and not ctx.scratch(path):
        return _R_SAVES
    return None


def _check_command(ctx, words, cwd, piped, depth):
    words = list(words)
    while words and (words[0] in _KEYWORDS or re.match(r'[A-Za-z_][A-Za-z0-9_]*\+?=', words[0])):
        words.pop(0)
    if not words:
        return None
    if words[0].dynamic or words[0].glob:
        return _R_OPAQUE
    name = posixpath.basename(words[0])
    args = words[1:]
    if name in _WRAPPERS:
        for index, arg in enumerate(args):
            base = posixpath.basename(arg)
            if base in _INTERESTING or base.startswith('mkfs') or _INTERPRETER_RE.match(base):
                # xargs/parallel supply more targets that we never see.
                if name in ('xargs', 'parallel') and base in _DELETERS | {'mv', 'shred', 'truncate'}:
                    return _R_DELETE
                return _check_command(ctx, args[index:], cwd, piped, depth)
        # "su -c '...'", "flock x -c '...'", "watch 'rm ...'"
        for arg in args:
            if ' ' in arg:
                reason = _check_text(ctx, arg, cwd, depth + 1)
                if reason:
                    return reason
        return None
    if name in _SHELLS:
        for index, arg in enumerate(args):
            if re.match(r'-[A-Za-z]*c[A-Za-z]*$', arg):
                script = _operands(args[index + 1:])
                if not script or (script[0].dynamic and str(script[0]).startswith('$')):
                    return _R_OPAQUE
                return _check_text(ctx, script[0], cwd, depth + 1)
        return _R_OPAQUE if piped and _reads_stdin(args) else None
    if _INTERPRETER_RE.match(name):
        if any(re.search(r'\brm\s+-|\bmkfs|of=/dev/|\bwipefs\b', a) for a in args):
            return _R_OPAQUE
        return _R_OPAQUE if piped and _reads_stdin(args) else None
    if name in ('eval', 'source', '.'):
        if name == 'eval':
            if any(a.dynamic for a in args):
                return _R_OPAQUE
            return _check_text(ctx, ' '.join(args), cwd, depth + 1)
        return None
    if name == 'ssh':
        rest = _operands(args)[1:]
        if not rest:
            return None
        start = args.index(rest[0])
        return _check_text(ctx, ' '.join(args[start:]), None, depth + 1)
    if name.startswith('mkfs') or name in _DISK_COMMANDS:
        return _R_DISK
    if name == 'dd':
        for arg in args:
            if arg.startswith('of='):
                target = _word(arg[3:], arg.dynamic)
                return _R_DISK if target.dynamic else _write_risk(ctx, target, cwd)
        return None
    if (name == 'nvme' and {'format', 'sanitize'} & set(args)) or \
            (name == 'hdparm' and any('erase' in a or 'sanitize' in a for a in args)):
        return _R_DISK
    if name == 'diskutil' and any(re.match(r'(?i)erase|partition|reformat|zero|secureerase', a) for a in args):
        return _R_DISK
    if name == 'steamos-readonly' and 'disable' in args:
        return _R_SYSTEM
    if name in ('sed', 'perl') and any(a == '--in-place' or re.match(r'-[A-Za-z0-9]*i', a) for a in args):
        operands = _operands(args)
        if not any(a.startswith(('-e', '-f', '--expression', '--file')) for a in args):
            operands = operands[1:]  # the first one is the script
        for target in operands:
            reason = _write_risk(ctx, target, cwd)
            if reason:
                return reason
        return None
    if name in _DELETERS:
        recursive = _short_flag(args, 'rR') or '--recursive' in args or name.startswith(('trash', 'gtrash'))
        targets = _operands(args)
        if any(a.dynamic and a.startswith('$') for a in args):
            return _R_DELETE
        return _delete_risk(ctx, targets, cwd, recursive)
    if name == 'gio' and args and args[0] in ('trash', 'remove'):
        return _delete_risk(ctx, _operands(args[1:]), cwd, True)
    if name == 'rmdir':
        return _delete_risk(ctx, _operands(args), cwd, False)
    if name == 'find':
        acts = '-delete' in args or any(
            a in ('-exec', '-execdir', '-ok', '-okdir') and i + 1 < len(args)
            and posixpath.basename(args[i + 1]) in _DELETERS | _SHELLS | {'mv', 'shred', 'truncate', 'dd'}
            for i, a in enumerate(args))
        if not acts:
            return None
        roots = []
        for arg in args:
            if arg in ('-H', '-L', '-P'):
                continue
            if arg.startswith(('-', '(', '!')):
                break
            roots.append(arg)
        return _delete_risk(ctx, roots or [_word('.')], cwd, True)
    if name == 'mv':
        operands = _operands(args)
        if len(operands) > 1 and not any(a.startswith(('-t', '--target-directory')) for a in args):
            destination = operands.pop()
            if destination.dynamic:
                return _R_SAVES
            if destination == '/dev/null':
                return _R_SAVES
            reason = _write_risk(ctx, destination, cwd)
            if reason:
                return reason
        for target in operands:
            path = ctx.resolve(target, cwd)
            if target.dynamic or path is None:
                return _R_SAVES
            if ctx.system(path):
                return _R_SYSTEM
            if path == '/dev/null' or (not ctx.scratch(path) and ctx.broad(path)):
                return _R_SAVES
        return None
    if name in ('cp', 'ln', 'install', 'rsync'):
        operands = _operands(args)
        if name == 'rsync' and any(a.startswith(('--delete', '--remove-source-files')) or a == '--del' for a in args):
            return _delete_risk(ctx, operands, cwd, True)
        return _write_risk(ctx, operands[-1], cwd) if len(operands) > 1 else None
    if name in ('tee', 'truncate', 'touch'):
        for target in _operands(args):
            if name == 'truncate' and re.fullmatch(r'[+<>/%-]?[0-9]+[KMGTkmgt]?i?B?', target):
                continue
            reason = _write_risk(ctx, target, cwd)
            if reason:
                return reason
        return None
    if name in ('chmod', 'chown', 'chgrp') and (_short_flag(args, 'R') or '--recursive' in args):
        for target in _operands(args)[1:]:
            path = ctx.resolve(target, cwd)
            if path is None or target.dynamic or (not ctx.scratch(path) and (ctx.broad(path) or ctx.system(path))):
                return _R_SYSTEM
        return None
    if name == 'git' and 'clean' in args and _short_flag(args, 'fdxX'):
        return _R_DELETE
    if name == 'flatpak' and {'uninstall', 'remove'} & set(args):
        return _R_UNINSTALL
    if name in ('pacman', 'yay', 'paru') and any(re.match(r'-[A-Za-z]*R', a) or a == '--remove' for a in args):
        return _R_UNINSTALL
    if name in ('apt', 'apt-get', 'dnf', 'legendary', 'heroic', 'nile', 'gogdl') and \
            {'remove', 'purge', 'uninstall'} & set(args):
        return _R_UNINSTALL
    if name in ('steam', 'steamcmd', 'steamcmd.sh') and any('uninstall' in a for a in args):
        return _R_UNINSTALL
    return None


def _check_text(ctx, text, cwd, depth):
    if depth > 6 or len(text) > 100_000:
        return _R_OPAQUE
    try:
        segments, nested = _parse(text, ctx.home)
    except ValueError:
        return _R_OPAQUE
    for inner in nested:
        reason = _check_text(ctx, inner, cwd, depth + 1)
        if reason:
            return reason
    for words, redirects, piped in segments:
        for target in redirects:
            reason = _write_risk(ctx, target, cwd)
            if reason:
                return reason
        if words and words[0] in ('cd', 'pushd'):
            operands = _operands(words[1:])
            if not operands:
                cwd = ctx.home
            else:
                cwd = None if operands[0].dynamic or operands[0].glob or operands[0] == '-' \
                    else ctx.resolve(operands[0], cwd)
            continue
        reason = _check_command(ctx, words, cwd, piped, depth)
        if reason:
            return reason
    return None


def _changes(params, extra=None):
    """[(verb, path)] from a request, its item, or changes remembered from item/started."""
    item = params.get('item') or {}
    changes = extra if extra is not None else (params.get('changes') or item.get('changes')
                                               or params.get('fileChanges') or [])
    if isinstance(changes, dict):  # legacy {path: {type: ...}} shape
        changes = [dict(v if isinstance(v, dict) else {}, path=k) for k, v in changes.items()]
    result = []
    for change in changes if isinstance(changes, (list, tuple)) else []:
        if not isinstance(change, dict):
            result.append(('update', ''))
            continue
        kind = change.get('kind', change.get('type', 'update'))
        moved = change.get('movePath') or change.get('move_path')
        if isinstance(kind, dict):
            moved = moved or kind.get('movePath') or kind.get('move_path')
            kind = kind.get('type', 'update')
        verb = str(kind).lower()
        if moved:
            result.append(('delete', str(change.get('path') or '')))
            result.append(('add', str(moved)))
        else:
            result.append((verb, str(change.get('path') or '')))
    return result


def _permission_risk(ctx, value, cwd, depth=0):
    """Walk any permission profile shape looking for broad write access."""
    if depth > 8:
        return _R_ACCESS
    if isinstance(value, dict):
        if value.get('access') in ('read', 'none', 'deny'):
            return None
        if value.get('type') == 'special' or value.get('kind') in ('root', 'home'):
            special = value.get('value', value)
            kind = special.get('kind') if isinstance(special, dict) else special
            if kind not in ('tmpdir', 'slash_tmp', 'project_roots', 'current_working_directory', 'minimal'):
                return _R_ACCESS
        for key, inner in value.items():
            if key not in ('read', 'access', 'type'):
                reason = _permission_risk(ctx, inner, cwd, depth + 1)
                if reason:
                    return reason
    elif isinstance(value, (list, tuple)):
        for inner in value:
            reason = _permission_risk(ctx, inner, cwd, depth + 1)
            if reason:
                return reason
    elif isinstance(value, str) and ('/' in value or value.startswith('~')):
        path = ctx.resolve(value, cwd)
        if path is None or (not ctx.scratch(path) and (ctx.broad(path) or ctx.system(path))):
            return _R_ACCESS
    return None


def manual_reason(params, method='', changes=None, home=None, protected=()):
    """Why this approval must be answered by a person, or None if auto-accept is acceptable.

    ``params``: the Codex approval request params; ``method``: the request method;
    ``changes``: file changes remembered from the item/started notification (file change
    requests usually carry only an itemId); ``protected``: extra paths, e.g. the state dir.
    Any internal error also returns a reason.
    """
    try:
        if not isinstance(params, dict):
            return _R_OPAQUE
        ctx = _Context(home or Path.home(), protected)
        cwd = str(params.get('cwd') or (params.get('item') or {}).get('cwd') or '') or None
        command = params.get('command') or (params.get('item') or {}).get('command')
        text = ''
        if isinstance(command, str):
            text = command
            reason = _check_text(ctx, command, cwd, 0)
        elif isinstance(command, (list, tuple)):
            text = ' '.join(str(part) for part in command)
            reason = _check_command(ctx, [_word(str(part)) for part in command], cwd, False, 0)
        else:
            reason = _R_OPAQUE if command else None
        if reason:
            return reason
        if text:
            if _CODE_DELETE_RE.search(text):
                return _R_DELETE
            if re.search(r'maintenance\.py["\']?\s+delete\b', text):
                return _R_SAVES
            if re.search(r'device_memory\.py["\']?\s+(?:clear|remove)\b', text):
                return _R_SYSTEM
            if re.search(r'auto-approve|auto-journal|save-backups|set_full_approve|enable_auto_approve|auto_approve_options|'
                         r'\bimport\s+safety\b|disableAllHooks|\.claude/settings', text):
                return _R_SYSTEM
        files = _changes(params, changes)
        if 'fileChange' in method and not any(path for _, path in files):
            return _R_NOPATHS
        for verb, target in files:
            path = ctx.resolve(target, cwd) if target else None
            if path is None:
                return _R_NOPATHS
            if ctx.system(path):
                return _R_SYSTEM
            risky = ctx.game_data if verb == 'delete' else ctx.save_data
            if risky(path) and not ctx.scratch(path):
                return _R_SAVES
        if sum(verb == 'delete' for verb, _ in files) > 20:
            return _R_DELETE
        if params.get('grantRoot'):
            reason = _permission_risk(ctx, str(params['grantRoot']), cwd)
            if reason:
                return reason
        for key in ('permissions', 'additionalPermissions'):
            if params.get(key):
                reason = _permission_risk(ctx, params[key], cwd)
                if reason:
                    return reason
        if not command and not files and not params.get('permissions') and 'permissions' not in method:
            return _R_OPAQUE  # e.g. a network-only or future request with nothing to inspect
        return None
    except Exception:
        return _R_OPAQUE


# --------------------------------------------------------------------------
# Save-game backup
BACKUP_DIR = 'save-backups'
BACKUP_MAX_BYTES = 512 * 1024 * 1024
BACKUP_KEEP = 5
_MAX_FILES = 50_000
_MAX_DEPTH = 40
_ID_RE = re.compile(r'[0-9]{8}-[0-9]{6}-[0-9a-f]{8}')


class BackupError(RuntimeError):
    pass


class BackupTooLarge(BackupError):
    pass


def _appid(value):
    if isinstance(value, str) and value.isdigit():
        value = int(value)
    if type(value) is not int or not 0 < value <= 0xffffffff:
        raise ValueError('Некорректный AppID.')
    return str(value)


def steam_libraries(home):
    """Steam root plus libraries listed in libraryfolders.vdf (real paths)."""
    found = []
    for relative in ('.local/share/Steam', '.steam/steam', '.var/app/com.valvesoftware.Steam/.local/share/Steam'):
        root = Path(home) / relative
        if not root.is_dir():
            continue
        candidates = [str(root)]
        try:
            text = _read_small(root / 'steamapps/libraryfolders.vdf', 256 * 1024).decode('utf-8', 'replace')
            candidates += [p.replace('\\\\', '\\') for p in re.findall(r'"path"\s+"((?:[^"\\]|\\.)*)"', text)]
        except OSError:
            pass
        for candidate in candidates:
            if os.path.isabs(candidate) and os.path.isdir(candidate):
                real = os.path.realpath(candidate)
                if real not in found:
                    found.append(real)
    return found


def _open_dir(base, parts, create=False):
    """Open base/parts as a directory fd, refusing symlinks below ``base``."""
    fd = os.open(base, os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in parts:
            if part in ('', '.', '..') or '/' in part:
                raise BackupError('Недопустимый путь.')
            if create:
                try:
                    os.mkdir(part, 0o700, dir_fd=fd)
                except FileExistsError:
                    pass
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | _NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
    except BaseException:
        os.close(fd)
        raise
    return fd


def save_locations(appid, home=None):
    """[(base, relative)] directories that may hold saves of this game, and skipped ones."""
    appid = _appid(appid)
    home = os.path.realpath(str(home or Path.home()))
    found, skipped = [], []

    def consider(base, relative):
        try:
            os.close(_open_dir(base, relative.split('/')))
        except FileNotFoundError:
            return
        except OSError:  # a symlink or not a directory
            skipped.append(os.path.join(base, relative))
            return
        if (base, relative) not in found:
            found.append((base, relative))

    for library in steam_libraries(home):
        consider(library, 'steamapps/compatdata/%s/pfx/drive_c/users' % appid)
        try:
            users = os.listdir(os.path.join(library, 'userdata'))
        except OSError:
            users = []
        for user in sorted(users):
            if user.isdigit():
                consider(library, 'userdata/%s/%s' % (user, appid))
    return found, skipped


def _walk(fd, prefix, skipped, depth=0):
    """Yield (relative_name, parent_fd, name, stat) without ever following links."""
    for name in sorted(os.listdir(fd)):
        relative = prefix + name
        try:
            info = os.stat(name, dir_fd=fd, follow_symlinks=False)
        except FileNotFoundError:
            continue
        if stat.S_ISREG(info.st_mode):
            yield relative, fd, name, info
        elif stat.S_ISDIR(info.st_mode):
            if relative.endswith(('/AppData/Local/Temp', '/Microsoft/Windows/INetCache')):
                continue  # Proton scratch data, never saves
            if depth >= _MAX_DEPTH:
                raise BackupError('Слишком глубокая структура папок сохранений.')
            yield relative, fd, name, info
            child = os.open(name, os.O_RDONLY | os.O_DIRECTORY | _NOFOLLOW, dir_fd=fd)
            try:
                for item in _walk(child, relative + '/', skipped, depth + 1):
                    yield item
            finally:
                os.close(child)
        else:
            skipped.append(relative)


def snapshot_saves(state, appid, home=None, label='', extra_paths=(), max_bytes=BACKUP_MAX_BYTES,
                   keep=BACKUP_KEEP, _protect=()):
    """Archive a game's saves. Returns the backup record, or None if nothing was found.

    ``extra_paths``: more directories below ``home`` (native Linux saves are not guessed).
    Raises BackupTooLarge/BackupError/OSError; no partial archive is left behind.
    Close the game first: files being written may be captured half-done.
    """
    appid = _appid(appid)
    home = os.path.realpath(str(home or Path.home()))
    roots, skipped = save_locations(appid, home)
    for extra in extra_paths:
        relative = os.path.relpath(os.path.abspath(os.path.expanduser(str(extra))), home)
        if relative == '.' or relative.split('/')[0] == '..':
            raise ValueError('Дополнительная папка должна быть внутри домашней папки.')
        try:
            os.close(_open_dir(home, relative.split('/')))
            roots.append((home, relative))
        except OSError:
            skipped.append(str(extra))
    if not roots:
        return None
    folder = Path(state) / BACKUP_DIR / appid
    _private_dir(folder)
    created = time.time()
    ident = time.strftime('%Y%m%d-%H%M%S', time.gmtime(created)) + '-' + secrets.token_hex(4)
    temp = folder / (ident + '.part')
    total = count = 0
    try:
        fd = os.open(str(temp), os.O_WRONLY | os.O_CREAT | os.O_EXCL | _NOFOLLOW, 0o600)
        with os.fdopen(fd, 'wb') as raw, tarfile.open(fileobj=raw, mode='w:gz', compresslevel=3,
                                                      format=tarfile.PAX_FORMAT) as archive:
            for index, (base, relative) in enumerate(roots):
                root_fd = _open_dir(base, relative.split('/'))
                try:
                    for name, parent, leaf, info in _walk(root_fd, '', skipped):
                        count += 1
                        if count > _MAX_FILES:
                            raise BackupTooLarge('Слишком много файлов сохранений.')
                        member = tarfile.TarInfo('r%d/%s' % (index, name))
                        member.mtime = int(info.st_mtime)
                        if stat.S_ISDIR(info.st_mode):
                            member.type, member.mode = tarfile.DIRTYPE, 0o700
                            archive.addfile(member)
                            continue
                        file_fd = os.open(leaf, os.O_RDONLY | _NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
                        with os.fdopen(file_fd, 'rb') as stream:
                            actual = os.fstat(stream.fileno())
                            if not stat.S_ISREG(actual.st_mode):
                                skipped.append(name)
                                continue
                            total += actual.st_size
                            if total > max_bytes:
                                raise BackupTooLarge('Сохранения больше лимита резервной копии (%d МБ).'
                                                     % (max_bytes // 1048576))
                            member.size, member.mode = actual.st_size, actual.st_mode & 0o777
                            archive.addfile(member, stream)
                finally:
                    os.close(root_fd)
        record = {'id': ident, 'appid': int(appid), 'created': created, 'label': str(label)[:200],
                  'bytes': total, 'entries': count, 'roots': [list(root) for root in roots],
                  'skipped': skipped[:100], 'skippedCount': len(skipped)}
        os.replace(str(temp), str(folder / (ident + '.tar.gz')))
        _write_private(folder / (ident + '.json'), json.dumps(record, ensure_ascii=False).encode())
    finally:
        try:
            os.unlink(str(temp))
        except FileNotFoundError:
            pass
    # Keep the newest few, never the one a restore is working with.
    # Copies taken before a restore rotate on their own, so they never push out real backups.
    # Automatic copies rotate on their own too: they never push out ones the owner made.
    def family(value):
        value = str(value or '')
        return 'rollback' if value == 'before-restore' else 'auto' if value.startswith('auto:') else 'owner'
    same = [old for old in list_backups(state, appid) if family(old.get('label')) == family(label)]
    for old in same[2 if family(label) == 'rollback' else max(1, keep):]:
        if old['id'] not in _protect and old['id'] != ident:
            for suffix in ('.json', '.tar.gz'):
                try:
                    os.unlink(str(folder / (old['id'] + suffix)))
                except FileNotFoundError:
                    pass
    return record


def list_backups(state, appid=None):
    """Backup records, newest first."""
    base = Path(state) / BACKUP_DIR
    if appid is not None:
        folders = [base / _appid(appid)]
    else:
        folders = [p for p in base.glob('*') if p.name.isdigit()]
    records = []
    for folder in folders:
        for path in folder.glob('*.json'):
            try:
                record = json.loads(_read_small(path, 1024 * 1024).decode())
                if _ID_RE.fullmatch(record['id']) and (folder / (record['id'] + '.tar.gz')).is_file():
                    record['created'] = float(record['created'])
                    records.append(record)
            except (OSError, ValueError, KeyError, TypeError):
                continue
    return sorted(records, key=lambda r: r['created'], reverse=True)


def restore_saves(state, appid, backup_id, home=None, max_bytes=BACKUP_MAX_BYTES):
    """Write a backup's files back. Current saves are snapshotted first.

    Files created after the backup are left in place. Symlinked directories are never
    traversed; a symlink where a file belongs is replaced, not followed.
    """
    appid = _appid(appid)
    home = os.path.realpath(str(home or Path.home()))
    if not _ID_RE.fullmatch(str(backup_id)):
        raise ValueError('Некорректный идентификатор копии.')
    record = next((r for r in list_backups(state, appid) if r['id'] == backup_id), None)
    if record is None:
        raise BackupError('Резервная копия не найдена.')
    libraries = steam_libraries(home)
    roots = []
    for base, relative in record['roots']:
        steam_root = base in libraries and re.fullmatch(
            r'steamapps/compatdata/%s/pfx/drive_c/users|userdata/[0-9]+/%s' % (appid, appid), relative)
        home_root = base == home and not any(p in ('', '.', '..') for p in relative.split('/'))
        if not (steam_root or home_root):
            raise BackupError('Папка из копии сейчас недоступна (карта памяти извлечена?): ' + str(base))
        roots.append((base, relative.split('/')))
    safety_copy = snapshot_saves(state, appid, home, label='before-restore',
                                 extra_paths=[os.path.join(home, r) for b, r in record['roots']
                                              if b == home and not r.startswith(('steamapps/', 'userdata/'))],
                                 max_bytes=max_bytes, _protect=(backup_id,))
    restored = total = 0
    archive_path = Path(state) / BACKUP_DIR / appid / (backup_id + '.tar.gz')
    fd = os.open(str(archive_path), os.O_RDONLY | _NOFOLLOW)
    with os.fdopen(fd, 'rb') as raw, tarfile.open(fileobj=raw, mode='r|gz') as archive:
        for member in archive:
            parts = member.name.rstrip('/').split('/')
            match = re.fullmatch(r'r([0-9]{1,4})', parts[0])
            if not match or int(match[1]) >= len(roots) or len(parts) < 2 or \
                    any(p in ('', '.', '..') for p in parts) or not (member.isreg() or member.isdir()):
                raise BackupError('Архив повреждён или изменён.')
            total += member.size
            if total > max_bytes:
                raise BackupTooLarge('Архив больше допустимого размера.')
            base, relative = roots[int(match[1])]
            inside = parts[1:] if member.isdir() else parts[1:-1]
            parent = _open_dir(base, relative + inside, create=True)
            try:
                if member.isdir():
                    continue
                temp = '.deck-ai-restore-' + secrets.token_hex(8)
                out = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | _NOFOLLOW, 0o600, dir_fd=parent)
                try:
                    with os.fdopen(out, 'wb') as target:
                        shutil.copyfileobj(archive.extractfile(member), target, 1024 * 1024)
                        os.fchmod(target.fileno(), (member.mode & 0o777) | 0o600)
                    os.utime(temp, (member.mtime, member.mtime), dir_fd=parent, follow_symlinks=False)
                    os.replace(temp, parts[-1], src_dir_fd=parent, dst_dir_fd=parent)
                    restored += 1
                finally:
                    try:
                        os.unlink(temp, dir_fd=parent)
                    except FileNotFoundError:
                        pass
            finally:
                os.close(parent)
    return {'restored': restored, 'safetyBackup': safety_copy and safety_copy['id']}
