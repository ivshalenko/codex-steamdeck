"""Voice input extras: game names, voice commands, noise filter, word error rate.

Standard library only, no model loads. Everything here prefers leaving the
dictation unchanged over guessing.
"""
import re
import subprocess
from pathlib import Path

# ---------------------------------------------------------------- Steam library

_NOT_GAMES = re.compile(r'^(?:proton\b|steam linux runtime|steamworks|steamvr\b|steam controller)|redistributable|dedicated server', re.I)


def _read(path, limit=8_000_000):
    try:
        with Path(path).open('rb') as handle:
            return handle.read(limit)
    except OSError:
        return b''


def _acf_value(text, key):
    match = re.search(r'"%s"\s+"((?:\\.|[^"\\])*)"' % re.escape(key), text, re.I)
    return re.sub(r'\\(.)', r'\1', match.group(1)) if match else ''


def game_titles(home=None, limit=500):
    """Installed Steam games and non-Steam shortcuts, most recently played first."""
    home = Path(home) if home else Path.home()
    roots = [home/'.local/share/Steam', home/'.steam/steam']
    libraries = list(roots)
    for root in roots:
        listing = _read(root/'steamapps/libraryfolders.vdf').decode('utf-8', 'replace')
        libraries += [Path(p.replace('\\\\', '\\')) for p in re.findall(r'"path"\s+"([^"]+)"', listing)]
    found, seen = [], set()
    for library in libraries:
        try:
            key = (library/'steamapps').resolve()
            if key in seen:
                continue
            seen.add(key)
            manifests = list((library/'steamapps').glob('appmanifest_*.acf'))
        except OSError:
            continue
        for manifest in manifests:
            text = _read(manifest, 200_000).decode('utf-8', 'replace')
            played = _acf_value(text, 'LastPlayed')
            found.append((int(played) if played.isdecimal() else 0, _acf_value(text, 'name')))
    for root in roots:
        for shortcuts in root.glob('userdata/*/config/shortcuts.vdf'):
            # Binary VDF: string fields are \x01 key \0 value \0.
            for raw in re.findall(rb'\x01appname\x00([^\x00]{1,200})\x00', _read(shortcuts), re.I):
                found.append((0, raw.decode('utf-8', 'replace')))
    titles = {}
    for _played, name in sorted(found, key=lambda item: (-item[0], item[1].lower())):
        name = re.sub(r'\s+', ' ', re.sub('[™®©]', '', name)).strip()
        if name and name.lower() != 'deck ai' and not _NOT_GAMES.search(name):
            titles.setdefault(name.lower(), name)
    return list(titles.values())[:limit]


def whisper_prompt(titles, base='', limit=600):
    """initial_prompt for Whisper: the existing prompt followed by whole game names."""
    text = base.strip()
    for title in titles:
        for alias in _aliases(title)[:1]:
            if alias.lower() in text.lower():
                continue
            candidate = (text.rstrip('.') + ', ' + alias if text else alias)
            # A name that does not fit is skipped; a shorter later one may still fit.
            if len(candidate) + 1 <= limit:
                text = candidate
    return text if not text or text.endswith('.') else text + '.'


# ------------------------------------------------------------------ Game names

_EDITION = re.compile(r'\s*[-:(]?\s*\b(?:(?:definitive|complete|deluxe|enhanced|ultimate|anniversary|special|gold|legendary)\s+edition|'
                      r'game of the year(?: edition)?|goty(?: edition)?|remastered|director\'?s cut)\b\)?\s*$', re.I)
_ROMAN = {'ii': '2', 'iii': '3', 'iv': '4', 'v': '5', 'vi': '6', 'vii': '7', 'viii': '8', 'ix': '9'}
_NUMBERS = {'два': '2', 'две': '2', 'три': '3', 'четыре': '4', 'пять': '5', 'шесть': '6', 'семь': '7', 'восемь': '8', 'девять': '9',
            'two': '2', 'three': '3', 'four': '4', 'five': '5', 'six': '6', 'seven': '7', 'eight': '8', 'nine': '9'}
# Ordinary words that are also game titles or sound like one.
_ORDINARY = frozenset('''
портал контроль сталкер инсайд транзистор бастион легенда призрак аватар империя симулятор фермер механик спектр фрагмент
горизонт вектор сигнал сектор матрица алгоритм паладин пиксель инферно квантум фактория колония станция миссия оператор
характер формат проект сервер монитор ремонт турист доктор директор капитан пилот рейтинг маркер фильтр
'''.split())
_COMMON_EN = frozenset('''
a an the and or of to in on at for it is be i you we they my your this that two one three takes take time day way out up
no not all new old man war life game control inside portal prey rust doom dead space among us before after over into
'''.split())
_SHORT_RU = frozenset('а и в во на не но ну с со к ко у о об я ты он мы вы по за из от до же бы ли то это'.split())
_TRANSLIT = dict(zip('абвгдежзийклмнопрстуфхцчшщъыьэюя',
                     ['a', 'b', 'v', 'g', 'd', 'e', 'zh', 'z', 'i', 'i', 'k', 'l', 'm', 'n', 'o', 'p', 'r', 's', 't', 'u', 'f',
                      'h', 'ts', 'ch', 'sh', 'sh', '', 'i', '', 'e', 'u', 'a']))
