"""One manual official Moomoo AU US cash-account order-list read; no trade operations.
Imported for pure receipt projection; only the tightly gated preview can launch --read-once.
"""
from __future__ import annotations
from contextlib import redirect_stdout
from datetime import datetime, timezone
from numbers import Integral
from pathlib import Path
from tempfile import TemporaryDirectory, mkstemp
import fcntl, json, logging, math, os, re, stat, sys

SYMBOLS = ("SMCI", "NVDA", "LRCX")
SCOPE = "MOOMOO_AU_REAL_CASH_US"
PROVIDER = "MOOMOO_AU_OPEND"
COOLDOWN = 90
TTL = 300
HOST, PORT = "127.0.0.1", 11111
BASIS = "US market order list · Moomoo AU REAL CASH"
DIR = Path(__file__).resolve().parents[3] / "broker-receipts"
SEED = "moomoo-au-three-symbol-20261220T101018Z.json"
GOOD = "moomoo-au-preview-last-orders.json"
ATTEMPT = "moomoo-au-preview-last-attempt.json"
LOCK = "moomoo-au-preview-order-read.lock"
STOP = {"STOP", "STOP_LIMIT", "TRAILING_STOP", "TRAILING_STOP_LIMIT"}
NONSTOP = {"NORMAL", "MARKET", "ABSOLUTE_LIMIT", "AUCTION", "AUCTION_LIMIT", "SPECIAL_LIMIT",
           "SPECIAL_LIMIT_IOC", "TWAP", "VWAP", "TWAP_LIMIT", "VWAP_LIMIT", "MARKET_IF_TOUCHED",
           "LIMIT_IF_TOUCHED", "MKT", "LMT", "ODD_LOT", "HEDGE", "JP_MARKET", "JP_LIMIT"}
STATES = {"UNSUBMITTED", "WAITING_SUBMIT", "SUBMITTING", "SUBMITTED", "FILLED_PART", "FILLED_ALL",
          "CANCELLING_PART", "CANCELLING_ALL", "CANCELLED_PART", "CANCELLED_ALL", "FAILED", "DISABLED",
          "DELETED", "SUBMIT_FAILED", "FILL_CANCELLED", "TIMEOUT", "UNKNOWN", "NONE", "N/A"}
SESSIONS = {"RTH", "ETH", "ALL", "OVERNIGHT", "NONE", "N/A"}
TIME_IN_FORCE = {"DAY", "GTC", "GTD", "IOC", "FOK", "AT_THE_OPEN", "AT_THE_CLOSE", "N/A"}
ERRORS = {"unavailable", "account_scope_unverified", "gateway_auth_unavailable",
          "data_unverified", "timeout", "cooldown", "checking"}
UTC = timezone.utc
LIMIT = 16_384

def stamp(now=None):
    return (now or datetime.now(UTC)).isoformat(timespec="seconds")

def instant(s):
    if not isinstance(s, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:[+-]\d\d:\d\d|Z)",s):
        return None
    try:
        t = datetime.fromisoformat(s)
        return t.astimezone(UTC) if t.tzinfo else None
    except (ValueError, OverflowError):
        return None

def recorded_time(s):
    """Order record's own reported clock; do not infer a time zone."""
    if not isinstance(s,str) or not re.fullmatch(r"\d{4}-\d\d-\d\d[ T]\d\d:\d\d:\d\d(?:\.\d{1,6})?",s):
        return None
    try:
        return datetime.fromisoformat(s).isoformat(sep=" ",timespec="seconds")
    except (ValueError, OverflowError):
        return None

def num(v, *, positive=False):
    if isinstance(v, bool):
        return None
    try:
        v = float(v)
    except (TypeError, ValueError, OverflowError):
        return None
    return v if math.isfinite(v) and 0 <= v < 10_000_000 and (v > 0 or not positive) else None

def token(s, allowed, fallback=None):
    return s if isinstance(s, str) and s in allowed and s not in {"NONE","N/A"} else fallback

