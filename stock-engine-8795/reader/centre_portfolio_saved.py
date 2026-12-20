"""Project one immutable #1 comparison from existing, dated portfolio evidence."""
from __future__ import annotations

from datetime import datetime, timezone, timedelta
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo
import math
import re

SYDNEY=ZoneInfo("Australia/Sydney")
BROKERS={"ibkr":"IBKR","moomoo_au":"Moomoo AU","moomoo_sg":"Moomoo SG","webull_au":"Webull AU","angelone":"Angel One"}
MEASURES={
    "broker_net_liquidation":"Broker net liquidation value",
    "broker_net_assets":"Broker net assets",
    "local_securities_plus_cash_estimate":"Estimated securities + cash (not broker NAV)",
    "other_reported_account_value":"Saved account value (NAV not verified)",
    "demat_shares_only":"Shares only; cash and liabilities unverified",
}


def stamp(v):
    if not isinstance(v,str):return None
    try:
        t=datetime.fromisoformat(v.replace("Z","+00:00"))
        return t.astimezone(timezone.utc) if t.tzinfo is not None else None
    except (ValueError,OverflowError):return None


def number(v):
    return v if type(v) in (int,float) and abs(v)<=1e15 and math.isfinite(v) else None


def money(v,signed=False):
    n=number(v)
    if n is None:return None
    return ("-" if n<0 else "+" if signed and n>0 else "")+"A$"+f"{abs(n):,.2f}"


def safe(v,limit=120):
    return v[:limit] if isinstance(v,str) else None


def _alignment(g,now):
    e=g.get("estimate_evidence") or {}
    a,b=stamp(g.get("as_of_start")),stamp(g.get("as_of_end"))
    value=number(g.get("estimate_aud"))
    parts=e.get("components") or []
    if (value is None or g.get("estimate_status") not in ("current","last_aligned") or a is None or b is None
         or b>now or a>b or b-a>timedelta(hours=2)
         or a.astimezone(SYDNEY).date()!=now.astimezone(SYDNEY).date()
         or b.astimezone(SYDNEY).date()!=now.astimezone(SYDNEY).date()
         or stamp(e.get("as_of_start"))!=a or stamp(e.get("as_of_end"))!=b
         or not isinstance(parts,list) or len(parts)!=len(BROKERS)):
        return None
    rows=[];cents=Decimal(0);clocks=[];seen=set()
    for x in parts:
        if not isinstance(x,dict):return None
        k=x.get("key"); basis=x.get("measure"); observed=stamp(x.get("as_of")); v=number(x.get("amount_aud"))
        if (k not in BROKERS or k in seen or basis not in MEASURES or
            observed is None or not a<=observed<=b or v is None):
            return None
        rows.append([BROKERS[k],MEASURES[basis],money(v),observed.isoformat()])
        seen.add(k);clocks.append(observed)
        cents+=Decimal(str(v))
    if min(clocks)!=a or max(clocks)!=b or abs(cents-Decimal(str(value)))>Decimal("0.03"):
        return None
    return rows,a.isoformat(),b.isoformat()


def report(p,*,now=None):
    now=now or datetime.now(timezone.utc)
    result={"title":"Global portfolio · saved comparison","source_kind":"Dated local broker records",
            "source_at":None,"status":"blocked","mode":"Save from existing snapshots",
            "summary":"No verified five-broker capture dated today can be saved as today’s comparison.",
            "metrics":[],"columns":[],"rows":[],"notes":[
                 "No older total was used to stand in for today's data. Existing saved comparisons are unchanged.",
                 "No broker was refreshed and the live CLI was not run."]}
    g=p.get("aggregate") or {}
    checked=_alignment(g,now)
    if checked is None:return result
    rows,start,end=checked
    last=g.get("estimate_status")=="last_aligned"
    result.update(status="partial" if last else "complete",source_at=end,
        summary=("Saved today’s last verified aligned capture. Individual broker readings may be newer." if last else
                 "Saved the verified five-broker estimate and the dates of its underlying records."),
        metrics=[{"label":"Estimated total (AUD)","value":money(g["estimate_aud"])},
                 {"label":"Aligned capture start","value":start},{"label":"Aligned capture end","value":end},
                 {"label":"Reference FX date","value":safe(g.get("fx_date"))},
                 {"label":"Net sale proceeds","value":"Not verified"}],
        columns=["Broker","Valuation basis","Value included (AUD)","Source capture"],
        rows=rows,notes=[
            "Each amount in the estimate uses the same aligned window. The exact JSON retains the underlying cents; display rounding may differ by A$1.",
            "This is an estimated brokerage valuation, not household net worth or confirmed sale proceeds.",
            "Broker changes and open P&L below use their own saved clocks. They are not adjustments to the estimate.",
            "No broker, original CLI, login, alert, or order was run. Zerodha is excluded."])
    perf=p.get("performance") or {}
    brokers={x.get("key"):x for x in (p.get("brokers") or []) if isinstance(x,dict)}
    open_lots={x.get("broker_key"):x for x in (perf.get("brokers") or []) if isinstance(x,dict)}
    details=[]
    for key,name in BROKERS.items():
        b=brokers.get(key,{})
        o=open_lots.get(key,{})
        m=b.get("market_move") or {}
        verified_nse=m.get("status")=="verified" and b.get("status")=="current" and key=="angelone"
        move=money(b.get("change_aud"),True) if safe(b.get("prior_date")) else None
        nse=money(m.get("change_aud"),True) if verified_nse else None
        coverage=f"{o['covered_positions']}/{o['total_positions']}" if type(o.get("covered_positions")) is int and type(o.get("total_positions")) is int else None
        details.append([name,safe(b.get("as_of")),move,safe(b.get("prior_date")) if move is not None else None,nse,
            safe(m.get("prior_date")) if nse is not None else None,safe(m.get("current_date")) if nse is not None else None,
            money(o.get("gain_aud"),True),coverage,safe(o.get("as_of"))])
    result["appendices"]=[{
        "title":"Latest saved broker movements and open P&L","source_kind":"Independent broker receipts; timestamps are shown per row",
        "source_at":None,"status":"partial","summary":"Movement and open P&L are separate from the aligned account valuation.",
        "columns":["Broker","Broker observation","Balance change (AUD)","Balance compared with","NSE price move (AUD)",
                   "NSE prior session","NSE current session","Open P&L (AUD)","Matched holdings","Open P&L capture"],
        "rows":details,"notes":["A missing move or cost is unknown. An NSE price move is not a balance change or a realized return."]}]
    positions=p.get("positions") or []
    if positions and len(positions)<=4000:
        holding_rows=[]
        for x in positions:
            if not isinstance(x,dict) or x.get("broker_key") not in BROKERS:continue
            m=x.get("open_position_pnl") or {}
            holding_rows.append([safe(x.get("symbol"),48),BROKERS[x["broker_key"]],number(x.get("shares")),
                safe(x.get("currency"),3),money(x.get("market_value_aud")),money(m.get("cost_aud")),
                money(m.get("gain_aud"),True),safe(x.get("as_of")),safe(m.get("cost_as_of"))])
        if holding_rows:
            result["appendices"].append({
                "title":"Latest saved holdings for comparison","source_kind":"Broker holdings and matching cost receipts",
                "source_at":None,"status":"partial","summary":"Positions and matched open cost, with each source capture.",
                "columns":["Ticker","Broker","Units","Currency","Market value (AUD)","Matched cost (AUD)",
                           "Open P&L (AUD)","Holding capture","Cost capture"],
                "rows":holding_rows,"notes":["Holdings do not include unverified cash or margin. A blank cost or gain is not zero."]})
    return result


