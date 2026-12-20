"""Read-only projections of existing paper, score-study and execution evidence.

No scanner, brokerage, Telegram, scheduler or production write path is imported.
"""
from collections import Counter
from contextlib import closing
from datetime import datetime, timedelta, timezone
from functools import lru_cache
import json
import math
from pathlib import Path
import re
import sqlite3
import threading

def num(x):
    try:
        v=float(x)
        return v if math.isfinite(v) else None
    except (TypeError, ValueError, OverflowError):
        return None

def stamp():
    return datetime.now(timezone.utc).isoformat()

def read_json(path, cap=2_000_000):
    path=Path(path)
    if path.is_symlink() or not path.is_file() or path.stat().st_size>cap:
        raise OSError("Saved evidence unavailable")
    with path.open("rb") as f:
        raw=f.read(cap+1)
    if len(raw)>cap: raise OSError("Saved evidence too large")
    return json.loads(raw)

def rows(db, sql, params=()):
    db=Path(db)
    if db.is_symlink() or not db.is_file(): raise OSError("Ledger unavailable")
    with closing(sqlite3.connect(db.resolve().as_uri()+"?mode=ro",uri=True,timeout=2)) as con:
        con.execute("PRAGMA query_only=ON")
        con.row_factory=sqlite3.Row
        return [dict(x) for x in con.execute(sql,params)]

def paper_summary(db):
    try:
        data=rows(db, """SELECT status, count(*) n, max(updated_at) as_of,
              count(net_return_pct) measured, avg(net_return_pct) mean_net_pct,
              sum(CASE WHEN net_return_pct>0 THEN 1 ELSE 0 END) wins
              FROM paper_alert_trades GROUP BY status""")
        return {"status":"available","counts":{x["status"]:x["n"] for x in data},
                "closed":next((x for x in data if x["status"]=="CLOSED"),None),
                "as_of":max((x["as_of"] for x in data if x["as_of"]),default=None)}
    except (OSError,sqlite3.Error,ValueError):
        return {"status":"unavailable","counts":{},"closed":None,"as_of":None}

_archive_lock=threading.Lock()
@lru_cache(maxsize=1)
def _funded_cached(path, mtime, size):
    data=read_json(path, 90_000_000)
    result=[]
    generated=data.get("generated_utc")
    if not isinstance(generated,str): raise ValueError("Missing source timestamp")
    groups=data["groups"]["WIN19"]  # WIN20 retired; never combine arms.
    for market,currency in (("AU","AUD"),("US","USD"),("IN","INR")):
        g=groups.get(market)
        if not g: continue
        identity=g.get("account_identity",{})
        if identity.get("strategy")!="WIN19" or identity.get("currency")!=currency: continue
        snaps=g.get("snapshots",[])
        if not snaps: continue
        latest=snaps[-1]
        complete=next((s for s in reversed(snaps) if num(s.get("nav")) is not None and s.get("missing")==0),None)
        missing=latest.get("missing")
        nav=num(latest.get("nav")) if missing==0 else None
        ret=num(latest.get("return_pct")) if nav is not None else None
        result.append({"market":market,"currency":currency,"initial_capital":num(g.get("initial_capital")),
          "as_of":latest.get("at"),"nav":nav,"return_pct":ret,"realized":num(latest.get("realized")),
          "cash":num(latest.get("cash")),"open_positions":latest.get("positions"),
          "marked":latest.get("marked"),"missing":missing,
          "last_full_nav":num(complete.get("nav")) if complete else None,
          "last_full_return_pct":num(complete.get("return_pct")) if complete else None,
          "last_full_at":complete.get("at") if complete else None})
    return {"status":"available","generated_at":generated,"accounts":result,
            "allocation_pct":num(data.get("assumptions",{}).get("allocation_per_signal_pct"))}
