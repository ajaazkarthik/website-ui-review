"""Live Market Regime Engine & Home Trend Widget (read-only, cached).

Combines three grounded evidence pillars into a single 0–100 Market Regime score
(0 = Strongly Buyer's / Bearish, 50 = Balanced, 100 = Strongly Seller's / Bullish):
  1. Real sale vs asking guide (trailing 60d, fallback last 30 sales) — weight 0.45
  2. Daily listing pressure (7d price cuts vs rises & cut share)        — weight 0.35
  3. Sydney macro & auction backdrop (clearance, discount, 3m prices)  — weight 0.20

Provides bounded, monotonic offer-calibration adjustments (aim_less, first_gap, walk_bump)
for `negotiate.py` and strictly point-in-time `historical()` for `accuracy.py` backtesting.
"""
import datetime as dt
import html
import json
import statistics as stat
import threading
from pathlib import Path

HERE = Path(__file__).parent
E = lambda x: html.escape(str(x if x is not None else ''), quote=True)
LOCK = threading.Lock()
CACHE = {}


def adjust_for_index(index):
    """Map regime index [-2.0 .. +2.0] to score [0..100], band label, and bounded offer calibration."""
    idx = max(-2.0, min(2.0, float(index)))
    score = int(round(50.0 + idx * 25.0))
    if score <= 25:
        label, stance, tone = 'Strong Buyer’s Market', 'Bearish · Strongly favours buyers', 'buyer'
    elif score <= 42:
        label, stance, tone = 'Buyer’s Market', 'Softening · Favours buyers', 'buyer'
    elif score <= 57:
        label, stance, tone = 'Balanced Market', 'Neutral · Even ground', 'neutral'
    elif score <= 74:
        label, stance, tone = 'Seller’s Market', 'Firming · Favours sellers', 'seller'
    else:
        label, stance, tone = 'Strong Seller’s Market', 'Bullish · Strongly favours sellers', 'seller'

    aim_less = round(max(-2.5, min(3.5, 0.5 - 1.25 * idx)), 2)
    first_gap = 4.0 if idx <= -0.5 else (3.0 if idx < 0.5 else 2.0)
    walk_bump = 0.0 if idx <= 0.0 else round(min(3.0, 1.5 * idx), 2)
    return dict(
        index=round(idx, 2),
        score=score,
        label=label,
        stance=stance,
        tone=tone,
        aim_less=aim_less,
        first_gap=first_gap,
        walk_bump=walk_bump,
    )


def _sale_ratios(sales_rows):
    mids, tops = [], []
    for r in sales_rows:
        p = r.get('price')
        lo = r.get('ask_lo')
        hi = r.get('ask_hi') or lo
        if not (isinstance(p, (int, float)) and p > 0 and isinstance(lo, (int, float)) and lo > 0):
            continue
        mid = (lo + hi) / 2.0
        mids.append(100.0 * (p / mid - 1.0))
        if hi and hi > 0:
            tops.append(100.0 * (p / hi - 1.0))
    return mids, tops


def _pillar_daily(daily_7d):
    if not daily_7d:
        return None
    cuts = int(daily_7d.get('cuts') or 0)
    rises = int(daily_7d.get('rises') or 0)
    tracked = max(1, int(daily_7d.get('tracked') or 1))
    cut_share = 100.0 * cuts / tracked
    net_ratio = (rises - cuts) / max(1, cuts + rises)
    return max(-2.0, min(2.0, net_ratio * 1.4 + (1.5 - cut_share) * 0.2))


def _pillar_macro(macro_d, neg_d):
    parts = []
    auc = ((neg_d or {}).get('auctions') or {}).get('sold_pct')
    if isinstance(auc, (int, float)):
        parts.append((auc - 60.0) / 15.0)
    disc = ((neg_d or {}).get('market') or {}).get('discount')
    if isinstance(disc, (int, float)):
        parts.append((3.5 - disc) / 1.5)
    dw3m = ((macro_d or {}).get('prices') or {}).get('dwellings_3m')
    if isinstance(dw3m, (int, float)):
        parts.append(dw3m / 3.0)
    if not parts:
        return None
    return max(-2.0, min(2.0, sum(parts) / len(parts)))


