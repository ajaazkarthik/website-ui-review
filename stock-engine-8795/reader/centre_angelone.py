from __future__ import annotations
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import json
import math
import os
import re
import stat
import time
from zoneinfo import ZoneInfo
try:
    from .centre_portfolio import SYDNEY, _checked, _load as _load_fx
except ImportError:
    from centre_portfolio import SYDNEY, _checked, _load as _load_fx
INDIA = ZoneInfo('Asia/Kolkata')
UTC = timezone.utc
COOLDOWN = timedelta(minutes=15)
RUN_TIMEOUT = 45.0
CLOCK_SLOP = timedelta(seconds=5)
STALE_AFTER = timedelta(hours=36)
MAX_ROWS = 800
MAX_REPLY = 768 * 1024
MAX_SAVE = 5 * 1024 * 1024
MAX_DAYS = 14
SYMBOL = re.compile('[A-Z0-9][A-Z0-9&._-]{0,31}\\Z')
DATA_FILE = 'demat-snapshots.json'
ALIGNED_FILE = 'aligned-demat-snapshots.json'
ALIGN_WINDOW = timedelta(hours=2)
BROKER = 'angelone'
READ_ARGS = json.dumps({'fresh': True, 'brokers': [BROKER]}, separators=(',', ':'))
MARK_BASES = frozenset({'broker_reported', 'quantity_times_price'})
ATTEMPT_MESSAGES = {'running': 'Reading Angel One through the existing private connector.', 'saved': 'A new demat snapshot was saved.', 'saved_partial': 'The latest read was incomplete. Any previous verified snapshot was kept.', 'interrupted': 'The previous refresh did not finish. The last saved snapshot was kept.', 'authentication_required': 'The existing Angel One session could not be confirmed. No new snapshot was saved.', 'transport_failed': 'The private Angel One reader did not return a usable response. No new snapshot was saved.', 'invalid_response': 'The response did not match the requested fresh demat scope. No new snapshot was saved.', 'storage_unavailable': 'Private Angel One storage is unavailable. No reader was started or result accepted.'}

class CaptureError(Exception):
    """An allowlisted UI reason, never a raw broker error."""

    def __init__(self, state):
        self.state = state

def _clock(now=None):
    v = datetime.now(UTC) if now is None else now
    if not isinstance(v, datetime) or v.tzinfo is None or v.utcoffset() is None:
        raise ValueError('An aware clock is required')
    return v.astimezone(UTC)

def _dt(x):
    try:
        if not isinstance(x, str) or len(x) > 55:
            return None
        t = datetime.fromisoformat(x.replace('Z', '+00:00'))
        return t.astimezone(UTC) if t.tzinfo is not None else None
    except (ValueError, OverflowError):
        return None

def _num(x):
    if type(x) not in (int, float):
        return None
    try:
        n = float(x)
        return n if math.isfinite(n) and abs(n) <= 1000000000000000.0 else None
    except OverflowError:
        return None

def _above_zero(x):
    n = _num(x)
    return n if n is not None and n > 0 else None

def _sum(items):
    try:
        return _num(math.fsum(items))
    except (ValueError, OverflowError):
        return None

def _strict_pairs(pairs):
    r = {}
    for k, v in pairs:
        if k in r:
            raise ValueError('Duplicate response field')
        r[k] = v
    return r

def _no_constant(_):
    raise ValueError('Non-finite response field')

def _decode(data):
    j = json.loads(data, object_pairs_hook=_strict_pairs, parse_constant=_no_constant)
    if not isinstance(j, dict):
        raise ValueError('Response must be an object')
    return j

def _fx(home, clock):
    """Use the latest available dated INR-per-AUD RBA set observed by that time."""
    local_day = clock.astimezone(SYDNEY).date()
    root = home / '.local/share/bunny-portfolio/snapshots'
    candidates = []
    for gap in range(5):
        day = local_day - timedelta(days=gap)
        raw = _load_fx(root / (day.isoformat() + '.json'))
        check = _checked(raw, day, clock) if raw else None
        if check is None or check['value'] is None:
            continue
        rate = _above_zero(check['rates'].get('INR'))
        fx_day = check['fx']
        if rate and 0 <= (local_day - fx_day).days <= 4:
            candidates.append((fx_day, day, rate))
    result = max(candidates, default=None)
    return (result[0].isoformat(), result[2]) if result else (None, None)

