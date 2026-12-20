"""Risk and saved-report projections of the common portfolio. No broker or engine writes."""
from collections import Counter,defaultdict
from datetime import date,datetime,timedelta,timezone
from zoneinfo import ZoneInfo
import math
import re
from centre_market_mark import INDIA,same_holdings_window

SYDNEY=ZoneInfo("Australia/Sydney")
BROKER_KEYS={"IBKR":"ibkr","Moomoo-AU":"moomoo_au","Moomoo-SG":"moomoo_sg","Webull":"webull_au"}
PREFIX={"AUD":{"AU","ASX"},"USD":{"US","NASDAQ","NYSE","AMEX","ARCA","NYSEARCA","BATS","CBOE"},
        "JPY":{"JP","TSE","TYO"},"HKD":{"HK","HKEX"},"SGD":{"SG","SGX"},
        "KRW":{"KR","KRX","KOSPI","KOSDAQ"}}
CODE=re.compile(r"[A-Z0-9][A-Z0-9._/&-]{0,31}\Z")

def clock(v):
    if not isinstance(v,str):return None
    try:
        t=datetime.fromisoformat(v.replace("Z","+00:00"))
        return t.astimezone(timezone.utc) if t.tzinfo is not None else None
    except (TypeError,ValueError,OverflowError):return None

def num(v,positive=False):
    if type(v) not in (int,float):return None
    try:
        f=float(v)
        return f if math.isfinite(f) and abs(f)<1e15 and (not positive or f>0) else None
    except (ValueError,OverflowError):return None

def ticker(symbol,currency):
    if not isinstance(symbol,str) or currency not in PREFIX:return None
    prefix=PREFIX[currency]; code=symbol.upper()
    if ":" in code:
        a,code=code.split(":",1)
        if a not in prefix:return None
    elif "." in code and code.split(".",1)[0] in prefix:code=code.split(".",1)[1]
    if not CODE.fullmatch(code):return None
    return code.lstrip("0") or "0" if currency=="HKD" and code.isdigit() else code

def same_window(left,right):
    a,b=clock(left),clock(right)
    return bool(a and b and a.astimezone(SYDNEY).date()==b.astimezone(SYDNEY).date() and abs(a-b)<=timedelta(hours=2))

def _brief(v):
    return v[:300] if isinstance(v,str) and v else None

