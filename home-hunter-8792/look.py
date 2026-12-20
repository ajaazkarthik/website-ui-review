"""Picture-first cards and price bars (owner, 18 Dec 2026: "too many words ... not giving information at the glance").

Presentation only. Every number comes from the same functions the site already uses: glance.signals (colour bands),
fair_value.of (our estimate), negotiate.of (first offer, aim, walk away), decision.readiness (what to check first).
Nothing here changes a rank, a score or the database. Colours sit in CSS classes (the page's CSP blocks inline styles)."""
import html, re
from urllib.parse import urlencode
import glance as G, decision as D, negotiate as NG, fair_value as FV

E = lambda x: html.escape(str(x if x is not None else ''), quote=True)
GOAL, LIMIT = 800_000, 1_000_000

_ICO_HOME = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 10.5 12 3l9 7.5"/><path d="M5 9.5V20h14V9.5"/><path d="M10 20v-5h4v5"/></svg>'
_ICO_TH = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2 10 7 5l5 5v10H2z"/><path d="M12 10l5-5 5 5v10H12z"/><path d="M6 20v-4h2v4"/><path d="M16 20v-4h2v4"/></svg>'
_ICO_BED = '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2 13V7.5A1.5 1.5 0 0 1 3.5 6h9A1.5 1.5 0 0 1 14 7.5V13"/><path d="M2 10.5h12"/><path d="M4 6V4.5A1.5 1.5 0 0 1 5.5 3h5A1.5 1.5 0 0 1 12 4.5V6"/></svg>'
_ICO_BATH = '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2.5 8h11v2.5a3 3 0 0 1-3 3h-5a3 3 0 0 1-3-3V8z"/><path d="M4 8V4.5A1.5 1.5 0 0 1 5.5 3c.7 0 1.2.4 1.4 1"/></svg>'
_ICO_CAR = '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2.5 10.5 4 6.5A1.5 1.5 0 0 1 5.4 5.5h5.2a1.5 1.5 0 0 1 1.4 1l1.5 4v2.5h-11z"/><circle cx="4.8" cy="11.2" r=".8" fill="currentColor"/><circle cx="11.2" cy="11.2" r=".8" fill="currentColor"/></svg>'
_SPEC_ICONS = {'bed': _ICO_BED, 'bath': _ICO_BATH, 'car': _ICO_CAR}


def _photo_store():
    import photo_check as PC
    return (PC.STORE / 'homes').resolve()


def photo_files(r):
    """Sorted Paths of saved listing photos for r inside data/listing_photos/homes. Read-only."""
    key = (r or {}).get('_key')
    if not key:
        return []
    try:
        import photo_check as PC
        rec = PC.index().get(key)
    except Exception:
        return []
    if not rec or not rec.get('dir'):
        return []
    store = _photo_store()
    base = (PC.ROOT / rec['dir']).resolve()
    if not base.is_relative_to(store):
        return []
    pdir = (base / 'photos').resolve()
    if not pdir.is_relative_to(store) or not pdir.is_dir():
        return []
    files = [p.resolve() for p in sorted(pdir.iterdir()) if re.fullmatch(r'photo_\d+\.jpg', p.name)]
    return [p for p in files if p.is_relative_to(store) and p.is_file()]


def photo_list(r):
    return len(photo_files(r))


def photo_file(key, n):
    files = photo_files({'_key': key})
    return files[n - 1] if 1 <= n <= len(files) else None


def photo_thumb(A, r, cls='ai-thumb'):
    """Reusable property thumbnail (real saved photo with count badge, or suburb placeholder). Read-only."""
    if not r:
        return ''
    street, suburb = G.where(r)
    kind = (r.get('t') or '').capitalize()
    link = E(A.propurl(r['_key']))
    n_photos = photo_list(r)
    if n_photos:
        pu = '/photo?' + urlencode({'key': r['_key'], 'n': 1, 'w': 640})
        badge = f'<span class="photo-count">{n_photos} photo{"s" if n_photos != 1 else ""}</span>' if cls != 'ai-thumb-sm' else ''
        return f'<a class="{E(cls)}" href="{link}"><img src="{E(pu)}" alt="{E(street)}, {E(suburb)}" decoding="async">{badge}</a>'
    is_th = (r.get('g') == 'Townhouse') or ('townhouse' in (r.get('t') or '').lower())
    ico = _ICO_TH if is_th else _ICO_HOME
    ptype = 'townhouse' if is_th else 'house'
    short_kind = kind or 'Home'
    if cls == 'ai-thumb-sm':
        low_k = short_kind.lower()
        if 'townhouse' in low_k:
            short_kind = 'Townhouse'
        elif 'duplex' in low_k or 'semi' in low_k:
            short_kind = 'Duplex'
        elif 'villa' in low_k:
            short_kind = 'Villa'
        elif len(short_kind) > 10:
            short_kind = short_kind[:9] + '…'
    return (f'<a class="{E(cls)} vc-placeholder {ptype}" href="{link}">{ico}'
            f'<span class="vc-ph-sub">{E(suburb or "Home")}</span>'
            f'<span class="vc-ph-type">{E(short_kind)}</span></a>')


def k(v):
    """$845k / $1.02m"""
    return '–' if not isinstance(v, (int, float)) else (f'${v/1e6:.2f}m' if v >= 1e6 else f'${v/1e3:,.0f}k')


def chips(r):
    """The colour signals as short chips: Value, Travel, Crime, Schools, Built, Flood (price is shown big instead)."""
    out = []
    for n, l, big, d in G.signals(r):
        if n == 'Price':
            continue
        if n == 'Crime':
            m = re.match(r'(\d+)% (above|below)', big)
            big = (('+' if m[2] == 'above' else '−') + m[1] + '%') if m else big
            if 'hotspot at home' in d:
                big += ' !'
        elif n == 'Schools':
            big = big if big[:1].isdigit() else '?'
        elif n == 'Built':
            big = big if big[:1].isdigit() else 'Unknown'
        elif n == 'Flood':
            big = {'good': 'Clear', 'bad': 'Warning'}.get(l, 'Not checked')
        elif n == 'Noise':
            try:
                import noise_corridor as NC
                big = NC.chip_text(r)
            except Exception:
                pass
        elif n == 'Value' and big == '–':
            big = '?'
        tip = n + ': ' + d.replace(' | ', ' · ')
        cls_extra = (' noise-chip' if n == 'Noise' else '') + (' needs-check' if n in ('Built', 'Flood') and l == 'none' else '')
        out.append(f'<li class="chip {l}{cls_extra}" title="{E(tip)}"><span>{E(n)}</span><b>{E(big)}</b></li>')
    return '<ul class="chips2" aria-label="Signals">' + ''.join(out) + '</ul>'


