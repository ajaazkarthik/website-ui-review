"""Read the existing private daily portfolio snapshots; never fetch balances.

A snapshot date (Sydney), broker retrieval timestamps, and the dated rate set
are different clocks. Foreign balances are divided by their own snapshot's RBA
foreign currency units per AUD. No positions or cash are used to fill a missing
account balance. Values and changes are neither streaming nor profit/loss.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
import json
import math
import os
from pathlib import Path
import re
import stat
from zoneinfo import ZoneInfo


SYDNEY = ZoneInfo("Australia/Sydney")
BROKERS = {
    "ibkr": ("IBKR", frozenset({"broker_reported_net_liquidation"})),
    "moomoo_au": ("Moomoo AU", frozenset({"broker_reported_total_assets"})),
    "moomoo_sg": ("Moomoo SG", frozenset({"broker_reported_total_assets"})),
    "webull_au": ("Webull AU", frozenset({"broker_reported_total_assets", "market_value_plus_cash_estimate"})),
}
ESTIMATE = "market_value_plus_cash_estimate"
MAX_FILE_BYTES = 512 * 1024
LOOKBACK_DAYS = 60
MAX_FX_LAG_DAYS = 7
CLOCK_SPAN = timedelta(hours=1)
CCY = re.compile(r"[A-Z]{3}\Z")
SYMBOL = re.compile(r"[A-Z0-9][A-Z0-9._:/-]{0,31}\Z")

VALUE_NOTE = "Saved account values, not streaming quotes. Times show broker reads, not individual quote timestamps."
CHANGE_NOTE = "Account-value change, not investment P&L or principal loss. It includes any cash flows, fees, market marks and FX."
RATE_NOTE = "Each snapshot uses its own dated reference FX to convert foreign balances to AUD."
ESTIMATE_NOTE = "Webull AU is estimated as market value plus cash, not confirmed net liquidation."
MOVERS_NOTE = "Position moves use unchanged quantities and stored broker marks, translated at latest reference FX; exclude flows and are not a reconciliation."


def _empty(status, message, *, snapshot_date=None):
    return {
        "status": status, "snapshot_date": snapshot_date, "as_of": None, "prior_date": None,
        "fx_date": None, "value_aud": None, "change_aud": None, "change_pct": None,
        "fx_translation_aud": None, "accounts": [],
        "top_up": [], "top_down": [], "comparable_positions": None, "notes": [message],
    }


def _number(x):
    if type(x) in (int, float):
        try:
            n = float(x)
            if math.isfinite(n):
                return n
        except (OverflowError, ValueError):
            pass
    return None


def _iso_date(x):
    try:
        value = date.fromisoformat(x)
        return value if value.isoformat() == x else None
    except (TypeError, ValueError):
        return None


def _clock(x, *, day, now):
    try:
        value = datetime.fromisoformat(x.replace("Z", "+00:00"))
        if value.tzinfo is None or value > now or value.astimezone(SYDNEY).date() != day:
            return None
        return value.astimezone(timezone.utc)
    except (AttributeError, TypeError, ValueError, OverflowError):
        return None


def _pairs(pairs):
    d = {}
    for k, v in pairs:
        if k in d:
            raise ValueError("duplicate snapshot key")
        d[k] = v
    return d


def _bad_constant(_):
    raise ValueError("non-finite snapshot value")


def _load(path):
    """None means absent; empty dict means present but not a trusted snapshot."""
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
        with os.fdopen(fd, "rb") as f:
            info = os.fstat(f.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                    or info.st_nlink != 1 or info.st_mode & 0o077 or not 0 < info.st_size <= MAX_FILE_BYTES):
                return {}
            data = f.read(MAX_FILE_BYTES + 1)
        if len(data) != info.st_size:
            return {}
        payload = json.loads(data, object_pairs_hook=_pairs, parse_constant=_bad_constant)
        return payload if isinstance(payload, dict) else {}
    except FileNotFoundError:
        return None
    except (OSError, ValueError, OverflowError, RecursionError):
        return {}


def _convert(amount, ccy, rates):
    amount = _number(amount)
    if amount is None or not isinstance(ccy, str) or not CCY.fullmatch(ccy):
        return None
    if ccy == "AUD":
        # An explicit invalid AUD rate is not silently replaced.
        if "AUD" in rates and _number(rates["AUD"]) != 1.0:
            return None
        return amount
    r = _number(rates.get(ccy))
    if r is None or r <= 0:
        return None
    return _number(amount / r)


def _sum(values):
    try:
        return _number(math.fsum(values))
    except (OverflowError, ValueError):
        return None


def _value(entries, rates):
    converted = [_convert(x["value"], x["currency"], rates) for x in entries]
    return _sum(converted) if all(x is not None for x in converted) else None


def _checked(payload, day, now):
    fx = _iso_date(payload.get("fx_date"))
    rates = payload.get("rates")
    brokers = payload.get("brokers")
    if (_iso_date(payload.get("date")) != day or fx is None or not 0 <= (day - fx).days <= MAX_FX_LAG_DAYS
            or not isinstance(rates, dict) or not isinstance(brokers, dict)
            or ("AUD" in rates and _number(rates["AUD"]) != 1.0)):
        return None
    valid, missing = {}, []
    for code, (name, accepted) in BROKERS.items():
        b = brokers.get(code)
        if not isinstance(b, dict) or b.get("complete") is not True or b.get("status") != "ok":
            missing.append(name)
            continue
        when = _clock(b.get("as_of"), day=day, now=now)
        entries = b.get("balances")
        if (when is None or not isinstance(entries, list) or not 1 <= len(entries) <= 16
                or any(not isinstance(x, dict) or not isinstance(x.get("basis"), str)
                       or x["basis"] not in accepted or "currency" not in x or "value" not in x for x in entries)):
            missing.append(name)
            continue
        v = _value(entries, rates)
        if v is None:
            missing.append(name)
            continue
        keys = Counter((x["basis"], x["currency"]) for x in entries)
        valid[code] = {"value": v, "entries": entries, "bases": keys, "as_of": when, "raw": b}
    moments = [v["as_of"] for v in valid.values()]
    span = max(moments) - min(moments) if moments else None
    total = _sum(v["value"] for v in valid.values()) if not missing and span <= CLOCK_SPAN else None
    return {"date": day, "fx": fx, "rates": rates, "accounts": valid, "missing": missing,
            "as_of": min(moments) if total is not None else None, "value": total}


def _positions(b):
    if b.get("positions_ok") is not True or not isinstance(b.get("positions"), list):
        return None
    valid, duplicate = {}, set()
    for p in b["positions"][:4000]:
        if not isinstance(p, dict):
            continue
        account, symbol, ccy = p.get("account"), p.get("symbol"), p.get("currency")
        if (not isinstance(account, str) or not account or not isinstance(symbol, str)
                or not SYMBOL.fullmatch(symbol) or not isinstance(ccy, str) or not CCY.fullmatch(ccy)):
            continue
        k = (account, symbol, ccy)  # opaque, in-memory only; never returned
        if k in valid:
            duplicate.add(k)
        valid[k] = p
    return {k: p for k, p in valid.items() if k not in duplicate}


def _movers(current, previous):
    accum = defaultdict(list)
    comparable = 0
    for broker in BROKERS:
        now = _positions(current["accounts"][broker]["raw"])
        old = _positions(previous["accounts"][broker]["raw"])
        if now is None or old is None:
            continue
        for k in now.keys() & old.keys():
            a, b = now[k], old[k]
            q = _number(a.get("quantity"))
            if not q or q != _number(b.get("quantity")):
                continue
            p1, p0 = _number(a.get("price")), _number(b.get("price"))
            v1, v0 = _number(a.get("market_value")), _number(b.get("market_value"))
            if not p1 or not p0 or p1 < 0 or p0 < 0 or not v1 or not v0:
                continue
            mark_move = v1 - v0
            price_move = (p1 - p0) * q
            # Do not call a stale/inconsistent mark a stock-level winner or loser.
            if (abs(mark_move) > 0.01 and abs(price_move) <= 1e-9
                    or mark_move * price_move < 0):
                continue
            ccy = k[2]
            amt = _convert(mark_move, ccy, current["rates"])
            if amt is None:
                continue
            symbol = k[1]
            # Explicit US feed routing prefix vs unprefixed USD ticker.
            if ccy == "USD" and re.fullmatch(r"US\.[A-Z]{1,8}", symbol):
                symbol = symbol[3:]
            accum[symbol, ccy].append(amt)
            comparable += 1

    rows = []
    for (symbol, ccy), amounts in accum.items():
        amount = _sum(amounts)
        if amount is not None and abs(amount) >= .01:
            rows.append({"symbol": symbol, "currency": ccy, "change_aud": round(amount, 2)})
    # Rounded amounts are intentional for tie-breaking stability across runs.
    return (sorted((r for r in rows if r["change_aud"] > 0),
                   key=lambda r: (-r["change_aud"], r["symbol"], r["currency"]))[:2],
            sorted((r for r in rows if r["change_aud"] < 0),
                   key=lambda r: (r["change_aud"], r["symbol"], r["currency"]))[:2],
            comparable)


def pulse(home: Path, *, now: datetime | None = None) -> dict:
    """Project current/prior daily balance receipts into a minimal private UI model."""
    now = datetime.now(timezone.utc) if now is None else now
    if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("A timezone-aware current clock is required.")
    today = now.astimezone(SYDNEY).date()
    source = Path(home) / ".local" / "share" / "bunny-portfolio" / "snapshots"
    latest = None
    previous = None
    for offset in range(LOOKBACK_DAYS + 1):
        day = today - timedelta(days=offset)
        payload = _load(source / (day.isoformat() + ".json"))
        if payload is None:
            continue
        checked = _checked(payload, day, now)
        if latest is None:
            if checked is None:
                return _empty("incomplete",
                              "Latest snapshot has no verified date, rates or four-broker record. Total withheld.",
                              snapshot_date=day.isoformat())
            latest = checked
            if latest["value"] is None:
                break
        elif checked is not None and checked["value"] is not None:
            previous = checked
            break
    if latest is None:
        return _empty("unavailable", "No saved daily snapshot in the last 60 days.")

    total = latest["value"]
    clock = latest["as_of"]
    current = total is not None and latest["date"] == today
    result = _empty("current" if current else "stale" if total is not None else "incomplete", VALUE_NOTE,
                    snapshot_date=latest["date"].isoformat())
    result.update(as_of=clock.isoformat() if clock else None, fx_date=latest["fx"].isoformat(),
                  value_aud=round(total, 2) if total is not None else None)
    notes = result["notes"]
    if latest["missing"]:
        notes.append("Combined value withheld; verified balance or timestamp missing for " +
                     ", ".join(latest["missing"]) + ".")
    elif total is None:
        notes.append("Combined value withheld; broker readings do not form a consistent snapshot.")
    elif not current:
        notes.append("No complete snapshot dated today in Sydney. Showing last saved values, not live balances.")

    changes = {}
    same_bases = (
        previous is not None and total is not None
        and all(latest["accounts"][k]["bases"] == previous["accounts"][k]["bases"] for k in BROKERS))
    if previous is not None:
        result["prior_date"] = previous["date"].isoformat()
        for k, item in latest["accounts"].items():
            prev = previous["accounts"][k]
            if item["bases"] == prev["bases"]:
                changes[k] = _number(item["value"] - prev["value"])
    if same_bases and all(changes.get(k) is not None for k in BROKERS):
        delta = _sum(changes.values())
        if delta is not None:
            prior_value = previous["value"]
            result["change_aud"] = round(delta, 2)
            result["change_pct"] = _number(100 * delta / prior_value) if prior_value > 0 else None
            if result["change_pct"] is not None:
                result["change_pct"] = round(result["change_pct"], 4)
            repriced = [_value(previous["accounts"][k]["entries"], latest["rates"]) for k in BROKERS]
            repriced_total = _sum(repriced) if all(v is not None for v in repriced) else None
            if repriced_total is not None:
                translation = _number(repriced_total - prior_value)
                if translation is not None:
                    result["fx_translation_aud"] = round(translation, 2)
            notes.append(CHANGE_NOTE)
            top_up, top_down, comparable = _movers(latest, previous)
            result.update(top_up=top_up, top_down=top_down, comparable_positions=comparable)
            if top_up or top_down:
                notes.append(MOVERS_NOTE)
    if total is not None and result["change_aud"] is None:
        notes.append("Change unavailable: " + ("account valuation basis changed." if previous is not None
                                                else "no earlier complete snapshot in this window."))

    for k, (name, _) in BROKERS.items():
        b = latest["accounts"].get(k)
        d = changes.get(k)
        result["accounts"].append({
            "name": name, "value_aud": round(b["value"], 2) if b else None,
            "change_aud": round(d, 2) if d is not None else None,
            "as_of": b["as_of"].isoformat() if b else None,
            "estimated": bool(b and any(basis == ESTIMATE for basis, _ in b["bases"])),
        })
    if any(b["estimated"] for b in result["accounts"]):
        notes.append(ESTIMATE_NOTE)
    notes.append(RATE_NOTE)
    return result