def projection(r, *, stored=False):
    kind = token(r.get("type"), STOP)
    if not kind or r.get("side") != "SELL":
        raise ValueError("Unexpected scoped order kind")
    qty, filled = num(r.get("qty"), positive=True), num(r.get("filled"))
    if qty is None or filled is None or filled > qty:
        raise ValueError("Unverified quantity")
    ccy = token(r.get("currency"), {"USD"})
    fixed = kind in {"STOP","STOP_LIMIT"}
    trail = kind in {"TRAILING_STOP","TRAILING_STOP_LIMIT"}
    trigger = num(r.get("trigger_usd"), positive=True) if fixed and ccy else None
    limit = num(r.get("limit_usd"), positive=True) if kind == "STOP_LIMIT" and ccy else None
    pct = num(r.get("trail_pct"), positive=True) if trail else None
    amount = num(r.get("trail_amount_usd"), positive=True) if trail and ccy else None
    return {"type":kind,"side":"SELL","status":token(r.get("status"), STATES, "UNKNOWN"),"currency":ccy,
            "qty":qty,"filled":filled,"trigger_usd":trigger,"limit_usd":limit,"trail_pct":pct if pct and pct<100 else None,
            "trail_amount_usd":amount,"tif":token(r.get("tif"),TIME_IN_FORCE),"session":token(r.get("session"),SESSIONS),
            "updated_at":recorded_time(r.get("updated_at")),"expires_at":recorded_time(r.get("expires_at"))}

def empty_rows():
    return {s:{"symbol":s,"held_at_read":None,"match_status":"no_matching_stop","orders":[]} for s in SYMBOLS}

def parse_snapshot(raw, now=None):
    if not isinstance(raw,dict) or raw.get("scope")!=SCOPE or raw.get("provider")!=PROVIDER:
        return None
    ts = instant(raw.get("checked_at"))
    if not ts or ts > (now or datetime.now(UTC)):
        return None
    rows = raw.get("rows")
    if not isinstance(rows,list) or len(rows) != len(SYMBOLS):
        return None
    shaped = {}
    try:
        for r in rows:
            s = r["symbol"]
            if s not in SYMBOLS or s in shaped or r.get("match_status") not in {"matched","no_matching_stop","incomplete"}:
                return None
            src = r["orders"]
            if not isinstance(src,list) or len(src)>8:
                return None
            arr = [projection(o, stored=True) for o in src]
            state = r["match_status"]
            if (state=="matched" and not arr) or (state=="no_matching_stop" and arr):
                return None
            shaped[s] = {"symbol":s,"held_at_read":num(r.get("held_at_read")),"match_status":state,"orders":arr}
    except (TypeError, AttributeError, ValueError, KeyError, OverflowError):
        return None
    return {"scope":SCOPE,"provider":PROVIDER,"checked_at":stamp(ts),"rows":[shaped[s] for s in SYMBOLS]}

def private_folder(base):
    st=base.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077:
        raise PermissionError("Private receipt folder required")

def load_file(base, name):
    private_folder(base)
    with os.fdopen(os.open(base/name,os.O_RDONLY|os.O_NOFOLLOW),"rb") as f:
        st=os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077 or not 0<st.st_size<=LIMIT:
            raise PermissionError("Private receipt required")
        b=f.read(LIMIT+1)
    if len(b)>LIMIT:
        raise ValueError("Oversize in receipt")
    return json.loads(b)

def view_reads(base=DIR, now=None):
    now=now or datetime.now(UTC)
    good=None; attempt=None
    try:
        good=parse_snapshot(load_file(base,GOOD),now)
    except (OSError,ValueError):
        pass
    if not good:
        try:
            x=load_file(base,SEED)
            if not isinstance(x,dict) or x.get("scope")!=SCOPE or x.get("ok") is not True:
                raise ValueError("Wrong seed scope")
            rows=empty_rows()
            for p in x["positions"]:
                s=p["symbol"]
                if s not in rows or rows[s]["held_at_read"] is not None:
                    raise ValueError("Unexpected seed holding")
                rows[s]["held_at_read"]=num(p["held"])
            for o in x["orders"]:
                row=rows[o["symbol"]]
                row["orders"].append(projection({**o,"currency":"USD","trigger_usd":o.get("trigger")}, stored=True))
                row["match_status"]="matched"
            good=parse_snapshot({"scope":SCOPE,"provider":PROVIDER,"checked_at":x["checked_at_utc"],"rows":list(rows.values())},now)
        except (OSError,ValueError,TypeError,KeyError,AttributeError):
            pass
    try:
        x=load_file(base,ATTEMPT)
        if isinstance(x,dict) and x.get("status") in ERRORS|{"success"} and instant(x.get("attempt_at")):
            attempt={"status":x["status"],"attempt_at":x["attempt_at"]}
    except (OSError,TypeError,ValueError):
        pass
    return good,attempt

