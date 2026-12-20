from datetime import datetime, timezone
from decimal import Decimal, ROUND_DOWN
from pathlib import Path
import json, math, os, stat, threading
try:
    from .centre_moomoo_trail import current_plan
except ImportError:
    from centre_moomoo_trail import current_plan
SYMBOL = 'LRCX'
TERMINAL = ('CLOSE_BREACH_REVIEW', 'DATA_GAP_REVIEW')

def number(value):
    if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
        raise ValueError('Invalid positive price')
    return float(value)

class FixedStopShadow:

    def _private(self, p, kind):
        s = p.lstat()
        if not kind(s.st_mode) or s.st_uid != os.geteuid() or s.st_mode & 63:
            raise PermissionError('Private shadow state required')

    def _read(self):
        if not self.path.exists():
            return []
        self._private(self.path, stat.S_ISDIR)
        f = self.path / 'history.json'
        if not f.exists():
            return []
        self._private(f, stat.S_ISREG)
        if f.stat().st_size > 2000000:
            raise ValueError('Shadow history limit')
        d = json.loads(f.read_text())
        rows = d['history']
        if d['schema'] != 1 or d['symbol'] != SYMBOL or (not isinstance(rows, list)):
            raise ValueError('Invalid shadow history')
        prior = None
        for r in rows:
            if prior and (r['session'] <= prior['session'] or number(r['stop_usd']) < number(prior['stop_usd']) or prior['decision'] in TERMINAL):
                raise ValueError('Invalid shadow ratchet')
            if r['decision'] not in ('INITIALIZED', 'TIGHTENED', 'RETAINED', *TERMINAL):
                raise ValueError('Invalid state')
            number(r['stop_usd'])
            prior = r
        return rows

    def snapshot(self):
        with self.lock:
            try:
                rows = self._read()
                p = self.plan(self.clock())
                last = rows[-1] if rows else None
                status = ('review' if last['decision'] in TERMINAL else 'current' if p.ready and last['session'] == p.sessions[-1] else 'waiting_next_session') if last else 'waiting'
                return {'symbol': SYMBOL, 'mode': 'SHADOW_ONLY', 'status': status, 'live_modify': False, 'latest': last, 'history': rows[-30:], 'sessions_recorded': len(rows)}
            except (OSError, ValueError, KeyError, TypeError, IndexError, OverflowError):
                return {'symbol': SYMBOL, 'mode': 'SHADOW_ONLY', 'status': 'unavailable', 'live_modify': False, 'latest': None, 'history': [], 'sessions_recorded': 0}

class SavedShadow(FixedStopShadow):
    def __init__(self, directory):
        self.path=directory
        self.clock=lambda: datetime.now(timezone.utc)
        self.plan=current_plan
        self.lock=threading.Lock()
