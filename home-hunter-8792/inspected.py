"""Inspected homes log, field scorecard, reality-check insight & My Homes promotion funnel.

Stored in its own `inspected_homes` table inside `buyer_website_feedback.sqlite` so marking
a home Inspected NEVER writes to `followed` / `feedback` or pollutes `My homes`.
"""
import datetime as dt
import html
import json
import os
import re
from contextlib import closing
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import evidence as EV
import glance as G
import look as L
import mine as MY
import negotiate as NG

SYDNEY = ZoneInfo('Australia/Sydney')
E = lambda x: html.escape(str(x if x is not None else ''), quote=True)

VERDICTS = [
    ('love', 'Love it — shortlist'),
    ('maybe', 'Maybe — keep watching'),
    ('pass', 'Pass — not for us'),
]
VERDICT_MAP = dict(VERDICTS)
VERDICT_SHORT = {'love': 'Love it', 'maybe': 'Maybe', 'pass': 'Pass'}

SCORE_FIELDS = [
    ('s_condition', 'Condition & damp', 'Cond'),
    ('s_noise', 'Noise & street', 'Noise'),
    ('s_light', 'Light & layout', 'Light'),
    ('s_family', 'Kids, yard & parking', 'Family'),
    ('s_value', 'Value feel', 'Value'),
]

RED_FLAGS = [
    ('mould', 'Mould / damp'),
    ('cracks', 'Cracks / movement'),
    ('noise', 'Train / road noise'),
    ('dark', 'Dark rooms'),
    ('small_garage', 'Tight garage / parking'),
    ('busy_road', 'Busy street'),
    ('needs_reno', 'Needs renovation'),
    ('strata_walls', 'Thin shared walls'),
]
FLAG_MAP = dict(RED_FLAGS)


def init(c):
    c.execute(
        '''CREATE TABLE IF NOT EXISTS inspected_homes(
            property_key TEXT PRIMARY KEY,
            address TEXT NOT NULL,
            inspected_on TEXT NOT NULL,
            verdict TEXT NOT NULL,
            s_condition INTEGER,
            s_noise INTEGER,
            s_light INTEGER,
            s_family INTEGER,
            s_value INTEGER,
            flags TEXT NOT NULL,
            gut_price INTEGER,
            notes TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )'''
    )


def _row_to_dict(row):
    d = dict(row)
    try:
        d['flags'] = json.loads(d.get('flags') or '[]')
        if not isinstance(d['flags'], list):
            d['flags'] = []
    except (TypeError, ValueError):
        d['flags'] = []
    return d


def all_map(A):
    """Safe read-only dict {property_key: inspected_record}."""
    try:
        with closing(A.connect_feedback()) as c:
            if not c.execute("select 1 from sqlite_master where name='inspected_homes'").fetchone():
                return {}
            c.row_factory = __import__('sqlite3').Row
            return {r['property_key']: _row_to_dict(r) for r in c.execute('select * from inspected_homes')}
    except Exception:
        return {}


def get(A, key):
    return all_map(A).get(key)


def _parse_money(raw):
    s = str(raw or '').strip().lower().replace('$', '').replace(',', '').replace(' ', '')
    if not s:
        return None
    mult = 1
    if s.endswith('m'):
        mult = 1_000_000
        s = s[:-1]
    elif s.endswith('k'):
        mult = 1_000
        s = s[:-1]
    try:
        val = int(round(float(s) * mult))
        if val <= 0 or val > 10_000_000:
            raise ValueError('Enter a realistic AUD price (e.g. 820000 or 820k)')
        return val
    except ValueError:
        raise ValueError('Enter a valid gut price (e.g. 820000 or 820k)')


