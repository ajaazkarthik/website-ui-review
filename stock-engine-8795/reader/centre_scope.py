"""A five-broker valuation desk over existing private, dated read evidence.

No network, broker methods, scheduler hooks or writes. Keep account values,
demat equity values, and marked-position totals conceptually distinct. Never
infer a current portfolio value by mixing an old broker day or reference FX.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
import math
from pathlib import Path
import re

try:
    from . import centre_portfolio as four
    from . import centre_angelone as angel
except ImportError:
    import centre_portfolio as four
    import centre_angelone as angel


UTC = timezone.utc
SYDNEY = four.SYDNEY
MAX_SPAN = angel.ALIGN_WINDOW
MAX_ROWS = 1200
ORDER = ("ibkr", "moomoo_au", "moomoo_sg", "webull_au", "angelone")
NAMES = dict((k, v[0]) for k, v in four.BROKERS.items())
NAMES["angelone"] = "Angel One"
SYMBOL = re.compile(r"[A-Z0-9][A-Z0-9&._:/-]{0,47}\Z")
PREFIXES = {"US":"USD","AU":"AUD","HK":"HKD","SG":"SGD","JP":"JPY","CA":"CAD","SH":"CNY","SZ":"CNY"}
LIVE_NOTE = "Broker read times, not verified market-close timestamps."
MOVE_NOTE = "Position moves match the same broker, instrument, price units and quantity; AUD moves use latest FX and omit flows and currency translation."
GAIN_NOTE = "Price gain versus entry is shown only with supplied cost evidence. AUD estimates translate local gain at capture FX, not historical tax cost or realised P&L."


def _num(n):
    result = four._number(n)
    return result if result is not None and abs(result) <= 1e15 else None


def _money(n):
    v = _num(n)
    return round(v, 2) if v is not None else None


def _sum(values):
    vals = list(values)
    if any(v is None for v in vals):
        return None
    return _num(four._sum(vals))


def _pct(now, old):
    if now is None or old is None or old <= 0:
        return None
    result = _num((now-old)/old*100)
    return round(result,4) if result is not None else None


def _utc(x):
    return angel._dt(x)


def _iso(x):
    return x.isoformat() if x is not None else None


def _aud(v, ccy, rates):
    return _num(four._convert(v,ccy,rates)) if isinstance(rates,dict) else None


def _four_source(home, day, clock):
    day = four._iso_date(day)
    if day is None:
        return None
    p = four._load(Path(home) / ".local/share/bunny-portfolio/snapshots" / (day.isoformat()+".json"))
    if not p:
        return None
    r = four._checked(p,day,clock)
    return {**r,"raw":p["brokers"]} if r is not None else None


def _empty_book(key):
    return {"key":key,"clock":None,"fx":None,"rates":{},"rows":[],"positions":{},
            "value":None,"received":None,"reason":"Holdings capture unavailable.",
            "source":"Angel One demat snapshot" if key=="angelone" else "Saved four-broker portfolio snapshot"}


def _trusted_mark(q, p, mv):
    # Holding unit = share/price unit. Do not assume a derivative contract
    # multiplier or that signs, quoted currencies or adjusted prices agree.
    return (q not in (None,0) and p is not None and p > 0 and mv not in (None,0)
            and (q>0) == (mv>0) and math.isclose(q*p,mv,rel_tol=0.0005,abs_tol=0.05))


def _display_symbol(symbol, currency):
    prefix,sep,local=symbol.partition(".")
    if sep and PREFIXES.get(prefix)==currency and local:
        return local, prefix
    return symbol,None


def _position(*, key, raw_symbol, account, exchange, ccy, q, price, value, entry, basis, rates, as_of, fx, source):
    symbol,market = _display_symbol(raw_symbol,ccy)
    valid = _trusted_mark(q,price,value)
    size = _aud(value,ccy,rates) if valid else None
    fx_per_aud=(1.0 if ccy=="AUD" else _num(rates.get(ccy))) if size is not None else None
    gain_pct = _pct(price,entry)
    gain_local = _num(q*(price-entry)) if valid and entry is not None and key=="angelone" else None
    gain_aud = _aud(gain_local,ccy,rates)
    cost_now = _aud(q*entry,ccy,rates) if entry is not None and valid and key=="angelone" else None
    cost_source = "Angel One average cost" if entry is not None and key=="angelone" else None
    return {
        "_id":(account,raw_symbol,exchange,ccy), "_aud":size, "_fx_rates":rates,
        "broker":NAMES[key], "broker_key":key, "symbol":symbol,"source_symbol":raw_symbol,
        "exchange":exchange,"market":market,"currency":ccy,"shares":q,
        "units":"shares / price unit","as_of":_iso(as_of),"source":source,"fx_date":_iso(fx),"fx_per_aud":fx_per_aud,
        "entry_price":entry,"current_price":price,"market_value":value,"market_value_aud":_money(size),
        "mark_basis":basis,"cost_source":cost_source,"cost_basis_aud":_money(cost_now),
        "gain_pct":gain_pct,"gain_aud":_money(gain_aud),
        "prior_date":None,"mark_change_aud":None,"price_change_pct":None,"match_status":"no_prior_snapshot",
        "mark_status":"verified" if size is not None else ("fx_missing" if valid else "unit_or_mark_unverified"),
    }


def _finish_book(book, rows, coverage, bad=0):
    counts=Counter(r["_id"] for r in rows)
    rows=[r for r in rows if counts[r["_id"]] == 1]
    dup=sum(n for n in counts.values() if n>1)
    book["rows"],book["positions"]=rows,{r["_id"]:r for r in rows}
    if coverage and not bad and not dup:
        book["value"]=_sum(r["_aud"] for r in rows)
    if book["value"] is not None:
        book["reason"]=None
    elif not coverage or bad or dup:
        book["reason"]="Holdings coverage was incomplete, rejected or duplicated."
    else:
        book["reason"]="Some holding marks, units or currency conversions were unverified."
    return book


def _from_four(key, src, clock):
    b=_empty_book(key)
    if not src:
        return b
    raw=src["raw"].get(key)
    if not isinstance(raw,dict):
        return b
    as_of=four._clock(raw.get("as_of"),day=src["date"],now=clock)
    values=raw.get("positions")
    b.update(clock=as_of,fx=src["fx"],rates=src["rates"])
    if (as_of is None or raw.get("positions_ok") is not True
            or not isinstance(values,list) or len(values)>MAX_ROWS):
        return b
    skipped=raw.get("positions_skipped")
    covered = type(skipped) is int and skipped==0
    b["received"]=len(values)+(skipped if type(skipped) is int and 0<=skipped<=MAX_ROWS else 0)
    rows,bad=[],0
    for p in values:
        if not isinstance(p,dict):
            bad+=1
            continue
        account,symbol,ccy = p.get("account"),p.get("symbol"),p.get("currency")
        q = _num(p.get("quantity"))
        if (not isinstance(account,str) or not account or len(account)>200
                or not isinstance(symbol,str) or not SYMBOL.fullmatch(symbol)
                or not isinstance(ccy,str) or not four.CCY.fullmatch(ccy) or not q):
            bad+=1
            continue
        rows.append(_position(key=key,raw_symbol=symbol,account=account,exchange=None,ccy=ccy,q=q,
                    price=_num(p.get("price")),value=_num(p.get("market_value")),entry=None,
                    basis="saved_broker_mark",rates=b["rates"],as_of=as_of,fx=b["fx"],source=b["source"]))
    return _finish_book(b,rows,covered,bad)


def _from_angel(home, source):
    b=_empty_book("angelone")
    if not source:
        return b
    as_of=_utc(source.get("as_of"))
    if as_of is None:
        return b
    saved_fx=four._iso_date(source.get("fx_date"))
    fx_day, rate=angel._fx(home,as_of)
    # Exact reference date, standalone snapshot provenance; no invented rate.
    rates={"INR":rate} if saved_fx is not None and _iso(saved_fx)==fx_day and rate else {}
    b.update(clock=as_of,fx=saved_fx,rates=rates,received=source["received_count"])
    rows=[]
    for p in source["rows"]:  # _read independently verifies strict state schema
        rows.append(_position(key="angelone",raw_symbol=p["symbol"],account="single-demat",
                    exchange=p["exchange"],ccy="INR",q=p["shares"],price=p["current_price"],
                    value=p["market_value"],entry=p["entry_price"],basis=p["market_value_basis"],
                    rates=rates,as_of=as_of,fx=saved_fx,source=b["source"]))
    return _finish_book(b,rows,source["coverage_complete"] and not source["partial"])


def _book_basis(book):
    return {k:(r["shares"],r["mark_basis"],r["units"]) for k,r in book["positions"].items()}


def _book_move(book, old):
    if (book["value"] is None or old["value"] is None or not book["clock"] or not old["clock"]
            or book["clock"].astimezone(SYDNEY).date() <= old["clock"].astimezone(SYDNEY).date()
            or _book_basis(book)!=_book_basis(old)):
        return None
    return _num(book["value"]-old["value"])


def _mark_moves(book, old):
    count, excluded, moves = 0, 0, []
    day = old["clock"].astimezone(SYDNEY).date().isoformat() if old["clock"] and book["clock"] and old["clock"].astimezone(SYDNEY).date() < book["clock"].astimezone(SYDNEY).date() else None
    a,b=book["positions"],old["positions"] if day else {}
    for k,r in a.items():
        p=b.get(k)
        local=None
        state="no_prior_snapshot"
        if day:
            state="no_exact_prior_lot"
            if p:
                local=(r["market_value"]-p["market_value"]) if r["_aud"] is not None and p["_aud"] is not None else None
                state="quantity_changed" if r["shares"]!=p["shares"] else "basis_changed" if r["mark_basis"]!=p["mark_basis"] else "unverified_marks"
                if state=="unverified_marks" and local is not None:
                    expect=(r["current_price"]-p["current_price"])*r["shares"]
                    if (abs(local) <= .05 or abs(expect) > 1e-9 and local*expect >= 0) and math.isclose(local,expect,rel_tol=.03,abs_tol=.08):
                        delta=_aud(local,r["currency"],r["_fx_rates"])
                        if delta is not None:
                            state="comparable"
                            r["mark_change_aud"]=_money(delta)
                            r["price_change_pct"]=_pct(r["current_price"],p["current_price"])
                            if abs(delta)>=.01:
                                # Only explicitly identified same market and currency can
                                # merge across books; otherwise preserve broker scope.
                                known=r["exchange"] or (r["market"] if r["broker_key"].startswith("moomoo") else None)
                                kscope=(r["symbol"],r["currency"],known,r["broker_key"] if not known else "")
                                moves.append((kscope,delta,r["broker"]))
        r.update(prior_date=day,match_status=state)
        count+=state=="comparable"
        excluded+=state!="comparable"
    excluded+=len(set(b)-set(a))
    excluded+=max(0,(book["received"] or 0)-len(a))
    return count,excluded,moves


def _align(base, books, current_day=None):
    if not base or any(books[k]["clock"] is None for k in ORDER):
        return None,None,"incomplete","All five verified source clocks are needed."
    times=[books[k]["clock"] for k in ORDER]
    start,end=min(times),max(times)
    days={c.astimezone(SYDNEY).date() for c in times}
    if current_day is not None and base["date"]!=current_day:
        return start,end,"stale","The four account balances are not from today in Sydney."
    if days!={base["date"]}:
        return start,end,"misaligned","The Angel One and four-broker receipts are from different Sydney dates."
    if end-start>MAX_SPAN:
        return start,end,"misaligned","The five collection times differ by more than two hours."
    a=books["angelone"]
    if a["fx"] is None:
        return start,end,"incomplete","Angel One has no verified dated AUD conversion."
    ref=base["fx"]
    rate=four._number(base["rates"].get("INR"))
    a_rate=four._number(a["rates"].get("INR"))
    if a["fx"]!=ref or rate is None or a_rate is None or rate!=a_rate:
        return start,end,"misaligned","The five sources do not share the same dated reference FX."
    return start,end,"current",None


def _old_india(archive, as_of, prefer_day):
    past=[]
    for item in archive:
        ts=_utc(item.get("as_of"))
        if ts is not None and as_of is not None and ts.astimezone(SYDNEY).date()<as_of.astimezone(SYDNEY).date():
            past.append((ts,item))
    exact=next((a for t,a in past if _iso(t.astimezone(SYDNEY).date())==prefer_day),None)
    latest=max(past,key=lambda x:x[0],default=(None,None))[1]
    return exact,latest


def _a_value(s, book):
    if not s or s["partial"] or not s["coverage_complete"] or s["value_aud"] is None or s["value_inr"] is None:
        return None
    local=_sum(r["market_value"] for r in s["rows"])
    calc=_aud(local,"INR",book["rates"])
    if calc is None or _money(calc)!=s["value_aud"]:
        return None
    return calc


def _leaders(moves):
    pool=defaultdict(list)
    homes=defaultdict(set)
    for k,d,b in moves:
        pool[k].append(d)
        homes[k].add(b)
    out=[]
    for k,ds in pool.items():
        value=_money(_sum(ds))
        if value not in (0,None):
            out.append({"symbol":k[0],"currency":k[1],"market":k[2],"change_aud":value,
                        "brokers":sorted(homes[k]),"broker":", ".join(sorted(homes[k]))})
    return (sorted((m for m in out if m["change_aud"]>0),key=lambda m:(-m["change_aud"],m["symbol"],m["broker"]))[:2],
            sorted((m for m in out if m["change_aud"]<0),key=lambda m:(m["change_aud"],m["symbol"],m["broker"]))[:2])


def _scaffold(key):
    return {"key":key,"name":NAMES[key],"status":"unavailable","as_of":None,"fx_date":None,"basis":None,
            "value_aud":None,"change_aud":None,"change_pct":None,"prior_date":None,
            "holding_count":None,"marked_count":None,"holdings_value_aud":None,"holdings_change_aud":None,
            "holdings_prior_date":None,"holdings_status":"unavailable","source":None,"estimated":key=="angelone",
            "notes":[]}


def _pin_india(archive, view, passed, clock):
    """Honor the exact already-read Angel snapshot from the request, not a racing refresh."""
    if passed is None:
        return archive["latest"],archive["by_day"],view
    empty=angel._empty_store()
    if not isinstance(passed,dict):
        return None,[],angel._view(empty,clock)
    candidate=None
    if passed.get("as_of") is not None:
        candidate={k:passed.get(k) for k in angel._SNAP_KEYS}
        candidate.update(partial=passed.get("status")=="partial",coverage_complete=passed.get("status") in ("current","stale"))
        # A partial latest may have good row counts but incomplete marks; the
        # stricter reconstructed coverage flag keeps any total withheld.
        if not angel._stored_snapshot(candidate):
            return None,[],angel._view(empty,clock)
    old=archive["latest"]
    exact_match=(candidate is not None and old is not None and candidate["as_of"]==old["as_of"]
                 and candidate["saved_at"]==old["saved_at"] and candidate["rows"]==old["rows"]
                 and candidate["value_aud"]==old["value_aud"] and candidate["value_inr"]==old["value_inr"]
                 and candidate["fx_date"]==old["fx_date"])
    pinned=old if exact_match else candidate
    history=archive["by_day"] if exact_match else []
    # Rebuild only the allowlisted state and preserve the original safe failure
    # code/time, never a caller-supplied status message or payload string.
    attempt_at=_utc(passed.get("last_attempt_at"))
    attempted_done=_utc(passed.get("last_attempt_finished_at"))
    attempt_type=passed.get("last_attempt_status")
    if attempt_at and isinstance(attempt_type,str) and attempt_type in angel.ATTEMPT_MESSAGES:
        empty["attempt"]={"at":_iso(attempt_at),"status":attempt_type,"finished_at":_iso(attempted_done)}
    empty.update(latest=pinned,by_day=history)
    return pinned,history,angel._view(empty,clock)


def _paired_cohorts(home, candidates, clock, bases):
    """Rebuild only original, date/FX-aligned receipts; never accept a cached total."""
    out={}
    seen=set()
    records=sorted((r for r in candidates if r is not None),key=lambda r:r["as_of"],reverse=True)
    for r in records:
        ts=_utc(r["as_of"])
        if ts is None or ts>clock or ts in seen or r["partial"]:
            continue
        seen.add(ts)
        day=ts.astimezone(SYDNEY).date()
        if day in out and out[day].get("marked") is not None:
            continue
        if day not in bases:
            bases[day]=_four_source(home,day.isoformat(),clock)
        base=bases[day]
        if base is None:
            continue
        books={k:_from_four(k,base,clock) for k in ORDER[:-1]}
        books["angelone"]=_from_angel(home,r)
        start,end,status,_=_align(base,books)
        if status!="current":
            continue
        indian_value=_a_value(r,books["angelone"])
        value=_sum((base["value"],indian_value))
        marked=_sum(books[k]["value"] for k in ORDER)
        if value is None and marked is None:
            continue
        item=dict(record=r,start=start,end=end,base=base,books=books,value=value,marked=marked)
        entry=out.setdefault(day,{})
        if value is not None:entry.setdefault("estimate",item)
        if marked is not None:entry.setdefault("marked",item)
    return out


def _estimate_evidence(item):
    """Explain the exact estimate cohort. Latest independent broker rows may differ."""
    if item is None or item["value"] is None:
        return None
    parts=[]
    broker_values=[]
    base=item["base"]
    for key in ORDER[:-1]:
        entry=base["accounts"][key]
        bases={basis for basis,_ in entry["bases"]}
        measure="other_reported_account_value"
        if key=="ibkr" and bases=={"broker_reported_net_liquidation"}:
            measure="broker_net_liquidation"
        elif key in ("moomoo_au","moomoo_sg") and bases=={"broker_reported_total_assets"}:
            # Moomoo OpenAPI Get Account Funds calls this field Total Net Assets.
            measure="broker_net_assets"
        elif key=="webull_au" and bases=={"market_value_plus_cash_estimate"}:
            measure="local_securities_plus_cash_estimate"
        value=entry["value"]
        if measure in ("broker_net_liquidation","broker_net_assets"):
            broker_values.append(value)
        parts.append({"key":key,"name":NAMES[key],"amount_aud":_money(value),
                      "measure":measure,"as_of":_iso(entry["as_of"])})
    book=item["books"]["angelone"]
    demat=_a_value(item["record"],book)
    if demat is None:
        return None
    parts.append({"key":"angelone","name":NAMES["angelone"],"amount_aud":_money(demat),
                  "measure":"demat_shares_only","as_of":_iso(book["clock"])})
    return {"components":parts,"broker_reported_net_values_aud":_money(_sum(broker_values)) if broker_values else None,
            "broker_reported_count":len(broker_values),"as_of_start":_iso(item["start"]),"as_of_end":_iso(item["end"]),
            "fx_date":_iso(base["fx"]),"net_sale_proceeds_aud":None,"withdrawable_cash_aud":None,
            "household_net_worth_aud":None}


def _best(cohorts,key):
    return next((cohorts[d][key] for d in sorted(cohorts,reverse=True) if key in cohorts[d]),None)


def _previous(cohorts,cohort,key,pulse):
    if cohort is None:
        return None
    d=cohort["base"]["date"]
    if d.isoformat()==pulse["snapshot_date"]:
        return cohorts.get(four._iso_date(pulse["prior_date"]),{}).get(key)
    # Displaying a historical pair must also display its actual comparison day,
    # never the current four-broker change as if it describes this older total.
    return next((cohorts[k][key] for k in sorted(cohorts,reverse=True) if k<d and key in cohorts[k]),None)


def _paired_state(item,today,latest):
    if item is None:
        return None
    current = item["base"]["date"]==today and latest is not None and item["record"]["as_of"]==latest["as_of"]
    return "current" if current else "last_aligned"


def _performance_projection(item, today, latest):
    if item is None:return None
    return {"status":_paired_state(item,today,latest),"as_of_start":_iso(item["start"]),"as_of_end":_iso(item["end"]),
            "fx_date":_iso(item["base"]["fx"]),
            "brokers":[{"key":key,"as_of":_iso(item["books"][key]["clock"]),"fx_date":_iso(item["books"][key]["fx"]),
                        "holding_count":item["books"][key]["received"],"holdings_status":
                            "current" if item["base"]["date"]==today else "stale"} for key in ORDER],
            "positions":[{k:v for k,v in row.items() if not k.startswith("_")}
                         for key in ORDER for row in item["books"][key]["rows"]]}


def portfolio(home: Path, angel_directory: Path, *,now=None,detail=False,angel_evidence=None,
              performance=False,performance_prior_day=None) -> dict:
    clock=angel._clock(now)
    today=clock.astimezone(SYDNEY).date()
    home,angel_directory=Path(home),Path(angel_directory)
    p=four.pulse(home,now=clock)
    cur=_four_source(home,p["snapshot_date"],clock)
    prev=_four_source(home,p["prior_date"],clock)
    if cur and p["value_aud"] is not None and (_money(cur["value"])!=p["value_aud"] or _iso(cur["as_of"])!=p["as_of"]):
        cur=None  # A concurrent replacement: don't blend two versions of the same day's source.
    if prev and p["value_aud"] is not None and p["change_aud"] is not None and (prev["value"] is None or
            abs(prev["value"]-(p["value_aud"]-p["change_aud"]))>.015):
        prev=None
    try:
        archive=angel._read(angel_directory)
        aview=angel._view(archive,clock)
    except (OSError,ValueError,TypeError,KeyError,RecursionError):
        archive=angel._empty_store()
        aview=angel._unavailable(clock)
    curr_i,i_history,aview=_pin_india(archive,aview,angel_evidence,clock)
    try:
        anchors = angel._read_aligned(angel_directory)
    except (OSError,ValueError,TypeError,KeyError,RecursionError):
        anchors = []  # Unverified archive data cannot alter latest or daily receipts.
    # Keep missing/currently inconsistent entries pinned as well. A second read
    # must not make them usable without repeating the four-account verification.
    bases={d:v for d,v in ((four._iso_date(p["snapshot_date"]),cur),
                            (four._iso_date(p["prior_date"]),prev)) if d is not None}
    latest_clock=_utc(aview["as_of"])
    recorded_clock=_utc(archive["latest"]["as_of"]) if archive["latest"] else None
    pinned_older=latest_clock is not None and recorded_clock is not None and latest_clock!=recorded_clock
    # A pinned historic view (e.g. a race during report assembly) cannot grow new
    # observations or previously unpinned prior days behind the caller's back.
    usable_anchors=[r for r in anchors if latest_clock and _utc(r["as_of"])<=latest_clock and
                    (not pinned_older or _utc(r["as_of"]).astimezone(SYDNEY).date()==latest_clock.astimezone(SYDNEY).date())]
    paired=_paired_cohorts(home,[curr_i,*i_history,*usable_anchors],clock,bases)
    four_prior=paired.get(four._iso_date(p["prior_date"]),{})
    aligned_prior_i=next((four_prior[k]["record"] for k in ("estimate","marked") if k in four_prior),None)
    exact_i,prev_i=_old_india(i_history,latest_clock,p["prior_date"])
    books={k:_from_four(k,cur,clock) for k in ORDER[:-1]}
    old={k:_from_four(k,prev,clock) for k in ORDER[:-1]}
    books["angelone"]=_from_angel(home,curr_i)
    old["angelone"]=_from_angel(home,aligned_prior_i or exact_i)
    old_angel=_from_angel(home,prev_i)
    _,_,alignment,reason=_align(cur,books,today)
    linked=cur is not None and alignment=="current"
    old_linked=prev is not None and _align(prev,old)[2]=="current"
    last_est=_best(paired,"estimate")
    last_marks=_best(paired,"marked")
    prev_est=_previous(paired,last_est,"estimate",p)
    prev_marks=_previous(paired,last_marks,"marked",p)
    estimate_status=_paired_state(last_est,today,curr_i)
    marked_status=_paired_state(last_marks,today,curr_i)
    estimate=last_est["value"] if last_est else None
    old_estimate=prev_est["value"] if prev_est else None
    marked=last_marks["marked"] if last_marks else None
    old_marked=prev_marks["marked"] if prev_marks else None
    estimate_delta=None
    if last_est and prev_est:
        ec,ep=last_est["books"]["angelone"],prev_est["books"]["angelone"]
        if (ec["value"] is not None and ep["value"] is not None and _book_basis(ec)==_book_basis(ep)
                and len(ec["rows"])==last_est["record"]["holding_count"] and len(ep["rows"])==prev_est["record"]["holding_count"]
                and all(last_est["base"]["accounts"][k]["bases"]==prev_est["base"]["accounts"][k]["bases"] for k in ORDER[:-1])):
            estimate_delta=_num(estimate-old_estimate)
    marked_delta=None
    if last_marks and prev_marks and all(_book_move(last_marks["books"][k],prev_marks["books"][k]) is not None for k in ORDER):
        marked_delta=_num(marked-old_marked)
    if estimate_status=="last_aligned":
        reason=(reason+" " if reason else "")+"Showing the last verified aligned estimate, not a newly aligned balance."
    elif estimate_status is None and not reason:
        reason="A verified account balance or complete Angel One demat estimate is missing."
    if marked_status=="last_aligned":
        marked_reason="Showing the last verified aligned holdings marks."
    elif marked_status is None:
        marked_reason="Holdings-only total requires an aligned capture with every mark and conversion verified."
    else:
        marked_reason=None
    delta_reason=None if estimate_delta is not None else (
        "No comparable earlier five-broker capture on the same prior Sydney date and FX basis, or holdings changed."
        if estimate is not None else reason)

    statuses={}
    noncomparable=Counter()
    comparable,excluded,moves,scope=0,0,[],[]
    outside_scope=0
    for key in ORDER:
        # Angel One rows can show their own prior date, but must not enter the
        # four-broker top-movers cohort unless both aligned days are comparable.
        chosen=old[key] if key!="angelone" or (linked and old_linked) else old_angel
        n,e,m=_mark_moves(books[key],chosen)
        statuses[key]=(n,e,chosen)
        if key!="angelone" or (linked and old_linked):
            comparable+=n
            excluded+=e
            moves.extend(m)
            for item in books[key]["rows"]:
                if item["match_status"]!="comparable":
                    noncomparable[item["match_status"]]+=1
            visible_nonmatch=sum(item["match_status"]!="comparable" for item in books[key]["rows"])
            if e>visible_nonmatch:
                noncomparable["removed_or_unverified_source_rows"]+=e-visible_nonmatch
            if n:
                scope.append(NAMES[key])
        else:
            outside_scope=books[key]["received"] or 0

    rows=[]
    cards=[]
    existing={b["name"]:b for b in p["accounts"]}
    for key in ORDER:
        c=_scaffold(key)
        base=existing.get(NAMES[key],{}) if key!="angelone" else {}
        b=books[key]
        n,e,old_book=statuses[key]
        hmove=_book_move(b,old_book)
        oldday=_iso(old_book["clock"].astimezone(SYDNEY).date()) if old_book["clock"] and hmove is not None else None
        c.update(holding_count=b["received"],marked_count=sum(x["_aud"] is not None for x in b["rows"]) if b["received"] is not None else None,
                 holdings_value_aud=_money(b["value"]),holdings_change_aud=_money(hmove),holdings_prior_date=oldday,
                 holdings_status="unavailable" if b["clock"] is None else "partial" if b["value"] is None else
                   "stale" if b["clock"].astimezone(SYDNEY).date()!=today else "current",
                 source=b["source"],comparable_positions=n,excluded_positions=e)
        if b["reason"]:
            c["notes"].append(b["reason"])
        if key=="angelone":
            c.update(as_of=aview["as_of"],fx_date=aview["fx_date"],basis="demat_holdings_estimate",estimated=True,
                     value_aud=aview["value_aud"],change_aud=aview["change_aud"],change_pct=None,
                     prior_date=aview["prior_date"],status=aview["status"],value_inr=aview["value_inr"],
                     change_inr=aview["change_inr"])
            if c["change_aud"] is not None and c["value_aud"] is not None:
                c["change_pct"]=_pct(c["value_aud"],c["value_aud"]-c["change_aud"])
            c["notes"]+=aview["notes"]
        else:
            ac=cur["accounts"].get(key) if cur else None
            pac=prev["accounts"].get(key) if prev else None
            bases=sorted({x[0] for x in ac["bases"]}) if ac else []
            prior_value=pac["value"] if pac and base.get("change_aud") is not None else None
            c.update(as_of=base.get("as_of") or _iso(b["clock"]),fx_date=p["fx_date"],
                     basis=bases[0] if len(bases)==1 else "mixed_reported_basis" if bases else None,
                     estimated=bool(base.get("estimated")),value_aud=base.get("value_aud"),
                     change_aud=base.get("change_aud"),change_pct=_pct(ac["value"] if ac else None,prior_value),
                     prior_date=p["prior_date"] if base.get("change_aud") is not None else None,
                     status="unavailable" if base.get("value_aud") is None else "stale" if p["snapshot_date"]!=today.isoformat() else "current")
            if base.get("estimated"):
                c["notes"].append("Webull value is market value plus cash, not confirmed net liquidation.")
        cards.append(c)
        if detail:
            rows.extend({k:v for k,v in row.items() if not k.startswith("_")} for row in b["rows"])
    rows.sort(key=lambda r:(-(abs(r["market_value_aud"]) if r["market_value_aud"] is not None else -1),r["broker_key"],r["symbol"]))
    up,down=_leaders(moves)
    notes=[LIVE_NOTE,
           "Mixed valuation estimate = four account values plus Angel One demat equity only. Not a five-account NAV. Includes estimated Webull account value when marked.",
           "Holdings-only total uses signed independently marked positions; excludes cash, fees, margin liabilities, funds and unverified rows.",
           "Account-value changes may include cash flows and FX. Neither comparison is a return on principal.",
           MOVE_NOTE,GAIN_NOTE]
    if delta_reason:
        notes.append(delta_reason)
    if estimate_status=="last_aligned" and reason:
        notes.append(reason)
    if marked_reason:
        notes.append(marked_reason)
    agg={"estimate_aud":_money(estimate),"estimate_evidence":_estimate_evidence(last_est),"estimate_change_aud":_money(estimate_delta),
         "estimate_change_pct":_pct(estimate,old_estimate) if estimate_delta is not None else None,
         "estimate_prior_date":_iso(prev_est["base"]["date"]) if estimate_delta is not None else None,
         "estimate_status":estimate_status or ("stale" if aview["is_stale"] else "incomplete" if linked else alignment),
         "estimate_reason":reason,"estimate_change_reason":delta_reason,
         "accounts_subtotal_aud":p["value_aud"],"accounts_change_aud":p["change_aud"],
         "accounts_change_pct":p["change_pct"],"accounts_prior_date":p["prior_date"],"accounts_status":p["status"],
         "accounts_fx_translation_aud":p["fx_translation_aud"],
         "marked_aud":_money(marked),"marked_change_aud":_money(marked_delta),
         "marked_prior_date":_iso(prev_marks["base"]["date"]) if marked_delta is not None else None,
         "marked_status":marked_status or ("incomplete" if linked else alignment),"marked_reason":marked_reason,
         "marked_as_of_start":_iso(last_marks["start"]) if last_marks else None,
         "marked_as_of_end":_iso(last_marks["end"]) if last_marks else None,
         "marked_fx_date":_iso(last_marks["base"]["fx"]) if last_marks else None,
         "as_of_start":_iso(last_est["start"]) if last_est else None,
         "as_of_end":_iso(last_est["end"]) if last_est else None,
         "fx_date":_iso(last_est["base"]["fx"]) if last_est else p["fx_date"],"max_capture_span_minutes":120,
         "prior_as_of_start":_iso(prev_est["start"]) if estimate_delta is not None else None,
         "prior_as_of_end":_iso(prev_est["end"]) if estimate_delta is not None else None}
    refresh_keys=("as_of","status","next_capture_at","last_attempt_at","last_attempt_status","last_attempt_message","is_stale","source_age_seconds")
    scope_text=f"Comparable stored marks from {len(scope)} brokers" if scope else "No comparable marks yet"
    if outside_scope:
        scope_text+="; Angel One lacks an aligned prior capture"
    cohorts={}
    if performance:
        latest_perf=_performance_projection(last_marks,today,curr_i)
        earlier_perf=None
        if last_marks is not None and performance_prior_day is not None and performance_prior_day < last_marks["base"]["date"]:
            earlier_perf=_performance_projection(paired.get(performance_prior_day,{}).get("marked"),today,curr_i)
        cohorts["_performance_cohorts"]=(latest_perf,earlier_perf)
    return {**p,**cohorts,"brokers":cards,"aggregate":agg,"comparison_scope":scope_text,
            "comparison_brokers":scope,"top_up":up,"top_down":down,
            "comparable_positions":comparable,"excluded_positions":excluded,"comparison_exclusions":dict(noncomparable),
            "outside_comparison_scope":outside_scope,"positions":rows,
            "refresh":{k:aview[k] for k in refresh_keys},"notes":notes}
