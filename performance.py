#!/usr/bin/env python3
"""Per-game performance profiles, MangoHud measurements and battery estimate.

    performance.py profiles
    performance.py apply APPID --profile battery|balance|smooth|baseline [--fps N] [--manual]
    performance.py undo APPID [--manual]
    performance.py status [APPID]
    performance.py logs APPID [--profile NAME]
    performance.py analyze PATH... [--frame-generation on|off|unknown]
    performance.py compare --before PATH --after PATH
    performance.py battery [--samples N]
    performance.py export FILE
    performance.py import FILE [--map OLD_APPID:NEW_APPID]

A profile changes only what the deck user can change: one MangoHud config file
per game and that game's Steam launch options. TDP, GPU clock and screen
refresh rate are never set here; `manual_steps` says how to set them by hand.
"""
import argparse
import contextlib
import csv
import json
import math
import os
import re
import shlex
import shutil
import sys
import tempfile
import time
from pathlib import Path

try:
    import fcntl
except ImportError:  # not available off Linux/macOS
    fcntl = None

FORMAT = 'deck-ai-performance-profiles'
VERSION = 1
MAX_IMPORT = 256_000
MAX_LOG = 100_000_000

PROFILES = {
    'battery': {'title': 'Батарея', 'fps_limit': 30, 'fps_limit_method': 'early', 'hud': True},
    'balance': {'title': 'Баланс', 'fps_limit': 40, 'fps_limit_method': 'early', 'hud': True},
    'smooth': {'title': 'Плавность', 'fps_limit': 60, 'fps_limit_method': 'early', 'hud': True},
    'baseline': {'title': 'Замер без ограничения', 'fps_limit': 0, 'fps_limit_method': 'late', 'hud': True},
}
SETTING_KEYS = ('fps_limit', 'fps_limit_method', 'hud')

_QAM = 'Нажмите кнопку «···», откройте «Производительность» и включите профиль для этой игры. '
MANUAL_STEPS = {
    'battery': [_QAM + 'Deck AI не меняет эти параметры:',
                'Частота экрана: 60 Гц (на OLED можно 60 Гц вместо 90 Гц).',
                'Ограничение TDP: начните с 8–10 Вт и поднимите, если игра не держит 30 FPS.'],
    'balance': [_QAM + 'Deck AI не меняет эти параметры:',
                'Частота экрана: 40 Гц на LCD или 80 Гц на OLED, иначе 40 FPS идут неравномерно.',
                'Ограничение TDP: начните с 11–12 Вт.'],
    'smooth': [_QAM + 'Deck AI не меняет эти параметры:',
               'Частота экрана: 60 Гц (на OLED для 90 FPS выберите 90 Гц и задайте --fps 90).',
               'Ограничение TDP: выключите или поставьте максимум.'],
    'baseline': ['Для замера «до» ничего не меняйте в меню «···».'],
}


def _home(home=None):
    return Path(home) if home else Path.home()


def config_dir(home=None):
    return _home(home) / '.config/deck-ai/performance'


def log_dir(appid, profile=None, home=None):
    folder = _home(home) / '.local/share/deck-ai/performance/logs' / str(_appid(appid))
    return folder / _profile(profile) if profile else folder


def config_path(appid, home=None):
    return config_dir(home) / (str(_appid(appid)) + '.conf')


# --- validation -----------------------------------------------------------

def _appid(value):
    if isinstance(value, str) and re.fullmatch(r'[0-9]{1,10}', value):
        value = int(value)
    if type(value) is not int or not 0 < value < 2 ** 32:
        raise ValueError('Invalid Steam application id.')
    return value


def _profile(value):
    if not isinstance(value, str) or value not in PROFILES:
        raise ValueError('Unknown profile. Use one of: ' + ', '.join(PROFILES))
    return value


def validate_settings(value):
    """Return a clean copy of profile settings; reject anything unexpected."""
    if not isinstance(value, dict) or set(value) != set(SETTING_KEYS):
        raise ValueError('Profile settings must contain exactly: ' + ', '.join(SETTING_KEYS))
    fps = value['fps_limit']
    if type(fps) is not int or not (fps == 0 or 15 <= fps <= 240):
        raise ValueError('fps_limit must be 0 (no limit) or a whole number from 15 to 240.')
    method = value['fps_limit_method']
    if not isinstance(method, str) or method not in ('early', 'late'):
        raise ValueError('fps_limit_method must be "early" or "late".')
    if type(value['hud']) is not bool:
        raise ValueError('hud must be true or false.')
    return {key: value[key] for key in SETTING_KEYS}