def save(A, r, form_dict):
    """Save or update an inspection scorecard without touching `followed` or `feedback`."""
    if os.environ.get('HOME_HUNTER_READ_ONLY') == '1':
        raise ValueError('This copy is read-only. Log inspections on the main site.')
    v = lambda k, d='': (form_dict.get(k) or [d])[0].strip()

    verdict = v('verdict', 'maybe')
    if verdict not in VERDICT_MAP:
        raise ValueError('Choose a valid verdict: Love it, Maybe, or Pass')

    raw_day = v('inspected_on') or dt.datetime.now(SYDNEY).date().isoformat()
    try:
        inspected_on = dt.date.fromisoformat(raw_day).isoformat()
    except ValueError:
        raise ValueError('Use a valid inspection date (YYYY-MM-DD)')

    scores = {}
    for col, _, _ in SCORE_FIELDS:
        raw_s = v(col)
        if not raw_s:
            scores[col] = None
        else:
            try:
                iv = int(raw_s)
            except ValueError:
                raise ValueError('Scores must be 1 to 5')
            if not 1 <= iv <= 5:
                raise ValueError('Scores must be 1 to 5')
            scores[col] = iv

    raw_flags = form_dict.get('flags') or []
    flags = [f for f in dict.fromkeys(raw_flags) if f in FLAG_MAP]
    gut_price = _parse_money(v('gut_price'))
    notes = v('notes')[:2000]

    with closing(A.connect_feedback()) as c, c:
        init(c)
        c.execute(
            '''INSERT OR REPLACE INTO inspected_homes(
                property_key, address, inspected_on, verdict,
                s_condition, s_noise, s_light, s_family, s_value,
                flags, gut_price, notes, updated_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)''',
            (
                r['_key'], r['a'], inspected_on, verdict,
                scores['s_condition'], scores['s_noise'], scores['s_light'],
                scores['s_family'], scores['s_value'],
                json.dumps(flags), gut_price, notes, EV.now(),
            ),
        )


def remove(A, key):
    if os.environ.get('HOME_HUNTER_READ_ONLY') == '1':
        raise ValueError('This copy is read-only.')
    with closing(A.connect_feedback()) as c, c:
        init(c)
        c.execute('delete from inspected_homes where property_key=?', (key,))


def total_score(rec):
    if not rec:
        return 0, 0
    vals = [rec.get(col) for col, _, _ in SCORE_FIELDS if isinstance(rec.get(col), int)]
    return sum(vals), len(vals) * 5


def _k(v):
    return '–' if not isinstance(v, (int, float)) else (f'${v/1e6:.2f}m' if v >= 1e6 else f'${v/1e3:,.0f}k')


def reality_check(A, r, rec):
    """Smart post-inspection synthesis comparing field scorecard, AI rank, flags, and gut price."""
    bits = []
    tot, mx = total_score(rec)
    flags = rec.get('flags') or []
    gut = rec.get('gut_price')
    p = NG.of(A, r) or {} if r else {}
    aim = p.get('target')
    ask_hi = (r.get('hi') or r.get('lo')) if r else None

    if rec.get('verdict') == 'love' and len(flags) >= 2:
        bits.append(f'Strong feel ({tot}/{mx}) but {len(flags)} red flags logged — price the fixes into your offer or get B&P before bidding.')
    elif rec.get('verdict') == 'love' and mx and tot >= mx * 0.8:
        bits.append(f'Top field pick ({tot}/{mx}) — strong candidate to move into My homes and request the contract.')
    elif rec.get('verdict') == 'pass' and ('mould' in flags or 'cracks' in flags or 'noise' in flags):
        named = ', '.join(FLAG_MAP[f].lower() for f in flags if f in ('mould', 'cracks', 'noise'))
        bits.append(f'Logged deal-breaker(s): {named}. Good call keeping it out of My homes.')
    elif mx and tot <= mx * 0.5:
        bits.append(f'Low field score ({tot}/{mx}) — keep as reference only unless price drops sharply.')

    if gut and aim:
        diff = gut - aim
        if diff < -15000:
            bits.append(f'Your gut price ({_k(gut)}) is {_k(-diff)} BELOW our Aim ({_k(aim)}) — trust your eyes; open lower.')
        elif diff > 15000:
            bits.append(f'Your gut price ({_k(gut)}) is {_k(diff)} ABOVE our Aim ({_k(aim)}) — don’t overpay; check the cap ({_k(p.get("walk"))}).')
        else:
            bits.append(f'Your gut price ({_k(gut)}) lines up right with our Aim ({_k(aim)}).')
    elif gut and ask_hi:
        gap_pct = 100 * (gut / ask_hi - 1)
        bits.append(f'Your gut price ({_k(gut)}) is {abs(gap_pct):.0f}% {"below" if gap_pct < 0 else "above"} the asking top ({_k(ask_hi)}).')

    return ' '.join(bits) if bits else 'Saved in your Inspected log. Promote to My homes whenever you want to track it.'