def bar(A, r, big=False):
    """One line from low to high price: the asking range (thick), our estimate (diamond), the aim (green tick),
    the walk-away price (red tick) and your $800k goal (dashed). Labels only on the large version."""
    lo, hi = r['lo'] or r['hi'], r['hi'] or r['lo']
    if not hi:
        return ''
    z = FV.of(A, r) or {}
    p = NG.of(A, r) or {}
    show_offer = D.readiness(A, r).can_show_offer and not p.get('stop')
    pts = [lo, hi, GOAL] + [z.get('est')] + ([p.get('target'), p.get('walk')] if show_offer else [])
    pts = [v for v in pts if isinstance(v, (int, float)) and v > 0]
    a, b = min(pts) * .97, max(pts) * 1.03
    W, H, L, R = (640, 78, 14, 14) if big else (300, 34, 6, 6)
    X = lambda v: L + (W - L - R) * (v - a) / (b - a)
    y = 30 if big else 17
    o = [f'<svg class="pbar{" big" if big else ""}" viewBox="0 0 {W} {H}" role="img" aria-label="'
         + E(f'Asking {k(lo)} to {k(hi)}' + (f', our estimate {k(z["est"])}' if z.get('est') else '')
             + (f', aim {k(p["target"])}, walk away above {k(p["walk"])}' if show_offer and p.get('target') else '')) + '">']
    o.append(f'<line class="track" x1="{L}" x2="{W-R}" y1="{y}" y2="{y}"/>')
    o.append(f'<line class="goal" x1="{X(GOAL):.1f}" x2="{X(GOAL):.1f}" y1="{y-12}" y2="{y+12}"/>')
    o.append(f'<rect class="ask" x="{X(lo)-2:.1f}" y="{y-6}" width="{max(X(hi)-X(lo)+4, 6):.1f}" height="12" rx="6"/>')
    if show_offer and p.get('target'):
        o.append(f'<line class="aim" x1="{X(p["target"]):.1f}" x2="{X(p["target"]):.1f}" y1="{y-11}" y2="{y+11}"/>')
    if show_offer and p.get('walk'):
        o.append(f'<line class="walk" x1="{X(p["walk"]):.1f}" x2="{X(p["walk"]):.1f}" y1="{y-11}" y2="{y+11}"/>')
    if z.get('est'):
        e = X(z['est'])
        o.append(f'<path class="est {z.get("conf", "").lower()}" d="M{e:.1f} {y-8} l7 8 l-7 8 l-7 -8 z"/>')
    if big:
        lab = [(X(GOAL), 'Goal ' + k(GOAL), 'goal', y + 28), ((X(lo) + X(hi)) / 2, 'Asking ' + (k(lo) + '–' + k(hi) if hi != lo else k(hi)), 'ask', y - 16)]
        if z.get('est'):
            lab.append((X(z['est']), 'Our estimate ' + k(z['est']), 'est', y + 44))
        if show_offer and p.get('target'):
            lab.append((X(p['target']), 'Aim ' + k(p['target']), 'aim', y + 28))
        if show_offer and p.get('walk'):
            lab.append((X(p['walk']), 'Walk away ' + k(p['walk']), 'walk', y + 44))
        lab.sort(key=lambda t: t[0])
        last = {}
        for x, t, c, yy in lab:   # move a label down a row when it would overlap the one before it at that height
            while yy in last and x - last[yy] < 120:
                yy += 16
            last[yy] = x
            anchor = 'start' if x < 70 else 'end' if x > W - 70 else 'middle'
            o.append(f'<text class="lbl l-{c}" x="{x:.1f}" y="{yy}" text-anchor="{anchor}">{E(t)}</text>')
    o.append('</svg>')
    return ''.join(o)


def tone(d):
    return {'caution': 'warn', 'stop': 'stop', 'danger': 'stop'}.get(d.tone, 'ok' if d.can_show_offer else 'warn')


def ranks(A, r, ai=None):
    if ai is False:
        out = [('Program rank', f'#{r["prank"]}' if r.get('prank') else '–')]
    else:
        import ai_rank as AI
        L = AI.look(A)
        n = ai if isinstance(ai, int) else L['num'].get(r.get('_key'))
        out = [('AI rank', f'#{n}' if n else '–'), ('Program rank', f'#{r["prank"]}' if r.get('prank') else '–')]
    return '<div class="rk3">' + ''.join(f'<span><small>{t}</small><b>{E(v)}</b></span>' for t, v in out) + '</div>'


def gone_card(address, note=''):
    """Compact .vc placeholder card for sold/off-market archived picks where no active row exists."""
    return (f'<article class="vc vc-gone"><div class="vc-body">'
            f'<h3>{E(address)}</h3>'
            + (f'<p class="vc-note" title="{E(note)}">{E(note)}</p>' if note else '')
            + '</div></article>')


def rank_disagreement(A, r):
    """Flag a meaningful divergence between AI rank and program rank without guessing causes."""
    import ai_rank as AI
    try:
        ai = AI.look(A)['num'].get(r['_key'])
        program = r.get('prank')
        return bool(ai and program and abs(int(ai) - int(program)) >= 25)
    except (ValueError, TypeError, KeyError):
        return False


def ranking_clarity(A, r):
    """Property-only explanation; source facts kept separate from speculative ranking causes."""
    if not rank_disagreement(A, r):
        return ''
    checks = []
    for name, level, big, detail in G.signals(r):
        if name in ('Noise', 'Flood', 'Built', 'Schools', 'Travel', 'Crime') and level in ('bad', 'none'):
            checks.append((0 if level == 'bad' else 1, 0 if name == 'Noise' else 1,
                           name + ': ' + (big if big not in ('–', '?') else 'not verified')))
    checks.sort()
    shown = [txt for _, _, txt in checks[:4]]
    return ('<section class="rank-clarity" aria-label="Why the two recommendations differ">'
            '<h2 id="rank-explanation">Why the AI and program ranks differ</h2>'
            '<p>The <strong>AI order</strong> assesses the home as a whole from saved written facts. '
            'The <strong>program order</strong> uses fixed numeric weights for price, commute, schools, crime and other captured facts. '
            'Different positions do not mean one has confirmed the other is wrong.</p>'
            + ('<p><strong>Evidence to check before trusting either:</strong> ' + E(' · '.join(shown)) + '.</p>' if shown else '')
            + '<p><a href="#ai">Read the AI reasoning</a> · <a href="#program-rating">See the weighted point breakdown</a> · '
            '<a href="#inspect-prep">Check missing evidence</a></p>'
            '<p class="muted">Unknown fields and a good rank never mean a home is safe or legally cleared.</p></section>')