def _normalize(raw):
    """Strict projection. Source stock names, authentication and funds are never copied."""
    if not isinstance(raw, dict) or raw.get('broker') != BROKER or raw.get('currency') != 'INR':
        return None
    symbol = raw.get('symbol')
    qty = _above_zero(raw.get('quantity'))
    if not isinstance(symbol, str) or not SYMBOL.fullmatch(symbol) or qty is None or (not qty.is_integer()):
        return None
    exchange = raw.get('exchange')
    exchange = exchange.upper() if isinstance(exchange, str) else None
    if exchange not in ('NSE', 'BSE'):
        exchange = None
    price = _above_zero(raw.get('current_price'))
    entry = _above_zero(raw.get('average_cost'))
    value = _above_zero(raw.get('market_value'))
    basis = raw.get('market_value_basis')
    derived = _num(price * qty) if price is not None else None
    if basis == 'quantity_times_price':
        if value is None or derived is None or (not math.isclose(value, derived, rel_tol=1e-05, abs_tol=0.05)):
            value = None
    elif not (basis == 'broker_reported' and value is not None):
        value, basis = (derived, 'quantity_times_price')
    if value is None:
        basis = None
    pct = _num((price / entry - 1) * 100) if price is not None and entry is not None else None
    return {'symbol': symbol, 'exchange': exchange, 'shares': int(qty), 'currency': 'INR', 'entry_price': entry, 'current_price': price, 'market_value': value, 'market_value_basis': basis, 'gain_pct': round(pct, 3) if pct is not None else None}

def _parse(raw, started, ended, home):
    if not isinstance(raw, dict) or type(raw.get('schema_version')) is not int or raw['schema_version'] != 1 or (raw.get('cached') is not False) or (raw.get('mode') != 'snapshot') or (raw.get('requested_brokers') != [BROKER]) or (raw.get('error') not in (None, '')) or (type(raw.get('coverage_complete')) is not bool):
        raise CaptureError('invalid_response')
    brokers = raw.get('brokers')
    if not isinstance(brokers, list) or len(brokers) != 1 or (not isinstance(brokers[0], dict)) or (brokers[0].get('broker') != BROKER):
        raise CaptureError('invalid_response')
    b = brokers[0]
    if b.get('status') == 'authentication_required':
        raise CaptureError('authentication_required')
    if b.get('status') in ('error', 'not_connected'):
        raise CaptureError('transport_failed')
    top, source = (_dt(raw.get('as_of_utc')), _dt(b.get('as_of_utc')))
    if not source or not top or (not started - CLOCK_SLOP <= source <= top <= ended + CLOCK_SLOP) or (top - source > timedelta(seconds=RUN_TIMEOUT + 5)) or (top.astimezone(INDIA).date() != source.astimezone(INDIA).date()) or (type(b.get('real_accounts')) is not int) or (b['real_accounts'] != 1) or (b.get('status') not in ('ok', 'partial')) or (raw['coverage_complete'] != (b['status'] == 'ok')):
        raise CaptureError('invalid_response')
    sections = b.get('sections')
    positions = b.get('holdings')
    if not isinstance(sections, dict) or sections.get('holdings') not in ('ok', 'partial', 'truncated') or (b['status'] == 'ok' and sections.get('holdings') != 'ok') or (not isinstance(positions, list)) or (len(positions) > MAX_ROWS) or ('holdings_count' in b and (type(b['holdings_count']) is not int or b['holdings_count'] != len(positions))):
        raise CaptureError('invalid_response')
    seen, duplicate = ({}, set())
    for raw_row in positions:
        r = _normalize(raw_row)
        if r is None:
            continue
        key = (r['symbol'], r['exchange'])
        if key in seen:
            duplicate.add(key)
        seen[key] = r
    rows = sorted((v for k, v in seen.items() if k not in duplicate), key=lambda x: (x['symbol'], x['exchange'] or ''))
    rejected = len(positions) - len(rows)
    marked = [r['market_value'] for r in rows if r['market_value'] is not None]
    all_holdings = sections['holdings'] == 'ok' and (not rejected)
    total = _sum(marked) if all_holdings and len(marked) == len(rows) else None
    fx_date, rate = _fx(home, min(source, ended))
    translated = _num(total / rate) if total is not None and rate else None
    return {'as_of': source.isoformat(), 'session_date': source.astimezone(INDIA).date().isoformat(), 'saved_at': ended.isoformat(), 'partial': total is None, 'coverage_complete': all_holdings, 'holding_count': len(rows), 'received_count': len(positions), 'marked_count': len(marked), 'value_inr': round(total, 2) if total is not None else None, 'value_aud': round(translated, 2) if translated is not None else None, 'fx_date': fx_date, 'rows': rows}

