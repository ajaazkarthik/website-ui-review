#!/usr/bin/env python3
"""Private preview: saved evidence plus a gated one-shot broker read. No trade actions."""
from __future__ import annotations
import sys, os, sqlite3, threading, stat
from pathlib import Path
from urllib.parse import parse_qs,urlsplit
ROOT_DIR=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT_DIR/"reader"))
sys.dont_write_bytecode=True
_ALLOWED=threading.local()
_RUNTIME=ROOT_DIR/"probe-runtime"
_READ_ARGV=(sys.executable,"-I","-B",str(ROOT_DIR/"reader"/"au_broker_read.py"),"--read-once")
_READ_ENV={"HOME":str(_RUNTIME),"TMPDIR":str(_RUNTIME),"PATH":os.defpath,"LANG":"en_US.UTF-8"}
_ORDER_READ_PATH="/api/moomoo-order-read"
# Popen(DEVNULL) internally opens this device O_RDWR after our write audit
# starts. Open only the real system sink now; do not exempt any open later.
_NULL_FD=os.open("/dev/null",os.O_RDWR|os.O_CLOEXEC|os.O_NOFOLLOW)
_null_stat=os.fstat(_NULL_FD)
if not stat.S_ISCHR(_null_stat.st_mode) or _null_stat.st_uid!=0:
    os.close(_NULL_FD)
    raise RuntimeError("Unexpected system null device")

def audit(event,args):
    if event=="subprocess.Popen" and getattr(_ALLOWED,"once",False):
        # The only child exception is for the pinned isolated AU order-list reader, no shell.
        if (len(args)==4 and args[0]==_READ_ARGV[0] and tuple(args[1])==_READ_ARGV
            and args[2]==str(_RUNTIME) and args[3]==_READ_ENV):
            _ALLOWED.once=False
            return
    if event in {"socket.connect","socket.getaddrinfo","socket.gethostbyname","socket.gethostbyaddr","socket.sendto",
                 "subprocess.Popen","os.system","os.exec","os.posix_spawn",
                 "os.mkdir","os.remove","os.rmdir","os.rename","os.symlink","os.link","os.chmod","os.truncate"}:
        raise PermissionError("Preview only reads locally saved files")
    if event=="open" and len(args)>2 and isinstance(args[2],int):
        if (args[2] & os.O_ACCMODE) != os.O_RDONLY or (args[2] & (os.O_CREAT|os.O_TRUNC|os.O_APPEND)):
            raise PermissionError("Preview storage is read-only")
    if event=="sqlite3.connect":
        p=str(args[0])
        if not p.startswith("file:") or parse_qs(urlsplit(p).query).get("mode")!=["ro"]:
            raise PermissionError("SQLite must open read-only")
sys.addaudithook(audit)

# Namespace for the audited source projections; no live web module is imported.
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from socketserver import TCPServer
from datetime import datetime,timezone
from collections import Counter
from contextlib import closing
from urllib.parse import unquote
import html,re,json,math,time
from centre_balance_timeline import timeline as balance_timeline
from centre_ibkr_protection import snapshot as _ibkr
from centre_moomoo_trail import SavedTrail
from moomoo_evidence import evidence_context
from au_broker_view import AUOrderView
import subprocess

def invoke_order_reader():
    runtime=_RUNTIME.lstat()
    if not stat.S_ISDIR(runtime.st_mode) or runtime.st_uid!=os.getuid() or runtime.st_mode&0o077:
        raise PermissionError("Unexpected order reader runtime")
    _ALLOWED.once=True
    try:
        p=subprocess.run(list(_READ_ARGV),cwd=str(_RUNTIME),env=_READ_ENV,stdin=_NULL_FD,
                         stdout=subprocess.PIPE,stderr=_NULL_FD,timeout=12,check=True)
        if not 0<len(p.stdout)<4096:raise ValueError("Unexpected read response")
        return json.loads(p.stdout)
    except subprocess.TimeoutExpired:
        raise TimeoutError("One-shot order read timed out") from None
    finally:
        _ALLOWED.once=False
from centre_moomoo_fixed_shadow import SavedShadow
from centre_moomoo_generic import latest as generic_saved
from centre_research import paper_summary,paper_performance,benchmark,execution
from centre_money_view import display_report
from centre_scope import portfolio as canonical_portfolio
from centre_angel_risk import angel_risk
from centre_market_mark import angel_close_move
from centre_portfolio_view import with_risk
from centre_performance import calculate as calculate_performance,attach_costs,guard_cost_day,history as performance_history
from centre_angelone import snapshot as angel_snapshot
from centre_catalogue import catalogue,archive_links,archive_link
from centre_menu_reports import report as build_menu_report,REPORT_SPECS
from centre_jobs import ReadJobs

HERE=ROOT_DIR/"assets"
PREFIX=Path.home()/".local/share/stock-control-centre"
connect=sqlite3.connect
def ro_sqlite(db,*a,**kw):
    if not isinstance(db,str) or not db.startswith("file:") or parse_qs(urlsplit(db).query).get("mode")!=["ro"]:
        raise PermissionError("Cached SQLite only")
    p=Path(unquote(urlsplit(db).path))
    if not p.is_file():
        raise FileNotFoundError(p.name)
    if Path(str(p)+"-wal").exists() and not Path(str(p)+"-shm").exists():
        raise PermissionError("Cannot use WAL evidence without existing shared-memory state in this preview")
    return connect(db,*a,**kw)
sqlite3.connect=ro_sqlite