def buyer_next_action(A, r):
    """Short buyer decision summary before the mobile gallery; red hazards always lead."""
    d = D.readiness(A, r)
    risk = []
    for name, level, big, detail in G.signals(r):
        if name in ('Noise', 'Flood', 'Built', 'Schools') and level in ('bad', 'none'):
            risk.append((0 if level == 'bad' else 1, 0 if name == 'Noise' else 1,
                         name + ': ' + (big if big not in ('–', '?') else 'unknown')))
    risk.sort()
    shown = [txt for _, _, txt in risk[:4]]
    rationale = d.reasons[0] if d.reasons else 'Review the evidence before committing to any offer.'
    discrepancy = ''
    if rank_disagreement(A, r):
        import ai_rank as AI
        n = AI.look(A)['num'].get(r['_key'])
        discrepancy = ('<p class="hero-rank-warning"><b>Rankings disagree:</b> AI #' + E(n)
                       + ' vs program #' + E(r.get('prank'))
                       + ' · <a href="#rank-explanation">Why they differ</a></p>')
    return ('<div class="hero-buyer-top"><strong>Buyer decision · ' + E(d.label) + '</strong>'
            + discrepancy
            + '<p>' + E(rationale) + '</p>'
            + ('<p class="hero-checks"><b>Check:</b> ' + E(' · '.join(shown)) + '</p>' if shown else '')
            + '<div class="hero-jumps"><a href="#inspect-prep">Inspection checklist</a>'
            '<a href="#negotiation">Offer guidance</a>'
            '<a href="#where">Location &amp; map</a></div></div>')


def _dom_pill(r):
    """Compact days-on-market pill shown on every card beside the asking price."""
    import datetime as dt
    try:
        n, least = NG.days_listed(r, dt.date.today())
    except Exception:
        return ''
    if n is None:
        return ''
    h = r.get('_history') or {}
    cuts = sum(1 for e in h.get('events', []) if len(e) > 1 and str(e[1]).lower() in ('drop', 'cut'))
    cls = 'dom-long' if n >= 60 else ('dom-mid' if n >= 30 else 'dom-new')
    label = f'{n}{"+" if least else ""}d on market' + (f' · {cuts} cut{"s" if cuts != 1 else ""}' if cuts else '')
    tip = (f'{"At least " if least else ""}{n} day{"s" if n != 1 else ""} on market (Sydney typical 46 days)'
           + (f' · {cuts} recorded price cut{"s" if cuts != 1 else ""}' if cuts else ''))
    return f'<span class="dom-pill {cls}" title="{E(tip)}">{E(label)}</span>'


def card(A, r, pick=False, ai=None, back=None, note=None):
    """The one card every list uses: photo or banner, ranks, status, address, price, price bar, chips, offer row."""
    link = E(A.propurl(r['_key'], back) if back else A.propurl(r['_key']))
    street, suburb = G.where(r)
    d = D.readiness(A, r)
    b = (list(r.get('b') or []) + [None] * 3)[:3]
    lay_parts = [f'<span class="spec-ico">{_SPEC_ICONS[w]}{v} {w}</span>' for v, w in zip(b, ('bed', 'bath', 'car')) if v]
    kind = (r.get('t') or '').capitalize()
    status = f'<p class="st {tone(d)}"><a href="{E(d.link)}">{E(d.label)}</a></p>' if d.label else ''
    n_photos = photo_list(r)
    if n_photos:
        pu = '/photo?' + urlencode({'key': r['_key'], 'n': 1, 'w': 640})
        pbadge = f'<span class="photo-count">{n_photos} photo{"s" if n_photos != 1 else ""}</span>'
        media = f'<a class="vc-img" href="{link}"><img src="{E(pu)}" alt="{E(street)}, {E(suburb)}" decoding="async">{pbadge}</a>'
    else:
        is_th = (r.get('g') == 'Townhouse') or ('townhouse' in (r.get('t') or '').lower())
        ico = _ICO_TH if is_th else _ICO_HOME
        cls = 'townhouse' if is_th else 'house'
        media = (f'<a class="vc-img vc-placeholder {cls}" href="{link}">{ico}'
                 f'<span class="vc-ph-sub">{E(suburb)}</span>'
                 f'<span class="vc-ph-type">{E(kind or "Home")}</span></a>')
    sub_line = f'{E(suburb)} · {E(kind)}' + (' · ' + ' · '.join(lay_parts) if lay_parts else '')
    noise_pill = ''
    try:
        import noise_corridor as NC
        nrec = NC.of(r['_key'])
        if nrec and NC.level_of(nrec) == 'bad':
            noise_pill = f'<p class="noise-alert">⚠ {E(NC.chip_text(r))} · train/road noise risk</p>'
    except Exception:
        pass
    gap = rank_disagreement(A, r)
    if gap:
        note = (note + ' · ' if note else '') + '⚠ Ranks differ — check risks'
    note_cls = ' vc-rank-gap' if gap else ''
    note_html = f'<p class="vc-note{note_cls}" title="{E(note)}">{E(note)}</p>' if note else ''
    cardplan = _cardplan(A, r)
    offer_link = ('<a class="vc-offer-link" href="' + link + '#negotiation" aria-label="See full offer guidance for ' + E(r['a']) + '">' + cardplan + '</a>') if cardplan else ''
    return ('<article class="vc">'
            + f'<div class="vc-media{"" if n_photos else " no-photo"}">{media}<div class="vc-top">{ranks(A, r, ai)}{status}</div></div>'
            + '<div class="vc-body">'
            + f'<h3><a href="{link}">{E(street)}</a></h3><p class="sub">{sub_line}</p>'
            + note_html
            + noise_pill
            + f'<div class="vc-pr-row"><p class="pr">{E(G.span(r))}</p>{_dom_pill(r)}</div>' + bar(A, r)
            + chips(r) + offer_link + (G.NG.line(A, r) if r.get('g') == 'Under offer' else '')
            + ('<label class="pick"><input type="checkbox" name="key" form="cmp" value="' + E(r['_key']) + '"> Compare</label>' if pick else '')
            + '</div></article>')


def grid(A, rows, **kw):
    return '<div class="vgrid">' + ''.join(card(A, r, **kw) for r in rows) + '</div>'


def legend():
    return ('<p class="vkey"><span class="k ask"></span>Asking <span class="k est"></span>Our estimate '
            '<span class="k aim"></span>Aim <span class="k walk"></span>Walk away <span class="k goal"></span>$800k goal · '
            '<span class="chip good"><b>green</b></span> good <span class="chip ok"><b>amber</b></span> fair '
            '<span class="chip bad"><b>red</b></span> weak <span class="chip none"><b>grey</b></span> unknown</p>')