def _balance_amount(v):
    if not isinstance(v,str) or not v or len(v)>28:return None
    # Only the application's exact cents output, not a free-form label.
    if not re.fullmatch(r"-?A\$[0-9,]+\.[0-9]{2}",v):
        return None
    try:return Decimal(v.replace("A$","").replace(",",""))
    except InvalidOperation:return None


def _comparison_amount(n,signed=False):
    return ("-" if n<0 else "+" if signed and n>0 else "")+"A$"+f"{abs(n):,.2f}"


def _comparison_key(r):
    if (r.get("status") not in ("complete","partial") or r.get("mode")!="Save from existing snapshots"
            or r.get("columns")!=["Broker","Valuation basis","Value included (AUD)","Source capture"]):
        return None
    rows=r.get("rows") or []
    if len(rows)!=len(BROKERS):return None
    by_name={}
    for row in rows:
        if not isinstance(row,list) or len(row)!=4:return None
        n,b,v,t=row
        amount=_balance_amount(v); clock=stamp(t)
        if n not in BROKERS.values() or n in by_name or b not in MEASURES.values() or amount is None or clock is None:return None
        by_name[n]=(b,amount,clock)
    total=next((_balance_amount(m.get("value")) for m in r.get("metrics",[]) if m.get("label")=="Estimated total (AUD)"),None)
    cap=stamp(r.get("source_at"))
    if total is None or cap is None or max(x[2] for x in by_name.values())!=cap or abs(total-sum(x[1] for x in by_name.values()))>Decimal("0.03"):
        return None
    return by_name,total,cap


def with_prior_comparison(current,previous):
    """Compare against the latest earlier integrity-verified #1 of the same scope.
    Each earlier row keeps its original currency-converted valuation basis and read time.
    """
    current_key=_comparison_key(current)
    if current_key is None:return current
    now_rows,now_total,now_capture=current_key
    baseline=None
    for run,item in previous:
        checked=_comparison_key(item)
        if checked is None or run.get("option")!="1" or stamp(run.get("finished_at")) is None:continue
        before_rows,before_total,before_capture=checked
        if before_capture>now_capture or any(before_rows[n][0]!=v[0] or before_rows[n][2]>v[2] for n,v in now_rows.items()):
            continue
        baseline=(run,before_rows,before_total,before_capture)
        break
    metrics=list(current.get("metrics",[]))
    notes=list(current.get("notes",[]))
    if baseline is None:
        metrics.append({"label":"Earlier #1 baseline","value":"No earlier comparable saved #1" if previous else "No earlier saved #1 baseline"})
    else:
        run,prior_rows,prior_total,prior_capture=baseline
        metrics.extend([
            {"label":"Earlier #1 saved","value":safe(run.get("finished_at"))},
            {"label":"Earlier broker capture","value":prior_capture.isoformat()},
            {"label":"Earlier estimated total (AUD)","value":_comparison_amount(prior_total)},
        ])
        unchanged=all(v[2]==prior_rows[n][2] for n,v in now_rows.items())
        if unchanged:
            if now_total==prior_total and all(v[1]==prior_rows[n][1] for n,v in now_rows.items()):
                metrics.append({"label":"Compared with saved #1","value":"Same broker readings; source time unchanged"})
            else:
                notes.append("A value changed at an unchanged source clock. This is not a new observed balance move, so no difference is reported.")
        else:
            metrics.append({"label":"Estimate difference (AUD)","value":_comparison_amount(now_total-prior_total,True)})
            notes.append("The two saves use matching broker valuation bases and their own dated FX. Their difference can include cash flows and FX; it is not investment P&L.")
    return {**current,"metrics":metrics,"notes":notes}
