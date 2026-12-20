"""Read a local, source-pinned NSE price-only comparison. No network or broker calls."""
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import json
import os
from pathlib import Path
import re
import stat
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

SCHEMA = "angelone_nse_fixed_holdings_close_move_v1"
NOTE = ("NSE close-to-close movement on the shares held in the dated Angel One capture, "
        "using one RBA rate. No assumed previous-day share balance; excludes cash, trades, "
        "fees and FX movement. Not an account-value change or broker P&L.")
BASE = "https://archives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_{}_F_0000.csv.zip"
HASH = re.compile(r"[a-f0-9]{64}\Z")
SYMBOL = re.compile(r"[A-Z0-9][A-Z0-9&._-]{0,31}-EQ\Z")
ISIN = re.compile(r"IN[A-Z0-9]{10}\Z")
CENT = Decimal("0.01")
INDIA = ZoneInfo("Asia/Kolkata")
SYDNEY = ZoneInfo("Australia/Sydney")
NSE_OPEN = time(9, 15)


def same_holdings_window(receipt_stamp, observed_stamp):
    """A later same-morning observation can corroborate these exact closing marks.
    The caller must also verify every instrument, quantity, price and FX basis.
    The NSE receipt timestamp never changes."""
    if receipt_stamp is None or observed_stamp is None:
        return False
    if receipt_stamp == observed_stamp:
        return True
    r, o = receipt_stamp.astimezone(INDIA), observed_stamp.astimezone(INDIA)
    return (timedelta(0) < observed_stamp - receipt_stamp <= timedelta(hours=2)
            and r.date() == o.date() and r.time() < NSE_OPEN and o.time() < NSE_OPEN
            and receipt_stamp.astimezone(SYDNEY).date() == observed_stamp.astimezone(SYDNEY).date())


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate input key")
        result[key] = value
    return result


def _number(value, positive=True):
    if type(value) not in (float, int, Decimal):
        raise ValueError("Invalid number")
    n = Decimal(str(value))
    if not n.is_finite() or abs(n) > Decimal("1e15") or (positive and n <= 0):
        raise ValueError("Invalid number")
    return n


def _round(n):
    return float(n.quantize(CENT, rounding=ROUND_HALF_UP))


def _time(value):
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.utcoffset() is None:
        raise ValueError("Missing timestamp timezone")
    return dt


def _read(directory):
    directory = Path(directory)
    info = directory.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError("Private receipt directory required")
    path = directory / "market-move.json"
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        info = os.fstat(f.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077 or not 1 <= info.st_size <= 65536:
            raise ValueError("Private bounded receipt required")
        raw = f.read(65537)
        if len(raw) > 65536:
            raise ValueError("Receipt grew while reading")
    return json.loads(raw, object_pairs_hook=_pairs, parse_float=Decimal)


def angel_close_move(home: Path, angel_directory: Path, evidence: dict) -> dict:
    failure = {"status":"unavailable", "rows":[], "note":"No NSE close comparison matches this holdings capture."}
    try:
        if evidence.get("status") != "current" or evidence.get("is_stale") or not evidence.get("rows"):
            return failure
        a = _read(angel_directory)
        stamp = _time(a["capture_as_of"])
        observed = _time(evidence["as_of"])
        receipt_fx = date.fromisoformat(a["fx_date"])
        prior = date.fromisoformat(a["prior_session"])
        current = date.fromisoformat(a["current_session"])
        india = stamp.astimezone(INDIA)
        if a.get("schema") != SCHEMA or not same_holdings_window(stamp, observed) or a["fx_date"] != evidence["fx_date"] or \
           not current <= india.date() or not 0 <= (india.date()-current).days <= 7 or not 1 <= (current-prior).days <= 7 or \
           not 0 <= (observed.astimezone(SYDNEY).date()-receipt_fx).days <= 4:
            return failure
        sources = a["sources"]
        if not isinstance(sources,list) or len(sources)!=2:
            return failure
        for proof, day in zip(sources,(prior,current)):
            if proof["date"] != day.isoformat() or proof["url"] != BASE.format(day.strftime("%Y%m%d")) or not HASH.fullmatch(proof["sha256"]):
                return failure
        original = {(r["symbol"],r["exchange"]):r for r in evidence["rows"]}
        if len(original)!=len(evidence["rows"]) or len(original)!=len(a["rows"]) or len(original)!=evidence["holding_count"] or len(original)>200:
            return failure
        if not 1 <= len(original) == evidence["marked_count"]:
            return failure
        rate = _number(a["inr_per_aud"])
        rows, seen, isins, total, basis, closing = [],set(),set(),Decimal(0),Decimal(0),Decimal(0)
        for r in a["rows"]:
            key=(r["symbol"],r["exchange"])
            if key in seen or key not in original or key[1]!="NSE" or not SYMBOL.fullmatch(key[0]) or r["series"]!="EQ" or not ISIN.fullmatch(r["isin"]) or r["isin"] in isins:
                return failure
            seen.add(key)
            isins.add(r["isin"])
            e = original[key]
            qty, prev, close = [_number(r[k]) for k in ("quantity","prior_close_inr","close_inr")]
            if e.get("currency") not in (None,"INR") or qty!=_number(e["shares"]) or close!=_number(e["current_price"]):
                return failure
            change = qty*(close-prev)
            total += change
            basis += qty*prev
            closing += qty*close
            rows.append({"symbol":key[0],"exchange":key[1],"shares":float(qty),"prior_price":float(prev),
                         "current_price":float(close),"change_inr":_round(change),"change_aud":_round(change/rate),
                         "price_change_pct":_round((close/prev-1)*100)})
        if _round(closing)!=_round(_number(evidence["value_inr"])) or _round(closing/rate)!=_round(_number(evidence["value_aud"])):
            return failure
        return {"status":"verified","as_of":stamp.isoformat(),"holdings_as_of":observed.isoformat(),"current_date":current.isoformat(),
                "prior_date":prior.isoformat(),"fx_date":receipt_fx.isoformat(),"change_inr":_round(total),
                "change_aud":_round(total/rate),"price_change_pct":_round(total/basis*100),
                "source":"NSE official equity close; current Angel One holdings only",
                "source_urls":[x["url"] for x in sources],"rows":rows,"note":NOTE}
    except (OSError, TypeError, KeyError, ValueError, InvalidOperation, ArithmeticError,
            RecursionError, AttributeError, ZoneInfoNotFoundError):
        return failure