def summary(A, r):
    """Top of a home's page: the big price picture and the signals as tiles. Reasons sit one click away."""
    d = D.readiness(A, r)
    p = NG.of(A, r) or {}
    nums = ''
    if d.can_show_offer and p.get('first') and not p.get('stop'):
        nums = ('<div class="offer3">' + ''.join(f'<span class="{c}"><small>{t}</small><b>{k(v)}</b></span>' for t, v, c in
                (('First offer', p['first'], 'first'), ('Aim', p['target'], 'aim'), ('Walk away', p.get('walk'), 'walk')) if v) + '</div>')
    why_list = list(d.reasons)
    try:
        import noise_corridor as NC
        nc_msg = NC.caution(r)
        if nc_msg:
            why_list.insert(0, nc_msg)
    except Exception:
        pass
    why = ''.join(f'<li>{E(x)}</li>' for x in why_list)
    return ('<section class="panel vsum">' + ranks(A, r)
            + (f'<p class="st {tone(d)} big">{E(d.label)}</p>' if d.label else '')
            + (f'<details class="why"><summary>Why</summary><ul>{why}</ul><p><a href="{E(d.link)}">{E(d.next)}</a></p></details>' if why else '')
            + bar(A, r, big=True) + nums + '<div class="desk">' + G.tiles(r) + '</div><div class="phone">' + chips(r) + '</div>' + legend() + '</section>')


# ---- Full-width buyer dashboard (18 Dec 2026, the buyer: use the whole screen, keep every detail, show how accurate we are) ----

def _acc():
    try:
        import accuracy as AC
        return AC.load() or {}
    except Exception:
        return {}


def errstrip(rows, w=320, h=46):
    """One dot per sale: how far our value was from the sale price (-30% .. +30%). Green band = within 10%."""
    pts = [r['err'] for r in rows if isinstance(r.get('err'), (int, float))]
    if not pts:
        return ''
    x = lambda e: 10 + (max(-30, min(30, e)) + 30) / 60 * (w - 20)
    o = [f'<svg class="estrip" viewBox="0 0 {w} {h}" role="img" aria-label="Our value against sale price for {len(pts)} sales">',
         f'<rect class="band" x="{x(-10):.1f}" y="6" width="{x(10) - x(-10):.1f}" height="22" rx="4"/>',
         f'<line class="zero" x1="{x(0):.1f}" x2="{x(0):.1f}" y1="3" y2="31"/>']
    for i, e in enumerate(pts):
        c = 'in' if abs(e) <= 10 else 'out'
        o.append(f'<circle class="{c}" cx="{x(e):.1f}" cy="{17 + ((i * 7) % 11) - 5}" r="3"/>')
    o.append(f'<text x="{x(-30):.0f}" y="{h - 2}" class="t">−30%</text><text x="{x(0):.0f}" y="{h - 2}" class="t mid">sale price</text>'
             f'<text x="{x(30):.0f}" y="{h - 2}" class="t end">+30%</text></svg>')
    return ''.join(o)


def track(A, compact=False):
    """Our track record in plain English: Offer Plan accuracy (what you negotiate with) vs Fair Value sanity check."""
    z = _acc()
    s = (z.get('summary') or {})
    v = s.get('value')
    if not v:
        return '<section class="panel trk"><h2>How accurate are we?</h2><p class="muted">The check runs within an hour of each search.</p></section>'
    o = s.get('offer') or {}
    ask_acc = s.get('asking_same') or s.get('asking') or {}
    lean = 'about right' if abs(v['bias']) < 1 else ('a little high' if v['bias'] > 0 else 'a little low')
    aim_errs = sorted(abs(r['aim_err']) for r in (z.get('rows') or []) if isinstance(r.get('aim_err'), (int, float)))
    import statistics as _st
    aim_med = _st.median(aim_errs) if aim_errs else ask_acc.get('median_abs')
    aim_pct = f"~{aim_med:.1f}%" if aim_med is not None else '–'
    walk_pct = f"{round(100 * o['sold_below_walk'] / o['with_walk'])}%" if o.get('with_walk') else '–'
    aim_buy = f"{round(100 * o['sold_below_aim'] / o['n'])}%" if o.get('n') else '–'
    plan_tiles = [
        (aim_pct, 'Aim price typical miss', f"half within {aim_med:.1f}%" if aim_med is not None else 'vs actual sale'),
        (f"{o.get('sold_below_aim', 0)}/{o.get('n', 0)}", 'Sold at or below Aim', f'{aim_buy} of checked sales'),
        (f"{o.get('sold_below_walk', 0)}/{o.get('with_walk', 0)}", 'Sold under Walk-away', f'{walk_pct} stayed under cap'),
    ] if o.get('n') else []
    fv_tiles = [
        (f"{v['median_abs']:.0f}%", 'Fair-value typical miss', f'{lean} ({v["bias"]:+.1f}%)'),
        (f"{v['within10']}%", 'Within 10% of sale', f'{v["n"]} backtested sales'),
        (f"{s.get('inside', 0)}/{s.get('valued', 0)}", 'Inside likely range', 'when range shown'),
    ]
    h = ('<section class="panel trk"><div class="row"><h2>How accurate are we?</h2><a href="/estimates">Every sale →</a></div>'
         + ('<p class="trk-sub"><b>Offer plan (what you negotiate with):</b> built from the guide + seller pressure</p>'
            '<div class="trk3 offer">' + ''.join(f'<span><b>{a}</b><small>{b}</small><em>{c}</em></span>' for a, b, c in plan_tiles) + '</div>' if plan_tiles else '')
         + '<p class="trk-sub"><b>Background fair-value check:</b> built from past sales alone</p>'
         + '<div class="trk3 fv">' + ''.join(f'<span><b>{a}</b><small>{b}</small><em>{c}</em></span>' for a, b, c in fv_tiles) + '</div>'
         + errstrip(z.get('rows') or [])
         + f'<p class="muted">Each dot is one real sale ({v["n"]} rebuilt as of sale day). Green landed within 10% of our background value; red missed further. '
         + 'Always negotiate from the <b>Offer Plan (Open → Aim → Walk away)</b>, which has been far closer to real sale prices than the background fair-value estimate.</p>')
    if not compact:
        h += recent(z, 8, A)
    return h + '</section>'


def pagekeys(A):
    """Keys of every home that has its own page: homes in the search and sold homes we tracked."""
    ks = {r['_key'] for r in A.data()[0]}
    try:
        import soldhomes as SH
        ks |= {r['_key'] for r in SH.records(A)}
    except Exception:
        pass
    return ks


