from __future__ import annotations
import json, math, os
from datetime import datetime, timezone
from decimal import Decimal, ROUND_FLOOR, ROUND_HALF_UP
from pathlib import Path
SYMBOLS = {'PLTR': 444857009, 'IBKR': 43645865, 'AVGO': 313130367}
PLAN_NAME = 'Requested 3-stock protection'

def number(v):
    return isinstance(v, (int, float)) and (not isinstance(v, bool)) and math.isfinite(v)

def money(v):
    return float(Decimal(str(v)).quantize(Decimal('0.01'), rounding=ROUND_FLOOR))

def utcnow():
    return datetime.now(timezone.utc)

def age(v, now):
    try:
        t = datetime.fromisoformat(v.replace('Z', '+00:00'))
        if t.tzinfo is None:
            return None
        age = (now - t).total_seconds()
        return round(age) if age >= 0 else None
    except (ValueError, TypeError, AttributeError):
        return None

def read_private(p):
    try:
        if p.is_symlink() or p.parent.is_symlink() or (not p.is_file()) or (p.stat().st_size > 64000) or p.stat().st_mode & 63:
            return None
        data = json.loads(p.read_text())
        return data if isinstance(data, dict) else None
    except (OSError, ValueError, TypeError):
        return None

def make_draft(r):
    sym = r.get('symbol')
    if sym not in SYMBOLS or r.get('contract_id') != SYMBOLS[sym] or r.get('currency') != 'USD':
        raise ValueError('Contract identity mismatch')
    for k in ('shares', 'account_mark', 'avg_price', 'atr14', 'reference_spread_pct'):
        if not number(r.get(k)) or r[k] <= 0:
            raise ValueError('Missing or invalid ' + k)
    qty, mark, atr = (r['shares'], r['account_mark'], r['atr14'])
    if qty != int(qty) or r.get('history_valid') is not True or mark <= r['avg_price']:
        raise ValueError('Not a verified profitable whole-share reference')
    distance = float((Decimal(str(atr)) * Decimal('1.5')).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))
    stop = money(round(mark - distance, 8))
    if stop <= 0 or stop >= mark:
        raise ValueError('Invalid stop reference')
    ticket = {'symbol': sym, 'contract_id': SYMBOLS[sym], 'action': 'SELL', 'order_type': 'TRAIL', 'quantity': int(qty), 'currency': 'USD', 'trailing_amount': distance, 'initial_stop_reference': stop, 'time_in_force': 'GTC', 'outside_regular_hours': False, 'transmit': False}
    return ticket