def score_pillars(daily_7d, sales_rows, macro_d, neg_d):
    """Blend 3 evidence pillars into a single regime dict."""
    s_daily = _pillar_daily(daily_7d)
    s_macro = _pillar_macro(macro_d, neg_d)

    # Pick trailing 60 days of priced sales with asking guides; fallback to last 30 sales.
    dated = [r for r in (sales_rows or []) if r.get('price') and r.get('ask_lo') and r.get('date')]
    dated.sort(key=lambda r: str(r['date']))
    window_sales = []
    if dated:
        latest_d = dt.date.fromisoformat(str(dated[-1]['date'])[:10])
        cut_d = (latest_d - dt.timedelta(days=60)).isoformat()
        recent_60 = [r for r in dated if str(r['date'])[:10] >= cut_d]
        window_sales = recent_60 if len(recent_60) >= 10 else dated[-30:]
    mids, tops = _sale_ratios(window_sales)
    sale_vs_mid = round(stat.median(mids), 2) if mids else None
    sale_vs_top = round(stat.median(tops), 2) if tops else None
    s_sales = max(-2.0, min(2.0, sale_vs_mid / 1.5)) if (len(mids) >= 5 and sale_vs_mid is not None) else None

    if s_sales is not None and s_daily is not None and s_macro is not None:
        idx = 0.45 * s_sales + 0.35 * s_daily + 0.20 * s_macro
        source = 'live_3_pillars'
    elif s_sales is not None and s_daily is not None:
        idx = 0.56 * s_sales + 0.44 * s_daily
        source = 'live_2_pillars_sales_daily'
    elif s_sales is not None and s_macro is not None:
        idx = 0.70 * s_sales + 0.30 * s_macro
        source = 'live_2_pillars_sales_macro'
    elif s_daily is not None and s_macro is not None:
        idx = 0.65 * s_daily + 0.35 * s_macro
        source = 'live_2_pillars_daily_macro'
    elif s_sales is not None:
        idx = s_sales
        source = 'live_1_pillar_sales'
    elif s_daily is not None:
        idx = s_daily
        source = 'live_1_pillar_daily'
    elif s_macro is not None:
        idx = s_macro
        source = 'live_1_pillar_macro'
    else:
        idx = 0.0
        source = 'baseline_default'

    reg = adjust_for_index(idx)
    reg.update(
        pillars=dict(
            daily=round(s_daily, 2) if s_daily is not None else None,
            sales=round(s_sales, 2) if s_sales is not None else None,
            macro=round(s_macro, 2) if s_macro is not None else None,
        ),
        sale_vs_mid=sale_vs_mid,
        sale_vs_top=sale_vs_top,
        sales_n=len(mids),
        source=source,
    )
    return reg


def historical(sale_rows, as_of_date):
    """Strictly point-in-time historical regime using ONLY priced sales dated < as_of_date."""
    as_of_iso = as_of_date.isoformat() if isinstance(as_of_date, dt.date) else str(as_of_date)[:10]
    prior = [r for r in (sale_rows or []) if r.get('price') and r.get('ask_lo') and r.get('date') and str(r['date'])[:10] < as_of_iso]
    if len(prior) < 5:
        return None
    prior.sort(key=lambda r: str(r['date']))
    cut_d = (dt.date.fromisoformat(as_of_iso) - dt.timedelta(days=90)).isoformat()
    win = [r for r in prior if str(r['date'])[:10] >= cut_d]
    if len(win) < 5:
        win = prior[-20:]
    mids, tops = _sale_ratios(win)
    if len(mids) < 5:
        return None
    sale_vs_mid = stat.median(mids)
    s_sales = max(-2.0, min(2.0, sale_vs_mid / 1.5))
    reg = adjust_for_index(s_sales)
    reg.update(
        sale_vs_mid=round(sale_vs_mid, 2),
        sale_vs_top=round(stat.median(tops), 2) if tops else None,
        sales_n=len(mids),
        source='historical_sales',
    )
    return reg


def _short_label(iso):
    try:
        d = dt.date.fromisoformat(str(iso)[:10])
        return f'{d.day} {d:%b}'
    except ValueError:
        return str(iso)[:5]


def _mtime(p):
    try:
        return p.stat().st_mtime_ns
    except OSError:
        return 0


