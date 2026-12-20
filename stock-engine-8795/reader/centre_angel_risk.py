"""Local Angel One position-risk evidence; no broker requests or sell actions.

The original Option 15 guard excludes Angel One, so no original engine score,
stop, priority, tax-lot P&L or armed protection is inferred. Optional historical
Wilder ATR uses exactly named cached daily candles. It is research context only;
the adjustment basis is not attested and the engine's other inputs are missing.
"""
from __future__ import annotations

import ast
from datetime import datetime, time, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path
import re
from zoneinfo import ZoneInfo

INDIA=ZoneInfo("Asia/Kolkata")
UTC=timezone.utc
STALE_AFTER=timedelta(hours=36)
MAX_CACHE_BYTES=2*1024*1024
MAX_ROWS=800
MAX_LOOKUPS=24
MAX_CANDLES=8000
ATR_PERIOD=14
_REVIEWED_ATR_AST_SHA256="3149224ce53b289d6dd57cdbf678408b1609f7e69134321284788e119d79ee17"
_SYMBOL=re.compile(r"[A-Z0-9][A-Z0-9&._-]{0,31}\Z")

_ENGINE_GAPS=(
    "Opening lot dates unavailable", "ATR at entry unavailable",
    "Post-entry high-water marks unverified", "Split-adjusted cost and mark parity unverified",
    "No matching guarded Option 15 risk result",
)
_RISK_METHOD=("Review evidence only. No legacy login or combined India broker path was invoked. "
              "Original Option 15 output, when available, is a separate guarded snapshot; none of "
              "these Angel One rows has an original guarded exit diagnostic.")
_ATR_LABEL=("Historical TradingView daily candles only. Wilder ATR matches the engine's reviewed formula, "
            "not its live or adjusted yfinance inputs, and is not an exit score, risk limit or stop.")
_MARK_LABEL=("Mark vs cost is price-only in INR, before fees, tax, cash flows or corporate-action reconciliation. "
             "Position share uses total marked Demat holdings only, not account NAV or the wider portfolio.")

def _num(x):
    return float(x) if type(x) in (int,float) and abs(x)<=1e15 and math.isfinite(x) else None

def _pos(x):
    v=_num(x)
    return v if v is not None and v>0 else None

def _stamp(x):
    if not isinstance(x,str) or len(x)>45:return None
    try:
        d=datetime.fromisoformat(x.replace("Z","+00:00"))
        return d.astimezone(UTC) if d.utcoffset() is not None else None
    except (TypeError,ValueError,OverflowError):
        return None

def _bounded(path,limit=MAX_CACHE_BYTES):
    # Fixed paths and strict symbol components; do not follow symlinked inputs.
    if not path.is_file() or path.is_symlink() or path.parent.is_symlink():raise OSError("No usable fixed source")
    with path.open("rb") as f: x=f.read(limit+1)
    if len(x)>limit:raise ValueError("Source exceeds audit bound")
    return x

def _normalized_def(node):
    if ast.get_docstring(node,clean=False) is not None:
        node.body=node.body[1:]
    return ast.unparse(node)

def _atr_signature(stocks):
    """Read the explicit original alias and pure function, without importing the engine."""
    engine=ast.parse(_bounded(stocks/"tradingview"/"signal_engine"/"sell_engine.py"))
    legacy=ast.parse(_bounded(stocks/"tradingview"/"sell"/"sell_strategy.py"))
    def assigned(tree,name):
        values=[ast.unparse(n.value) for n in tree if isinstance(n,ast.Assign)
                and any(isinstance(t,ast.Name) and t.id==name for t in n.targets)]
        if len(values)!=1:raise ValueError("Audit definition count changed")
        return values[0]
    def func(tree,name):
        vals=[_normalized_def(n) for n in tree if isinstance(n,ast.FunctionDef) and n.name==name]
        if len(vals)!=1:raise ValueError("Audit definition count changed")
        return vals[0]
    cl=[n for n in engine.body if isinstance(n,ast.ClassDef) and n.name=="SellEngine"]
    if len(cl)!=1:raise ValueError("Audit class count changed")
    imports=[ast.unparse(n) for n in legacy.body if isinstance(n,ast.ImportFrom)
             and any(a.name=="SellEngine" for a in n.names)]
    if len(imports)!=1:raise ValueError("Audit import count changed")
    data=[assigned(engine.body,"ATR_PERIOD"),func(engine.body,"compute_atr"),
          assigned(cl[0].body,"compute_atr"),imports[0],assigned(legacy.body,"ATR_PERIOD"),
          func(legacy.body,"compute_atr")]
    return hashlib.sha256("\n".join(data).encode()).hexdigest()

def _atr_matches(stocks):
    try:return _atr_signature(stocks)==_REVIEWED_ATR_AST_SHA256
    except (OSError,ValueError,SyntaxError,TypeError,RecursionError,UnicodeError):return False