def _empty_store():
    return {'v': 1, 'attempt': None, 'latest': None, 'by_day': []}

def _state_dir(path, create=False):
    if create:
        path.mkdir(mode=448, parents=True, exist_ok=True)
    st = path.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 63:
        raise ValueError('Private Angel One directory required')
_SNAP_KEYS = frozenset({'as_of', 'session_date', 'saved_at', 'partial', 'coverage_complete', 'holding_count', 'received_count', 'marked_count', 'value_inr', 'value_aud', 'fx_date', 'rows'})
_ROW_KEYS = frozenset({'symbol', 'exchange', 'shares', 'currency', 'entry_price', 'current_price', 'market_value', 'market_value_basis', 'gain_pct'})

def _stored_row(r):
    if not isinstance(r, dict) or set(r) != _ROW_KEYS or r['currency'] != 'INR' or (r['exchange'] not in (None, 'NSE', 'BSE')):
        return False
    if not isinstance(r['symbol'], str) or not SYMBOL.fullmatch(r['symbol']) or type(r['shares']) is not int or (_above_zero(r['shares']) is None) or any((r[k] is not None and _above_zero(r[k]) is None for k in ('entry_price', 'current_price', 'market_value'))):
        return False
    projected = _normalize({'broker': BROKER, 'symbol': r['symbol'], 'exchange': r['exchange'], 'currency': r['currency'], 'quantity': r['shares'], 'average_cost': r['entry_price'], 'current_price': r['current_price'], 'market_value': r['market_value'], 'market_value_basis': r['market_value_basis']})
    if projected is None:
        return False
    if r['market_value'] is None:
        if r['market_value_basis'] is not None:
            return False
        projected.update(market_value=None, market_value_basis=None)
    if r['gain_pct'] is not None and _num(r['gain_pct']) is None:
        return False
    return projected == r

def _stored_snapshot(s):
    if not isinstance(s, dict) or set(s) != _SNAP_KEYS:
        return False
    source, saved = (_dt(s['as_of']), _dt(s['saved_at']))
    if source is None or saved is None or s['as_of'] != source.isoformat() or (s['saved_at'] != saved.isoformat()) or (not -CLOCK_SLOP <= saved - source <= timedelta(seconds=RUN_TIMEOUT + 10)) or (s['session_date'] != source.astimezone(INDIA).date().isoformat()) or (type(s['partial']) is not bool) or (type(s['coverage_complete']) is not bool):
        return False
    rows = s['rows']
    if not isinstance(rows, list) or len(rows) > MAX_ROWS or (not all((_stored_row(r) for r in rows))) or (len({(r['symbol'], r['exchange']) for r in rows}) != len(rows)) or any((type(s[k]) is not int or not 0 <= s[k] <= MAX_ROWS for k in ('holding_count', 'received_count', 'marked_count'))):
        return False
    marks = [r['market_value'] for r in rows if r['market_value'] is not None]
    if s['holding_count'] != len(rows) or s['received_count'] < len(rows) or s['marked_count'] != len(marks) or (s['coverage_complete'] and s['received_count'] != len(rows)):
        return False
    total = _sum(marks) if s['coverage_complete'] and len(marks) == len(rows) else None
    fx_amount = s['value_aud']
    if s['partial'] != (total is None) or (s['value_inr'] is not None and _num(s['value_inr']) is None) or s['value_inr'] != (round(total, 2) if total is not None else None) or (fx_amount is not None and (_num(fx_amount) is None or fx_amount < 0 or total is None or (s['fx_date'] is None))):
        return False
    if s['fx_date'] is not None:
        try:
            day = date.fromisoformat(s['fx_date'])
            if day.isoformat() != s['fx_date'] or not 0 <= (source.astimezone(SYDNEY).date() - day).days <= 4:
                return False
        except (ValueError, TypeError):
            return False
    return True