class ReadError(Exception):
    """A fixed public category only; never include an SDK response string."""
    def __init__(self, status):
        self.status=status if status in ERRORS else "unavailable"

def safe_failure(data, fallback):
    if isinstance(data,str) and re.search(r"\b(?:not logged|login|log[ -]in|authentication|not authorised|not authorized)\b",data[:400],re.I):
        return ReadError("gateway_auth_unavailable")
    return ReadError(fallback)

def without_push(context, ok):
    """Use the SDK's connection callback without its optional account push subscription."""
    if not callable(getattr(context,"on_api_socket_reconnected",None)):
        raise ReadError("unavailable")
    class OrderListOnly(context):
        def on_api_socket_reconnected(self):
            # SDK handshake already completed. We explicitly read account eligibility below.
            return ok,""
    return OrderListOnly

def fetch_once(factory=None, imported=None, clock=None):
    if imported is None:
        from moomoo import OpenSecTradeContext, TrdMarket, SecurityFirm, TrdEnv, RET_OK
        imported=(without_push(OpenSecTradeContext,RET_OK),TrdMarket,SecurityFirm,TrdEnv,RET_OK)
    context, markets, firms, env, ok = imported
    c=(factory or context)(host=HOST,port=PORT,security_firm=firms.FUTUAU,filter_trdmarket=markets.US)
    try:
        ret, accounts=c.get_acc_list()
        if ret!=ok:
            raise safe_failure(accounts,"gateway_auth_unavailable")
        try:
            eligible=[a for a in accounts.itertuples() if a.trd_env==env.REAL and a.acc_type=="CASH"]
            a=eligible[0]
            if (len(eligible)!=1 or a.security_firm!=firms.FUTUAU or a.acc_status!="ACTIVE"
                or not isinstance(a.trdmarket_auth,(list,tuple)) or markets.US not in a.trdmarket_auth
                or isinstance(a.acc_id,bool) or not isinstance(a.acc_id,Integral) or int(a.acc_id)<=0):
                raise ValueError("Scoped account not verified")
            acc_id=int(a.acc_id)
        except (AttributeError,ValueError,IndexError,TypeError):
            raise ReadError("account_scope_unverified") from None
        # Exactly one fresh order query. Nothing else (no position query, no histories, no trades).
        ret, orders=c.order_list_query(order_market=markets.US, trd_env=env.REAL, acc_id=acc_id, refresh_cache=True)
        if ret!=ok:
            raise safe_failure(orders,"unavailable")
        columns={"code","order_market","trd_side","order_type","order_status","order_id","qty","dealt_qty"}
        if not columns.issubset(getattr(orders,"columns",())):
            raise ReadError("data_unverified")
        codes={"US."+s:s for s in SYMBOLS}
        rows=empty_rows(); private_ids=set()
        for o in orders.itertuples():
            s=codes.get(o.code)
            if not s:
                continue
            row=rows[s]
            if o.order_market!=markets.US or o.trd_side not in {"BUY","SELL"}:
                row["match_status"]="incomplete";continue
            if o.trd_side!="SELL" or o.order_type in NONSTOP:
                continue
            if o.order_type not in STOP or len(row["orders"])>=8:
                row["match_status"]="incomplete";continue
            oid=o.order_id
            if not isinstance(oid,str) or not 0<len(oid)<=100 or oid in private_ids:
                row["match_status"]="incomplete";continue
            private_ids.add(oid)
            try:
                safe=projection({"type":o.order_type,"side":"SELL","status":o.order_status,"currency":getattr(o,"currency",None),
                    "qty":o.qty,"filled":o.dealt_qty,"trigger_usd":getattr(o,"aux_price",None),
                    "limit_usd":getattr(o,"price",None),"trail_pct":getattr(o,"trail_value",None) if getattr(o,"trail_type",None)=="RATIO" else None,
                    "trail_amount_usd":getattr(o,"trail_value",None) if getattr(o,"trail_type",None)=="AMOUNT" else None,
                    "tif":getattr(o,"time_in_force",None),"session":getattr(o,"session",None),
                    "updated_at":getattr(o,"updated_time",None),"expires_at":getattr(o,"expire_time",None)})
            except (AttributeError,TypeError,ValueError):
                row["match_status"]="incomplete";continue
            row["orders"].append(safe)
            if row["match_status"]!="incomplete":
                row["match_status"]="matched"
        now=(clock or (lambda:datetime.now(UTC)))()
        return {"scope":SCOPE,"provider":PROVIDER,"checked_at":stamp(now),"rows":list(rows.values())}
    finally:
        c.close()