def _wilder_atr(rows,period=ATR_PERIOD):
    """Scalar equivalent of the reviewed SellEngine.compute_atr for finite OHLC."""
    if len(rows)<period+1:return None
    tr=[max(cur[1]-cur[2],abs(cur[1]-prev[3]),abs(cur[2]-prev[3])) for prev,cur in zip(rows,rows[1:])]
    ata=sum(tr[:period])/period
    for a in tr[period:]:ata=(ata*(period-1)+a)/period
    return round(ata,4)

def _market_key(symbol,exchange):
    if exchange not in ("NSE","BSE"):return None
    # Use the exchange in the connector receipt, never legacy's default NSE.
    if symbol.endswith("-EQ"):
        code=symbol[:-3]
    elif re.search(r"-(?:BE|BZ|BL|SM|ST|MF|SG|GB|GS|N[0-9]|[A-Z]{2})\Z",symbol):
        return None  # Do not convert a different or ambiguous trading series.
    else:
        code=symbol
    return f"{exchange}:{code}" if _SYMBOL.fullmatch(code) else None

def _history(stocks,key,as_of):
    if key is None:return {"history_state":"symbol_unverified"}
    candidate=stocks.parent/".config"/"win-shadow"/"tv-bars-cache"/(key.replace(":","_")+"__1D.json")
    if not candidate.is_file():return {"history_state":"daily_candles_unavailable"}
    try:
        x=json.loads(_bounded(candidate))
        if (not isinstance(x,dict) or x.get("schema")!="WIN_TV_CANDLES_CACHE_V1"
                or x.get("symbol")!=key or x.get("timeframe")!="1D" or x.get("full_history_loaded") is not True):
            raise ValueError("Cache identity")
        st=x.get("fetched_at_ms")
        if type(st) is not int or st<0:raise ValueError("Cache clock")
        observed=datetime.fromtimestamp(st/1000,tz=UTC)
        if observed>as_of:return {"history_state":"observed_after_holdings"}
        candles=x.get("candles")
        count=x.get("candle_count")
        if not isinstance(candles,list) or len(candles)>MAX_CANDLES or type(count) is not int or count!=len(candles):
            raise ValueError("Cache coverage")
        days=[]
        previous=None
        for c in candles:
            if not isinstance(c,dict) or type(c.get("time")) is not int:raise ValueError("Candle time")
            t=datetime.fromtimestamp(c["time"],tz=UTC)
            local=t.astimezone(INDIA)
            day=local.date()
            if t>observed or (previous is not None and day<=previous):
                raise ValueError("Duplicate or future control bar")
            previous=day
            high,low,close,op=(_pos(c.get(k)) for k in ("high","low","close","open"))
            if any(v is None for v in (high,low,close,op)) or not low<=min(close,op)<=max(close,op)<=high:
                raise ValueError("Inconsistent OHLC")
            # Exclude an incomplete same-date candle conservatively unless the read was
            # made at or after 16:00 India time. This is a report cutoff, not an exchange feed.
            close_check=datetime.combine(day,time(16),tzinfo=INDIA)
            if min(observed,as_of)>=close_check:
                days.append((t,high,low,close))
        if not days:return {"history_state":"no_completed_daily_candles"}
        last=days[-1][0]
        if as_of-last>timedelta(days=7):return {"history_state":"daily_candles_too_old","history_day":last.astimezone(INDIA).date().isoformat(),"history_observed_at":observed.isoformat()}
        # Same one-year lookback convention as Option 15; provider/adjustment may differ.
        window=[c for c in days if c[0]>=last-timedelta(days=365)]
        atr=_wilder_atr(window)
        if atr is None:return {"history_state":"insufficient_daily_bars"}
        close=days[-1][3]
        pct=_num(atr/close*100)
        if pct is None:return {"history_state":"daily_candle_evidence_invalid"}
        return {"history_state":"historical","history_day":last.astimezone(INDIA).date().isoformat(),
                "technical_evidence_at":last.isoformat(),"history_observed_at":observed.isoformat(),
                "atr_14_daily_inr":atr,"atr_14_pct_of_close":round(pct,2),
                "historical_close_inr":close,"history_currency":"INR",
                "history_bars":len(window),"history_basis":"TradingView cached daily closing bars; split/dividend basis unverified"}
    except (AttributeError,OverflowError,ValueError,TypeError,RecursionError,OSError):
        return {"history_state":"daily_candle_evidence_invalid"}

def _holding(row):
    if not isinstance(row,dict) or row.get("currency")!="INR":return None
    symbol=row.get("symbol");qty=row.get("shares")
    if (not isinstance(symbol,str) or not _SYMBOL.fullmatch(symbol)
            or type(qty) is not int or qty<=0 or qty>1e10):return None
    exch=row.get("exchange")
    if exch not in ("NSE","BSE"):exch=None
    mark=_pos(row.get("current_price")); cost=_pos(row.get("entry_price"))
    mv=_pos(row.get("market_value")); basis=row.get("market_value_basis")
    mathematically_derived=_pos(qty*mark) if mark is not None else None
    if (basis=="quantity_times_price" and (mv is None or mathematically_derived is None or
            not math.isclose(mv,mathematically_derived,abs_tol=.05,rel_tol=1e-5)) or
            basis not in ("quantity_times_price","broker_reported") or mv is None):
        mv=basis=None
    gain=_num((mark/cost-1)*100) if mark is not None and cost is not None else None
    local_change=_num(qty*(mark-cost)) if mark is not None and cost is not None else None
    return dict(symbol=symbol,exchange=exch,market_symbol=_market_key(symbol,exch),currency="INR",
                shares=qty,current_price=mark,entry_price=cost,market_value=mv,market_value_basis=basis,
                exposure_pct=None,gain_pct=round(gain,3) if gain is not None else None,
                price_only_change_inr=round(local_change,2) if local_change is not None else None,
                history_day=None,history_observed_at=None,technical_evidence_at=None,
                atr_14_daily_inr=None,atr_14_pct_of_close=None,
                risk_state="withheld",status="evidence_gap")