def quick_form(A, r, token, rec=None, ret='property', collapsed=True):
    """Reusable mobile-friendly inspection scorecard form (POST /inspected-save)."""
    today_s = dt.datetime.now(SYDNEY).date().isoformat()
    verdict = (rec or {}).get('verdict') or 'maybe'
    day_val = (rec or {}).get('inspected_on') or today_s
    gut_val = str((rec or {}).get('gut_price') or '')
    notes_val = (rec or {}).get('notes') or ''
    cur_flags = set((rec or {}).get('flags') or [])

    scores_html = ''.join(
        f'<label>{E(lbl)}<select name="{col}">'
        '<option value="">–</option>'
        + ''.join(
            f'<option value="{n}"{" selected" if (rec or {}).get(col) == n else ""}>{n} / 5</option>'
            for n in (5, 4, 3, 2, 1)
        )
        + '</select></label>'
        for col, lbl, _ in SCORE_FIELDS
    )
    flags_html = ''.join(
        f'<label class="ins-flag-opt"><input type="checkbox" name="flags" value="{k}"{" checked" if k in cur_flags else ""}><span>{E(lbl)}</span></label>'
        for k, lbl in RED_FLAGS
    )
    summary_txt = 'Update inspection scorecard' if rec else 'Mark as Inspected (log scorecard)'
    inner = (
        f'<form method="post" action="/inspected-save" class="ins-form">'
        f'<input type="hidden" name="csrf" value="{E(token)}">'
        f'<input type="hidden" name="key" value="{E(r["_key"])}">'
        f'<input type="hidden" name="return" value="{E(ret)}">'
        '<div class="ins-form-row">'
        '<label>Verdict<select name="verdict">'
        + ''.join(f'<option value="{k}"{" selected" if k == verdict else ""}>{E(lbl)}</option>' for k, lbl in VERDICTS)
        + '</select></label>'
        f'<label>Inspection date<input type="date" name="inspected_on" value="{E(day_val)}" required></label>'
        f'<label>Your gut price (AUD)<input type="text" name="gut_price" value="{E(gut_val)}" placeholder="e.g. 820000 or 820k"></label>'
        '</div>'
        f'<div class="ins-score-inputs">{scores_html}</div>'
        f'<fieldset class="ins-flag-set"><legend>Red flags spotted on site</legend><div class="ins-flag-grid">{flags_html}</div></fieldset>'
        f'<label>Field notes<textarea name="notes" rows="2" maxlength="2000" placeholder="Natural light, street feel, agent comments, neighbour boundary, damp spots…">{E(notes_val)}</textarea></label>'
        '<div class="ins-form-actions">'
        f'<button type="submit">{"Update Inspected log" if rec else "Save to Inspected"}</button>'
        '<span class="muted">Kept separate from <strong>My homes</strong> until you choose to move it there.</span>'
        '</div></form>'
    )
    cls = ' class="row-fold ins-fold"' if collapsed else ' open class="ins-fold"'
    return f'<details{cls}><summary>{E(summary_txt)}</summary>{inner}</details>'