def _title(value):
    if not isinstance(value, str) or len(value) > 120 or not (value == '' or value.isprintable()):
        raise ValueError('Invalid game title.')
    return value


# --- files ----------------------------------------------------------------

def _write(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=str(path.parent), prefix='.tmp-')
    try:
        with os.fdopen(handle, 'w', encoding='utf-8') as stream:
            stream.write(text)
        os.replace(temporary, str(path))
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _load_store(home):
    path = config_dir(home) / 'store.json'
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        return {'games': {}}
    except ValueError:
        raise RuntimeError('The profile store is damaged: ' + str(path))
    if not isinstance(data, dict) or not isinstance(data.get('games'), dict):
        raise RuntimeError('The profile store is damaged: ' + str(path))
    return data


def _save_store(home, data):
    _write(config_dir(home) / 'store.json', json.dumps(data, ensure_ascii=False, indent=2))


@contextlib.contextmanager
def _locked(home):
    folder = config_dir(home)
    folder.mkdir(parents=True, exist_ok=True)
    with open(str(folder / 'lock'), 'w') as stream:
        if fcntl:
            fcntl.flock(stream, fcntl.LOCK_EX)
        yield


def _game(store, appid):
    return store['games'].setdefault(str(appid), {'title': '', 'profiles': {}, 'applied': None})


# --- profiles -------------------------------------------------------------

def mangohud_config(appid, profile, settings, home=None, autostart=60, duration=120):
    settings = validate_settings(settings)
    folder = str(log_dir(appid, profile, home))
    if '#' in folder or '\n' in folder:
        raise ValueError('MangoHud cannot use a log folder whose path contains "#".')
    if type(autostart) is not int or type(duration) is not int or not 0 <= autostart <= 3600 or not 0 <= duration <= 3600:
        raise ValueError('Log delay and duration must be 0 to 3600 seconds.')
    lines = ['# Written by Deck AI; "performance.py undo" removes it.',
             'fps_limit=%d' % settings['fps_limit'],
             'fps_limit_method=' + settings['fps_limit_method'],
             'fps', 'frametime', 'frame_timing', 'cpu_power', 'gpu_power', 'battery',
             'output_folder=' + folder,
             'log_interval=0']  # one row per frame, needed for a true 1% low
    if autostart:
        lines.append('autostart_log=%d' % autostart)
    if duration:
        lines.append('log_duration=%d' % duration)
    if not settings['hud']:
        lines.append('no_display')
    return '\n'.join(lines) + '\n'


def build_launch_options(current, conf):
    """Add our MangoHud config to existing launch options without losing them."""
    if not isinstance(current, str) or any(c in current for c in '\r\n\0'):
        raise ValueError('Unexpected launch options.')
    assignment = 'MANGOHUD_CONFIGFILE=' + shlex.quote(str(conf))
    if assignment in current:
        return current
    for pattern, problem in (
            (r'\bMANGOHUD_CONFIG(FILE)?=', 'they already choose a MangoHud configuration'),
            (r'\bDISABLE_MANGOHUD=', 'they disable MangoHud'),
            (r'\bgamescope\b', 'they start a nested gamescope, where the MangoHud wrapper is not supported')):
        if re.search(pattern, current):
            raise ValueError('Launch options were left unchanged: ' + problem + '.')
    if current.count('%command%') > 1:
        raise ValueError('Launch options contain %command% twice; change them by hand.')
    if '%command%' in current:
        before, after = current.split('%command%')
    else:
        before, after = '', (' ' + current.strip() if current.strip() else '')
    if re.search(r'[;&|`]|\$\(', before):
        raise ValueError('Launch options contain shell commands before %command%; change them by hand.')
    wrapped = re.search(r'(^|\s)([^\s=]*/)?mangohud(\s|$)', before)
    words = [assignment, before.strip(), '' if wrapped else 'mangohud', '%command%']
    return ' '.join(word for word in words if word) + after