def funded(home):
    try:
        d=Path(home)/"Documents/Stocks Paper Analytics/Archive"
        candidates=[p for p in d.glob("WIN19-WIN20-v3-*.json") if re.fullmatch(r"WIN19-WIN20-v3-\d{4}-\d{2}-\d{2}-\d{8}T\d{12}Z\.json",p.name)]
        # Names carry the actual generation clock; avoid a copied file's mtime.
        path=max(candidates,key=lambda p:p.name)
        st=path.stat()
        with _archive_lock:
            return _funded_cached(str(path),st.st_mtime_ns,st.st_size)
    except (OSError,ValueError,TypeError,KeyError,IndexError):
        return {"status":"unavailable","accounts":[]}

def paper_performance(root,home):
    root,home=Path(root),Path(home)
    return {"at":stamp(),"win19":paper_summary(home/".config/win-shadow/win19-common-stock-exits.sqlite"),
            "scanner":paper_summary(root/"database/alert_tracker.db"),"funded":funded(home)}

def distribution(values):
    """Linear quantiles of the validated fixed-7-day outcome sample."""
    v=sorted(values)
    if not v:return None
    def q(p):
        x=(len(v)-1)*p;i=math.floor(x);j=math.ceil(x)
        return v[i]+(v[j]-v[i])*(x-i)
    return {"n":len(v),"q1":q(.25),"median":q(.50),"q3":q(.75)}

def current_study(db):
    """Same fixed 7d outcome, score bands and 3% threshold as #35.
    Reuse logical dedup key, not legacy load_trades (it writes duplicate DB).
    No vectorbt invocation or fabricated portfolio returns.
    """
    try:
        raw=rows(db, """SELECT a.tv_symbol symbol,a.fire_time,a.entry_price,a.composite_score score,pm.return_7d ret
                 FROM alerts a JOIN performance_metrics pm ON a.alert_uuid=pm.alert_uuid
                 WHERE a.composite_score IS NOT NULL AND a.entry_price IS NOT NULL
                 AND pm.return_7d IS NOT NULL ORDER BY a.fire_time,a.id""")
        scores={k:[] for k in ("LOW","MED","HIGH","APEX")}; seen=set(); dates=[]; dup=invalid=0
        for x in raw:
            try:
                d=datetime.fromisoformat(x["fire_time"].replace("Z","+00:00"))
                # Historical source can be timezone-naive; only calendar date is used.
                score,entry,ret=map(num,(x["score"],x["entry_price"],x["ret"]))
                if score is None or not 0<=score<=100 or entry is None or entry<=0 or ret is None or not x["symbol"]: raise ValueError()
            except (TypeError,ValueError,AttributeError):
                invalid+=1;continue
            key=(x["symbol"],d.date().isoformat(),round(entry,4))
            if key in seen: dup+=1;continue
            seen.add(key); dates.append(d.date().isoformat())
            k="LOW" if score<55 else "MED" if score<65 else "HIGH" if score<75 else "APEX"
            scores[k].append(ret)
        return {"status":"available" if seen else "unavailable","n":len(seen),"duplicate_rows":dup,
            "invalid_rows":invalid,"first_fire_day":min(dates,default=None),"last_fire_day":max(dates,default=None),
            "buckets":[{"bucket":k,"n":len(v),"mean_pct":sum(v)/len(v) if v else None,
              "hit_pct":100*sum(x>=3 for x in v)/len(v) if v else None, "dist":distribution(v)} for k,v in scores.items()]}
    except (OSError,sqlite3.Error,ValueError):
        return {"status":"unavailable","buckets":[]}