def property_widget(A, r, token):
    """Compact inspection-log box rendered inside #inspect-prep on /property."""
    rec = get(A, r['_key'])
    if rec:
        tot, mx = total_score(rec)
        score_s = f' · <strong>{tot}/{mx}</strong>' if mx else ''
        rc = reality_check(A, r, rec)
        followed = r['_key'] in MY.keys(A)
        promote_btn = (
            '<span class="ins-pill in-mine">✓ In My homes</span>'
            if followed
            else (
                f'<form method="post" action="/follow" class="ins-inline-form">'
                f'<input type="hidden" name="csrf" value="{E(token)}">'
                f'<input type="hidden" name="key" value="{E(r["_key"])}">'
                '<input type="hidden" name="on" value="1">'
                f'<input type="hidden" name="return" value="{E(A.propurl(r["_key"]))}#inspect-log">'
                '<button type="submit" class="button secondary">Move to My homes →</button></form>'
            )
        )
        head = (
            f'<div class="ins-logged-bar">'
            f'<span class="ins-verdict {E(rec["verdict"])}">{E(VERDICT_SHORT.get(rec["verdict"], rec["verdict"]))}</span>'
            f'<span>Inspected <strong>{E(rec["inspected_on"])}</strong>{score_s}</span>'
            f'{promote_btn}<a href="/inspected">Open Inspected log →</a></div>'
            f'<p class="ins-reality">{E(rc)}</p>'
        )
    else:
        head = (
            '<p class="muted ins-empty-hint">Been inside this home? Log your verdict, 1–5 field scores, red flags and gut price here — '
            'kept separate in <a href="/inspected">Inspected</a> until you decide to move it to <strong>My homes</strong>.</p>'
        )
    return f'<div class="ins-prop-box" id="inspect-log">{head}{quick_form(A, r, token, rec=rec, ret="property", collapsed=True)}</div>'


def _fmt_day_short(iso_day):
    try:
        d = dt.date.fromisoformat(iso_day)
        return f'{d:%a} {d.day} {d:%b %Y}'
    except ValueError:
        return str(iso_day or '')