class Steam:
    """Read and write one game's launch options through Steam's own interface."""
    READ_JS = '''(async()=>{
 const id=PAYLOAD.appid,overview=appStore.GetAppOverviewByAppID(id);
 if(!overview)throw Error('Unknown game');
 const shortcut=overview.app_type===1073741824;
 let registration,timer;
 try{
  return await new Promise((resolve,reject)=>{
   timer=setTimeout(()=>reject(Error('Steam did not report the game properties')),5000);
   registration=SteamClient.Apps.RegisterForAppDetails(id,d=>{
    const options=d&&(shortcut?d.strShortcutLaunchOptions:d.strLaunchOptions);
    if(d&&d.unAppID===id&&typeof options==='string')resolve({options,shortcut,title:String(overview.display_name||'')});
   });
  });
 }finally{clearTimeout(timer);registration&&registration.unregister();}
})()'''
    WRITE_JS = '''(()=>{
 const p=PAYLOAD;
 SteamClient.Apps[p.shortcut?'SetShortcutLaunchOptions':'SetAppLaunchOptions'](p.appid,p.options);
 return true;
})()'''

    def __init__(self, adapter=None, sleep=time.sleep):
        self._adapter, self.sleep = adapter, sleep

    def _evaluate(self, script, payload):
        if self._adapter is None:
            from steam_tools import _adapter
            self._adapter = _adapter()
        return self._adapter.evaluate(script.replace('PAYLOAD', json.dumps(payload)), timeout=30)

    def read(self, appid):
        result = self._evaluate(self.READ_JS, {'appid': _appid(appid)})
        if not isinstance(result, dict) or not isinstance(result.get('options'), str):
            raise RuntimeError('Steam did not report the launch options.')
        return result

    def write(self, appid, expected, options, shortcut):
        if self.read(appid)['options'] != expected:
            raise RuntimeError('Launch options changed in the meantime; nothing was written.')
        self._evaluate(self.WRITE_JS, {'appid': _appid(appid), 'options': options, 'shortcut': bool(shortcut)})
        for _ in range(5):
            self.sleep(.4)
            if self.read(appid)['options'] == options:
                return
        raise RuntimeError('Steam did not confirm the new launch options.')


def apply_profile(appid, profile, fps=None, home=None, steam=None, current=None,
                  autostart=60, duration=120, which=shutil.which):
    """Apply a profile. With `current` set, Steam is not contacted (manual mode)."""
    appid, profile = _appid(appid), _profile(profile)
    manual = current is not None
    with _locked(home):
        store = _load_store(home)
        before_store = json.loads(json.dumps(store))
        game = _game(store, appid)
        settings = game['profiles'].get(profile) or {key: PROFILES[profile][key] for key in SETTING_KEYS}
        settings = dict(settings)
        if fps is not None:
            settings['fps_limit'] = fps
        settings = validate_settings(settings)
        conf = config_path(appid, home)
        text = mangohud_config(appid, profile, settings, home, autostart, duration)
        shortcut, title = False, game.get('title', '')
        if not manual:
            steam = steam or Steam()
            details = steam.read(appid)
            current, shortcut = details['options'], bool(details['shortcut'])
            title = ''.join(c for c in str(details.get('title', '')) if c.isprintable())[:120]
        options = build_launch_options(current, conf)

        previous_text = conf.read_text(encoding='utf-8') if conf.is_file() else None
        record = game.get('applied')
        # Keep the true original across profile switches.
        if not record or str(conf) not in current:
            record = {'previous_options': current,
                      'previous_config': record['previous_config'] if record else previous_text}
        record.update(options=options, profile=profile, settings=settings, shortcut=shortcut, manual=manual)
        game['applied'], game['title'] = record, title
        if fps is not None:
            game['profiles'][profile] = settings
        log_dir(appid, profile, home).mkdir(parents=True, exist_ok=True)
        _write(conf, text)
        _save_store(home, store)  # journal first, so a crash can still be undone
        if not manual and options != current:
            try:
                steam.write(appid, current, options, shortcut)
            except Exception:
                try:
                    unchanged = steam.read(appid)['options'] == current
                except Exception:
                    unchanged = False
                if unchanged:
                    if previous_text is None:
                        conf.unlink()
                    else:
                        _write(conf, previous_text)
                    _save_store(home, before_store)
                raise
    warnings = []
    if not which('mangohud'):
        warnings.append('MangoHud не найден в PATH: до его установки игра с этими параметрами может не запуститься.')
    if not settings['hud']:
        warnings.append('Запись замеров при скрытом HUD не проверена.')
    return {'appid': appid, 'profile': profile, 'title': PROFILES[profile]['title'], 'settings': settings,
            'config': str(conf), 'launch_options': options, 'previous_launch_options': record['previous_options'],
            'launch_options_written': not manual, 'logs': str(log_dir(appid, profile, home)),
            'manual_steps': (['Вставьте launch_options в «Свойства» игры → «Параметры запуска».'] if manual else [])
            + MANUAL_STEPS[profile] + ['Изменения подействуют при следующем запуске игры.'],
            'warnings': warnings}