_TRANSLIT['ё'] = 'o'
_ENGLISH = [(r'igh', 'ai'), (r'^kn', 'n'), (r'^wr', 'r'), (r'ph', 'f'), (r'ck', 'k'), (r'qu', 'kv'), (r'x', 'ks'),
            (r'cy', 'sai'), (r'c(?=[ei])', 's'), (r'c(?!h)', 'k'), (r'th', 't'), (r'wh', 'w'), (r'ee|ea', 'i'), (r'oo', 'u'),
            (r'ew', 'u'), (r'ow', 'ou'), (r'ey$', 'i'), (r'a([bdfgklmnprstvz])e(?=s?$)', r'ei\1'),
            (r'i([bdfgklmnprstvz])e(?=s?$)', r'ai\1'), (r'(?<=[bdfgklmnprstvz]{2})e$', ''), (r'(?<=o[bdfgklmnprstvz])e$', ''),
            (r'y', 'i'), (r'w', 'v')]


def _key(word):
    """Rough pronunciation key shared by English spelling and Russian spelling of it."""
    word = word.lower()
    if re.search('[а-яё]', word):
        word = ''.join(_TRANSLIT.get(char, char) for char in word).replace('dzh', 'j')
    else:
        for pattern, replacement in _ENGLISH:
            word = re.sub(pattern, replacement, word)
    word = re.sub(r'[^a-z0-9]', '', word)
    word = word.replace('tch', 'ch').replace('au', 'av')
    # Russian speech devoices: "сабнафтика" is "сабнавтика".
    word = word.replace('f', 'v')
    word = re.sub(r'^ui', 'vi', word)
    return re.sub(r'([a-z])\1+', r'\1', word)


def _skeleton(key):
    return re.sub(r'([a-z])\1+', r'\1', re.sub(r'[aeiou]', '', key))


def _distance(a, b):
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        last, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            last, row[j] = row[j], min(row[j] + 1, row[j-1] + 1, last + (x != y))
    return row[-1]


def _aliases(title):
    """Ways a title is said: full (without edition), before and after a subtitle, without 'The'."""
    full = re.sub(r'\s+', ' ', re.sub('[™®©]', '', title)).strip()
    previous = None
    while previous != full:
        previous, full = full, _EDITION.sub('', full).strip()
    parts = [p.strip() for p in re.split(r':\s+|\s+[-–—]\s+', full) if p.strip()]
    names = [full]
    if len(parts) > 1:
        names.append(parts[0])
        tail = parts[-1]
        words = tail.lower().split()
        if (len(words) == 1 and len(tail) >= 7) or (len(words) > 1 and not all(w in _COMMON_EN for w in words)):
            names.append(tail)
    names += [name[4:] for name in names if name.lower().startswith('the ') and len(name.split()) > 2]
    return list(dict.fromkeys(name for name in names if name))


def _spoken_words(alias):
    words = re.findall(r'[^\W_]+', re.sub(r"['’.]", '', alias))
    return [_ROMAN.get(word.lower(), word) for word in words]


def _index(titles):
    index = {}
    for title in titles:
        for alias in _aliases(title):
            words = _spoken_words(alias)
            if not words or re.search('[а-яё]', alias, re.I):
                continue
            key = ''.join(_key(word) for word in words)
            if len(key) >= 4:
                index.setdefault(_skeleton(key), []).append((key, alias, words))
    return index


def _cyrillic_cost(window, entry):
    key, _alias, words = entry
    names = [w for w in words if not w.isdecimal()]
    spoken = [w for w in window if not (w.isdecimal() or w in _NUMBERS)]
    digits = [w for w in words if w.isdecimal()]
    said = [_NUMBERS.get(w, w) for w in window if w.isdecimal() or w in _NUMBERS]
    if digits != said or not spoken:
        return None
    if len(spoken) == 1 and spoken[0] in _ORDINARY and not (said and window[-1].isdecimal()):
        return None
    if len(window) > len(words) and any(w in _SHORT_RU for w in window):
        return None
    heard = ''.join(_key(_NUMBERS.get(w, w)) for w in window)
    if _skeleton(heard) != _skeleton(key):
        return None
    cost = _distance(heard, key)
    size = len(key)
    if len(names) == 1:
        budget = 0 if size < 6 else 1 if size < 9 else 2
        # The last vowel carries Russian inflection: "портала" is not "Portal".
        if len(spoken) == 1 and (heard[-1] in 'aeiou' or key[-1] in 'aeiou') and heard[-1] != key[-1]:
            return None
        if size < 5:
            return None
    else:
        budget = 0 if size < 6 else 1 if size < 10 else 3
    return cost if cost <= budget else None


