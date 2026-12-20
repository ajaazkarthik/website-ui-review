"""Explicit check state. Ordinary reads perform no broker I/O."""
from __future__ import annotations
from datetime import datetime,timezone
from math import ceil
from threading import Lock
from au_broker_read import SCOPE,PROVIDER,TTL,COOLDOWN,ERRORS,instant,stamp,view_reads,BASIS

class AUOrderView:
    def __init__(self, enabled=False, invoke=None, read_saved=view_reads, clock=None):
        self._enabled=bool(enabled and invoke)
        self._invoke=invoke
        self._read_saved=read_saved
        self._clock=clock or (lambda:datetime.now(timezone.utc))
        self._lock=Lock()
        self._busy=False
        self._own_attempt=None
        self._started=None

    def load(self):
        now=self._clock()
        good,attempt=self._read_saved(now=now)
        with self._lock:
            started,busy,own=self._started,self._busy,self._own_attempt
        if own and (not attempt or (instant(own['attempt_at']) or now)>=(instant(attempt["attempt_at"]) or now)):
            attempt=own
        at=(instant(attempt["attempt_at"]) if attempt else None)
        attempt_status=attempt.get("status") if attempt else None
        if busy:
            attempt_status="checking"
            at=instant(started)
        elif attempt_status=="checking" and at and (now-at).total_seconds()>13:
            attempt_status="unavailable"
        cooldown=max(0,ceil(COOLDOWN-(now-at).total_seconds())) if at else 0
        when=instant(good.get("checked_at")) if good else None
        status="recent" if when and 0<=(now-when).total_seconds()<=TTL else "stale" if when else "not_checked"
        if attempt_status not in (None,"success","checking","cooldown"):
            status="unavailable"
        if attempt_status=="checking":
            status="checking"
        return {"scope":SCOPE,"provider":PROVIDER,"basis":BASIS,"status":status,
                "check_enabled":self._enabled,"checked_at":stamp(when) if when else None,
                "last_attempt_at":stamp(at) if at else None,"last_attempt_status":attempt_status,
                "retry_after_seconds":max(0,min(COOLDOWN,cooldown)),
                "freshness_seconds":TTL,"rows":good["rows"] if good else []}

    def check(self):
        if not self._enabled:
            return self.load()
        current=self.load()
        if current["retry_after_seconds"] or current["status"]=="checking":
            return current
        with self._lock:
            now=self._clock()
            recent=instant(self._started)
            if self._busy or (recent is not None and (now-recent).total_seconds()<COOLDOWN):
                started=None
            else:
                self._busy=True
                self._started=started=stamp(now)
        if not started:
            return self.load()
        try:
            result=self._invoke()
            status=result.get("status") if isinstance(result,dict) else "unavailable"
            ts=result.get("attempt_at") if isinstance(result,dict) else None
            if status not in ERRORS|{"success"}:
                status="unavailable"
            attempt=instant(ts)
            if not attempt or attempt>self._clock():
                ts=started
        except TimeoutError:
            status,ts="timeout",started
        except Exception:
            status,ts="unavailable",started
        finally:
            with self._lock:
                self._busy=False
                if status not in {"checking","cooldown"}:
                    self._own_attempt={"status":status,"attempt_at":ts}
        return self.load()