def undo(appid, home=None, steam=None, manual=False):
    """Restore the launch options and MangoHud file from before the first apply."""
    appid = _appid(appid)
    with _locked(home):
        store = _load_store(home)
        game = store['games'].get(str(appid))
        record = game and game.get('applied')
        if not record:
            raise ValueError('Nothing to undo for this game.')
        conf = config_path(appid, home)
        previous = record['previous_options']
        written = False
        if not (manual or record.get('manual')):
            steam = steam or Steam()
            details = steam.read(appid)
            current = details['options']
            if current == record['options']:
                if current != previous:
                    steam.write(appid, current, previous, details['shortcut'])
                    written = True
            elif current != previous and str(conf) in current:
                raise RuntimeError('Launch options were edited after Deck AI changed them. Restore by hand to: '
                                   + (previous or '(empty)') + ' and run undo again.')
        if record['previous_config'] is None:
            if conf.is_file():
                conf.unlink()
        else:
            _write(conf, record['previous_config'])
        game['applied'] = None
        _save_store(home, store)
    by_hand = manual or record.get('manual')
    return {'appid': appid, 'restored_launch_options': previous, 'launch_options_written': written,
            'manual_steps': ['Верните в «Параметры запуска» значение restored_launch_options.'] if by_hand else []}


def status(appid=None, home=None):
    games = _load_store(home)['games']
    if appid is not None:
        key = str(_appid(appid))
        games = {key: games[key]} if key in games else {}
    return {'games': games}


# --- measurements ---------------------------------------------------------

def find_logs(path):
    path = Path(path)
    if path.is_file():
        return [path]
    if not path.is_dir():
        raise ValueError('Log not found: ' + str(path))
    found = [p for p in path.rglob('*.csv') if not p.name.endswith('_summary.csv') and p.is_file()]
    return sorted(found, key=lambda p: (p.stat().st_mtime, p.name))


