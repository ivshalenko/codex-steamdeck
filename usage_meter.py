"""Per-service counters of requests, tokens and cost, only as reported by the services.

Nothing is estimated or priced here. A value no response ever reported is None
("unknown"). The record_* functions never raise, so a broken counter cannot
break a reply.
"""
import contextlib
import fcntl
import json
import math
import os
import tempfile
import time
import urllib.parse
from pathlib import Path

FILE_NAME = 'usage-meter.json'
FIELDS = ('input_tokens', 'output_tokens', 'total_tokens', 'cost_usd')
_KEEP = 100


def default_state_dir():
    """Same lookup as decky/runtime_paths.resolve_state_dir, usable from any install layout."""
    base = Path.home() / '.local/state'
    candidates = [base / name for name in ('deck-ai', 'deck-voice', 'codex-steamdeck')]
    return next((path for path in candidates if path.is_dir()), candidates[0])


def _path(state_dir):
    return Path(state_dir or default_state_dir()) / FILE_NAME


def _number(value, integer=True):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not math.isfinite(value) or value < 0:
        return None
    return int(value) if integer else float(value)


def _load(path):
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        if isinstance(data, dict) and isinstance(data.get('services'), dict):
            return data
    except (OSError, ValueError):
        pass
    return {'services': {}, 'codexThreads': {}, 'codexTurns': [], 'codexPending': []}