def _read_document(path, filename):
    _state_dir(path)
    fd = os.open(path / filename, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0))
    with os.fdopen(fd, 'rb') as f:
        st = os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 63 or (st.st_nlink != 1) or (not 0 < st.st_size <= MAX_SAVE):
            raise ValueError('Private Angel One file required')
        data = f.read(MAX_SAVE + 1)
    if len(data) != st.st_size:
        raise ValueError('Evidence was not fully read')
    return _decode(data)

def _read(path):
    try:
        j = _read_document(path, DATA_FILE)
        if j.get('v') != 1 or set(j) != {'v', 'attempt', 'latest', 'by_day'} or (not isinstance(j['by_day'], list)) or (len(j['by_day']) > MAX_DAYS) or (not all((isinstance(s, dict) for s in j['by_day']))) or (j['latest'] is not None and (not isinstance(j['latest'], dict))):
            raise ValueError('Unknown snapshot format')
        a = j['attempt']
        if a is not None and (not isinstance(a, dict) or not _dt(a.get('at')) or set(a) != {'at', 'status', 'finished_at'} or (not isinstance(a.get('status'), str)) or (a['status'] not in ATTEMPT_MESSAGES) or (a.get('finished_at') is not None and (not _dt(a.get('finished_at')))) or ((a['status'] == 'running') != (a['finished_at'] is None))):
            raise ValueError('Unverified attempt record')
        latest, history = (j['latest'], j['by_day'])
        if latest is not None and (a is None or not _stored_snapshot(latest)) or not all((_stored_snapshot(s) and (not s['partial']) for s in history)) or (history and latest is None) or (latest and any((_dt(s['saved_at']) > _dt(latest['saved_at']) for s in history))):
            raise ValueError('Unverified snapshot record')
        days = [s['session_date'] for s in history]
        if days != sorted(set(days), reverse=True):
            raise ValueError('Unverified snapshot history')
        return j
    except FileNotFoundError:
        return _empty_store()

def _read_aligned(path):
    """Separate backward-compatible anchor ledger; does not change the old capture format."""
    try:
        saved = _read_document(path, ALIGNED_FILE)
    except FileNotFoundError:
        return []
    r = saved.get('snapshots')
    if set(saved) != {'v', 'snapshots'} or type(saved['v']) is not int or saved['v'] != 1 or (not isinstance(r, list)) or (len(r) > MAX_DAYS) or (not all((_stored_snapshot(x) and (not x['partial']) and (x['value_aud'] is not None) for x in r))):
        raise ValueError('Unverified aligned snapshot history')
    days = [_dt(x['as_of']).astimezone(SYDNEY).date() for x in r]
    if days != sorted(set(days), reverse=True):
        raise ValueError('Unverified aligned dates')
    return r

def alignment_distance(home, record, clock):
    """Check eligibility from the actual four-account source, never from the receipt label."""
    if record is None or record['partial'] or record['value_aud'] is None:
        return None
    ts = _dt(record['as_of'])
    if ts is None or ts > clock:
        return None
    day = ts.astimezone(SYDNEY).date()
    raw = _load_fx(home / '.local/share/bunny-portfolio/snapshots' / (day.isoformat() + '.json'))
    checked = _checked(raw, day, clock) if raw else None
    if not checked or checked['value'] is None or record['fx_date'] != checked['fx'].isoformat():
        return None
    rate = _above_zero(checked['rates'].get('INR'))
    if rate is None or round(record['value_inr'] / rate, 2) != record['value_aud']:
        return None
    times = [r['as_of'] for r in checked['accounts'].values()] + [ts]
    span = max(times) - min(times)
    return span if span <= ALIGN_WINDOW else None

