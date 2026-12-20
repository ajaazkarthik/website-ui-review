"""Read-only portfolio performance evidence assembled from already verified snapshots.

Open-position marks and costs are compared on the same quantities and currency.
No broker calls, order or cost mutations, live FX lookup, or inferred principal.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date,datetime,timedelta,timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_EVEN
from pathlib import Path
import json
import os
import re
import stat
from zoneinfo import ZoneInfo

try:
    from .centre_portfolio_view import ticker, BROKER_KEYS
except ImportError:
    from centre_portfolio_view import ticker, BROKER_KEYS

SYDNEY=ZoneInfo("Australia/Sydney")
ORDER=("ibkr","moomoo_au","moomoo_sg","webull_au","angelone")
NAMES={"ibkr":"IBKR","moomoo_au":"Moomoo AU","moomoo_sg":"Moomoo SG","webull_au":"Webull AU","angelone":"Angel One"}
COST_SOURCE="Broker cost from matched guard receipt"
ANGEL_SOURCE="Angel One average cost"
CENT=Decimal("0.01")
LIMIT=Decimal("1e15")
HIDE=(
    "The five-broker estimate includes different balance/holding measures. The marked-holdings value is what the saved securities were worth, not what was invested. The gap is not a loss or a verified cash balance.",
    "Open-position profit/loss compares the same captured holdings with matched broker average cost. Both are translated at the capture's reference FX. This does not measure FX since purchase, taxable gains, realized results, or fees and distributions outside those saved inputs.",
    "Balance change is not investment profit. Lifetime and year-to-date performance require verified opening values and complete net deposits, withdrawals, transfers and FX across the period.",
)
MISSING={
    "mark_unverified":"Quantity, matching native mark, or dated AUD conversion was not verified.",
    "cost_unavailable":"No correctly matched and dated broker average cost.",
    "cost_receipt_mismatch":"Broker cost receipt did not match this holding's date or quote basis.",
    "holdings_missing":"Some positions or marks were absent from the broker receipt.",
}
FUNDING_REASONS={
    "ibkr":"Available statement periods and recent broker receipts do not cover every external cash flow or transfer since funding began.",
    "moomoo_au":"Saved CGT rows are not a funding ledger; complete cash-flow and transfer records were not verified.",
    "moomoo_sg":"Saved trade/FY rows are not funding. Lifetime external flows, account transfers and historical FX were not verified.",
    "webull_au":"The valuation may be an estimate, and the current deposit/withdrawal and transfer history is not verified end-to-end.",
    "angelone":"Current evidence is demat holdings only. Cash, net liquidation and a complete funding ledger were not verified.",
}


def _d(x,positive=False):
    if type(x) not in (int,float,Decimal): return None
    try:
        n=Decimal(str(x))
        return n if n.is_finite() and abs(n)<=LIMIT and (not positive or n>0) else None
    except (InvalidOperation,ValueError,OverflowError):return None


def _money(n):
    if n is None or not n.is_finite() or abs(n)>LIMIT:return None
    return float(n.quantize(CENT,rounding=ROUND_HALF_EVEN))


def _clock(s):
    if not isinstance(s,str):return None
    try:
        t=datetime.fromisoformat(s.replace("Z","+00:00"))
        return t.astimezone(timezone.utc) if t.tzinfo is not None else None
    except (ValueError,OverflowError):return None


def _day(s):
    try:
        out=date.fromisoformat(s)
        return out if out.isoformat()==s else None
    except (ValueError,TypeError,OverflowError):return None


def guard_cost_day(guard,now):
    times=guard.get("snapshot_times") or {}
    stamped=[_clock(times.get(k)) for k in ("ibkr","local")]
    if guard.get("status")!="COMPLETE" or _clock(guard.get("generated_at")) is None or _clock(guard["generated_at"])>now:
        return None
    days={v.astimezone(SYDNEY).date() for v in stamped if v is not None and v<=now}
    return next(iter(days)) if len(days)==1 and all(v is not None and v<=now for v in stamped) else None


def attach_costs(p,guard,now):
    """A dated matching cost is evidence about that receipt, not a current stop.
    It can still corroborate a genuinely historical same-window mark.
    """
    guard_day=guard_cost_day(guard,now)
    raw=defaultdict(list)
    for x in (guard.get("rows") or []) if guard_day is not None else []:
        broker=BROKER_KEYS.get(x.get("broker"))
        code=ticker(x.get("symbol"),x.get("currency"))
        if broker and code and x.get("status") in ("REVIEW_ONLY","DATA_GAP"):
            raw[broker,code,x["currency"]].append(x)
    def key(r):return r.get("broker_key"),ticker(r.get("symbol"),r.get("currency")),r.get("currency")
    counts=Counter(key(r) for r in p.get("positions",[]))
    rows=[]
    for r in p.get("positions",[]):
        row=dict(r); k=r.get("broker_key")
        if k=="angelone" and r.get("cost_source")==ANGEL_SOURCE:
            row.update(cost_as_of=r.get("as_of"),cost_reference_price=r.get("current_price"))
        elif k in ORDER and len(raw[key(r)])==1 and counts[key(r)]==1:
            source=raw[key(r)][0]
            qty,expected=_d(r.get("shares"),True),_d(source.get("shares"),True)
            cost=_d(source.get("entry_price"),True)
            stamp=guard["snapshot_times"].get("ibkr" if k=="ibkr" else "local")
            mark_clock=_clock(r.get("as_of"));cost_clock=_clock(stamp)
            pair=(mark_clock is not None and cost_clock is not None and mark_clock<=now and cost_clock<=now
                  and mark_clock.astimezone(SYDNEY).date()==cost_clock.astimezone(SYDNEY).date()
                  and abs(mark_clock-cost_clock)<=timedelta(hours=2))
            if pair and qty is not None and expected is not None and abs(qty-expected)<=max(qty*Decimal("1e-9"),Decimal("1e-9")) and cost is not None:
                row.update(entry_price=source["entry_price"],cost_source=COST_SOURCE,
                    cost_as_of=stamp,cost_reference_price=source.get("current_price"))
        rows.append(row)
    return {**p,"positions":rows}


def _candidate(r,now):
    k=r.get("broker_key")
    qty,price,mark,rate=(_d(r.get(x),True) for x in ("shares","current_price","market_value","fx_per_aud"))
    aud=_d(r.get("market_value_aud"))
    observed=_clock(r.get("as_of")); fx=_day(r.get("fx_date"))
    if (k not in NAMES or r.get("mark_status")!="verified" or None in (qty,price,mark,rate,aud) or not observed or
        observed>now or fx is None or not 0<=(observed.astimezone(SYDNEY).date()-fx).days<=7 or
        (r.get("currency")=="AUD" and rate!=1) or
        abs(qty*price-mark)>max(CENT*5,mark*Decimal("0.0005")) or
        abs(mark/rate-aud)>Decimal("0.011")):
        return None,"mark_unverified"
    source=r.get("cost_source")
    expected=ANGEL_SOURCE if k=="angelone" else COST_SOURCE
    cost,ref=(_d(r.get(x),True) for x in ("entry_price","cost_reference_price"))
    stamp=_clock(r.get("cost_as_of"))
    if source!=expected or cost is None:
        return None,"cost_unavailable"
    same_date=stamp is not None and stamp<=now and stamp.astimezone(SYDNEY).date()==observed.astimezone(SYDNEY).date()
    paired=same_date and (stamp==observed if k=="angelone" else abs(stamp-observed)<=timedelta(hours=2))
    # Guard uses broker-native price, not the engine's model quote. Don't
    # pair a stale/adjusted or evidently differently denominated cost with a mark.
    if not paired or ref is None or abs(price/ref-1)>Decimal("0.03"):
        return None,"cost_receipt_mismatch"
    native_cost=qty*cost
    result={"cost_aud":native_cost/rate,"mark_aud":mark/rate,"gain_aud":(mark-native_cost)/rate,
            "cost_native":native_cost,"mark_native":mark,"gain_native":mark-native_cost,
            "fx_date":r["fx_date"],"as_of":r["as_of"],"cost_as_of":r["cost_as_of"],
            "currency":r.get("currency"),"gain_pct":(mark/native_cost-1)*100}
    if any(abs(result[k])>LIMIT for k in ("cost_aud","mark_aud","gain_aud","cost_native","mark_native","gain_native")):
        return None,"cost_receipt_mismatch"
    return result,None


def _public_lot(r,rejected):
    if r is None:return {"status":"unavailable","reason":MISSING[rejected]}
    return {k:_money(v) if isinstance(v,Decimal) else v for k,v in r.items()}|{"status":"verified"}


def _sum(lots):
    if not lots:return {"cost_aud":None,"mark_aud":None,"gain_aud":None,"gain_pct":None}
    cost=sum(r["cost_aud"] for r in lots)
    value=sum(r["mark_aud"] for r in lots)
    gain=sum(r["gain_aud"] for r in lots)
    return {"cost_aud":_money(cost),"mark_aud":_money(value),"gain_aud":_money(gain),
            "gain_pct":_money(gain/cost*100) if cost>0 else None}


def _empty_verified():
    return {"cost_aud":0.0,"mark_aud":0.0,"gain_aud":0.0,"gain_pct":None}


def _broker_coverage(b, rows, lots, reasons, now):
    received=b.get("holding_count")
    total=received if type(received) is int and received>=len(rows) else len(rows) if rows else None
    why=Counter(reason for reason in reasons if reason)
    if total is not None and total>len(rows):why["holdings_missing"]+=total-len(rows)
    obs=_clock(b.get("as_of"))
    stale=(obs is not None and obs.astimezone(SYDNEY).date()!=now.astimezone(SYDNEY).date()) or b.get("holdings_status")=="stale"
    empty=(total==0 and not rows and obs is not None and obs<=now and
           b.get("holdings_status") in ("current","stale") and _day(b.get("fx_date")) is not None)
    status=("older" if stale else "partial" if len(lots)<total else "covered") if lots and total is not None else ("empty_verified" if empty else "unavailable")
    return {"broker_key":b["key"],"name":NAMES[b["key"]],"as_of":b.get("as_of"),"fx_date":b.get("fx_date"),
            "status":status,"capture_is_older":bool(stale),"total_positions":total,"covered_positions":len(lots),
            "missing":[{"reason":MISSING[k],"count":v} for k,v in sorted(why.items())],
            "cost_receipts":sorted({x["cost_as_of"] for x in lots}),**(_empty_verified() if empty else _sum(lots))}


def _measure(brokers, positions, now):
    rows=defaultdict(list); lots=defaultdict(list); reasons=defaultdict(list); annotated=[]
    for r in positions:
        k=r.get("broker_key")
        if k not in NAMES:continue
        out,failure=_candidate(r,now)
        rows[k].append(r)
        if out:lots[k].append(out)
        else:reasons[k].append(failure)
        annotated.append({**r,"open_position_pnl":_public_lot(out,failure)})
    scopes={b["key"]:b for b in brokers if b.get("key") in NAMES}
    read=[_broker_coverage(scopes.get(k,{"key":k}),rows[k],lots[k],reasons[k],now) for k in ORDER]
    return read,annotated,[x for k in ORDER for x in lots[k]]


def _aligned_summary(aligned,now):
    combined={"status":"unavailable","covered_positions":0,"total_positions":None,
              "as_of_start":None,"as_of_end":None,"fx_date":None,"brokers":[],**_sum([])}
    if aligned:
        start,end=_clock(aligned.get("as_of_start")),_clock(aligned.get("as_of_end"))
        fx=aligned.get("fx_date")
        bros=aligned.get("brokers",[])
        positions=aligned.get("positions",[])
        # Do not trust a declared cohort without checking its recorded receipt
        # clocks and dated FX for every participating broker and every row.
        clocks={b.get("key"):_clock(b.get("as_of")) for b in bros}
        valid=(start is not None and end is not None and start<=end<=now and end-start<=timedelta(hours=2)
               and start.astimezone(SYDNEY).date()==end.astimezone(SYDNEY).date()
               and set(clocks)==set(ORDER) and all(v is not None for v in clocks.values())
               and min(clocks.values())==start and max(clocks.values())==end
               and _day(fx) is not None and all(b.get("fx_date")==fx for b in bros)
               and all(r.get("broker_key") in clocks and _clock(r.get("as_of"))==clocks.get(r.get("broker_key")) and r.get("fx_date")==fx for r in positions))
        if valid:
            summary,_,lots=_measure(bros,positions,now)
            counts=[b["total_positions"] for b in summary]
            n=sum(counts) if all(x is not None for x in counts) else None
            empty=n==0 and all(b["status"]=="empty_verified" for b in summary)
            status="empty_verified" if empty else "unavailable" if not lots else "complete" if n==len(lots) else "partial"
            combined.update(status=status,cohort_status=aligned.get("status"),covered_positions=len(lots),
                            total_positions=n,as_of_start=aligned["as_of_start"],as_of_end=aligned["as_of_end"],
                            fx_date=fx,brokers=summary,**(_empty_verified() if empty else _sum(lots)))
    return combined


def calculate(p, aligned, prior_aligned=None, *,now=None):
    """Latest independent broker rows and distinct latest/earlier aligned rollups."""
    now=now or datetime.now(timezone.utc)
    latest,annotated,_=_measure(p.get("brokers",[]),p.get("positions",[]),now)
    combined=_aligned_summary(aligned,now)
    earlier=_aligned_summary(prior_aligned,now)
    if earlier["covered_positions"]<=combined["covered_positions"]:earlier=None
    funding={"status":"unreconciled","principal_aud":None,"lifetime_profit_aud":None,
             "financial_year_to_date_profit_aud":None,
             "brokers":[{"broker_key":k,"name":NAMES[k],"status":"unreconciled","reason":FUNDING_REASONS[k]} for k in ORDER]}
    return {"open":combined,"earlier_broader_open":earlier,"brokers":latest,"funding":funding,"notes":list(HIDE)},annotated


def _unique(pairs):
    out={}
    for key,value in pairs:
        if key in out:raise ValueError("Duplicate historical field")
        out[key]=value
    return out


def _archived_cache(stocks):
    """Only the existing dashboard projection. Never load PDFs or invoke its producer on GET."""
    path=Path(stocks)/".cache_realised_pnl.json"
    try:
        fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd,"rb") as f:
            s=os.fstat(f.fileno())
            if not stat.S_ISREG(s.st_mode) or s.st_uid!=os.getuid() or s.st_nlink!=1 or s.st_mode&0o022 or not 1<=s.st_size<=512*1024:
                return {},None
            raw=f.read(s.st_size+1)
            if len(raw)!=s.st_size:return {},None
        d=json.loads(raw,object_pairs_hook=_unique,parse_float=Decimal)
        return (d if isinstance(d,dict) else {}),datetime.fromtimestamp(s.st_mtime,timezone.utc).isoformat()
    except (OSError,ValueError,OverflowError,RecursionError):return {},None


def _statement_period(label,broker,year):
    if not isinstance(label,str) or len(label)>80:return None
    try:
        if broker=="ibkr":
            first,last=label.split(" - ")
            a,b=[datetime.strptime(v,"%B %d, %Y").date() for v in (first,last)]
        else:
            first,last=label.split(" to ")
            a,b=[datetime.strptime(v,"%d/%m/%Y").date() for v in (first,last)]
        if 0<=(b-a).days<=370 and b.year==year:
            return a.isoformat(),b.isoformat()
    except (TypeError,ValueError,OverflowError):pass
    return None


def _financial_year(label,now):
    m=re.fullmatch(r"FY(20\d{2})",label) if isinstance(label,str) else None
    year=int(m[1]) if m else None
    return year if year is not None and 2000<=year<=now.year+1 else None


def _statement(r,k,now):
    year=_financial_year(r.get("fy"),now)
    period=_statement_period(r.get("period"),k,year) if year else None
    value=_d(r.get("realized_usd" if k=="ibkr" else "net_inr"))
    if not period or value is None or period[-1]>now.astimezone(SYDNEY).date().isoformat():return None
    if k=="ibkr":
        stocks,forex=_d(r.get("stocks_usd")),_d(r.get("forex_usd"))
        if None in (stocks,forex) or abs(stocks+forex-value)>Decimal("0.03"):return None
    return {"broker_key":k,"name":NAMES[k],"fy":r["fy"],"fiscal_calendar":"Australian FY" if k=="ibkr" else "Indian FY",
            "period_start":period[0],"period_end":period[1],
            "measure":"Statement realized P&L (stocks + FX)" if k=="ibkr" else "Statement taxable P&L (not account return)",
            "currency":"USD" if k=="ibkr" else "INR","amount":_money(value),
            "completeness":"Only the stated historical statement period; no external-flow reconciliation."}


def _fifo(r,k,now):
    year=_financial_year(r.get("fy"),now)
    c=r.get("currency")
    n=r.get("n_trades")
    if year is None or c not in {"AUD","USD","HKD","SGD","JPY","CAD","CNH","CNY","EUR","GBP"} or type(n) is not int or not 1<=n<=1_000_000:
        return None
    sg,sl,lg,ll,taxable=(_d(r.get(x)) for x in ("st_gains","st_losses","lt_gross","lt_losses","net_taxable"))
    if None in (sg,sl,lg,ll,taxable) or min(sg,lg)<0 or max(sl,ll)>0:return None
    gross=sg+sl+lg+ll
    # Both original FIFO producers apply a 50% discount to positive long-term
    # gains, not the losses. Check the saved signs and identity before exposing
    # the pre-discount figure. Net taxable is NOT realized portfolio return.
    if abs(taxable-(gross-lg/2))>Decimal("0.07"):return None
    return {"broker_key":k,"name":NAMES[k],"fy":r["fy"],"fiscal_calendar":"Australian FY","period_start":None,"period_end":None,
            "measure":"Archived FIFO modeled gain/loss, before CGT discount","currency":c,"amount":_money(gross),
            "matched_trades":n,"completeness":"FY grouping only. Start/end and complete statement coverage are not verified."}


def history(stocks,*,now=None):
    now=now or datetime.now(timezone.utc)
    raw,file_at=_archived_cache(stocks)
    candidates=[]
    for section in ("ibkr","india","moomoo","webull"):
        rows=raw.get(section)
        if not isinstance(rows,list) or len(rows)>120:continue
        for r in rows:
            if not isinstance(r,dict):continue
            x=None
            if section=="ibkr":x=_statement(r,"ibkr",now)
            if section=="india" and r.get("broker")=="AngelOne":x=_statement(r,"angelone",now)
            if section=="moomoo" and r.get("broker") in {"Moomoo-AU","Moomoo-SG"}:
                x=_fifo(r,{"Moomoo-AU":"moomoo_au","Moomoo-SG":"moomoo_sg"}[r["broker"]],now)
            if section=="webull":x=_fifo(r,"webull_au",now)
            if x:candidates.append(x)
    def k(r):return (r["broker_key"],r["fy"],r["currency"],r["measure"])
    dup=Counter(k(x) for x in candidates)
    rows=sorted((x for x in candidates if dup[k(x)]==1),key=lambda r:(ORDER.index(r["broker_key"]),-int(r["fy"][2:]),r["currency"]))
    return {"status":"archived_partial" if rows else "unavailable","cache_file_modified_at":file_at,
            "rows":rows,"portfolio_realized_aud":None,"portfolio_ytd_aud":None,
            "notes":["Historical broker measures and native currencies cannot be added or turned into a current portfolio total.",
                     "Indian and Australian FY boundaries differ. A fiscal-year label is not complete coverage: only statement rows provide verified start/end dates.",
                     "No deposit estimates, fixed-deposit comparisons, current-FX conversions of historical trading gains, or fully funded YTD return are used here."]}