def _number(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _median(values):
    ordered = sorted(values)
    return ordered[len(ordered) // 2]


def parse_log(path):
    """Read a MangoHud CSV log: {'system': {...}, 'frames': [...], 'per_frame': bool}."""
    path = Path(path)
    if path.stat().st_size > MAX_LOG:
        raise ValueError('Log file is too large: ' + path.name)
    with open(str(path), newline='', encoding='utf-8', errors='replace') as stream:
        try:
            rows = list(csv.reader(line.replace('\0', '') for line in stream))
        except csv.Error:
            raise ValueError('Not a readable CSV file: ' + path.name)
    header = next((i for i, row in enumerate(rows[:20]) if 'fps' in row and 'frametime' in row), None)
    if header is None:
        raise ValueError('Not a MangoHud log (no fps/frametime columns): ' + path.name)
    system = {}
    for i in range(header - 1):
        if rows[i][:1] == ['os']:
            system = dict(zip(rows[i], rows[i + 1]))
    names = [name.strip() for name in rows[header]]
    frames = []
    for row in rows[header + 1:]:
        if len(row) < len(names) - 1:  # a game killed mid-write leaves a cut line
            continue
        frame = {name: _number(value) for name, value in zip(names, row)}
        if (frame.get('frametime') or 0) > 0:
            frames.append(frame)
    if not frames:
        raise ValueError('The log has no frames: ' + path.name)
    # Old releases wrote microseconds, current ones milliseconds.
    scale = [f['frametime'] * f['fps'] for f in frames if (f.get('fps') or 0) > 0]
    if scale and _median(scale) > 100_000:
        for frame in frames:
            frame['frametime'] /= 1000
    # "elapsed" is in nanoseconds; one row per frame means its step is the frame time.
    steps = [(b['elapsed'] - a['elapsed']) / 1e6 for a, b in zip(frames, frames[1:])
             if a.get('elapsed') is not None and b.get('elapsed') is not None]
    per_frame = bool(steps) and _median(steps) <= 1.5 * _median([f['frametime'] for f in frames])
    return {'system': system, 'frames': frames, 'per_frame': per_frame}


def _mean(values):
    values = [v for v in values if v is not None]
    return sum(values) / len(values) if values else None


def _round(value, digits=2):
    return None if value is None else round(value, digits)


def analyze(paths, frame_generation='unknown'):
    """Statistics over one or more logs.

    MangoHud logs do not mark generated frames, so real and generated FPS are
    reported only when the caller knows frame generation was off.
    """
    if frame_generation not in ('on', 'off', 'unknown'):
        raise ValueError('frame_generation must be on, off or unknown.')
    files = [Path(p) for p in ([paths] if isinstance(paths, (str, Path)) else paths)]
    if not files:
        raise ValueError('No logs to analyze.')
    logs = [parse_log(p) for p in files]
    frames = [f for log in logs for f in log['frames']]
    per_frame = all(log['per_frame'] for log in logs)
    times = sorted((f['frametime'] for f in frames), reverse=True)
    frametime = sum(times) / len(times)
    slowest = times[:max(1, math.ceil(len(times) * 0.01))]
    average = 1000 / frametime if per_frame else (_mean(f.get('fps') for f in frames) or 1000 / frametime)
    power = {}
    for column in ('battery_power', 'cpu_power', 'gpu_power'):
        values = [f[column] for f in frames if (f.get(column) or 0) > 0]
        power[column + '_w'] = _round(_mean(values))
    notes = []
    if not per_frame:
        notes.append('The log holds periodic samples, not every frame: the 1% low is only approximate.')
    if len(frames) < 1000:
        notes.append('Short log: the 1% low rests on very few frames.')
    off = frame_generation == 'off'
    generation = {
        'state': frame_generation, 'distinguishable': off,
        'real_fps': _round(average) if off else None,
        'generated_fps': 0 if off else None,
        'note': 'Frame generation was declared off, so every logged frame is real.' if off else
        'The MangoHud log does not mark generated frames. logged_fps may be real frames only or include '
        'generated ones (it depends on where the frame generator sits); they cannot be separated.'}
    return {'files': [str(p) for p in files], 'frames': len(frames), 'per_frame': per_frame,
            'logged_fps': _round(average), 'low_1_percent_fps': _round(1000 / _mean(slowest)),
            'frametime_ms': _round(frametime),
            'frametime_99th_ms': _round(slowest[-1]), 'power': power,
            'frame_generation': generation, 'system': logs[0]['system'], 'notes': notes}


def _latest(path):
    found = find_logs(path)
    if not found:
        raise ValueError('No MangoHud logs in ' + str(path))
    return found[-1]


def compare(before, after, before_generation='unknown', after_generation='unknown'):
    """Compare two logs; a folder means its newest log."""
    a = analyze(_latest(before), before_generation)
    b = analyze(_latest(after), after_generation)
    pairs = {name: (a[name], b[name]) for name in ('logged_fps', 'low_1_percent_fps', 'frametime_ms')}
    pairs.update({name: (a['power'][name], b['power'][name]) for name in a['power']})
    change = {}
    for name, (old, new) in pairs.items():
        if old is not None and new is not None:
            change[name] = {'before': old, 'after': new, 'delta': round(new - old, 2),
                            'percent': round((new - old) / old * 100, 1) if old else None}
    warnings = ['Compare the same scene and the same length of play; this cannot be checked from the logs.']
    if before_generation != after_generation or 'unknown' in (before_generation, after_generation):
        warnings.append('Frame generation differs or is unknown, so logged FPS may not be comparable.')
    if a['per_frame'] != b['per_frame']:
        warnings.append('The logs were recorded with different intervals; 1% lows are not comparable.')
    if a['system'] and b['system'] and a['system'].get('gpu') != b['system'].get('gpu'):
        warnings.append('The logs come from different graphics hardware.')
    return {'before': a, 'after': b, 'change': change, 'warnings': warnings}


# --- battery --------------------------------------------------------------

def _read(path):
    try:
        return path.read_text().strip()
    except (OSError, UnicodeError):
        return None


def _battery_once(folder):
    def value(name):
        return _number(_read(folder / name))

    volts = value('voltage_now')
    volts = volts / 1e6 if volts else None

    def energy(name):  # watt-hours
        direct = value('energy_' + name)
        if direct is not None:
            return direct / 1e6
        charge = value('charge_' + name)
        return charge / 1e6 * volts if charge is not None and volts else None

    watts = value('power_now')
    if watts is not None:
        watts = abs(watts) / 1e6
    else:
        current = value('current_now')
        watts = abs(current) / 1e6 * volts if current is not None and volts else None
    return {'status': _read(folder / 'status') or 'Unknown', 'percent': value('capacity'),
            'now': energy('now'), 'full': energy('full'), 'watts': watts}


def battery(sys_root='/sys/class/power_supply', samples=1, interval=2.0, sleep=time.sleep):
    """Time left at the present draw, from the kernel's battery readings."""
    samples = max(1, min(int(samples), 60))
    root = Path(sys_root)
    folder = next((p for p in sorted(root.glob('*'))
                   if _read(p / 'type') == 'Battery' and _read(p / 'scope') != 'Device'), None)
    if folder is None:
        return {'available': False, 'reason': 'No system battery was found.'}
    readings = []
    for index in range(samples):
        if index:
            sleep(interval)
        readings.append(_battery_once(folder))
    last = readings[-1]
    watts = _mean(r['watts'] for r in readings if r['status'] == last['status'])
    remaining = None
    if watts and watts > 0.5 and last['now'] is not None:
        if last['status'] == 'Discharging':
            remaining = last['now'] / watts
        elif last['status'] == 'Charging' and last['full'] is not None:
            remaining = max(0, last['full'] - last['now']) / watts
    return {'available': True, 'status': last['status'], 'percent': last['percent'],
            'power_w': _round(watts), 'energy_wh': _round(last['now']),
            'minutes_left': round(remaining * 60) if remaining is not None and last['status'] == 'Discharging' else None,
            'minutes_to_full': round(remaining * 60) if remaining is not None and last['status'] == 'Charging' else None,
            'note': 'An estimate from the current draw; it changes with the game, brightness and Wi-Fi.'}


# --- sharing --------------------------------------------------------------

def export_profiles(path, home=None):
    """Write saved and applied profile settings (never launch options or paths)."""
    entries = []
    for appid, game in sorted(_load_store(home)['games'].items(), key=lambda item: int(item[0])):
        profiles = dict(game.get('profiles') or {})
        if game.get('applied'):
            profiles[game['applied']['profile']] = game['applied']['settings']
        for profile, settings in sorted(profiles.items()):
            entries.append({'appid': _appid(appid), 'game': _title(game.get('title', '')),
                            'profile': _profile(profile), 'settings': validate_settings(settings)})
    _write(path, json.dumps({'format': FORMAT, 'version': VERSION, 'profiles': entries},
                            ensure_ascii=False, indent=2) + '\n')
    return {'file': str(path), 'profiles': len(entries)}


def _unique_keys(pairs):
    keys = [key for key, _ in pairs]
    if len(set(keys)) != len(keys):
        raise ValueError('Duplicate key in the profile file.')
    return dict(pairs)


def read_import(path):
    """Parse and strictly validate a shared file. Raises before anything changes."""
    path = Path(path)
    if not path.is_file():
        raise ValueError('File not found: ' + str(path))
    with open(str(path), 'rb') as stream:
        raw = stream.read(MAX_IMPORT + 1)
    if len(raw) > MAX_IMPORT:
        raise ValueError('The profile file is too large.')
    try:
        data = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique_keys)
    except RecursionError:
        raise ValueError('The profile file is nested too deeply.')
    if not isinstance(data, dict) or set(data) != {'format', 'version', 'profiles'}:
        raise ValueError('Not a Deck AI profile file.')
    if data['format'] != FORMAT or type(data['version']) is not int or data['version'] != VERSION:
        raise ValueError('Unsupported profile file format or version.')
    if not isinstance(data['profiles'], list) or len(data['profiles']) > 500:
        raise ValueError('Invalid profile list.')
    entries, seen = [], set()
    for item in data['profiles']:
        if not isinstance(item, dict) or set(item) != {'appid', 'game', 'profile', 'settings'} or type(item['appid']) is not int:
            raise ValueError('Invalid profile entry.')
        entry = {'appid': _appid(item['appid']), 'game': _title(item['game']),
                 'profile': _profile(item['profile']), 'settings': validate_settings(item['settings'])}
        key = (entry['appid'], entry['profile'])
        if key in seen:
            raise ValueError('The same profile appears twice.')
        seen.add(key)
        entries.append(entry)
    return entries


def import_profiles(path, home=None, mapping=None):
    """Save shared settings. Nothing is applied until the user runs `apply`.

    Non-Steam shortcuts have different ids on every Deck: `mapping` renames them.
    """
    entries = read_import(path)
    mapping = {_appid(old): _appid(new) for old, new in (mapping or {}).items()}
    for entry in entries:
        entry['appid'] = mapping.get(entry['appid'], entry['appid'])
    if len({(e['appid'], e['profile']) for e in entries}) != len(entries):
        raise ValueError('The mapping merges two different profiles.')
    with _locked(home):
        store = _load_store(home)
        for entry in entries:
            game = _game(store, entry['appid'])
            game['title'] = game.get('title') or entry['game']
            game['profiles'][entry['profile']] = entry['settings']
        _save_store(home, store)
    return {'imported': entries, 'applied': False}


# --- command line ---------------------------------------------------------

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('profiles')
    command = sub.add_parser('apply')
    command.add_argument('appid')
    command.add_argument('--profile', required=True, choices=list(PROFILES))
    command.add_argument('--fps', type=int)
    command.add_argument('--log-delay', type=int, default=60)
    command.add_argument('--log-duration', type=int, default=120)
    command.add_argument('--manual', action='store_true', help='do not contact Steam')
    command.add_argument('--current', help='current launch options (required with --manual)')
    command = sub.add_parser('undo')
    command.add_argument('appid')
    command.add_argument('--manual', action='store_true')
    sub.add_parser('status').add_argument('appid', nargs='?')
    command = sub.add_parser('logs')
    command.add_argument('appid')
    command.add_argument('--profile', choices=list(PROFILES))
    command = sub.add_parser('analyze')
    command.add_argument('path', nargs='+')
    command.add_argument('--frame-generation', choices=('on', 'off', 'unknown'), default='unknown')
    command = sub.add_parser('compare')
    command.add_argument('--before', required=True)
    command.add_argument('--after', required=True)
    for side in ('before', 'after'):
        command.add_argument('--%s-frame-generation' % side, choices=('on', 'off', 'unknown'), default='unknown')
    sub.add_parser('battery').add_argument('--samples', type=int, default=1)
    sub.add_parser('export').add_argument('file')
    command = sub.add_parser('import')
    command.add_argument('file')
    command.add_argument('--map', action='append', default=[], metavar='OLD:NEW')
    argv = list(sys.argv[1:] if argv is None else argv)
    if '--current' in argv[:-1]:  # launch options often start with a dash
        at = argv.index('--current')
        argv[at:at + 2] = ['--current=' + argv[at + 1]]
    args = parser.parse_args(argv)
    try:
        name = args.command
        if name == 'profiles':
            result = {key: dict(value, manual_steps=MANUAL_STEPS[key]) for key, value in PROFILES.items()}
        elif name == 'apply':
            if args.manual and args.current is None:
                raise ValueError('--manual needs --current with the present launch options ("" if empty).')
            try:
                import games
                saved = games.backup_saves(args.appid, reason='auto: performance profile')
            except Exception as error:
                saved = {'saved': False, 'message': 'Копия сохранений не сделана: ' + str(error)[:200]}
            result = apply_profile(args.appid, args.profile, args.fps,
                                   current=args.current if args.manual else None,
                                   autostart=args.log_delay, duration=args.log_duration)
            result = {**result, 'save_backup': saved}
        elif name == 'undo':
            result = undo(args.appid, manual=args.manual)
        elif name == 'status':
            result = status(args.appid)
        elif name == 'logs':
            folder = log_dir(args.appid, args.profile)
            result = {'folder': str(folder), 'logs': [str(p) for p in find_logs(folder)] if folder.is_dir() else []}
        elif name == 'analyze':
            files = []
            for path in args.path:
                files += find_logs(path)
            result = analyze(files, args.frame_generation)
        elif name == 'compare':
            result = compare(args.before, args.after, args.before_frame_generation, args.after_frame_generation)
        elif name == 'battery':
            result = battery(samples=args.samples)
        elif name == 'export':
            result = export_profiles(args.file)
        else:
            result = import_profiles(args.file, mapping=dict(item.split(':', 1) for item in args.map))
    except Exception as error:
        print(json.dumps({'error': str(error)}, ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