def _basis(snapshot):
    return {(r['symbol'], r['exchange'], r['shares'], r['market_value_basis']) for r in snapshot['rows']}

def _view(j, now):
    s = j['latest']
    a = j['attempt'] or {}
    start = _dt(a.get('at'))
    status = a.get('status')
    if status == 'running' and now - start > timedelta(seconds=RUN_TIMEOUT + 10):
        status = 'interrupted'
    info = {'status': 'unavailable', 'as_of': None, 'session_date': None, 'saved_at': None, 'source_age_seconds': None, 'is_stale': False, 'last_attempt_at': a.get('at'), 'last_attempt_finished_at': a.get('finished_at'), 'last_attempt_status': status, 'last_attempt_message': ATTEMPT_MESSAGES.get(status), 'next_capture_at': (start + COOLDOWN).isoformat() if start else None, 'value_inr': None, 'value_aud': None, 'fx_date': None, 'prior_date': None, 'change_inr': None, 'change_aud': None, 'holding_count': None, 'marked_count': None, 'received_count': None, 'rows': [], 'notes': ['Angel One demat holdings only. Excludes cash, funds, margin, mutual funds and intraday positions. Not account NAV or part of the four-broker totals.']}
    if not s:
        info['notes'].append('No verified snapshot saved yet.')
        return info
    clock = _dt(s['as_of'])
    if clock is None or clock > now + CLOCK_SLOP:
        raise ValueError('Unexpected snapshot clock')
    age = max(0, int((now - clock).total_seconds()))
    stale = now - clock > STALE_AFTER
    info.update({k: s[k] for k in ('as_of', 'session_date', 'saved_at', 'value_inr', 'value_aud', 'fx_date', 'holding_count', 'marked_count', 'received_count', 'rows')})
    info.update(status='partial' if s['partial'] else 'stale' if stale else 'current', source_age_seconds=age, is_stale=stale)
    notes = info['notes']
    notes.append('As-of is the connector read time in the capture window, not a verified quote or market-close time.')
    if stale:
        notes.append('The last saved demat snapshot is older than 36 hours; not current.')
    if s['partial']:
        notes.append('Total withheld: some demat rows or marks were missing, rejected or incomplete.')
    elif s['holding_count'] == 0:
        notes.append('An authenticated complete read returned no demat holdings.')
    if info['value_aud'] is None:
        if info['value_inr'] is not None:
            notes.append('No dated reference INR/AUD rate within four days of capture; AUD value withheld.')
    else:
        notes.append('AUD estimate uses dated reference FX from the existing portfolio snapshot, not a broker FX quote.')
    if any((r['gain_pct'] is not None for r in info['rows'])):
        notes.append('Per-position change versus saved average cost is price-only, before fees and tax.')
    prior = next((o for o in j['by_day'] if o['session_date'] < s['session_date']), None)
    if prior and (not s['partial']) and (not prior['partial']) and (_basis(prior) == _basis(s)):
        info['prior_date'] = prior['session_date']
        info['change_inr'] = round(s['value_inr'] - prior['value_inr'], 2)
        if s['value_aud'] is not None and prior['value_aud'] is not None:
            info['change_aud'] = round(s['value_aud'] - prior['value_aud'], 2)
        notes.append('Change compares saved days with matching holdings, quantities and mark bases. It is not a daily return, principal gain or verified close-to-close move.')
    elif not s['partial']:
        notes.append('No earlier distinct-day snapshot with comparable holdings, quantities and mark bases.')
    return info

def _unavailable(now, reason='storage_unavailable'):
    info = _view(_empty_store(), now)
    info['last_attempt_message'] = ATTEMPT_MESSAGES[reason]
    return info

def snapshot(home: Path, state: Path, *, now=None) -> dict:
    """Pure local read. Does not create a directory or invoke a subprocess."""
    clock = _clock(now)
    try:
        return _view(_read(Path(state)), clock)
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        return _unavailable(clock)
