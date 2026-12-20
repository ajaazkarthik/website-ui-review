from __future__ import annotations
import contextlib
import datetime as dt
import hashlib
import hmac
import json
import math
import os
import re
from pathlib import Path
import sqlite3
import stat
import threading
import time
import uuid
SUCCESS = frozenset(('complete', 'partial', 'blocked'))
MAX_REPORT_BYTES = 4 * 1024 * 1024
DEFAULT_DIRECTORY = Path.home() / '.local' / 'share' / 'stock-control-centre' / 'runs'
_PUBLIC = ('id', 'option', 'state', 'requested_at', 'started_at', 'finished_at', 'summary', 'source_at')
_PUBLIC_Q = ', '.join(_PUBLIC)

def _uuid(value):
    if not isinstance(value, str) or len(value) != 36:
        return None
    try:
        v = str(uuid.UUID(value))
        return v if v == value.lower() else None
    except (ValueError, AttributeError):
        return None

class Jobs:

    def get(self, run_id):
        rid = _uuid(run_id)
        if not rid:
            return None
        with self._db(write=False) as c:
            row = c.execute(f'SELECT {_PUBLIC_Q} FROM runs WHERE id=?', (rid,)).fetchone()
        return dict(row) if row else None

    def list(self, *, limit=200, offset=0):
        """Newest first, with bounded paging; older runs always remain reachable."""
        if type(limit) is not int or not 1 <= limit <= 200 or type(offset) is not int or (not 0 <= offset <= 2 ** 31 - 1):
            raise ValueError('Invalid history page.')
        with self._db(write=False) as c:
            rows = c.execute(f'SELECT {_PUBLIC_Q} FROM runs ORDER BY requested_at DESC,rowid DESC LIMIT ? OFFSET ?', (limit, offset)).fetchall()
        return [dict(r) for r in rows]

    def count(self):
        with self._db(write=False) as c:
            return c.execute('SELECT COUNT(*) FROM runs').fetchone()[0]

    def report(self, run_id):
        """Verify canonical ID, exact size and SHA-256 before exposing any data."""
        rid = _uuid(run_id)
        if not rid:
            return None
        with self._db(write=False) as c:
            r = c.execute('SELECT state,digest,size FROM runs WHERE id=?', (rid,)).fetchone()
        if not r or r['state'] not in SUCCESS or (not r['digest']) or (not 0 < (r['size'] or 0) <= MAX_REPORT_BYTES):
            return None
        try:
            fd = os.open(self.directory / (rid + '.json'), os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0))
            with os.fdopen(fd, 'rb') as f:
                st = os.fstat(f.fileno())
                if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_uid != os.getuid() or st.st_mode & 63 or (st.st_size != r['size']):
                    return None
                data = f.read(r['size'] + 1)
            if len(data) != r['size'] or not hmac.compare_digest(hashlib.sha256(data).hexdigest(), r['digest']):
                return None
            payload = json.loads(data)
            if isinstance(payload, dict) and payload.get('status') == r['state']:
                return payload
        except (OSError, ValueError, RecursionError):
            pass
        return None

    def report_html(self, run_id):
        """Read the original file paired with a verified #1 JSON, not a re-render."""
        rid = _uuid(run_id)
        if not rid:
            return None
        run = self.get(rid)
        if not run or run['option'] != '1':
            return None
        saved = self.report(rid)
        m = re.fullmatch('html-sha256:([a-f0-9]{64}):([0-9]{1,8})', str(saved.get('evidence_id', ''))) if saved else None
        if not m:
            return None
        size = int(m[2])
        if not 0 < size <= MAX_REPORT_BYTES:
            return None
        try:
            fd = os.open(self.directory / (rid + '.html'), os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0))
            with os.fdopen(fd, 'rb') as f:
                st = os.fstat(f.fileno())
                if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_uid != os.getuid() or st.st_mode & 63 or (st.st_size != size):
                    return None
                data = f.read(size + 1)
            if len(data) == size and hmac.compare_digest(hashlib.sha256(data).hexdigest(), m[1]):
                return data
        except (OSError, ValueError):
            pass
        return None

from contextlib import contextmanager
class ReadJobs(Jobs):
    def __init__(self):
        self.directory=DEFAULT_DIRECTORY
        self._index=self.directory/'history.sqlite3'
    @contextmanager
    def _db(self,*,write=False):
        if write: raise PermissionError('Read-only jobs evidence')
        c=sqlite3.connect(self._index.resolve().as_uri()+'?mode=ro',uri=True,timeout=2)
        try:
            c.row_factory=sqlite3.Row
            c.execute('PRAGMA query_only=ON')
            yield c
        finally: c.close()