def recent(z, n=8, A=None):
    """Latest sales we checked: sold price, asking before, our value and how far off. Addresses link to the home's page."""
    pages = pagekeys(A) if A else set()
    rows = sorted([r for r in (z.get('rows') or []) if r.get('price')], key=lambda r: r['date'], reverse=True)[:n]
    if not rows:
        return ''
    t = '<h3>Recent sales</h3><table class="rsales"><thead><tr><th>Home</th><th>Sold</th><th>Our value (rebuilt)</th><th>Off</th></tr></thead><tbody>'
    for r in rows:
        e = r.get('err')
        c = 'good' if e is not None and abs(e) <= 5 else 'ok' if e is not None and abs(e) <= 10 else 'bad' if e is not None else 'none'
        ask = (f'asked {k(r["ask_lo"])}' + (f'–{k(r["ask_hi"])}' if r.get('ask_hi') and r['ask_hi'] != r['ask_lo'] else '')) if r.get('ask_lo') else 'no asking price'
        nm = E(r["address"].split(",")[0])
        lk = (lambda x: f'<a href="{E(A.propurl(r["k"]))}">{x}</a>') if r.get('k') in pages else (lambda x: x)
        nm = lk(nm)
        t += (f'<tr><td>{nm}<small>{E(r["address"].split(",")[-1].strip())} · {E(__import__('datetime').date.fromisoformat(r["date"]).strftime('%-d %b'))} · {E(ask)}</small></td>'
              f'<td><b>{lk(k(r["price"]))}</b></td><td>{lk(k(r["est"])) if r.get("est") else "–"}</td>'
              f'<td><span class="chip {c}"><b>{"–" if e is None else f"{e:+.0f}%"}</b></span></td></tr>')
    return t + '</tbody></table>'


FACTOR_SAY = {
    'budget': ('Price vs budget', 'Asking price against your $800k goal and $1m ceiling'),
    'travel': ('Travel', 'Door-to-door trip to Parramatta'),
    'schools': ('Schools', 'Local school results, NSW average = 100'),
    'family': ('Family fit', 'Bedrooms, yard, freestanding, parking'),
    'history': ('Sale history', 'Past sales and price cuts on this home'),
    'street': ('Street', 'Crime and the street around it'),
    'overlays': ('Flood and planning', 'Flood, bushfire and planning maps'),
    'checks': ('Open checks', 'Things still to verify (points off)'),
}


def factors(A):
    """What the program weighs: each factor's biggest swing across homes inside your limits, as a bar."""
    rr = [r for r in A.data()[0] if r.get('_inside') and isinstance(r.get('_program_parts'), dict)]
    if not rr:
        return ''
    span = {}
    for r in rr:
        for f, v in r['_program_parts'].items():
            if isinstance(v, (int, float)):
                lo, hi = span.get(f, (0, 0))
                span[f] = (min(lo, v), max(hi, v))
    order = sorted(span, key=lambda f: -(span[f][1] - span[f][0]))
    top = max(span[f][1] - span[f][0] for f in order) or 1
    h = '<section class="panel fac"><h2>What decides the rank</h2><p class="muted">The program adds these up. Longer bar = can move a home further.</p>'
    for f in order:
        name, say = FACTOR_SAY.get(f, (f.replace('_', ' ').capitalize(), ''))
        w = 100 * (span[f][1] - span[f][0]) / top
        h += (f'<div class="facrow"><span><b>{E(name)}</b><small>{E(say)}</small></span>'
              f'<svg viewBox="0 0 100 8" preserveAspectRatio="none"><rect class="trk" width="100" height="8" rx="4"/>'
              f'<rect class="fill" width="{w:.0f}" height="8" rx="4"/></svg><em>{span[f][1] - span[f][0]:.0f}</em></div>')
    return h + '<p class="muted">The AI rank reads the whole report instead, so the two can disagree. A big gap is worth a look.</p></section>'


def parts(r):
    """This home's points, factor by factor, as small bars (green adds, red takes away)."""
    p = r.get('_program_parts') or {}
    p = {f: v for f, v in p.items() if isinstance(v, (int, float))}
    if not p:
        return ''
    m = max(abs(v) for v in p.values()) or 1
    h = f'<div class="hparts"><p class="lbl">Program points · {sum(p.values()):.1f}</p>'
    for f, v in sorted(p.items(), key=lambda t: -t[1]):
        w = 50 * abs(v) / m
        x = 50 if v >= 0 else 50 - w
        h += (f'<div class="facrow sm"><span>{E(FACTOR_SAY.get(f, (f.capitalize(),))[0])}</span>'
              f'<svg viewBox="0 0 100 8" preserveAspectRatio="none"><rect class="trk" width="100" height="8" rx="4"/>'
              f'<rect class="{"fill" if v >= 0 else "neg"}" x="{x:.0f}" width="{w:.0f}" height="8"/><line class="mid" x1="50" x2="50" y1="0" y2="8"/></svg>'
              f'<em>{v:+.1f}</em></div>')
    return h + '</div>'


JUMPS = [('inspect-prep', 'Inspection prep'), ('location', 'Commute & schools'), ('where', 'Map'), ('negotiate', 'Negotiation'),
         ('sold', 'Sold before'), ('history', 'Asking-price history'), ('value', 'Is the price fair?'),
         ('ai', 'AI recommendation'), ('photos', 'Photo check'), ('assess', 'Buyer assessment'), ('costs', 'Costs'), ('program-rating', 'Program rating'),
         ('contract', 'Contract'), ('facts', 'Facts'), ('checks', 'Checks'), ('feedback', 'Feedback')]