def benchmark(root):
    root=Path(root); out={"at":stamp(),"current":current_study(root/"database/alert_tracker.db")}
    try:
        d=read_json(root/"reports/backtest_vectorbt_report.json")
        bands=("LOW","MED","HIGH","APEX")
        points=[]
        for x in d.get("scatter_trades",[]):
            score,ret,k=num(x.get("score")),num(x.get("ret")),x.get("bucket")
            if score is not None and 0<=score<=100 and ret is not None and k in bands:
                points.append({"score":score,"ret":ret,"bucket":k})
        verified=len(points)==d["n_trades"] and sum(d["bucket_stats"][k]["n"] for k in bands)==d["n_trades"]
        out["archived_score"]={"status":"available","generated_at":d["generated_at"],"n":d["n_trades"],
          "buckets":[],"points":points if verified else [],
          "sources":[{"source":str(x.get("source",""))[:25],"n":x.get("n")} for x in d.get("source_stats",[]) if type(x.get("n")) is int],
          "significance":[{"label":x.get("label"),"verdict":x.get("verdict"),"ci_low":num(x.get("bootstrap",{}).get("ci_low")),"ci_high":num(x.get("bootstrap",{}).get("ci_high"))} for x in d.get("significance",[])]}
        for k in bands:
            v=d["bucket_stats"][k]; data=[x["ret"] for x in points if x["bucket"]==k]
            count=v.get("n"); mean=num(v.get("avg_return")); hit=num(v.get("win_rate"))
            accurate=verified and type(count) is int and count>0 and count==len(data)
            same_mean=accurate and mean is not None and abs(sum(data)/len(data)-mean)<=0.006
            same_hit=same_mean and hit is not None and abs(100*sum(x>=3 for x in data)/len(data)-hit)<=0.06
            out["archived_score"]["buckets"].append({"bucket":k,"n":count,"mean_pct":mean,
                 "hit_pct":hit if same_hit else None,"dist":distribution(data) if same_mean else None})
        if any(not q["dist"] for q in out["archived_score"]["buckets"]):
            out["archived_score"]["points"]=[]
    except (OSError,ValueError,TypeError,KeyError,AttributeError):out["archived_score"]={"status":"unavailable"}
    try:
        d=read_json(root/"reports/research/vectorbt-parity-20261023-final2-report.json")
        out["parity"]={"status":"available","as_of":d["alert_capture_at"],"parity":d["parity"],"lots":d["snapshot_lot_count"],
         "closed":d["realized_count"],"open_marked":d["open_mark_count"],"mismatches":len(d["mismatches"]),"version":d["vectorbt_version"]}
    except (OSError,ValueError,TypeError,KeyError):out["parity"]={"status":"unavailable"}
    return out

def execution(root):
    root=Path(root); out={"at":stamp(),"mode":"AUDIT_ONLY"}
    try:
        # Project only counts and latest time. Never expose order IDs or data JSON.
        rs=rows(root/"database/order_ledger.db", """SELECT broker,state,count(*) n,max(recorded_at) as_of
                  FROM signal_latest WHERE lower(coalesce(broker,'')) NOT LIKE '%zerodha%'
                  GROUP BY broker,state ORDER BY broker,state""")
        out["ledger"]={"status":"available","rows":rs,"count":sum(x["n"] for x in rs)}
    except (OSError,sqlite3.Error):out["ledger"]={"status":"unavailable","rows":[]}
    try:
        p=root/"reports/auto_trader_orders.json"; d=read_json(p)
        if not isinstance(d,list):raise ValueError()
        out["historical_preview"]={"status":"available","file_modified_at":datetime.fromtimestamp(p.stat().st_mtime,timezone.utc).isoformat(),
           "actions":dict(Counter(x.get("action","UNKNOWN") for x in d if isinstance(x,dict)))}
    except (OSError,ValueError,TypeError):out["historical_preview"]={"status":"unavailable"}
    try:
        d=read_json(root/"reports/core_strategies/latest.json")
        out["core"]={"status":"available","generated_at":d["generated_utc"],"asof_close":d["asof_close"],
          "trend":d["trend"],"rotation":d["rotation"],"pullback":d["pullback"]}
    except (OSError,ValueError,TypeError,KeyError):out["core"]={"status":"unavailable"}
    return out