def page(A, token, q):
    import ai_rank as AI
    import inspection_planner as IP

    imap = all_map(A)
    rows, _ = A.data()
    by_key = {r['_key']: r for r in rows}
    followed = set(MY.keys(A))
    try:
        ai_num, _ = AI.numbers(A, AI.load(None, A))
    except Exception:
        ai_num = {}

    flt = (q.get('verdict') or ['all'])[0]
    if flt not in ('all', 'love', 'maybe', 'pass'):
        flt = 'all'

    records = sorted(
        imap.values(),
        key=lambda x: (x.get('inspected_on') or '', {'love': 3, 'maybe': 2, 'pass': 1}.get(x.get('verdict'), 0), x.get('updated_at') or ''),
        reverse=True,
    )
    cnt_love = sum(1 for x in records if x.get('verdict') == 'love')
    cnt_maybe = sum(1 for x in records if x.get('verdict') == 'maybe')
    cnt_pass = sum(1 for x in records if x.get('verdict') == 'pass')
    cnt_promoted = sum(1 for x in records if x['property_key'] in followed)

    shown = [x for x in records if flt == 'all' or x.get('verdict') == flt]

    banner = ''
    if 'saved' in q:
        banner = '<div class="callout success">Inspection scorecard saved to <strong>Inspected</strong> (kept separate from My homes).</div>'
    elif 'moved' in q:
        banner = '<div class="callout success">Updated <strong>My homes</strong> tracking list. Your inspection scorecard stays saved here.</div>'
    elif 'removed' in q:
        banner = '<div class="callout">Removed from your Inspected log.</div>'

    liked_keys = [x['property_key'] for x in records if x.get('verdict') in ('love', 'maybe') and x['property_key'] in by_key][:4]
    cmp_btn = (
        '<a class="button" href="/compare?' + E(urlencode([('key', k) for k in liked_keys] + [('back', '/inspected')])) + '">Compare liked homes →</a>'
        if len(liked_keys) >= 2 else ''
    )

    funnel = (
        '<div class="ins-funnel">'
        f'<a class="ins-f-tile{" on" if flt == "all" else ""}" href="/inspected"><strong>{len(records)}</strong><span>All inspected</span></a>'
        f'<a class="ins-f-tile love{" on" if flt == "love" else ""}" href="/inspected?verdict=love"><strong>{cnt_love}</strong><span>Love it</span></a>'
        f'<a class="ins-f-tile maybe{" on" if flt == "maybe" else ""}" href="/inspected?verdict=maybe"><strong>{cnt_maybe}</strong><span>Maybe</span></a>'
        f'<a class="ins-f-tile pass{" on" if flt == "pass" else ""}" href="/inspected?verdict=pass"><strong>{cnt_pass}</strong><span>Pass</span></a>'
        f'<a class="ins-f-tile mine" href="/mine"><strong>{cnt_promoted}</strong><span>Moved to My homes</span></a>'
        '</div>'
    )

    cards_html = ''
    if shown:
        cards = []
        for rec in shown:
            k = rec['property_key']
            r = by_key.get(k)
            is_mine = k in followed
            tot, mx = total_score(rec)
            ar = ai_num.get(k)
            bphotos = A.buyer_photo_list(k)
            bstrip = ''
            if bphotos:
                bstrip = '<div class="ins-bphotos">' + ''.join(
                    f'<a href="{E("/buyer-photo?" + urlencode({"key": k, "file": bp["file"]}))}" target="_blank" rel="noopener noreferrer">'
                    f'<img src="{E("/buyer-photo?" + urlencode({"key": k, "file": bp["file"]}))}" alt="Your inspection photo"></a>'
                    for bp in bphotos[:5]
                ) + (f'<span class="muted">+{len(bphotos) - 5} more</span>' if len(bphotos) > 5 else '') + '</div>'

            if r:
                street, suburb = G.where(r)
                title_h = f'<a href="{E(A.propurl(k, "/inspected"))}">{E(street)}, {E(suburb)}</a>'
                thumb = L.photo_thumb(A, r, cls='ai-thumb-sm')
                price_s = G.span(r)
                p = NG.of(A, r) or {}
                aim_s = _k(p.get('target')) if p.get('target') else '–'
                prog_s = A.badge(r) or (f'#{r["prank"]}' if r.get('prank') else '–')
                rc = reality_check(A, r, rec)
                meta_line = f'<strong>{E(price_s)}</strong> · Aim {E(aim_s)} · AI {E(f"#{ar}" if ar else "–")} · Program {E(prog_s)}'
            else:
                title_h = E(rec['address'])
                thumb = ''
                rc = 'No longer in the latest active capture; scorecard preserved.'
                meta_line = 'Archived / off-market listing'

            score_pills = ''.join(
                f'<span class="ins-s-pill s-{rec[col]}">{E(short)} <b>{rec[col]}/5</b></span>'
                for col, _, short in SCORE_FIELDS if isinstance(rec.get(col), int)
            )
            flag_pills = ''.join(
                f'<span class="ins-f-pill">{E(FLAG_MAP.get(f, f))}</span>'
                for f in (rec.get('flags') or [])
            )
            gut_html = ''
            if rec.get('gut_price'):
                gut_html = f'<p class="ins-gut">Your gut price: <strong>{_k(rec["gut_price"])}</strong>'
                if r:
                    p = NG.of(A, r) or {}
                    if p.get('target'):
                        diff = rec['gut_price'] - p['target']
                        gut_html += f' <span class="muted">({_k(abs(diff))} {"below" if diff < 0 else "above" if diff > 0 else "at"} Aim)</span>'
                gut_html += '</p>'

            if is_mine:
                move_btn = (
                    '<span class="ins-pill in-mine">✓ In My homes</span> '
                    f'<form method="post" action="/follow" class="ins-inline-form">'
                    f'<input type="hidden" name="csrf" value="{E(token)}">'
                    f'<input type="hidden" name="key" value="{E(k)}">'
                    '<input type="hidden" name="on" value="0">'
                    '<input type="hidden" name="return" value="/inspected">'
                    '<button type="submit" class="ins-link-btn">Remove from My homes</button></form>'
                )
            else:
                move_btn = (
                    f'<form method="post" action="/follow" class="ins-inline-form">'
                    f'<input type="hidden" name="csrf" value="{E(token)}">'
                    f'<input type="hidden" name="key" value="{E(k)}">'
                    '<input type="hidden" name="on" value="1">'
                    '<input type="hidden" name="return" value="/inspected">'
                    '<button type="submit" class="button">Move to My homes →</button></form>'
                ) if r else ''

            del_btn = (
                f'<form method="post" action="/inspected-delete" class="ins-inline-form">'
                f'<input type="hidden" name="csrf" value="{E(token)}">'
                f'<input type="hidden" name="key" value="{E(k)}">'
                '<button type="submit" class="ins-link-btn danger">Delete log</button></form>'
            )
            edit_html = quick_form(A, r, token, rec=rec, ret='inspected', collapsed=True) if r else ''
            notes_html = f'<p class="ins-notes">{E(rec["notes"])}</p>' if rec.get('notes') else ''

            cards.append(
                f'<article class="panel ins-card v-{E(rec["verdict"])}">'
                '<div class="ins-card-top">'
                + thumb
                + '<div class="ins-card-head">'
                f'<div class="ins-card-title-row"><h3>{title_h}</h3>'
                f'<span class="ins-verdict {E(rec["verdict"])}">{E(VERDICT_SHORT.get(rec["verdict"], rec["verdict"]))}</span></div>'
                f'<p class="ins-meta">{meta_line}</p>'
                f'<p class="muted ins-date">Inspected {E(_fmt_day_short(rec["inspected_on"]))}'
                + (f' · Field score <strong>{tot}/{mx}</strong>' if mx else '')
                + '</p></div></div>'
                + (f'<div class="ins-scores">{score_pills}</div>' if score_pills else '')
                + (f'<div class="ins-flags">{flag_pills}</div>' if flag_pills else '')
                + gut_html + notes_html + bstrip
                + f'<p class="ins-reality">{E(rc)}</p>'
                + f'<div class="ins-actions">{move_btn}{del_btn}</div>'
                + edit_html + '</article>'
            )
        cards_html = '<div class="ins-grid">' + ''.join(cards) + '</div>'
    elif records:
        cards_html = '<section class="panel"><p class="muted">No homes in this verdict bucket yet. <a href="/inspected">Show all inspected homes</a>.</p></section>'

    # Quick-log section: select any followed/today-open/active home right from /inspected!
    unlogged_followed = [r for r in rows if r['_key'] in followed and r['_key'] not in imap]
    today_d = dt.datetime.now(SYDNEY).date()
    by_day = IP.collect_inspections(A)
    today_unlogged = [it['row'] for it in by_day.get(today_d, []) if it['key'] not in imap and it['key'] not in followed]
    picker_opts = []
    if unlogged_followed:
        picker_opts.append('<optgroup label="Currently in My homes (not logged as inspected yet)">' + ''.join(
            f'<option value="{E(r["_key"])}">{E(r["a"])} · {E(G.span(r))}</option>' for r in unlogged_followed
        ) + '</optgroup>')
    if today_unlogged:
        picker_opts.append('<optgroup label="Open for inspection today">' + ''.join(
            f'<option value="{E(r["_key"])}">{E(r["a"])} · {E(G.span(r))}</option>' for r in today_unlogged[:30]
        ) + '</optgroup>')
    other_active = sorted(
        [r for r in rows if r.get('g') != 'Under offer' and r['_key'] not in imap and r['_key'] not in followed],
        key=lambda r: (ai_num.get(r['_key']) or 9999, r['a']),
    )[:60]
    if other_active:
        picker_opts.append('<optgroup label="Other active homes (by AI rank)">' + ''.join(
            f'<option value="{E(r["_key"])}">AI #{ai_num.get(r["_key"]) or "–"} · {E(r["a"])} · {E(G.span(r))}</option>' for r in other_active
        ) + '</optgroup>')

    today_s = today_d.isoformat()
    q_scores = ''.join(
        f'<label>{E(lbl)}<select name="{col}"><option value="">–</option>'
        + ''.join(f'<option value="{n}">{n} / 5</option>' for n in (5, 4, 3, 2, 1))
        + '</select></label>'
        for col, lbl, _ in SCORE_FIELDS
    )
    q_flags = ''.join(
        f'<label class="ins-flag-opt"><input type="checkbox" name="flags" value="{k}"><span>{E(lbl)}</span></label>'
        for k, lbl in RED_FLAGS
    )
    log_form = (
        '<form method="post" action="/inspected-save" class="ins-form">'
        f'<input type="hidden" name="csrf" value="{E(token)}">'
        '<input type="hidden" name="return" value="inspected">'
        '<div class="ins-form-row ins-picker-row">'
        '<label class="ins-pick-wide">Home you inspected<select name="key" required>'
        '<option value="">Choose a home…</option>' + ''.join(picker_opts) + '</select></label>'
        '<label>Verdict<select name="verdict">'
        + ''.join(f'<option value="{k}"{" selected" if k == "maybe" else ""}>{E(lbl)}</option>' for k, lbl in VERDICTS)
        + '</select></label>'
        f'<label>Date<input type="date" name="inspected_on" value="{E(today_s)}" required></label>'
        '<label>Gut price (AUD)<input type="text" name="gut_price" placeholder="e.g. 820k"></label>'
        '</div>'
        f'<div class="ins-score-inputs">{q_scores}</div>'
        f'<fieldset class="ins-flag-set"><legend>Red flags spotted on site</legend><div class="ins-flag-grid">{q_flags}</div></fieldset>'
        '<label>Field notes<textarea name="notes" rows="2" maxlength="2000" placeholder="Street noise, light, damp, renovation feel, agent comments…"></textarea></label>'
        '<div class="ins-form-actions"><button type="submit">Save to Inspected</button>'
        '<span class="muted">Never adds to <strong>My homes</strong> automatically — promote only your favourites.</span></div></form>'
    )
    # Candidate links list for fast 1-click logging of followed / today's homes.
    quick_links = ''
    q_items = (unlogged_followed[:6] + today_unlogged[:6])[:8]
    if q_items:
        quick_links = '<div class="ins-quick-chips">' + ''.join(
            f'<a class="ins-q-chip" href="{E(A.propurl(r["_key"], "/inspected"))}#inspect-log">'
            f'<strong>{E(G.where(r)[0])}</strong><small>{E(G.where(r)[1])} · {"In My homes" if r["_key"] in followed else "Open today"}</small></a>'
            for r in q_items
        ) + '</div>'

    log_panel = (
        '<section class="panel ins-log-panel">'
        + ('<h2>Log an inspection</h2><p class="muted">Keep every home you walk through here — score it, record red flags and your gut price, then move only the keepers into <strong>My homes</strong>.</p>' + log_form + (('<h3>Quick jump</h3>' + quick_links) if quick_links else '')
           if not records else
           '<details class="row-fold"><summary>+ Log another inspected home</summary>' + log_form + (('<h3>Quick jump</h3>' + quick_links) if quick_links else '') + '</details>')
        + '</section>'
    )

    body = (
        '<div class="heading"><div><h1>Inspected homes</h1>'
        '<p class="muted">Your field-visit scorecard — separate from <strong>My homes</strong>. '
        'Review what you saw, compare your gut price with our Aim, and move only keepers to My homes.</p></div>'
        f'<div class="ins-head-actions">{cmp_btn}<a class="button secondary" href="/inspections">Inspection planner →</a></div></div>'
        + banner + funnel + cards_html + log_panel
    )
    return A.page('Inspected homes', body)