def plan(d, p, fv=None):
    """The buyer's offer path as three steps (the buyer 18 Dec: guide the buyer to open at the first offer, then aim, then walk away)."""
    if not p.get('first'):
        return ''
    auc = p.get('kind') == 'auction'
    below = lambda v: (f' · {100 * (1 - v / p["ask"]):.0f}% below the asking top' if p.get('ask') and v else '')
    steps = [('1', 'Open with (pre-auction / opening)' if auc else 'Open with', p['first'], 'first', 'talk to agent & start here' + below(p['first'])),
             ('2', 'Aim to pay', p.get('target'), 'aim', 'where you expect to land' + below(p['target'])),
             ('3', 'Walk away above', p.get('walk'), 'walk', 'do not go higher' + below(p['walk']))]
    ready = d.can_show_offer and not p.get('stop')
    head = 'Offer plan (pre-auction & auction)' if auc else ('Your offer plan' if ready else 'Offer plan, once the checks clear')
    raw_note = p.get('note') or ('First: ' + d.label if d.label else 'Checks still open')
    if auc:
        raw_note += ' You can talk to the agent before auction using Open with → Aim → Walk away above.'
    note = '' if ready else f'<p class="pnote">{E(raw_note)}</p>'
    press = (p.get('pressure') or {}).get('level')
    fv = fv or {}
    warn = ''
    if fv.get('est') and p.get('walk') and fv['est'] > p['walk'] * 1.02:
        warn = (f'<p class="owarn">Our value ({k(fv["est"])}) is above your walk-away. The asking guide has been the better predictor '
                f'(about 2% off sale prices, against about 9% for our value), so the limit stays at {k(p["walk"])}. You may be outbid above it. '
                f'<a href="#value">Sales we compared</a></p>')
    elif fv.get('est'):
        warn = f'<p class="oval">Our value: <b>{k(fv["est"])}</b> · <a href="#value">sales we compared</a></p>'
    v = ((_acc().get('summary') or {}).get('value') or {})
    acc = (f'<p class="oacc">Rebuilt as of each sale date, our values missed {v["n"]} real sale prices by about {v["median_abs"]:.0f}% (half were closer).</p>' if v else '')
    walk = p.get('walk')
    budget_guard = ''
    if isinstance(walk, (int, float)):
        delta = walk - 800000
        message = ('The modelled walk-away is ' + k(delta) + ' above your $800k target.' if delta > 0
                   else 'The modelled walk-away is within your $800k target.')
        budget_guard = '<p class="budget-guard">' + E(message) + ' Your hard maximum remains $1m, subject to all checks.</p>'
    return ('<div class="oplan' + ('' if ready else ' wait') + f'"><p class="ph">{head}</p>' + note
            + ''.join(f'<div class="ostep {c}"><i>{n}</i><span>{t}<small>{w}</small></span><b>{k(v)}</b></div>' for n, t, v, c, w in steps if v)
            + budget_guard + warn + f'<p class="pfoot">Plan confidence {E(p.get("conf") or "")}' + (f' · value confidence {E(fv["conf"])}' if fv.get('conf') else '')
            + (f' · {E(press)} seller pressure' if press else '') + ' · <a href="#calibration">how calibrated</a> · <a href="#negotiate">why these numbers</a></p>' + acc + '</div>')


def side(A, r, extra=''):
    """Sticky right column on a home's page: ranks, status, price picture, offer, points, quick links."""
    d = D.readiness(A, r)
    p = NG.of(A, r) or {}
    nums = plan(d, p, G.FV.of(A, r))
    why_list = list(d.reasons)
    try:
        import noise_corridor as NC
        nc_msg = NC.caution(r)
        if nc_msg:
            why_list.insert(0, nc_msg)
    except Exception:
        pass
    why = ''.join(f'<li>{E(x)}</li>' for x in why_list)
    jumps = [(i, t) for i, t in JUMPS
             if (i != 'assess' or ((r.get('_curated') or {}).get('analysis')))
             and (i != 'photos' or photo_list(r) > 0)]
    insp_pill = ''
    try:
        import inspected as IN
        irec = IN.get(A, r['_key'])
        if irec:
            tot, mx = IN.total_score(irec)
            vl = IN.VERDICT_SHORT.get(irec['verdict'], irec['verdict'])
            sc = f' · {tot}/{mx}' if mx else ''
            insp_pill = f'<a class="side-insp-pill {E(irec["verdict"])}" href="#inspect-log">✓ Inspected · {E(vl)}{E(sc)}</a>'
    except Exception:
        pass
    return ('<aside class="pside"><section class="panel vsum">'
            + _next(r) + insp_pill
            + (f'<ul class="whyl">{why}</ul><p><a href="{E(d.link)}">{E(d.next)}</a></p>' if why else '')
            + nums + bar(A, r, big=True) + extra
            + '<nav class="jump" aria-label="On this page">' + ''.join(f'<a href="#{i}">{E(t)}</a>' for i, t in jumps) + '</nav>'
            + '</section>' + track(A, compact=True) + '</aside>')


def _next(r, link_prep=True):
    """Inspection date where we have one, so the buyer sees the next real step."""
    try:
        t = D.inspection(r)
    except Exception:
        return ''
    if not t or 'not confirmed' in t.lower() or t.lower().startswith('no '):
        return ''
    tail = ' · <a href="#inspect-prep">Prep &amp; questions →</a>' if link_prep else ''
    return f'<p class="nextstep">Next inspection: <b>{E(t.split(" · ")[0])}</b>{tail}</p>'