def write_file(base, name, payload):
    body=json.dumps(payload,allow_nan=False,separators=(",",":")).encode()
    if len(body)>LIMIT:raise ValueError("Oversize projected receipt")
    fd,path=mkstemp(dir=base,prefix=".broker-read-")
    try:
        with os.fdopen(fd,"wb") as f:
            f.write(body);f.flush();os.fsync(f.fileno())
        os.replace(path,base/name)
    finally:
        try:os.unlink(path)
        except FileNotFoundError:pass

def execute(base=DIR, fetch=None, clock=None):
    """Global advisory lock and durable cooldown even if preview restarts."""
    clock=clock or (lambda:datetime.now(UTC)); now=clock()
    fetch=fetch or fetch_once
    private_folder(base)
    with os.fdopen(os.open(base/LOCK,os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600),"rb+") as lock:
        st=os.fstat(lock.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077:
            raise PermissionError("Private lock required")
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return {"status":"checking","attempt_at":stamp(now)}
        _,a=view_reads(base,now)
        t=instant(a.get("attempt_at")) if a else None
        if t and (now-t).total_seconds()<COOLDOWN:
            return {"status":"cooldown","attempt_at":stamp(t)}
        when=stamp(now)
        write_file(base,ATTEMPT,{"status":"checking","attempt_at":when})
        try:
            value=parse_snapshot(fetch(), clock())
            if not value:raise ReadError("data_unverified")
            write_file(base,GOOD,value)
            outcome={"status":"success","attempt_at":when}
        except ReadError as e:
            outcome={"status":e.status,"attempt_at":when}
        except Exception:
            outcome={"status":"unavailable","attempt_at":when}
        write_file(base,ATTEMPT,outcome)
        return outcome

def restrict_sdk(event,args):
    # Operational containment: the SDK's only network destination is the existing loopback AU OpenD.
    if event=="socket.connect" and (len(args)!=2 or args[1]!=(HOST,PORT)):
        raise PermissionError("Only the existing local AU OpenD is permitted")
    if event=="socket.getaddrinfo" and (len(args)<2 or args[0]!=HOST or args[1] not in (PORT,str(PORT))):
        raise PermissionError("Only the existing local AU OpenD is permitted")
    if event in {"socket.sendto","socket.sendmsg","socket.gethostbyname","socket.gethostbyaddr","socket.bind",
                 "subprocess.Popen","os.system","os.exec","os.posix_spawn","sqlite3.connect"}:
        raise PermissionError("Not allowed in one-shot order reader")

if __name__=="__main__":
    if sys.argv[1:]!=["--read-once"]:raise SystemExit(2)
    try:
        with TemporaryDirectory(dir=os.environ["TMPDIR"],prefix="isolated-sdk-") as work:
            os.environ.update(HOME=work,TMPDIR=work)
            logging.disable(logging.CRITICAL)
            sys.addaudithook(restrict_sdk)
            with redirect_stdout(sys.stderr):
                answer=execute()
        print(json.dumps(answer,allow_nan=False,separators=(",",":")))
    except Exception:
        print('{"status":"unavailable"}')
