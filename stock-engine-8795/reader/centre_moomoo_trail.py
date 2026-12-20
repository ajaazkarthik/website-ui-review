from __future__ import annotations
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta, timezone
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
import json
import math
import os
import re
import stat
import threading
from typing import NamedTuple
from zoneinfo import ZoneInfo
SYMBOLS = ('NVDA', 'SMCI', 'LRCX')
ATR_PERIOD = 14
ATR_MULTIPLIER = 1.5
SESSIONS = 64
PUBLICATION_DELAY = timedelta(minutes=5)
BACKGROUND_INTERVAL = 30
READ_LIMIT = 24576
CLAIM_DISPLAY = timedelta(seconds=30)
RUN_TIME = time(9, 15)
SYDNEY = ZoneInfo('Australia/Sydney')
MAX_HELPER_SECONDS = 6
SOURCE = 'Moomoo AU OpenD · US regular-session daily candles · QFQ (forward-adjusted)'
METHOD = 'WIN19 Wilder ATR(14) · 1.5× ATR; trail % = trail ÷ completed close × 100'
NOTE = 'Manual reference only. No order is placed or changed. WIN19’s dynamic high-water stop is not reproduced.'
EASTERN = ZoneInfo('America/New_York')
UTC = timezone.utc
REASONS = {'pending': 'Checking the three daily histories.', 'scheduled': 'No verified trailing value from the weekday check yet.', 'waiting_close': 'Waiting for the last closed US session to finalize.', 'no_calendar': 'The US market session date could not be verified.', 'source_unavailable': 'Moomoo AU daily candles were not available; no prior-session figure is substituted.', 'incomplete_daily_window': 'One or more required completed US sessions are missing or invalid.', 'calculation_unavailable': 'A positive trailing distance could not be verified from the WIN19 calculation.'}

class Plan(NamedTuple):
    sessions: tuple[str, ...]
    closed_at: datetime
    ready: bool

@lru_cache(maxsize=3)
def _schedule(today: date):
    import pandas_market_calendars as calendars
    market = calendars.get_calendar('NASDAQ')
    frame = market.schedule(start_date=today - timedelta(days=150), end_date=today)
    return tuple(((s.date().isoformat(), t.to_pydatetime().astimezone(UTC)) for s, t in frame['market_close'].items()))

def current_plan(now: datetime) -> Plan:
    if not isinstance(now, datetime) or now.utcoffset() is None:
        raise ValueError('Missing UTC clock')
    sessions = [(d, t) for d, t in _schedule(now.astimezone(EASTERN).date()) if t <= now]
    if len(sessions) < SESSIONS:
        raise ValueError('Missing market calendar')
    end = sessions[-1][1]
    return Plan(tuple((d for d, _ in sessions[-SESSIONS:])), end, end + PUBLICATION_DELAY <= now)

def _price(x):
    if type(x) not in (int, float) or not math.isfinite(x) or (not 0 < x < 10 ** 8):
        raise ValueError('Invalid daily price')
    return float(x)

def _blank(symbol, reason):
    return {'symbol': symbol, 'status': 'unavailable', 'reason': REASONS[reason], 'close_usd': None, 'atr14_usd': None, 'trail_usd': None, 'trail_pct': None}

def _state(status, plan=None, rows=None, checked_at=None, error=None):
    return {'status': status, 'reason': REASONS.get(error), 'source': SOURCE, 'method': METHOD, 'note': NOTE, 'currency': 'USD', 'broker': 'Moomoo AU', 'market': 'NASDAQ', 'atr_period': ATR_PERIOD, 'multiplier': ATR_MULTIPLIER, 'warmup_sessions': SESSIONS, 'session': plan.sessions[-1] if plan else None, 'first_session': plan.sessions[0] if plan else None, 'session_close_at': plan.closed_at.isoformat() if plan else None, 'checked_at': checked_at.isoformat() if checked_at else None, 'rows': rows if rows is not None else [_blank(s, error or 'source_unavailable') for s in SYMBOLS]}

def _clock(x):
    if isinstance(x, str):
        x = datetime.fromisoformat(x)
    if not isinstance(x, datetime) or x.utcoffset() is None:
        raise ValueError('Invalid evidence clock')
    return x.astimezone(UTC)

def _day(x):
    if not isinstance(x, str):
        raise ValueError('Invalid local date')
    d = date.fromisoformat(x)
    if x != d.isoformat():
        raise ValueError('Invalid local date')
    return d