def calibration(A, r):
    """Visual 4-part breakdown explaining exactly how the offer plan is calibrated."""
    import datetime as dt
    p = NG.of(A, r) or {}
    if not p.get('first'):
        return ''
    fv = G.FV.of(A, r) or {}
    C = NG.D.get('calibration') or {}
    lo, hi = r.get('lo') or r.get('hi'), r.get('hi') or r.get('lo')
    mid = (lo + hi) / 2 if lo and hi else None
    h = r.get('_history') or {}
    cuts = sum(1 for e in h.get('events', []) if len(e) > 1 and str(e[1]).lower() in ('drop', 'cut'))
    n_days, least = NG.days_listed(r, dt.date.today())
    pr = p.get('pressure') or {}
    pts = pr.get('points', 0)
    holds = p.get('hold') or []
    try:
        import photo_check as PC
        _, pc = PC.for_row(r)
    except Exception:
        pc = None
    pflags = (pc.get('check') or {}).get('flags') or [] if pc else []
    photo_say = f'{len(pflags)} flag(s) found ({", ".join(sorted({f.get("kind", "") for f in pflags if f.get("kind")}))})' if pflags else ('Checked — no defects flagged' if pc else 'Listing photos not AI-checked yet')
    nc_lv, nc_msg, nc_chip = 'none', '', ''
    try:
        import noise_corridor as NC
        nc_lv = NC.level_of(NC.of(r.get('_key')))
        nc_msg = NC.caution(r)
        nc_chip = NC.chip_text(r)
    except Exception:
        pass
    flag_heads = []
    if holds:
        flag_heads.append('Hold: ' + ', '.join(holds))
    if nc_lv == 'bad' and nc_chip:
        flag_heads.append('Noise hazard: ' + nc_chip)
    elif nc_lv == 'ok' and nc_chip:
        flag_heads.append('Noise caution: ' + nc_chip)
    flag_head = ' · '.join(flag_heads) if flag_heads else 'No formal hold recorded'
    flag_detail = ((f'{nc_msg} (not auto-deducted from the guide-based offer — factor into your bid). ' if nc_msg else '')
                   + f'Photo check: {photo_say}. Damp/mould/crack flags and cut speed are shown for negotiation leverage — ask for more off or inspect closely.')
    reg = p.get('regime')
    reg_banner = ''
    try:
        import market_regime as MR
        reg = reg or MR.current(A)
        reg_banner = MR.banner(reg)
    except Exception:
        pass
    al = reg['aim_less'] if reg else C.get('aim_less', 2)
    fg = reg['first_gap'] if reg else C.get('first_gap', 4)
    aim_rule = f'mid {"−" if al >= 0 else "+"} {abs(al):.1f}%'
    cards = [
        ('1. Asking guide anchor',
         f'Guide {G.span(r)}' + (f' (mid {k(mid)})' if mid else ''),
         f'Market-adjusted on {C.get("n", 85)} sold homes (median {abs(C.get("sale_vs_top", -3)):.0f}% below guide top): base Aim = {aim_rule}, Open = Aim − {fg:g}%.'),
        ('2. Suburb & comparable sales',
         f'Fair value {k(fv["est"])} ({fv.get("conf", "Unknown")} conf.)' if fv.get('est') else 'No fair-value estimate yet',
         'Built from this home’s last sale, street/complex sales & suburb trend. Sanity check only — lowers Walk-away when a hazard/contract hold is open.'),
        (f'3. Seller pressure ({pr.get("level", "Low")}, {pts:+g} pts)',
         f'{n_days}{"+" if least else ""} days listed · {cuts} price cut(s)' if n_days is not None else f'{cuts} price cut(s)',
         'Adds discount points for long days on market, cuts, relisting, passed-in auction & urgent words. Cut speed/timing is shown in Asking-price history.'),
        ('4. Contract, hazard & photo flags', flag_head, flag_detail),
    ]
    return ('<section class="panel cal-box" id="calibration"><h3>How your offer numbers are calibrated</h3>'
            + reg_banner
            + '<div class="cal-grid">' + ''.join(f'<div class="cal-item"><b>{E(t)}</b><strong>{E(v)}</strong><small>{E(d)}</small></div>' for t, v, d in cards) + '</div></section>')


def inspect_prep(A, r, token, buyer_photos=()):
    """Inspection prep card near the top: already known, missing/verify on site, questions for the agent, + photo/contract uploads."""
    import contract_library as CL
    p = NG.of(A, r) or {}
    known, missing, qs = [], [], []
    try:
        ls = G.S.last(A, r)
    except Exception:
        ls = None
    if r.get('yr'):
        known.append(f'Build year: {r["yr"]} (reported, not certified)')
    else:
        age = G.S.age(A, r)
        known.append(f'Build year: Unknown ({age[0]})' if age else 'Build year: Unknown')
        missing.append('Exact build year / strata registration & original vs renovated condition')
    known.append(f'Last sold: {k(ls["price"])} ({str(ls.get("date"))[:7]})' if ls else 'No NSW register sale recorded since 2019')
    h = r.get('_history') or {}
    cuts = sum(1 for e in h.get('events', []) if len(e) > 1 and str(e[1]).lower() in ('drop', 'cut'))
    known.append(f'Price movement: {cuts} recorded cut(s)' + (f' ({-h["net_pct"]:+.1f}%)' if h.get('net_pct') else ''))
    if r.get('tr'):
        known.append(f'Commute: {r["tr"]}')
    docs = CL.rows(r['_key'])
    c_finds = G.EV.rows(A, 'contract_findings', r['_key'])
    known.append(f'Saved contract docs: {len(docs)} PDF(s), {len(c_finds)} finding(s)')

    costs = D.costs_text(r, all_charges=True)
    if any(w in costs.lower() for w in ('not confirmed', 'unverified', 'missing')):
        missing.append('Annual outgoings (strata levies, council rates, water rates, special levies)')
    fl = G.HZ.flood(r, c_finds)
    if fl[0] != 'clear':
        missing.append(f'Council planning certificate (Section 10.7) — flood check is {fl[1].lower()}')
    try:
        import noise_corridor as NC
        nrec = NC.of(r['_key'])
        if nrec:
            rm, rdm = nrec.get('rail_m'), nrec.get('road_m')
            if rm is not None and rm <= NC.RAIL_OK_M:
                missing.append(f'Operational railway track {rm:.0f} m from property — listen for passenger & freight train noise/vibration')
                qs.append(f'How noticeable are night and freight trains from the railway line {rm:.0f} m away, and does the home have double glazing or acoustic insulation?')
            if rdm is not None and rdm <= NC.ROAD_OK_M:
                rcls = nrec.get('road_class') or 'Major road'
                missing.append(f'{rcls} {rdm:.0f} m from property — check peak and nighttime traffic noise')
                qs.append(f'How loud is traffic from the {rcls.lower()} {rdm:.0f} m away with windows closed and open?')
    except Exception:
        pass
    w = (r.get('warn') or '').lower()
    if 'leased' in w or 'tenanted' in w:
        missing.append('Lease end date, current rent, and vacant possession at settlement')
    try:
        import photo_check as PC
        _, pc = PC.for_row(r)
    except Exception:
        pc = None
    if pc:
        ck = pc.get('check') or {}
        for flg in (ck.get('flags') or [])[:3]:
            missing.append(f'Verify in person: {flg.get("kind", "issue")} (photo {flg.get("photo", "?")}) — {flg.get("what", "")}')
        if ck.get('not_shown'):
            missing.append(f'Rooms not shown in photos: {ck["not_shown"]}')
    else:
        missing.append('Listing photos not AI-checked yet — inspect ceilings, wet areas, and garage for damp or cracks')

    qs.append('Why is the owner selling, and have they already bought another home?')
    qs.append('Have there been any written offers or pre-auction offers so far, and what settlement length suits the seller?')
    qs.append('Can you confirm exact quarterly strata levies, council rates, water rates, and any upcoming special levies?')
    if 'leased' in w or 'tenanted' in w:
        qs.append('When does the lease end, and will the contract provide vacant possession at settlement?')
    if p.get('kind') == 'auction' or r.get('auction'):
        qs.append('Will the vendor consider a strong pre-auction offer now, and what is the expected reserve range?')
    try:
        import ai_rank as AI
        ad = AI.load(None, A)
        ap = next((x for x in (ad.get('picks') or []) if x.get('key') == r['_key']), None)
        if ap and ap.get('check'):
            qs.append(f'AI check first: {ap["check"]}')
    except Exception:
        pass
    if fl[0] != 'clear':
        qs.append('Can you email the contract of sale and Section 10.7 certificate today?')

    next_line = _next(r, link_prep=False)
    try:
        import mine as MY
        follow_btn = MY.button(A, r, token)
    except Exception:
        follow_btn = ''
    thumbs = ''
    if buyer_photos:
        thumbs = '<div class="bphotos">' + ''.join(
            f'<a class="bphoto" href="{E("/buyer-photo?" + urlencode({"key": r["_key"], "file": bp["file"]}))}" target="_blank" rel="noopener noreferrer">'
            f'<img src="{E("/buyer-photo?" + urlencode({"key": r["_key"], "file": bp["file"]}))}" alt="Inspection photo">'
            f'<span>{E(bp.get("note") or bp.get("uploaded_at", "")[:10])}</span></a>'
            for bp in buyer_photos
        ) + '</div>'
    upload_form = (f'<form method="post" action="/buyer-photo-upload" enctype="multipart/form-data" class="bphoto-form">'
                   f'<input type="hidden" name="csrf" value="{E(token)}">'
                   f'<input type="hidden" name="key" value="{E(r["_key"])}">'
                   f'<label>Inspection photos (phone / computer · up to 100 photos, 250 MB)<input type="file" name="photo" accept="image/*" multiple required></label>'
                   f'<label>Note (optional)<input type="text" name="note" maxlength="200" placeholder="e.g. Garage wall damp, street noise"></label>'
                   f'<button>Upload photos</button></form>')
    insp_box = ''
    try:
        import inspected as IN
        insp_box = IN.property_widget(A, r, token)
    except Exception:
        pass
    return ('<section class="panel prep-panel" id="inspect-prep">'
            '<div class="row"><div><h2>Inspection prep &amp; questions for the agent</h2>' + (next_line or '') + '</div>'
            f'<div class="prep-top-actions">{follow_btn}<a class="button secondary" href="#contract">Attach contract PDF (Gmail / Drive) ↓</a></div></div>'
            '<div class="prep3">'
            '<div><h3>Already known</h3><ul>' + ''.join(f'<li>{E(x)}</li>' for x in known) + '</ul></div>'
            '<div><h3>Missing — verify on site</h3><ul>' + ''.join(f'<li>{E(x)}</li>' for x in missing) + '</ul></div>'
            '<div><h3>Questions to ask the agent</h3><ul>' + ''.join(f'<li>{E(x)}</li>' for x in qs) + '</ul></div>'
            '</div>'
            + insp_box + thumbs + upload_form + '</section>')


