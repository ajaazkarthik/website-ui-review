"""A rounded print/screen projection of a saved result. Never change its evidence."""
from __future__ import annotations
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import re

_AMOUNT=re.compile(r"^([+\-−]?)\s*(A\$|US\$|C\$|HK\$|\$|₹|AUD|USD|INR|HKD|SGD|JPY|CAD|CNY|KRW)\s*([+\-−]?)([0-9][0-9,]{0,18}(?:\.[0-9]{1,8})?)$")
_UNIT_HEADERS={"signal trigger","market at scoring","broker mark","broker mark (inr)",
              "recorded cost","reported cost (inr)","diagnostic stop","guard level",
              "entry price","exit price","reference price","option strike","strike","width per share","unit price"}


def _match(value):
    return _AMOUNT.fullmatch(value.strip()) if isinstance(value,str) else None


def whole_money(value, *, change=False):
    """Round a complete currency expression, never a percentage, score or unit price."""
    m=_match(value)
    if not m:return value
    left,currency,right,amount=m.groups()
    if left and right:return value
    try:magnitude=Decimal(amount.replace(",",""))
    except InvalidOperation:return value
    signed="−" if (left or right) in ("-","−") else "+" if (left or right)=="+" else ""
    gap=" " if len(currency)==3 and currency.isalpha() else ""
    units=currency+gap
    if magnitude==0:signed=""
    if change and magnitude and not signed:signed="+"
    if 0<magnitude<Decimal("0.5"):
        return signed+"<"+units+"1"  # don't turn a small nonzero move into a false zero
    return signed+units+f"{magnitude.quantize(Decimal('1'),rounding=ROUND_HALF_UP):,}"


def _money_or_none(v):
    return whole_money(v,change=True) if _match(v) else None


def _short_date(v,year=False):
    if not isinstance(v,str):return None
    try:
        d=date.fromisoformat(v)
        return str(d.day)+" "+d.strftime("%b %Y" if year else "%b") if d.isoformat()==v else None
    except ValueError:return None


def _market_basis(d0,d1):
    first,last=_short_date(d0),_short_date(d1)
    if first and last:
        if d0[:4]!=d1[:4]:
            first,last=_short_date(d0,True),_short_date(d1,True)
        return "NSE price move, "+first+" to "+last
    return "NSE price move"


def _move(v,base,later,d0,d1,*,account=False,legacy=False):
    exact=_money_or_none(v)
    market=_money_or_none(later)
    if exact is not None and _short_date(base):
        basis="Balance change" if account else "Stored mark change"
        return exact+" · "+basis+", vs "+_short_date(base)
    if market is not None and _short_date(d0) and _short_date(d1):
        span=(date.fromisoformat(d1)-date.fromisoformat(d0)).days
        if 1<=span<=7:return market+" · "+_market_basis(d0,d1)
    if legacy and market is not None and d0 is None and d1 is None:
        return market+" · Archived NSE amount, dates not recorded"
    # Do not equate a number without a comparable date with a verified move.
    return None

def _metric(m):
    label=m.get("label",""); value=m.get("value")
    if label=="Latest change (AUD)" and isinstance(value,str) and " · " in value:
        amount,basis=value.split(" · ",1)
        if basis.startswith("NSE price move, ") and len(basis.split(" to "))==2:
            a,b=basis.removeprefix("NSE price move, ").split(" to ")
            basis=_market_basis(a,b)
        elif basis.startswith("Balance change, vs "):
            d=_short_date(basis.removeprefix("Balance change, vs "))
            basis="Balance change"+(", vs "+d if d else "")
        value=whole_money(amount,change=True)+" · "+basis if _match(amount) else None
    else:
        value=whole_money(value,change="change" in str(label).lower())
    return {**m,"value":value}


def _rounded_header(k):
    return k+" (rounded)" if k.lower() in _UNIT_HEADERS else k


def _tab(data):
    c=data.get("columns") or []
    if not isinstance(c,list) or not all(isinstance(k,str) for k in c):return dict(data)
    mode="broker" if "Account AUD change" in c and "NSE price-only move" in c else (
        "stock" if "Stored mark move" in c and "NSE price-only move" in c else None)
    rows=data.get("rows") or []
    keys= {x:i for i,x in enumerate(c)}
    container=dict(data)
    if mode:
        name="Account AUD change" if mode=="broker" else "Stored mark move"
        remove={"NSE price-only move","Prior capture","NSE prior session","NSE current session","Holding prior capture"}
        use=[(i,k) for i,k in enumerate(c) if k not in remove]
        container["columns"]=[("Latest change (AUD)" if k==name else _rounded_header(k)) for _,k in use]
        def converted(row):
            def grab(k):
                j=keys.get(k)
                return row[j] if j is not None and j<len(row) else None
            vals=[]
            for i,k in use:
                v=row[i] if i<len(row) else None
                if k==name:
                    vals.append(_move(v,grab("Prior capture" if mode=="broker" else "Holding prior capture"),
                                      grab("NSE price-only move"),grab("NSE prior session"),grab("NSE current session"),account=mode=="broker",
                                      legacy="NSE prior session" not in keys and "NSE current session" not in keys))
                else:vals.append(whole_money(v))
            return vals
        container["rows"]=[converted(row) for row in rows]
    elif rows:
        container["columns"]=[_rounded_header(k) for k in c]
        container["rows"]=[[whole_money(v) for v in row] for row in rows]
    if "metrics" in data:
        container["metrics"]=[_metric(m) for m in data["metrics"]]
    return container


def display_report(data):
    """Return a new object for visual rendering; raw data and exact JSON stay untouched."""
    root=_tab(data)
    if "appendices" in data:
        a=[_tab(part) for part in data["appendices"]]
        # Previously saved matrices still have their old raw formats. Reflect any
        # archived movement in their Angel summary too, without inventing dates.
        for part in a:
            c=part.get("columns") or []
            if "Broker" in c and "Latest change (AUD)" in c:
                j=c.index("Latest change (AUD)")
                price=next((r[j] for r in part.get("rows",[]) if r and r[0]=="Angel One" and len(r)>j),None)
                if price is not None:
                    for related in a:
                        if not str(related.get("title","")).startswith("Angel One"):continue
                        related["metrics"]=[{"label":"Latest change (AUD)","value":price} if m.get("label")=="Comparable account change" else m
                                            for m in related.get("metrics",[])]
        root["appendices"]=a
    return root