def ibkr_protection_snapshot(home):
    d=_ibkr(home,listener=lambda:False)
    return {**d,"gateway_socket_reachable":None,"paper_status":"NOT_PROBED_PREVIEW","live_status":"NOT_PROBED_PREVIEW",
            "working_orders_at_capture":d.get("working_orders_at_capture"),
            "note":"Saved receipts and draft estimates only; this preview did not connect to IBKR or probe the running Gateway."}

def worker(symbol):
    assert symbol in {"nvda","lrcx","smci"}
    root=PREFIX/("moomoo-"+symbol+"-live")
    def private(p):
        st=p.lstat()
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode & 0o077 or st.st_size>192_000:
            raise PermissionError("Unexpected local receipt")
        return json.loads(p.read_text())
    try:
        state=private(root/"state.json")
        beat=private(root/"heartbeat.json") if (root/"heartbeat.json").is_file() else {}
        checked=beat.get("checked_at")
        fresh=bool(checked and 0 <= (datetime.now(timezone.utc)-datetime.fromisoformat(checked)).total_seconds() < 1250)
        return {"phase":state.get("phase"),"live_enabled":None,"last_session":state.get("last_session"),
                "stop_usd":state.get("stop"),"last_cycle_status":beat.get("status"),"checked_at":checked,"worker_fresh":fresh}
    except (OSError,ValueError,TypeError,KeyError):
        return {"phase":"UNAVAILABLE","live_enabled":None,"last_session":None,"stop_usd":None,"worker_fresh":False}

def generic_au():
    saved=generic_saved()
    # Strip unnecessary account identifiers and order references from the preview view.
    keys={"account","symbol","shares","session","atr14_usd","reference_stop_usd","shadow_stop_usd","shadow_decision",
          "broker_stop_usd","status","order_count","code","currency","market"}
    pos=[{k:v for k,v in x.items() if k in keys} for x in saved.get("positions",[]) if isinstance(x,dict)]
    accounts=[x for x in saved.get("accounts",[]) if isinstance(x,dict) and isinstance(x.get("key"),str)]
    lookup={a["key"]:"AU holdings · "+str(i+1) for i,a in enumerate(accounts)}
    for x in pos:
        x["account"]=lookup.get(x.get("account"),"AU holdings")
    return {"scope":saved.get("scope"),"status":saved.get("status"),"fresh":saved.get("fresh") is True,
            "checked_at":saved.get("checked_at"),
            "holdings":saved.get("holdings") if type(saved.get("holdings")) is int and saved.get("holdings")==len(pos) else None,
            "counts":saved.get("counts",{}),"accounts":[{"key":v} for v in lookup.values()],
            "positions":pos,"errors":["Previous saved AU audit reported an incomplete input"] if saved.get("errors") else []}

def services():
    return [{"name":n,"label":label,"detail":detail,"status":("EXCLUDED" if n.startswith("Zerodha") else
             "PAUSED" if n.startswith("0DTE") else "RETIRED" if n.startswith("WIN20") else "NOT_PROBED_PREVIEW"),
             "last_exit":None} for n,label,detail in MODULES]

exec(compile((ROOT_DIR/"reader/compiled.py").read_text(),str(ROOT_DIR/"reader/compiled.py"),"exec"))
class Preview(Handler):
    def do_POST(self):
        if not self.valid_host():
            self.fail(403,"Private loopback only");return
        if self.path!=_ORDER_READ_PATH or not self.server.au_orders.load()["check_enabled"]:
            self.fail(405,"Preview does not permit that request");return
        host = self.headers["Host"]
        if ((self.headers.get_all("Origin") or [])!=["http://"+host]
           or (self.headers.get_all("X-Stock-Read") or [])!=["moomoo-au-pilot"]
           or self.headers.get("Sec-Fetch-Site") not in (None,"same-origin")
           or self.headers.get_all("Transfer-Encoding")
           or (self.headers.get_all("Content-Length") or ["0"])!=["0"]):
            self.fail(403,"Same-origin empty order-check request required");return
        self.js(self.server.au_orders.check())

    def do_GET(self):
        if not self.valid_host():
            self.fail(403,"Private loopback only");return
        try:super().do_GET()
        except (ImportError,AttributeError,RuntimeError,IndexError) as e:
            print("Saved evidence unavailable for",urlsplit(self.path).path.split("/")[1:3],type(e).__name__,flush=True)
            self.fail(503,"Saved evidence is temporarily unavailable.")

class ReadServer(ThreadingHTTPServer):
    daemon_threads=True
    allow_reuse_address=True
    def server_bind(self):
        TCPServer.server_bind(self)
        self.server_name="localhost"
        self.server_port=self.server_address[1]
    def __init__(self,port=18964, *, enable_au_order_read=False):
        if port not in (8795,18964): raise ValueError("Choose a private preview port")
        self.jobs=ReadJobs()
        self.au_orders=AUOrderView(enable_au_order_read,invoke_order_reader)
        self.angel_directory=PREFIX/"angelone"
        self.trail_preview=SavedTrail(PREFIX/"moomoo-atr")
        self.fixed_shadow=SavedShadow(PREFIX/"moomoo-fixed-shadow")
        super().__init__(("127.0.0.1",port),Preview)

if __name__=="__main__":
    import argparse
    args=argparse.ArgumentParser(description="Private read-only Stock Engine preview")
    args.add_argument("--port",type=int,choices=(8795,18964),default=18964)
    args.add_argument("--enable-au-order-read",action="store_true",help="Allow explicit on-demand Moomoo AU order-list reads only")
    opts=args.parse_args()
    with ReadServer(opts.port,enable_au_order_read=opts.enable_au_order_read) as http:
        print(f"Stock Engine · local private preview · http://127.0.0.1:{opts.port}",flush=True)
        http.serve_forever(poll_interval=0.3)