def _due(now):
    local = now.astimezone(SYDNEY)
    return local.weekday() < 6 and local.time() >= RUN_TIME

def _private(fd, kind):
    s = os.fstat(fd)
    if not kind(s.st_mode) or s.st_uid != os.geteuid() or stat.S_IMODE(s.st_mode) & 63:
        raise PermissionError('ATR receipt must be a private regular file or directory')

def _empty_receipt():
    return {'schema': 1, 'attempt': None, 'proof': None}

def _next_slot(now, attempted):
    local = now.astimezone(SYDNEY)
    day = max(local.date(), attempted + timedelta(days=1)) if attempted else local.date()
    while day.weekday() >= 6:
        day += timedelta(days=1)
    return datetime.combine(day, RUN_TIME, SYDNEY).isoformat()

def _schedule_status(next_check, status, detail, attempt=None):
    return {'timezone': 'Australia/Sydney', 'local_time': '09:15', 'weekdays_only': False, 'next_check_at': next_check, 'status': status, 'detail': detail, 'last_attempt_day': attempt['day'] if attempt else None, 'last_attempt_at': attempt['started_at'] if attempt else None, 'target_session': attempt['session'] if attempt else None}

def _verified_receipt(data, *, partial=False):
    if not isinstance(data, dict) or data.get('status') != ('partial' if partial else 'verified') or any((data.get(k) != v for k, v in {'source': SOURCE, 'method': METHOD, 'broker': 'Moomoo AU', 'market': 'NASDAQ', 'currency': 'USD', 'atr_period': ATR_PERIOD, 'multiplier': ATR_MULTIPLIER, 'warmup_sessions': SESSIONS}.items())):
        raise ValueError('Missing fixed-scope proof')
    day, first = (_day(data['session']), _day(data['first_session']))
    close, observed = (_clock(data['session_close_at']), _clock(data['checked_at']))
    if close.astimezone(EASTERN).date() != day or day.weekday() >= 5 or first.weekday() >= 5 or (not SESSIONS - 1 <= (day - first).days <= 150) or (observed < close + PUBLICATION_DELAY):
        raise ValueError('Invalid proof timestamps')
    raw = data.get('rows')
    if not isinstance(raw, list) or len(raw) != len(SYMBOLS) or (not all((isinstance(r, dict) for r in raw))) or (tuple((r.get('symbol') for r in raw)) != SYMBOLS):
        raise ValueError('Invalid proof scope')
    rows = []
    for r in raw:
        s = r['symbol']
        if partial and r.get('status') == 'unavailable':
            rows.append(_blank(s, 'incomplete_daily_window'))
            continue
        if r.get('status') != 'verified':
            raise ValueError('Invalid row proof')
        mark, atr, usd, pct = (_price(r[k]) for k in ('close_usd', 'atr14_usd', 'trail_usd', 'trail_pct'))
        if not 0 < pct < 100 or abs(usd - ATR_MULTIPLIER * atr) > 5.001e-07 or abs(pct - 100 * ATR_MULTIPLIER * atr / mark) > 5.001e-07:
            raise ValueError('Invalid row ratio')
        key1, key2 = (r['input_sha256'], r['atr_engine_sha256'])
        if not all((isinstance(k, str) and re.fullmatch('[0-9a-f]{64}', k) for k in (key1, key2))):
            raise ValueError('Invalid row lineage')
        rows.append({'symbol': s, 'status': 'verified', 'reason': None, 'close_usd': mark, 'atr14_usd': atr, 'trail_usd': usd, 'trail_pct': pct, 'input_sha256': key1, 'atr_engine_sha256': key2})
    if partial and (not 0 < sum((r['status'] == 'verified' for r in rows)) < len(SYMBOLS)):
        raise ValueError('Invalid partial proof')
    plan = Plan((first.isoformat(), day.isoformat()), close, True)
    return _state('partial' if partial else 'verified', plan, rows, observed)