def current(A):
    """Cached live market regime + daily trend series for the Home widget and offer engine."""
    import accuracy as AC
    import dailychanges as DC

    db_p = A.ROOT / 'data/search_twice_weekly/listing_history.sqlite'
    acc_p = HERE / 'accuracy.json'
    neg_p = HERE / 'negotiation.json'
    mac_p = HERE / 'macro.json'
    sig = (_mtime(db_p), _mtime(acc_p), _mtime(neg_p), _mtime(mac_p))
    with LOCK:
        if CACHE.get('sig') == sig:
            return CACHE['v']

    try:
        rows, _, tr = DC.compute(A, True)
    except Exception:
        rows, tr = [], None
    try:
        acc = AC.load() or {}
    except Exception:
        acc = {}
    try:
        neg_d = json.loads(neg_p.read_text())
    except (OSError, ValueError):
        neg_d = {}
    try:
        macro_d = json.loads(mac_p.read_text())
    except (OSError, ValueError):
        macro_d = {}

    daily_7d = None
    for x in (tr or {}).get('rows', []):
        if x.get('days') == 7 and (x.get('kind') or '').lower() == 'all' and x.get('cur'):
            daily_7d = x['cur']
            break

    non_base = [r for r in rows if not r.get('base')]
    # Oldest -> newest, up to last 14 runs.
    recent_runs = list(reversed(non_base[:14]))
    series = []
    for r in recent_runs:
        day_iso = str(r.get('run') or '')[:10]
        series.append(dict(
            day=day_iso,
            label=_short_label(day_iso),
            cuts=int(r.get('cuts') or 0),
            rises=int(r.get('rises') or 0),
            sold=int(r.get('sold') or 0),
            has_sold=r.get('sold') is not None,
            new=int(r.get('new') or 0),
            gone=int(r.get('gone') or 0),
            priced=int(r.get('priced') or 0),
        ))

    # Strict 7-day window (> latest_day - 7 days) so sold_7d never double-counts 8 calendar days.
    sold_7d = withheld_7d = new_7d = 0
    if non_base:
        latest_day = dt.date.fromisoformat(str(non_base[0]['run'])[:10])
        cutoff = (latest_day - dt.timedelta(days=7)).isoformat()
        for r in non_base:
            if str(r.get('run') or '')[:10] > cutoff:
                sold_7d += int(r.get('sold') or 0)
                withheld_7d += int(r.get('withheld') or 0)
                new_7d += int(r.get('new') or 0)

    cuts_7d = int((daily_7d or {}).get('cuts') if daily_7d else sum(x['cuts'] for x in series[-7:]))
    rises_7d = int((daily_7d or {}).get('rises') if daily_7d else sum(x['rises'] for x in series[-7:]))
    cut_share_7d = float((daily_7d or {}).get('share') or 0.0)
    avg_cut_7d = float((daily_7d or {}).get('cut_avg') or 0.0)
    avg_rise_7d = float((daily_7d or {}).get('rise_avg') or 0.0)

    reg = score_pillars(daily_7d, acc.get('rows') or [], macro_d, neg_d)
    reg.update(
        series=series,
        cuts_7d=cuts_7d,
        rises_7d=rises_7d,
        cut_share_7d=round(cut_share_7d, 1),
        avg_cut_7d=round(avg_cut_7d, 1),
        avg_rise_7d=round(avg_rise_7d, 1),
        sold_7d=sold_7d,
        withheld_7d=withheld_7d,
        new_7d=new_7d,
        as_of=str(non_base[0]['run'])[:10] if non_base else '',
        runs_count=len(series),
    )

    bits = []
    if cuts_7d or rises_7d:
        ratio = f' ({cuts_7d / rises_7d:.1f}×)' if rises_7d > 0 and cuts_7d > rises_7d else ''
        bits.append(f'Sellers cut {cuts_7d} times vs {rises_7d} rises in 7d{ratio}')
    if reg.get('sale_vs_top') is not None:
        v = reg['sale_vs_top']
        bits.append(f'recent sales closed {abs(v):.1f}% {"below" if v < 0 else "above"} top guide')
    reg['one_liner'] = ('; '.join(bits) + '.') if bits else 'Waiting for enough search runs to score the trend.'

    with LOCK:
        CACHE.clear()
        CACHE['sig'] = sig
        CACHE['v'] = reg
    return reg


