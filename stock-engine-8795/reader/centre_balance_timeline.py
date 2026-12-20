"""Read-only daily account-balance timeline. No broker clients, writes, or price interpolation."""
from __future__ import annotations
from datetime import timedelta
from pathlib import Path
try:
    from . import centre_scope as scope, centre_portfolio as four, centre_angelone as angel
except ImportError:
    import centre_scope as scope, centre_portfolio as four, centre_angelone as angel

DAYS = 366

def _base_key(base):
    return tuple((k,tuple(sorted(base["accounts"][k]["bases"].items()))) for k in scope.ORDER[:-1])

def _native(entry, rates):
    by_currency={}
    for item in entry["entries"]:
        by_currency.setdefault(item["currency"],[]).append(item["value"])
    return [{"currency":c,"value":round(four._sum(v),4),"rate":1 if c=="AUD" else rates[c]}
            for c,v in sorted(by_currency.items())]

def _read_candidates(directory,clock):
    try:
        archive=angel._read(directory)
        view=angel._view(archive,clock)
        pinned=scope._utc(view.get("as_of"))
    except (OSError,ValueError,TypeError,KeyError,RecursionError,OverflowError):
        return []
    if pinned is None:return []
    try: anchors=angel._read_aligned(directory)
    except (OSError,ValueError,TypeError,KeyError,RecursionError,OverflowError):anchors=[]
    return [r for r in [archive["latest"],*archive["by_day"],*anchors] if
        r is not None and scope._utc(r["as_of"])<=min(pinned,clock) and scope._utc(r["saved_at"])<=clock]

def timeline(home, directory, *, now=None):
    """Bounded, calendar-spaced. Only comparable epochs are joined by the view."""
    clock=angel._clock(now); today=clock.astimezone(four.SYDNEY).date()
    start=today-timedelta(days=DAYS-1); home=Path(home)
    rawdir=home/".local/share/bunny-portfolio/snapshots"
    # Generate known private paths; the source's owned/no-follow reader validates each file.
    # Skip absent dates without opening hundreds of files or trusting arbitrary names.
    try:
        days=sorted({d for p in rawdir.glob("????-??-??.json") if
                (d:=four._iso_date(p.stem)) is not None and start<=d<=today})
    except OSError:days=[]
    bases={day:scope._four_source(home,day.isoformat(),clock) for day in days}
    candidates=[r for r in _read_candidates(Path(directory),clock) if scope._utc(r["as_of"]).astimezone(four.SYDNEY).date() in bases]
    paired=scope._paired_cohorts(home,candidates,clock,bases)
    rows=[]; groups={}
    def epoch(k):return groups.setdefault(k,len(groups)+1)
    for day in days:
        b=bases[day]
        four_value=scope._money(b["value"]) if b else None
        accounts={k:scope._money(v["value"]) for k,v in b["accounts"].items()} if b else {}
        native={k:_native(v,b["rates"]) for k,v in b["accounts"].items()} if b else {}
        times={k:scope._iso(v["as_of"]) for k,v in b["accounts"].items()} if b else {}
        measure={}
        for k,v in (b or {}).get("accounts",{}).items():
            measure[k]=sorted({basis for basis,c in v["bases"]})
        series={k:epoch((k,tuple(sorted(v["bases"].items())))) for k,v in (b or {}).get("accounts",{}).items()}
        five_value=None; five_at=None
        if four_value is not None:series["four"]=epoch(("four",_base_key(b)))
        m=paired.get(day,{}).get("estimate")
        if m and four_value is not None:
            e=scope._estimate_evidence(m)
            if e:
                five_value=scope._money(m["value"]);five_at=e["as_of_end"]
                s=m["record"]; ak=tuple(sorted(angel._basis(s)))
                series["five"]=epoch(("five",_base_key(b),ak))
                series["angelone"]=epoch(("angelone",ak))
                aa=e["components"][-1]
                accounts["angelone"]=aa["amount_aud"];times["angelone"]=aa["as_of"]
                native["angelone"]=[{"currency":"INR","value":s["value_inr"],"rate":b["rates"]["INR"]}]
                measure["angelone"]=["demat_holdings_estimate"]
        rows.append({"date":day.isoformat(),"fx":scope._iso(b["fx"]) if b else None,
              "five":five_value,"four":four_value,"accounts":accounts,"native":native,"captured":times,
              "basis":measure,"groups":series,"five_at":five_at})
    return {"schema":1,"unit":"AUD","through":today.isoformat(),"start":start.isoformat(),
            "accounts":[{"key":k,"name":scope.NAMES[k]} for k in scope.ORDER],"rows":rows}

