from __future__ import annotations
import hashlib
import json
import math
import os
import re
import stat
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_DOWN
from pathlib import Path
from zoneinfo import ZoneInfo
HOME = Path.home()
ROOT = HOME / 'stocks'
STATE = HOME / '.local/share/stock-control-centre/moomoo-generic'
SCOPE = 'MOOMOO_AU_ONLY'
UTC = timezone.utc
MAX_AGE = 1250

def _read(path):
    try:
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) & 63 or (info.st_size > 2000000):
            raise PermissionError('Unsafe state receipt')
        return json.loads(path.read_text())
    except FileNotFoundError:
        return {}

def latest(directory=STATE, now=None):
    now = now or datetime.now(UTC)
    try:
        data = _read(directory / 'snapshot.json')
        checked = datetime.fromisoformat(data['checked_at'])
        if data.get('schema') != 1 or data.get('mode') != 'READ_ONLY' or data.get('scope') != SCOPE:
            raise ValueError('Wrong schema')
        age = (now - checked).total_seconds()
        data['fresh'] = 0 <= age < MAX_AGE
        if not data['fresh']:
            data['status'] = 'stale'
            for row in data.get('positions', []):
                row['live_auto_enabled'] = False
        else:
            data['status'] = 'verified' if not data.get('errors') else 'partial'
        return data
    except (OSError, ValueError, TypeError, KeyError, PermissionError):
        return {'schema': 1, 'mode': 'READ_ONLY', 'scope': SCOPE, 'status': 'unavailable', 'live_trading_enabled': False, 'positions': [], 'accounts': [], 'holdings': 0, 'counts': {}, 'errors': ['No fresh generic audit receipt']}