class TrailPreview:

    def _read(self, fd):
        try:
            r = os.open('receipt.json', os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
        except FileNotFoundError:
            return _empty_receipt()
        with os.fdopen(r, 'rb') as f:
            _private(f.fileno(), stat.S_ISREG)
            raw = f.read(READ_LIMIT + 1)
        if not 0 < len(raw) <= READ_LIMIT:
            raise ValueError('Invalid receipt size')
        d = json.loads(raw)
        if not isinstance(d, dict) or set(d) != {'schema', 'attempt', 'proof'} or type(d['schema']) is not int or (d['schema'] != 1):
            raise ValueError('Invalid receipt version')
        if d['proof'] is not None:
            d['proof'] = _verified_receipt(d['proof'])
        a = d['attempt']
        if a is not None:
            if not isinstance(a, dict) or set(a) != {'day', 'started_at', 'session', 'finished_at', 'status', 'partial'} or a['status'] not in ('checking', 'verified', 'partial', 'failed', 'no_new'):
                raise ValueError('Invalid attempt receipt')
            start = _clock(a['started_at'])
            if _day(a['day']) != start.astimezone(SYDNEY).date() or not _due(start):
                raise ValueError('Invalid attempt clock')
            if a['status'] == 'checking':
                if a['finished_at'] is not None:
                    raise ValueError('Invalid running receipt')
            elif _clock(a['finished_at']) < start:
                raise ValueError('Invalid attempt completion')
            _day(a['session'])
            if a['status'] == 'partial':
                part = _verified_receipt(a['partial'], partial=True)
                if part['session'] != a['session'] or _clock(part['checked_at']) != _clock(a['finished_at']):
                    raise ValueError('Invalid partial proof')
                a['partial'] = part
            elif a['partial'] is not None:
                raise ValueError('Unexpected partial proof')
            if a['status'] in ('verified', 'no_new'):
                if not d['proof'] or d['proof']['session'] != a['session']:
                    raise ValueError('Attempt lacks matching verified proof')
                observed = _clock(d['proof']['checked_at'])
                if a['status'] == 'verified' and observed != _clock(a['finished_at']) or (a['status'] == 'no_new' and observed > start):
                    raise ValueError('Invalid attempt evidence clock')
        return d

    def snapshot(self):
        """Read only; in particular GET cannot create a receipt or start a quote."""
        try:
            now = _clock(self.clock())
            try:
                with self._directory() as fd:
                    saved = self._read(fd)
            except FileNotFoundError:
                saved = _empty_receipt()
            return self._view(saved, now)
        except (OSError, ValueError, KeyError, TypeError, OverflowError):
            result = _state('unavailable', error='source_unavailable')
            result['schedule'] = _schedule_status(None, 'unavailable', 'Saved preview unavailable.')
            return result

    def _view(self, saved, now):
        a, proof = (saved['attempt'], saved['proof'])
        today = now.astimezone(SYDNEY).date()
        attempted = _day(a['day']) if a else None
        same_day = a is not None and attempted == today
        phase, text = ('waiting', 'Updates Monday–Saturday at 09:15 Sydney; each completed US session at most once.')
        if same_day and a['status'] == 'checking':
            elapsed = now - _clock(a['started_at'])
            if timedelta(0) <= elapsed <= CLAIM_DISPLAY:
                phase, text = ('checking', 'Scheduled check in progress.')
            else:
                phase, text = ('interrupted', 'The scheduled check was interrupted. No repeat today.')
        elif same_day and a['status'] == 'verified':
            phase = 'verified'
        elif same_day and a['status'] == 'no_new':
            phase, text = ('no_new', 'No newer US candle at the scheduled check.')
        elif same_day and a['status'] in ('partial', 'failed'):
            phase, text = (a['status'], 'The scheduled check could not verify all three candles.')
        elif _due(now) and (attempted is None or attempted < today):
            phase, text = ('pending', 'Today’s 09:15 Sydney check is pending.')
        if proof and _clock(proof['checked_at']) <= now:
            result = dict(proof, status='verified' if phase == 'verified' else 'previous')
            if phase == 'partial':
                text = 'Some symbols could not be verified. Showing the prior complete draft.'
        elif phase == 'partial' and _clock(a['partial']['checked_at']) <= now:
            result = a['partial']
        else:
            result = _state('checking' if phase == 'checking' else 'waiting' if phase in ('waiting', 'pending', 'no_new') else 'unavailable', error='pending' if phase == 'checking' else 'scheduled')
        result['schedule'] = _schedule_status(_next_slot(now, attempted), phase, text, a)
        return result

class SavedTrail(TrailPreview):
    def __init__(self, directory):
        self.directory=directory
        self.clock=lambda: datetime.now(UTC)
    @contextmanager
    def _directory(self):
        fd=os.open(self.directory,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:
            _private(fd,stat.S_ISDIR)
            yield fd
        finally:os.close(fd)