def _latin_match(window, entry):
    """English dictation: only fix a split compound or the capitals of a distinctive title."""
    _key_, _alias, words = entry
    target = [w.lower() for w in words]
    heard = [_NUMBERS.get(w, w) for w in window]
    if heard == target:
        return len(target) > 1 and not all(w in _COMMON_EN or w.isdecimal() for w in target)
    return (len(target) == 1 and len(target[0]) >= 8 and len(heard) == 2 and ''.join(heard) == target[0]
            and not any(w in _COMMON_EN for w in heard))


def correct_game_names(text, titles):
    """Write game names heard in Russian or English dictation the way Steam spells them."""
    index = _index(titles)
    tokens = list(re.finditer(r'[^\W_]+', text))
    if not index or not tokens:
        return text
    longest = max(len(entry[2]) for entries in index.values() for entry in entries) + 1
    lower = [t.group().lower() for t in tokens]
    matches = []
    for start in range(len(tokens)):
        for end in range(start + 1, min(start + longest, len(tokens)) + 1):
            if end - start > 1 and not re.fullmatch(r'[ \t\-]+', text[tokens[end-2].end():tokens[end-1].start()]):
                break
            window = lower[start:end]
            cyrillic = any(re.search('[а-я]', w.replace('ё', 'е')) for w in window)
            key = ''.join(_key(_NUMBERS.get(w, w)) for w in window)
            for entry in index.get(_skeleton(key), ()):
                if abs(len(window) - len(entry[2])) > 1:
                    continue
                if cyrillic:
                    cost = _cyrillic_cost(window, entry)
                else:
                    cost = 0 if _latin_match(window, entry) else None
                if cost is not None:
                    matches.append((cost, abs(len(window) - len(entry[2])), -(end - start), start, end, entry[1]))
    taken, chosen = set(), []
    # A longer exact title wins over a shorter one inside it, then the closest match.
    for match in sorted(matches, key=lambda m: (m[0] > 1, m[2], m[0], m[1], m[3])):
        start, end = match[3], match[4]
        inside = [m for m in matches if start <= m[3] and m[4] <= end and m[0] < match[0] and m[4]-m[3] == end-start-1]
        if inside and end - start > len(_spoken_words(match[5])):
            continue
        if not taken.intersection(range(start, end)):
            taken.update(range(start, end))
            chosen.append((tokens[start].start(), tokens[end-1].end(), match[5]))
    for begin, finish, alias in sorted(chosen, reverse=True):
        text = text[:begin] + alias + text[finish:]
    return text


# -------------------------------------------------------------- Voice commands

_COMMANDS = {
    'send': ('отправь', 'отправить', 'отправляй', 'send', 'send it', 'send message'),
    'clear': ('сотри', 'стереть', 'clear', 'erase', 'clear it', 'erase it'),
    'repeat': ('повтори', 'repeat', 'repeat it'),
}
# "... потом отправь" or "не отправь" is part of the message, not a command.
_KEEP_BEFORE = frozenset('не и а но или потом затем чтобы мне ему ей им нам это его ее их please not and then to'.split())


def voice_command(text):
    """'send', 'clear' or 'repeat' when the whole dictation is that command, else None."""
    said = ' '.join(re.findall(r'\w+', text.lower().replace('ё', 'е')))
    for command, phrases in _COMMANDS.items():
        if said in phrases:
            return command
    return None


def split_send(text):
    """Strip a closing "отправь"; returns (message, send_requested).

    English "send" counts only after punctuation ("Looks good. Send") or as
    "send message", because sentences often end with that word.
    """
    match = re.search(r'(?<![\w-])(отправь|send message|send it|send)[\s.!?…]*$', text, re.I)
    if not match:
        return text, False
    before = text[:match.start()].rstrip()
    words = re.findall(r'\w+', before.lower().replace('ё', 'е'))
    if not words or words[-1] in _KEEP_BEFORE:
        return text, False
    spoken = match.group(1).lower()
    if spoken in ('send', 'send it') and before[-1] not in '.!?;,…':
        return text, False
    before = before.rstrip(' ,;:-–—')
    return before, True


def interpret(text):
    """(text_to_show, command). Commands alone leave no text."""
    command = voice_command(text)
    if command:
        return '', command
    message, send = split_send(text)
    return message, 'send' if send else None


# ----------------------------------------------------------- Noise suppression

NOISE_FILTER = 'highpass=f=80,afftdn=nr=12:nf=-30:tn=1'


def noise_filter_args(enabled=False, ffmpeg='/usr/bin/ffmpeg', run=subprocess.run):
    """ffmpeg arguments to place after `-i source`; [] when off or unsupported."""
    if not enabled:
        return []
    try:
        result = run([ffmpeg, '-hide_banner', '-filters'], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return []
    if result.returncode:
        return []
    available = {line.split()[1] for line in result.stdout.splitlines() if len(line.split()) > 2}
    return ['-af', NOISE_FILTER] if {'highpass', 'afftdn'} <= available else []


# ------------------------------------------------------------- Word error rate

def wer_words(text):
    return re.findall(r'[^\W_]+', text.lower().replace('ё', 'е'))


def word_errors(reference, hypothesis):
    """(substitutions + insertions + deletions, reference word count)."""
    expected = wer_words(reference)
    return _distance(expected, wer_words(hypothesis)), len(expected)