def strip3(A, r):
    """Three facts a buyer asks first: last sale, how the asking price moved, how long it has been for sale."""
    import datetime as dt
    out = []
    try:
        x = G.S.last(A, r)
    except Exception:
        x = None
    if x:
        g = G.S.gain(A, r)
        out.append(('Last sold', f'{k(x["price"])}', (x['date'].strftime('%b %Y') if hasattr(x.get('date'), 'strftime') else str(x.get('date') or '')[:7]) + (f' · asking now {g:+.0f}%' if g is not None else '')))
    else:
        out.append(('Last sold', 'No record', 'NSW register 2019 on'))
    h = r.get('_history') or {}
    net = h.get('net_pct')
    cuts = sum(1 for e in h.get('events', []) if len(e) > 1 and str(e[1]).lower() in ('drop', 'cut'))
    out.append(('Asking price', (f'{-net:+.1f}%' if net else 'No change'), (f'{cuts} cut' + ('s' if cuts != 1 else '') if cuts else 'since first seen')))
    try:
        n, least = NG.days_listed(r, dt.date.today())
        out.append(('For sale', f'{n}{"+" if least else ""} days', 'Sydney typical 46'))
    except Exception:
        pass
    return '<div class="strip3">' + ''.join(f'<a href="#{"sold" if t == "Last sold" else "history"}"><small>{t}</small><b>{E(v)}</b><em>{E(w)}</em></a>' for t, v, w in out) + '</div>'


def _cardplan(A, r):
    try:
        p = NG.of(A, r) or {}
    except Exception:
        return ''
    if not p.get('target') or r.get('g') == 'Under offer':
        return ''
    return (f'<div class="cplan3">'
            f'<span><small>Open</small><b>{k(p["first"])}</b></span>'
            f'<span class="caim"><small>aim</small><b>{k(p["target"])}</b></span>'
            f'<span class="cstop"><small>stop</small><b>{k(p["walk"]) if p.get("walk") else "–"}</b></span>'
            f'</div>')


# ---- Link every mention of a home that has a page (the buyer 18 Dec 2026: "wherever the home is, it should be clickable") ----
_LINKS = {'sig': None, 'names': {}, 'rx': None}
_SKIP = ('a', 'pre', 'script', 'style', 'title', 'textarea', 'option', 'h1', 'summary', 'button', 'label', 'select', 'svg')


def _names(A):
    import re
    rr = A.data()[0]
    sig = (id(rr), len(rr))
    if _LINKS['sig'] == sig:
        return _LINKS
    try:
        import soldhomes as SH
        extra = SH.records(A)
    except Exception:
        extra = []
    seen = {}
    for r in list(rr) + list(extra):
        st = (r.get('a') or '').split(',')[0].strip()
        if len(st) >= 8 and any(ch.isdigit() for ch in st[:4]):
            seen.setdefault(st, set()).add(r['_key'])
    names = {n: next(iter(k)) for n, k in seen.items() if len(k) == 1}
    rx = re.compile(r'(?<![\w/])(' + '|'.join(re.escape(n) for n in sorted(names, key=len, reverse=True)) + r')(?![\w])') if names else None
    _LINKS.update(sig=sig, names=names, rx=rx)
    return _LINKS


def linkify(A, html, here=None):
    """Wrap plain-text mentions of a home with its own page in a link. Never inside links, code, forms, headings or SVG."""
    import re
    z = _names(A)
    if not z['rx']:
        return html
    out, depth, pos = [], {t: 0 for t in _SKIP}, 0
    for m in re.finditer(r'<(/?)([a-zA-Z0-9]+)\b[^>]*?(/?)>', html):
        text = html[pos:m.start()]
        if text and not any(depth.values()):
            text = z['rx'].sub(lambda x: x.group(1) if z['names'][x.group(1)] == here else
                               f'<a class="homelink" href="{E(A.propurl(z["names"][x.group(1)]))}">{x.group(1)}</a>', text)
        out.append(text)
        tag = m.group(2).lower()
        if tag in depth and not m.group(3):
            depth[tag] = max(0, depth[tag] + (-1 if m.group(1) else 1))
        out.append(m.group(0))
        pos = m.end()
    out.append(html[pos:])
    return ''.join(out)
