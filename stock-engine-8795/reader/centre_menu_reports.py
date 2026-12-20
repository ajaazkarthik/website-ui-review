"""Dedicated Engine Menu reports from validated local evidence. No CLI/process/broker calls."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

try:
    from . import centre_portfolio as four
except ImportError:
    import centre_portfolio as four

REPORT_SPECS = {
    "1": ("Global portfolio dashboard", "Open latest portfolio report", "Latest verified broker receipts, holdings and reference FX"),
    "2": ("India portfolio dashboard", "Open latest India report", "Latest verified Angel One demat capture and separate NSE receipt"),
    "3": ("Portfolio analytics", "Open 30-day balance analytics", "Dated daily four-account balance snapshots; latest aligned five-broker reading shown separately"),
    "4": ("Report analytics", "Open latest job analytics", "Local scheduler report-run receipts"),
    "4a": ("Comparable holdings movement", "Open latest mark attribution", "Verified fixed-quantity moves by broker; not realised or sector P&L"),
    "4c": ("Holdings analysis", "Open latest holdings report", "Saved broker holdings and matched guarded evidence"),
}
LOOKBACK_DAYS = 30


def _iso(v):
    return v.isoformat() if v is not None else None


def _money(v):
    n=four._number(v)
    return round(n,2) if n is not None and abs(n)<=1e15 else None


def _cutoff_status(state, observed, now):
    try:
        at=datetime.fromisoformat(observed)
        if at.tzinfo is None or at>now:return "unavailable"
        if state in ("current","complete","partial") and at.astimezone(four.SYDNEY).date()!=now.astimezone(four.SYDNEY).date():
            return "stale"
    except (ValueError,TypeError,OverflowError):
        if state in ("current","complete"):return "unavailable"
    return state


def _history(home, clock):
    today=clock.astimezone(four.SYDNEY).date()
    start=today-timedelta(days=LOOKBACK_DAYS-1)
    source=Path(home)/".local/share/bunny-portfolio/snapshots"
    rows=[]
    previous=None
    count=0
    for offset in range(LOOKBACK_DAYS):
        day=start+timedelta(days=offset)
        raw=four._load(source/(day.isoformat()+".json"))
        if raw is None:continue
        checked=four._checked(raw,day,clock)
        item={"day":day.isoformat(),"as_of":None,"fx_date":None,"accounts":{},"total_aud":None,
              "status":"unverified","change_aud":None,"prior_date":None}
        if checked is not None:
            total=_money(checked["value"])
            item.update(as_of=_iso(checked["as_of"]),fx_date=_iso(checked["fx"]),
                        accounts={key:_money(a["value"]) for key,a in checked["accounts"].items()},
                        total_aud=total,status="verified" if total is not None else "incomplete")
            if total is not None:
                item["_bases"]=tuple(tuple(sorted(checked["accounts"][k]["bases"].items())) for k in four.BROKERS)
                count+=1
                if previous is not None and all(checked["accounts"][k]["bases"]==previous["accounts"][k]["bases"] for k in four.BROKERS):
                    item["change_aud"]=_money(checked["value"]-previous["value"]);item["prior_date"]=_iso(previous["date"])
                elif previous is not None:item["status"]="basis_changed"
                previous=checked
        rows.append(item)
    missing=(today-datetime.fromisoformat(rows[0]["day"]).date()).days+1-len(rows) if rows else None
    newest=rows[-1] if rows else None
    last_verified=next((r for r in reversed(rows) if r["total_aud"] is not None),None)
    state=("unavailable" if not rows else "incomplete" if newest["total_aud"] is None else
           "current" if newest["day"]==today.isoformat() else "stale")
    matching=[r for r in rows if "_bases" in r and last_verified is not None and r["_bases"]==last_verified["_bases"]]
    sample=lambda r: {"day":r["day"],"total_aud":r["total_aud"]}
    high=max(reversed(matching),key=lambda r:r["total_aud"],default=None)
    low=min(reversed(matching),key=lambda r:r["total_aud"],default=None)
    cohort={"high":sample(high) if high else None,"low":sample(low) if low else None,"samples":[sample(r) for r in matching]}
    ranges=[]
    observed={r["day"] for r in rows}
    if rows and missing:
        anchor=datetime.fromisoformat(rows[0]["day"]).date()
        cursor=anchor
        while cursor<=today:
            if _iso(cursor) in observed:cursor+=timedelta(days=1);continue
            first=cursor
            while cursor<=today and _iso(cursor) not in observed:cursor+=timedelta(days=1)
            ranges.append({"first":_iso(first),"last":_iso(cursor-timedelta(days=1))})
    for item in rows:item.pop("_bases",None)
    return {"rows":list(reversed(rows)),"period_start":start.isoformat(),"period_end":today.isoformat(),
            "observed_days":len(rows),"verified_days":count,"missing_days_since_first":missing,"missing_ranges":ranges,
            "same_basis_range":cohort,"latest":newest,"last_verified":last_verified,"status":state,
            "accounts":[{"key":k,"name":v[0]} for k,v in four.BROKERS.items()]}


def _group_marked(p, field):
    groups=defaultdict(list)
    for r in p.get("positions") or ():
        v=_money(r.get("market_value_aud"))
        if v is not None:
            groups[field(r)].append(v)
    result=[{"name":name,"amount_aud":_money(four._sum(values)),"holdings":len(values)}
            for name,values in groups.items()]
    return sorted(result,key=lambda x:(-abs(x["amount_aud"] or 0),x["name"]))


def _mark_attribution(p):
    included=set(p.get("comparison_brokers") or ())
    groups=defaultdict(list)
    for r in p.get("positions") or ():
        if r.get("broker") not in included or r.get("match_status")!="comparable":continue
        v=_money(r.get("mark_change_aud"))
        if v is not None and r.get("prior_date"):
            groups[(r["broker"],r["prior_date"],r.get("as_of"))].append(v)
    return [{"broker":name,"prior_date":day,"as_of":obs,"positions":len(values),
             "change_aud":_money(four._sum(values))}
            for (name,day,obs),values in sorted(groups.items(),key=lambda v:(v[0][0],v[0][1],v[0][2] or ""))]


def _jobs(read:Callable[[],list[dict]],clock):
    rows=[]
    for r in read()[:100]:
        try:
            raw=r["generated_at"]
            when=datetime.fromisoformat(raw.replace("Z","+00:00"))
            if when.tzinfo is None:
                # This repository's report_db records datetime.now() on the
                # Sydney Mac. Do not invent an offset for a DST ambiguity.
                if r.get("run_date")!=_iso(when.date()):continue
                wall=when.replace(tzinfo=four.SYDNEY)
                if wall.utcoffset()!=wall.replace(fold=1).utcoffset():continue
                when=wall
            if when>clock or not isinstance(r["report_name"],str) or r["success"] not in (0,1):continue
            rows.append({"name":r["report_name"][:150],"as_of":_iso(when.astimezone(timezone.utc)),"success":bool(r["success"])})
        except (TypeError,ValueError,KeyError,AttributeError,OverflowError):continue
    rows.sort(key=lambda x:x["as_of"],reverse=True)
    return rows


def report(option,home,portfolio_reader,job_reader,*,now=None):
    if option not in REPORT_SPECS:raise KeyError(option)
    clock=now or datetime.now(timezone.utc)
    title,_,basis=REPORT_SPECS[option]
    result={"option":option,"title":title,"source_kind":basis,"generated_at":_iso(clock),
            "source_at":None,"status":"unavailable","notes":[]}
    if option=="4":
        jobs=_jobs(job_reader,clock)
        result.update(jobs=jobs,source_at=jobs[0]["as_of"] if jobs else None,
                      status=_cutoff_status("current",jobs[0]["as_of"],clock) if jobs else "unavailable",
                      notes=["These are scheduler run receipts; a successful job does not verify each underlying market input.",
                             "Each receipt has its own timestamp. No new run or alert is sent."])
        return result
    detail=option in ("1","2","4a","4c")
    p=portfolio_reader(detail=detail)
    g=p.get("aggregate") or {}
    if option=="2":
        angel=next((b for b in p.get("brokers",[]) if b.get("key")=="angelone"),{})
        rows=[r for r in p.get("positions",[]) if r.get("broker_key")=="angelone"]
        total=four._number(angel.get("value_inr"))
        demat=[]
        for row in rows:
            mv=four._number(row.get("market_value"))
            r=dict(row)
            r["weight_pct"]=round(mv/total*100,4) if total is not None and total>0 and mv is not None and 0<=mv<=total else None
            demat.append(r)
        # Scope the India payload itself. Do not expose unrelated brokers, cash or holdings.
        pp={"brokers":[angel] if angel else [],"positions":demat,"refresh":p.get("refresh") or {}}
        state=_cutoff_status(angel.get("status","unavailable"),angel.get("as_of"),clock)
        result.update(portfolio=pp,source_at=angel.get("as_of"),status=state,
                      notes=["Angel One demat equities only. Cash, funds, margin, intraday positions, active GTTs and net liquidation are not verified here.",
                             "INR is the native holdings value. AUD is a dated RBA reference conversion, not a broker FX quote.",
                             "A dated NSE price move is on the captured share quantities only, not an account change. Zerodha is excluded."])
        return result
    if option=="3":
        h=_history(home,clock)
        hist_clock=h["last_verified"]["as_of"] if h["last_verified"] else None
        result.update(history=h,aggregate=g,source_at=hist_clock,status=h["status"],
                      notes=["The historical series covers only complete, comparable IBKR, Moomoo AU/SG and Webull AU balance-style observations. The separately dated five-broker estimate is not backfilled into this series.",
                             "Period changes use the closest earlier verified receipt only when each broker's valuation basis matches. They can include deposits, withdrawals, cash, fees and FX. Do not read them as investment P&L, return or loss on principal.",
                             "No values are filled for missing days or invalid balances. Webull may be estimated. Angel One does not have a matching full account-balance history. Zerodha is excluded."])
        return result
    brokers=p.get("brokers") or []
    verified=[b for b in brokers if b.get("as_of") and (b.get("value_aud") is not None or b.get("holding_count") is not None)]
    clock_end=g.get("as_of_end") or p.get("as_of") or max((b["as_of"] for b in verified),default=None)
    state=(g.get("estimate_status") if g.get("estimate_aud") is not None else "partial" if verified else "unavailable")
    result.update(portfolio=p,status=_cutoff_status(state,clock_end,clock),source_at=clock_end,
                  notes=["Four broker account values plus Angel One demat equities are a mixed estimate, not five-broker net liquidation. Marked holdings exclude cash and cannot be added to that estimate.",
                         "Source clocks, scope and dated FX are retained. Zerodha is excluded. No orders, alerts or live engine actions run."])
    if option in ("1","4c"):
        result.update(exposures={"currency":_group_marked(p,lambda r:r.get("currency") or "Currency unverified"),
                                "market":_group_marked(p,lambda r:r.get("exchange") or r.get("market") or "Market not recorded")})
        result["notes"].append("Exposure totals are signed values of verified rows separately aggregated by currency or known market. Different broker clocks and unmatched rows can make them incomplete; they are not extra assets or an aligned total.")
    if option=="4a":
        rows=_mark_attribution(p)
        clock_end=max((r["as_of"] for r in rows if r["as_of"]),default=None)
        state=("current" if len({r["broker"] for r in rows})==5 and not p.get("excluded_positions") else "partial") if clock_end else "unavailable"
        state=_cutoff_status(state,clock_end,clock)
        result.update(attribution=rows,source_at=clock_end,status=state)
        result["notes"].append("Only matched unchanged quantities with verified marks enter these broker movements. This is not sector P&L or realised trading return. Standalone NSE moves are not included. Net amounts sum the saved per-position AUD amounts rounded to cents.")
    if option=="4c":
        covered=[b for b in brokers if b.get("holdings_status") in ("current","stale","partial")
                  and b.get("holding_count") is not None and b.get("as_of")]
        clock_end=max((b["as_of"] for b in covered),default=None)
        if not covered:state="unavailable"
        elif all(b["holdings_status"]=="stale" for b in covered):state="stale"
        elif len(covered)==5 and all(b["holdings_status"]=="current" for b in covered):state="current"
        else:state="partial"
        result.update(source_at=clock_end,status=_cutoff_status(state,clock_end,clock))
    return result