@contextlib.contextmanager
def _update(state_dir):
    path = _path(state_dir)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(str(path) + '.lock', os.O_WRONLY | os.O_CREAT | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        data = _load(path)
        yield data
        handle, temp = tempfile.mkstemp(prefix='.' + FILE_NAME, dir=str(path.parent))
        try:
            with os.fdopen(handle, 'w', encoding='utf-8') as stream:
                json.dump(data, stream, ensure_ascii=False)
            os.replace(temp, path)
        finally:
            if os.path.exists(temp):
                os.unlink(temp)
    finally:
        os.close(fd)


def _service(data, name):
    item = data['services'].setdefault(str(name)[:80], {})
    item.setdefault('requests', 0)
    item.setdefault('since', int(time.time()))
    item['updatedAt'] = int(time.time())
    return item


def _sum(item, field, value):
    if value is None:
        return
    slot = item.setdefault(field, {'sum': 0, 'reports': 0})
    slot['sum'] += value
    slot['reports'] += 1


def record(service, input_tokens=None, output_tokens=None, total_tokens=None, cost_usd=None,
           estimated=False, state_dir=None):
    """Count one completed request. Pass None for anything the response did not report."""
    try:
        values = (_number(input_tokens), _number(output_tokens), _number(total_tokens), _number(cost_usd, False))
        with _update(state_dir) as data:
            item = _service(data, service)
            item['requests'] += 1
            for field, value in zip(FIELDS, values):
                _sum(item, field, value)
            if estimated and values[3] is not None:
                item['costEstimated'] = True
        return True
    except Exception:
        return False


def _is_openrouter(base_url):
    try:
        return (urllib.parse.urlparse(base_url).hostname or '').lower() == 'openrouter.ai'
    except (ValueError, TypeError, AttributeError):
        return False


def record_openai(service, result, base_url=None, state_dir=None):
    """A chat/completions response. Cost is read only from OpenRouter, where `usage.cost` is in USD credits."""
    usage = result.get('usage') if isinstance(result, dict) else None
    usage = usage if isinstance(usage, dict) else {}
    openrouter = service == 'deepseek' or _is_openrouter(base_url)
    return record(service, usage.get('prompt_tokens'), usage.get('completion_tokens'), usage.get('total_tokens'),
                  usage.get('cost') if openrouter else None, state_dir=state_dir)


def record_claude(payload, service='claude', state_dir=None):
    """`claude -p --output-format json` result. Cached input counts as input; the cost is the CLI's own estimate."""
    payload = payload if isinstance(payload, dict) else {}
    usage = payload.get('usage')
    usage = usage if isinstance(usage, dict) else {}
    parts = [_number(usage.get(key)) for key in
             ('input_tokens', 'cache_creation_input_tokens', 'cache_read_input_tokens')]
    input_tokens = None if parts[0] is None else sum(part or 0 for part in parts)
    output = _number(usage.get('output_tokens'))
    total = None if input_tokens is None or output is None else input_tokens + output
    return record(service, input_tokens, output, total, payload.get('total_cost_usd'), estimated=True,
                  state_dir=state_dir)


def _breakdown(value):
    if not isinstance(value, dict):
        return None
    found = {field: _number(value.get(key)) for field, key in
             (('input_tokens', 'inputTokens'), ('output_tokens', 'outputTokens'), ('total_tokens', 'totalTokens'))}
    return None if found['total_tokens'] is None else found


def record_codex(method, params, state_dir=None):
    """Feed every app-server notification here; other methods are ignored.

    `thread/tokenUsage/updated` adds tokens as the growth of the thread total, so a
    repeated event or a second listener adds nothing. `turn/completed` counts one
    request. Codex reports no price.
    """
    if method not in ('thread/tokenUsage/updated', 'turn/completed'):
        return False
    try:
        thread = params.get('threadId') or (params.get('thread') or {}).get('id')
        turn = (params.get('turn') or {}).get('id') or params.get('turnId')
        if method == 'turn/completed':
            if not turn:
                return False
            with _update(state_dir) as data:
                seen = data.setdefault('codexTurns', [])
                if turn in seen:
                    return False
                data['codexTurns'] = (seen + [turn])[-_KEEP:]
                item = _service(data, 'codex')
                item['requests'] += 1
                pending = data.setdefault('codexPending', [])
                if turn in pending:
                    pending.remove(turn)
                    item['turnsWithUsage'] = item.get('turnsWithUsage', 0) + 1
            return True
        usage = params.get('tokenUsage') or {}
        total, last = _breakdown(usage.get('total')), _breakdown(usage.get('last'))
        if not thread or total is None:
            return False
        with _update(state_dir) as data:
            threads = data.setdefault('codexThreads', {})
            before = threads.pop(thread, None)
            threads[thread] = total
            for old in list(threads)[:-_KEEP]:
                del threads[old]
            if before and total['total_tokens'] >= before.get('total_tokens', 0):
                added = {key: None if total[key] is None else max(0, total[key] - (before.get(key) or 0))
                         for key in total}
            else:
                # First sight of this thread (its total includes older history) or a reset.
                added = last
            if not added or not added.get('total_tokens'):
                return False
            item = _service(data, 'codex')
            for field, value in added.items():
                _sum(item, field, value)
            pending = data.setdefault('codexPending', [])
            if turn and turn not in pending and turn not in data.get('codexTurns', []):
                data['codexPending'] = (pending + [turn])[-_KEEP:]
        return True
    except Exception:
        return False


def snapshot(state_dir=None):
    """{service: {...}}: each value is a number, or None when never reported.

    `partial` lists values that only some of the counted requests reported.
    """
    result = {}
    for name, item in _load(_path(state_dir))['services'].items():
        try:
            requests = int(item.get('requests', 0))
            row = {'requests': requests, 'since': item.get('since'), 'updatedAt': item.get('updatedAt'),
                   'costEstimated': bool(item.get('costEstimated')), 'partial': []}
            for field in FIELDS:
                slot = item.get(field)
                row[field] = slot['sum'] if slot and slot.get('reports') else None
                covered = item.get('turnsWithUsage', 0) if name == 'codex' else (slot or {}).get('reports', 0)
                if row[field] is not None and covered < requests:
                    row['partial'].append(field)
            result[name] = row
        except (AttributeError, TypeError, ValueError, KeyError):
            continue
    return result


def summary(row, english=False):
    """One short display line for a snapshot() row."""
    unknown = 'unknown' if english else 'неизвестно'

    def show(field, money=False):
        value = row.get(field)
        if value is None:
            return unknown
        text = ('$%.4f' % value) if money else str(value)
        return ('≥' if field in row.get('partial', ()) else '') + text

    cost = show('cost_usd', True)
    if row.get('cost_usd') is not None and row.get('costEstimated'):
        cost += ' (CLI estimate)' if english else ' (оценка CLI)'
    words = ('Requests', 'tokens in', 'out', 'cost') if english else ('Запросов', 'токенов на входе', 'на выходе', 'стоимость')
    return (f'{words[0]}: {row.get("requests", 0)} · {words[1]}: {show("input_tokens")} · '
            f'{words[2]}: {show("output_tokens")} · {words[3]}: {cost}')


def reset(service=None, state_dir=None):
    """Forget counters of one service, or all of them."""
    with _update(state_dir) as data:
        if service is None:
            data['services'] = {}
        else:
            data['services'].pop(service, None)