def with_risk(p,guard,angel_risk,market=None,*,now=None):
    """Co-render, never conflate, marks and risk. Require unique instrument and quantity."""
    now=now or datetime.now(timezone.utc)
    angel=next((b for b in p.get("brokers",[]) if b.get("key")=="angelone"),{})
    market=_verified_market(market,angel.get("as_of")) if angel.get("status")=="current" else {}
    release=guard.get("generated_at"); signed=clock(release)
    guard_ok=bool(guard.get("status")=="COMPLETE" and signed and timedelta(0)<=now-signed<=timedelta(hours=36))
    ts=guard.get("snapshot_times") or {}
    gtime=lambda k:ts.get("ibkr" if k=="ibkr" else "local")
    raw=guard.get("rows") or [] if guard_ok else []
    original=defaultdict(list); gc=defaultdict(Counter)
    for r in raw:
        k=BROKER_KEYS.get(r.get("broker"));c=r.get("currency")
        if not k or r.get("status") not in ("REVIEW_ONLY","DATA_GAP"):continue
        gc[k][r["status"]]+=1
        code=ticker(r.get("symbol"),c)
        if code:original[k,c,code].append(r)
    ao=defaultdict(list); mv=defaultdict(list)
    akey=lambda r:(r.get("symbol"),r.get("exchange"),r.get("shares"))
    gkey=lambda r:(r.get("broker_key"),r.get("currency"),ticker(r.get("symbol"),r.get("currency")))
    for r in angel_risk.get("rows") or []:ao[akey(r)].append(r)
    for r in market.get("rows") or []:
        if market.get("status")=="verified":mv[(r.get("symbol"),r.get("exchange"),r.get("shares"))].append(r)
    match_count=Counter(gkey(x) for x in p.get("positions",[]));out=[]
    for row in p.get("positions",[]):
        v=dict(row); k=v["broker_key"]
        risk=dict(status="not_covered",as_of=None,analysis_at=None,cause="No comparable guarded record for this holding.")
        if k=="angelone":
            ar=ao.get(akey(v),[])
            r=ar[0] if len(ar)==1 else {}
            risk=dict(status="data_gap",as_of=angel_risk.get("as_of"),analysis_at=None,
                      cause=_brief(r.get("risk_reason") or angel_risk.get("reason")) or "Original sell evidence is incomplete.")
            if r.get("history_day"):
                risk["research_at"]=r["history_day"];risk["historical_atr_inr"]=num(r.get("atr_14_daily_inr"),True)
            v["exposure_pct"]=num(r.get("exposure_pct"))
            mm=mv.get(akey(v),[])
            if (len(mm)==1 and v.get("exchange")=="NSE" and num(v.get("current_price"),True) is not None
                and num(mm[0].get("current_price"),True)==num(v.get("current_price"),True)
                and clock(market.get("holdings_as_of") or market.get("as_of"))==clock(v.get("as_of")) and clock(v.get("as_of")) is not None):
                v["market_move"]={**mm[0],**{label:market.get(label) for label in
                    ("status","prior_date","current_date","as_of","holdings_as_of","fx_date")}}
        elif k in BROKER_KEYS.values():
            hits=original.get(gkey(v),[])
            r=hits[0] if len(hits)==1 and match_count[gkey(v)]==1 else {}
            qty=num(v.get("shares"),True); prior=num(r.get("shares"),True)
            if qty is not None and prior is not None and math.isclose(qty,prior,rel_tol=1e-9,abs_tol=1e-9) and same_window(v.get("as_of"),gtime(k)):
                status="review_only" if r["status"]=="REVIEW_ONLY" else "data_gap"
                risk=dict(status=status,as_of=gtime(k),analysis_at=release,
                          cause=_brief(r.get("reason")) or "Original guarded diagnostic, not executable.")
                if status=="review_only":
                    risk["action"]=_brief(r.get("engine_action"));risk["stop"]=num(r.get("effective_stop_diagnostic"),True)
                basis=num(r.get("entry_price"),True);mark=num(v.get("current_price"),True)
                if basis is not None and v.get("entry_price") is None:
                    v.update(entry_price=basis,cost_source="Broker cost from matched guard receipt",cost_as_of=gtime(k))
                    gain=num((mark/basis-1)*100) if mark is not None else None
                    v["gain_pct"]=round(gain,2) if gain is not None else None
            elif not guard_ok:risk["cause"]="Original guard incomplete or older than 36 hours."
            elif len(hits)>1 or match_count[gkey(v)]>1:risk["cause"]="Similar positions cannot be matched uniquely."
            elif r:risk["cause"]="Holding quantity or receipt time does not match the guard."
        v["risk"]=risk;out.append(v)

    brokers=[]
    for original_broker in p.get("brokers",[]):
        b=dict(original_broker); k=b["key"]; count=b.get("holding_count")
        if k=="angelone":
            risk=dict(status="data_gap" if count is not None else "not_covered",analysed=0 if count is not None else None,
                      coverage=count,data_gaps=count,as_of=angel_risk.get("as_of"),analysis_at=None,
                      reason=_brief(angel_risk.get("reason")) or "Original guarded sell diagnostics unavailable for Angel One.")
            if market.get("status")=="verified":
                b["market_move"]={key:value for key,value in market.items() if key!="rows"}
        else:
            stats=gc[k]; covered=sum(stats.values()); ok=bool(covered and guard_ok and same_window(b.get("as_of"),gtime(k)))
            matching=[r["risk"]["status"] for r in out if r["broker_key"]==k] if ok and out else []
            analysed=sum(r in ("review_only","data_gap") for r in matching) if matching else covered if ok else None
            status="not_covered" if not ok else "partial" if matching and analysed!=count else "guarded"
            risk=dict(status=status,analysed=analysed,coverage=count,
                      data_gaps=matching.count("data_gap") if matching else stats["DATA_GAP"] if ok else None,
                      unmatched=max(0,count-analysed) if count is not None and analysed is not None else None,
                      as_of=gtime(k),analysis_at=release,
                      reason="Original guarded analysis; only matched instruments get position detail." if ok else "No current matching guard.")
        b["risk"]=risk;brokers.append(b)
    return {**p,"brokers":brokers,"positions":out,"risk":{
        "source_at":release,"source_status":"current" if guard_ok else "unavailable",
        "original_guarded_positions":len(raw) if guard_ok else None,
        "original_guarded_gap_count":sum(c["DATA_GAP"] for c in gc.values()) if guard_ok else None,
        "angel":{k:v for k,v in angel_risk.items() if k!="rows"},
        "note":"Guarded readings and broker marks are separate evidence. No active stop or order is inferred."}}


def _aud(v):
    n=num(v);return "A$"+f"{n:,.2f}" if n is not None else None

def _day(v):
    if not isinstance(v,str):return None
    try:
        day=date.fromisoformat(v)
        return day if day.isoformat()==v else None
    except ValueError:return None

def _prior(v,observed):
    prev,stamp=_day(v),clock(observed)
    return bool(prev and stamp and prev<stamp.astimezone(SYDNEY).date())

def _verified_market(m,observed):
    if not isinstance(m,dict) or m.get("status")!="verified" or num(m.get("change_aud")) is None:return {}
    a,b=_day(m.get("prior_date")),_day(m.get("current_date"))
    when=clock(observed)
    original=clock(m.get("as_of"))
    corroborated=clock(m.get("holdings_as_of") or m.get("as_of"))
    return m if (when and when==corroborated and same_holdings_window(original,when)
            and a and b and 1<=(b-a).days<=7 and b<=original.astimezone(INDIA).date()) else {}

def _move_snapshot(b):
    return (_aud(b.get("change_aud")),b.get("prior_date")) if _prior(b.get("prior_date"),b.get("as_of")) else (None,None)