def chart_svg(series):
    """Compact inline SVG: grouped bars for Cuts (coral) & Sold (teal) + polyline for New listings."""
    if not series:
        return '<p class="muted mkt-empty">Not enough daily runs yet to draw the trend graph.</p>'
    W, H = 340, 130
    L, R, T, B = 28, 10, 12, 24
    pw, ph = W - L - R, H - T - B
    max_val = max([4] + [max(d['cuts'], d['sold'], d['new']) for d in series])
    # Nice even top tick.
    step = 1 if max_val <= 6 else (5 if max_val <= 25 else (10 if max_val <= 60 else 20))
    ymax = ((max_val + step - 1) // step) * step
    ymid = ymax / 2.0

    Y = lambda v: T + ph - (max(0, v) / ymax) * ph
    n = len(series)
    slot = pw / max(1, n)
    bw = max(5.0, min(14.0, slot * 0.28))

    out = [f'<svg class="mkt-svg" viewBox="0 0 {W} {H}" role="img" aria-label="Daily market trend: price cuts, sold homes, and new listings">']
    # Horizontal gridlines + axis labels
    for val, lbl in ((0, '0'), (ymid, f'{ymid:g}'), (ymax, f'{ymax:g}')):
        yy = Y(val)
        out.append(f'<line class="mkt-grid" x1="{L}" x2="{W - R}" y1="{yy:.1f}" y2="{yy:.1f}"/>')
        out.append(f'<text class="mkt-ax" x="{L - 5}" y="{yy + 3:.1f}" text-anchor="end">{lbl}</text>')

    # Grouped bars: Cuts (coral) & Sold (teal)
    pts = []
    for i, d in enumerate(series):
        cx = L + slot * (i + 0.5)
        h_cut = max(0.0, Y(0) - Y(d['cuts']))
        h_sold = max(0.0, Y(0) - Y(d['sold']))
        tip_cut = f'{d["label"]}: {d["cuts"]} price cut{"s" if d["cuts"] != 1 else ""}'
        tip_sold = f'{d["label"]}: {d["sold"]} sold' if d['has_sold'] else f'{d["label"]}: sold check not run yet'
        out.append(f'<rect class="mkt-bar-cut" x="{cx - bw - 1:.1f}" y="{Y(d["cuts"]):.1f}" width="{bw:.1f}" height="{h_cut:.1f}" rx="2"><title>{E(tip_cut)}</title></rect>')
        if d['has_sold'] or d['sold'] > 0:
            out.append(f'<rect class="mkt-bar-sold" x="{cx + 1:.1f}" y="{Y(d["sold"]):.1f}" width="{bw:.1f}" height="{h_sold:.1f}" rx="2"><title>{E(tip_sold)}</title></rect>')
        pts.append((cx, Y(d['new']), d))

    # Polyline + dots for New listings
    if len(pts) >= 2:
        poly = ' '.join(f'{x:.1f},{y:.1f}' for x, y, _ in pts)
        out.append(f'<polyline class="mkt-line-new" points="{poly}" fill="none"/>')
    for x, y, d in pts:
        tip_new = f'{d["label"]}: {d["new"]} new listing{"s" if d["new"] != 1 else ""}'
        out.append(f'<circle class="mkt-dot-new" cx="{x:.1f}" cy="{y:.1f}" r="3"><title>{E(tip_new)}</title></circle>')

    # Smart non-overlapping X ticks (at most 5 evenly spaced).
    max_ticks = min(n, 5)
    if max_ticks == n:
        tick_idx = list(range(n))
    else:
        tick_idx = sorted({round(i * (n - 1) / (max_ticks - 1)) for i in range(max_ticks)})
    for i in tick_idx:
        cx = L + slot * (i + 0.5)
        out.append(f'<text class="mkt-ax" x="{cx:.1f}" y="{H - 7}" text-anchor="middle">{E(series[i]["label"])}</text>')
    out.append('</svg>')
    return ''.join(out)


def _cal_summary(reg):
    al = reg['aim_less']
    aim_txt = f'{abs(al):.1f}% under mid' if al >= 0 else f'{abs(al):.1f}% above mid'
    wb = reg['walk_bump']
    walk_txt = '≤ guide top' if wb <= 0 else f'≤ +{wb:.1f}% above top (cap $1m)'
    return f'aim {aim_txt} · open {reg["first_gap"]:g}% lower · walk {walk_txt}'


def _gauge_svg(score):
    """CSP-safe inline SVG gauge (zero inline style attributes) mapping 0..100 Buyer -> Seller."""
    s = max(0, min(100, int(score)))
    x = 10 + (s / 100.0) * 300.0
    return (
        '<svg class="mkt-gauge-svg" viewBox="0 0 320 22" role="img" '
        f'aria-label="Market favour gauge: {s} out of 100 (0 Buyer’s, 50 Balanced, 100 Seller’s)">'
        '<defs><linearGradient id="mktGrad" x1="0%" y1="0%" x2="100%" y2="0%">'
        '<stop offset="0%" stop-color="#1b8a62"/>'
        '<stop offset="30%" stop-color="#68b893"/>'
        '<stop offset="50%" stop-color="#e9c97b"/>'
        '<stop offset="75%" stop-color="#e49174"/>'
        '<stop offset="100%" stop-color="#c53b3b"/>'
        '</linearGradient></defs>'
        '<rect x="10" y="6" width="300" height="10" rx="5" fill="url(#mktGrad)"/>'
        f'<circle cx="{x:.1f}" cy="11" r="7.5" fill="#fff" stroke="#16302a" stroke-width="3"/>'
        '</svg>'
    )


def widget(A):
    """Compact Home sidebar Market Trend widget with gauge, 4 KPIs, SVG chart, and calibration status."""
    try:
        reg = current(A)
    except Exception:
        return ''
    tone = reg['tone']
    st_top = reg.get('sale_vs_top')
    top_txt = f'{st_top:+.1f}%' if st_top is not None else '–'
    top_sub = f'{reg["sales_n"]} recent sales' if reg.get('sales_n') else 'waiting for sales'
    cut_sub = f'{reg["cut_share_7d"]:.1f}% tracked · avg {reg["avg_cut_7d"]:+.1f}%' if reg.get('cut_share_7d') else 'no cuts recorded'
    rise_sub = f'avg rise {reg["avg_rise_7d"]:+.1f}%' if reg.get('rises_7d') and reg.get('avg_rise_7d') else 'no rises recorded'
    badge_txt = f'{reg["label"]} · {"Bearish" if tone == "buyer" else "Bullish" if tone == "seller" else "Neutral"}'
    return (
        '<section class="panel mkt-w" id="market-trend">'
        '<div class="row mkt-head"><h2>Market trend</h2><a href="/changes">Full data →</a></div>'
        f'<div class="mkt-badge-row"><span class="mkt-badge {tone}">{E(badge_txt)}</span>'
        f'<span class="mkt-score">{reg["score"]}/100</span></div>'
        '<div class="mkt-gauge">'
        + _gauge_svg(reg['score'])
        + '<div class="mkt-gauge-labels"><span>Buyer’s (0)</span><span>Balanced (50)</span><span>Seller’s (100)</span></div>'
        '</div>'
        f'<p class="mkt-one">{E(reg["one_liner"])}</p>'
        '<div class="mkt-kpis">'
        f'<div class="mkt-kpi cut"><strong>{reg["cuts_7d"]}</strong><small>Price cuts (7d)</small><em>{E(cut_sub)}</em></div>'
        f'<div class="mkt-kpi rise"><strong>{reg["rises_7d"]}</strong><small>Price rises (7d)</small><em>{E(rise_sub)}</em></div>'
        f'<div class="mkt-kpi sold"><strong>{reg["sold_7d"]}</strong><small>Sold (7d)</small><em>{reg["withheld_7d"]} price withheld</em></div>'
        f'<div class="mkt-kpi gap"><strong>{E(top_txt)}</strong><small>Sold vs top guide</small><em>{E(top_sub)}</em></div>'
        '</div>'
        '<div class="mkt-leg"><span><i class="sw cut"></i>Cuts</span><span><i class="sw sold"></i>Sold</span><span><i class="sw new"></i>New</span></div>'
        + chart_svg(reg['series'])
        + f'<p class="mkt-foot"><b>Auto-calibrated ({E(reg["label"])}):</b> {E(_cal_summary(reg))} · <a href="/estimates">See calibration →</a></p>'
        '</section>'
    )


def banner(reg):
    """Compact calibration banner for /property (#calibration) and /estimates."""
    if not reg:
        return ''
    tone = reg.get('tone', 'neutral')
    return (
        f'<div class="mkt-cal-strip {tone}">'
        f'<span class="mkt-badge {tone}">{E(reg["label"])} · {reg["score"]}/100</span>'
        f'<span class="mkt-cal-copy">Dynamic calibration active: <strong>{E(_cal_summary(reg))}</strong> '
        '(automatically shifts up in a seller’s market and down in a buyer’s market; hard cap $1m).</span>'
        '</div>'
    )
