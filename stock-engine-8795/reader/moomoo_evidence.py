"""Calendar-only attribution of saved Moomoo ATR references. This module never reads a quote."""
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from centre_moomoo_trail import current_plan

US = ZoneInfo("America/New_York")
UTC = timezone.utc

def session_day(v):
    if not isinstance(v,str) or len(v)!=10:
        return None
    try:
        d=date.fromisoformat(v)
        return d if d.isoformat()==v else None
    except ValueError:
        return None

def instant(v):
    try:
        t=datetime.fromisoformat(v)
        return t.astimezone(UTC) if t.utcoffset() is not None else None
    except (ValueError,TypeError,OverflowError):
        return None

def evidence_context(d, now=None, plan_reader=current_plan):
    """The schedule's target is the prior attempt, not a current market calendar.
    Compute the latest completed regular close using the existing offline calendar.
    Preserve proof from an older session as older; never fabricate an observation.
    """
    now=now or datetime.now(UTC)
    out={"calendar":"NASDAQ regular sessions (local calendar)","evaluated_at":now.isoformat(),
         "expected_session":None,"expected_close_at":None,"inputs_ready":None,
         "stored_state":"calendar_unavailable"}
    try:
        p=plan_reader(now)
        expected=session_day(p.sessions[-1])
        closed=p.closed_at if p.closed_at.utcoffset() is not None else None
        if expected is None or closed is None or closed>now or closed.astimezone(US).date()!=expected:
            return out
        out.update(expected_session=expected.isoformat(),expected_close_at=closed.isoformat(),inputs_ready=bool(p.ready))
    except (ValueError,TypeError,AttributeError,IndexError,ImportError,OSError,OverflowError,RuntimeError):
        return out
    source=d.get("source")
    basis=(d.get("currency")=="USD" and d.get("market")=="NASDAQ" and d.get("broker")=="Moomoo AU"
           and source=="Moomoo AU OpenD · US regular-session daily candles · QFQ (forward-adjusted)")
    if not basis:
        out["stored_state"]="unsupported_basis";return out
    reported=session_day(d.get("session"))
    checked=instant(d.get("checked_at"))
    stored_close=instant(d.get("session_close_at"))
    if reported is None or checked is None or stored_close is None:
        out["stored_state"]="missing_proof";return out
    if reported>expected or checked>now or stored_close.astimezone(US).date()!=reported or checked<stored_close:
        out["stored_state"]="invalid_proof";return out
    if reported<expected:
        out["stored_state"]="older" if p.ready else "awaiting_publication";return out
    if stored_close!=closed:
        out["stored_state"]="invalid_proof";return out
    if not p.ready:
        out["stored_state"]="awaiting_publication";return out
    rows=d.get("rows") or []
    keys=sorted(str(r.get("symbol")) for r in rows if isinstance(r,dict) and r.get("status")=="verified")
    out["stored_state"]="matched" if keys==["LRCX","NVDA","SMCI"] and len(rows)==3 and d.get("status") in ("verified","previous") else "partial"
    return out