def _move_summary(b):
    value,prior=_move_snapshot(b)
    if value is not None:
        return value+" · Balance change, vs "+prior
    m=_verified_market(b.get("market_move"),b.get("as_of")) if b.get("status")=="current" else {}
    if m:
        return _aud(m["change_aud"])+" · NSE price move, "+m["prior_date"]+" to "+m["current_date"]
    return None


def filed_portfolio(view):
    ag=view.get("aggregate") or {}; when=ag.get("as_of_end") or view.get("as_of")
    basis=view.get("brokers") or []; covered=ag.get("estimate_aud") is not None
    state={"current":"current","stale":"stale","last_aligned":"stale","partial":"partial","incomplete":"partial"}.get(ag.get("estimate_status"),"unavailable")
    cells=[]
    for b in basis:
        r=b.get("risk") or {};move=_verified_market(b.get("market_move"),b.get("as_of")) if b.get("status")=="current" else {}
        balance,prior=_move_snapshot(b)
        cells.append([b.get("name"),_aud(b.get("value_aud")),balance,prior,
                      _aud(move.get("change_aud")),b.get("basis"),b.get("as_of"),b.get("holding_count"),
                      str(r.get("status","not_covered")).replace("_"," "),move.get("prior_date"),move.get("current_date")])
    retained=ag.get("estimate_status")=="last_aligned"
    holdings_time=ag.get("marked_as_of_end")
    matrix={"title":"Portfolio coverage · all brokers","source_at":when,"status":state,
            "source_kind":"Verified broker snapshots and Angel One Demat",
            "summary":("Last aligned five-broker estimate; latest individual broker receipts can be newer." if retained else
                       "A dated estimate covers all five brokers." if covered else "A complete five-broker estimate is unavailable.")+" Zerodha is excluded.",
            "metrics":[{"label":k,"value":_aud(ag.get(v))} for k,v in (
                ("Five-broker value estimate","estimate_aud"),("Five-broker comparable change","estimate_change_aud"),
                ("Four account balance-style subtotal","accounts_subtotal_aud"),("Four-account comparable change","accounts_change_aud"),
                ("Five-broker marked holdings only","marked_aud"))],
            "columns":["Broker","AUD value","Account AUD change","Prior capture","NSE price-only move","Valuation basis","Observed at","Holdings","Risk evidence","NSE prior session","NSE current session"],
            "rows":cells,
            "notes":["Four balances plus marked Angel One Demat; Webull may be estimated. Not five-broker net liquidation.",
                     "Account movement requires comparable dated receipts. It can include cash changes and FX. NSE price movement uses current quantities, not an earlier broker receipt.",
                     "Original guarded counts above exclude Angel One; missing values are unknown, not zero.",
                     "Capture window: "+str(ag.get("as_of_start") or "unknown")+" to "+str(when or "unknown")+".",
                     "Reference FX: "+str(ag.get("fx_date") or "unavailable")+".",
                     "Marked holdings through "+str(holdings_time or "an unavailable date")+
                     (" (last aligned capture)." if ag.get("marked_status")=="last_aligned" else ".")] }
    a=next((b for b in basis if b.get("key")=="angelone"),{}); a_risk=a.get("risk") or {}; marks=[]
    parent_market=_verified_market(a.get("market_move"),a.get("as_of")) if a.get("status")=="current" else {}
    for r in view.get("positions") or []:
        if r.get("broker_key")!="angelone":continue
        rr=r.get("risk") or {}; gain=num(r.get("gain_pct"))
        change=_verified_market(r.get("market_move"),r.get("as_of")) if parent_market else {}
        if any(change.get(k)!=parent_market.get(k) for k in ("prior_date","current_date")): change={}
        earlier=r.get("prior_date") if _prior(r.get("prior_date"),r.get("as_of")) else None
        mark=num(r.get("current_price"))
        marks.append([r.get("symbol"),r.get("shares"),f"INR {mark:,.2f}" if mark is not None else None,_aud(r.get("market_value_aud")),
                      f"{gain:+.2f}%" if gain is not None else None,_aud(r.get("mark_change_aud")) if earlier else None,_aud(change.get("change_aud")),
                      rr.get("cause"),earlier,change.get("prior_date"),change.get("current_date")])
    appendix={"title":"Angel One · evidence and risk coverage","source_at":a.get("as_of"),
              "source_kind":"Angel One SmartAPI holdings and original-engine evidence audit",
              "status":("stale" if a.get("status")=="stale" else "partial") if marks else "unavailable",
              "summary":"Angel One positions are included; original stop/exit diagnostics require verified market history and lot inputs.",
              "metrics":[{"label":"Holdings","value":a.get("holding_count")},
                         {"label":"Marked holdings","value":_aud(a.get("value_aud"))},
                         {"label":"Latest change (AUD)","value":_move_summary(a)}],
              "columns":["Holding","Units","Broker mark","Marked AUD","Mark vs cost","Stored mark move","NSE price-only move","Evidence gap","Holding prior capture","NSE prior session","NSE current session"],
              "rows":marks,"notes":[a_risk.get("reason") or "Missing stop diagnostics are not broker protection.",
                 "Mark vs cost excludes fees/tax. No live order, stop, or trading recommendation."]}
    return [matrix,appendix]