def snapshot(home=None, *, now=None, listener=None):
    home = Path(home or Path.home())
    now = now or utcnow()
    root = home / '.config/stocks-ibkr-protection'
    data = read_private(root / 'draft_source.json') or {}
    check = read_private(root / 'paper_check.json') or {}
    live = read_private(root / 'live_check.json') or {}
    execution = read_private(root / 'execution_check.json') or {}
    execution_age = age(execution.get('checked_at'), now)
    execution_blocked = execution_age is not None and execution_age <= 900 and (execution.get('status') == 'BROKER_READ_ONLY')
    live_age = age(live.get('checked_at'), now)
    live_verified = live_age is not None and live_age <= 900 and (live.get('status') == 'LIVE_READ_ONLY_VERIFIED') and (live.get('matched_positions') == 3)
    connected = bool((listener or local_listener)())
    c_age = age(check.get('checked_at'), now)
    paper_verified = connected and c_age is not None and (c_age <= 900) and (check.get('status') == 'PAPER_READ_ONLY_VERIFIED')
    s_age = age(data.get('captured_at'), now)
    matching = data.get('scope') == 'IBKR_CONNECTOR_REVIEW_AND_APPROVE'
    if not matching:
        s_age = None
    raw = data.get('rows') if matching and isinstance(data.get('rows'), list) else []
    orders = data.get('working_orders_count') if matching and s_age is not None and isinstance(data.get('working_orders_count'), int) and (data['working_orders_count'] >= 0) else None
    rows = []
    for sym, conid in SYMBOLS.items():
        matches = [r for r in raw if isinstance(r, dict) and r.get('symbol') == sym]
        r = matches[0] if len(matches) == 1 else {}
        row = {'symbol': sym, 'status': 'DATA_GAP', 'broker_protection': 'UNVERIFIED', 'draft': None}
        if orders == 0:
            row['broker_protection'] = 'NONE_AT_CAPTURE' if s_age is not None and s_age <= 900 else 'UNKNOWN_STALE_CAPTURE'
        try:
            t = make_draft(r)
            row.update({'draft': t, 'mark': r['account_mark'], 'average': r['avg_price'], 'atr14': r['atr14'], 'pnl': r.get('unrealized_pnl') if number(r.get('unrealized_pnl')) else None, 'reference_spread_pct': r['reference_spread_pct'], 'history_end': r.get('history_end'), 'status': 'DRAFT_ONLY', 'reason': 'No live submission; fresh regular-hours quote, split/lot validation and explicit order review required.'})
            if r['reference_spread_pct'] > 3:
                row.update(status='QUOTE_REVIEW', reason='Wide earlier quote spread; verify a current regular-session quote before selecting a trigger.')
            if s_age is None or s_age > 900:
                row['status'] = 'STALE_DRAFT'
            if orders is not None and orders > 0:
                row.update(status='ORDER_RECONCILIATION_REQUIRED', reason='Working orders were present; reconcile reservations and quantities before any future order.')
        except (ValueError, TypeError, KeyError, ArithmeticError):
            row['reason'] = 'No valid, unambiguous local draft reference.'
        if live_verified:
            if live.get('working_orders_count') == 0:
                row['broker_protection'] = 'NONE_AT_LIVE_CHECK'
            if live.get('quotes_available') is False and row['draft']:
                row['status'] = 'LIVE_QUOTE_UNAVAILABLE'
                row['reason'] = 'Live account and holding verified; gateway supplied no current bid/ask/last. Do not submit from this stale reference.'
        if execution_blocked and row['draft']:
            row['status'] = 'BROKER_READ_ONLY'
            row['reason'] = 'IBKR rejected the non-executing preview: API interface read-only (321). No order sent.'
        if paper_verified:
            paper = check.get('positions') or {}
            row['paper_shares'] = paper.get(sym) if number(paper.get(sym)) else None
        rows.append(row)
    return {'name': PLAN_NAME, 'mode': 'DRAFT_READ_ONLY', 'live_execution_enabled': False, 'captured_at': data.get('captured_at') if matching else None, 'capture_age_seconds': s_age, 'working_orders_at_capture': orders, 'source': 'Authenticated IBKR connector snapshot; not a live order feed', 'gateway_installed': (home / 'Applications/IB Gateway/IB Gateway 10.50.app').is_dir(), 'gateway_port': 4002, 'gateway_socket_reachable': connected, 'execution_gate': 'BROKER_READ_ONLY' if execution_blocked else 'UNVERIFIED', 'execution_checked_at': execution.get('checked_at') if execution_age is not None else None, 'live_gateway_port': 4001, 'live_status': 'LIVE_READ_ONLY_VERIFIED' if live_verified else 'NOT_CURRENTLY_VERIFIED', 'live_checked_at': live.get('checked_at') if live_age is not None else None, 'live_working_orders_count': live.get('working_orders_count') if live_verified else None, 'live_quote_status': 'UNAVAILABLE' if live_verified and live.get('quotes_available') is False else 'UNVERIFIED', 'paper_status': 'PAPER_READ_ONLY_VERIFIED' if paper_verified else 'LOGIN_OR_API_VERIFICATION_REQUIRED', 'paper_checked_at': check.get('checked_at') if c_age is not None else None, 'rows': rows, 'note': 'Drafts represent fixed 1.5× ATR14 distances from captured account marks, not a live ratchet or guaranteed fill. No brokerage order was placed by this module.'}

def local_listener(): return False