def angel_risk(snapshot:dict,stocks:Path,*,now=None)->dict:
    """Inspect a verified-view projection of the captured Angel One Demat ledger.
    
    Produces a private display-only report structure; does not refresh holdings,
    cache, config or authentication, open any broker connection or run exits.
    """
    stocks=Path(stocks)
    now=now or datetime.now(UTC)
    out=dict(status="unavailable",reason="No verified Angel One Demat capture available for risk review.",
             as_of=None,holdings_checked=0,engine_positions=0,historical_atr_count=0,value_inr=None,
             marked_count=0,rows=[],notes=[_RISK_METHOD,_MARK_LABEL])
    if not isinstance(snapshot,dict) or snapshot.get("status") not in ("current","stale","partial"):return out
    clock=_stamp(snapshot.get("as_of"))
    if clock is None or clock>now+timedelta(seconds=5):return out
    out["as_of"]=clock.isoformat()
    raw=snapshot.get("rows")
    if not isinstance(raw,list) or len(raw)>MAX_ROWS:return out
    rows=[];seen=set()
    for source in raw:
        r=_holding(source)
        if r is None:continue
        key=(r["symbol"],r["exchange"])
        if key in seen:continue
        seen.add(key);rows.append(r)
    rows.sort(key=lambda r:(r["market_value"] is None,-(r["market_value"] or 0),r["symbol"],r["exchange"] or ""))
    marked=sum(r["market_value"] is not None for r in rows)
    verification_total=_num(math.fsum(r["market_value"] for r in rows if r["market_value"] is not None))
    basis_total=_num(snapshot.get("value_inr"))
    coverage=(snapshot["status"]!="partial" and len(rows)==len(raw)==snapshot.get("holding_count")==marked==snapshot.get("marked_count")
              and basis_total is not None and verification_total is not None and
              math.isclose(basis_total,verification_total,rel_tol=0,abs_tol=.05))
    stale=(snapshot.get("status")=="stale" or snapshot.get("is_stale") is True or now-clock>STALE_AFTER)
    have_approved_atr=bool(rows) and _atr_matches(stocks)
    notes=out["notes"]
    if have_approved_atr:notes.append(_ATR_LABEL)
    elif rows:notes.append("Historical ATR withheld: the installed Option 15 ATR formula could not be matched to the reviewed version.")
    for i,r in enumerate(rows):
        if coverage and basis_total>0:r["exposure_pct"]=round(r["market_value"]/basis_total*100,2)
        gaps=list(_ENGINE_GAPS)
        if r["current_price"] is None:gaps.insert(0,"Broker mark unavailable")
        if r["entry_price"] is None:gaps.insert(0,"Reported average cost unavailable")
        if r["market_value"] is None:gaps.insert(0,"Position value unavailable or did not reconcile")
        if r["market_symbol"] is None:gaps.insert(0,"Exact exchange and trading symbol not verified")
        if stale:gaps.insert(0,"Broker capture is stale")
        gaps.append("Current split-adjusted own-instrument daily history not verified")
        r["risk_reason"]=r["reason"]="; ".join(gaps)+"."
        r["gaps"]=gaps
        if not have_approved_atr:r["history_state"]="atr_rules_unverified"
        elif i>=MAX_LOOKUPS:r["history_state"]="history_lookup_limit"
        else:r.update(_history(stocks,r["market_symbol"],clock))
    historical=sum(r["history_state"]=="historical" for r in rows)
    if not coverage:notes.append("Aggregate INR value and exposure percentages withheld: Demat row/mark coverage or the reported total did not reconcile.")
    if stale:notes.append("The broker capture is older than the current-evidence window; refresh before relying on its marks.")
    if rows:
        reason=(f"{len(rows)} Angel One holdings checked, {marked} marked; full sell diagnostics withheld. "
                "Verify original entry lots, entry volatility, high-water marks and split-adjusted daily pricing before treating this as guarded coverage.")
    elif coverage and not raw:
        reason="The complete Angel One capture had no Demat holdings. No exit diagnostics were run."
    else:
        reason="No validated holdings can be checked from this Angel One capture."
    return {**out,"status":"stale" if stale else "partial" if rows or coverage else "unavailable","reason":reason,
            "holdings_checked":len(rows),"marked_count":marked,"historical_atr_count":historical,
            "value_inr":basis_total if coverage else None,"rows":rows,
            "notes":notes}
