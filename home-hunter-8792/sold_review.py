"""What was actually recorded before a REA sale. Separate from retrospective modelling."""
from datetime import date, datetime
from html import escape
from statistics import median
from zoneinfo import ZoneInfo

SYDNEY=ZoneInfo('Australia/Sydney')
E=lambda v:escape(str(v if v is not None else ''),quote=True)

def amount(x):
    return x if type(x) is int and x>0 else None

def money(x):
    return f'${x:,}' if amount(x) else 'Not recorded'

def when(value, *, clock=False):
    try:
        if clock and isinstance(value,str) and 'T' in value:
            d=datetime.fromisoformat(value)
            if d.tzinfo:
                t=d.astimezone(SYDNEY)
                return t.strftime('%d %b %Y, %I:%M %p').lstrip('0').replace(' 0',' ').replace('AM','am').replace('PM','pm')
        return date.fromisoformat(value).strftime('%d %b %Y').lstrip('0')
    except (TypeError,ValueError):
        return 'date not recorded'

def delta(sold,old):
    if not (amount(sold) and amount(old)):return ''
    if sold==old:return 'At this figure'
    return f'{money(abs(sold-old))} '+('above' if sold>old else 'below')

def guide_band(guide):
    if not guide:return None
    lo,hi=amount(guide.get('lo')),amount(guide.get('hi'))
    if lo and hi and lo<=hi:return lo,hi
    return None

def guide_words(guide):
    band=guide_band(guide)
    if band:
        lo,hi=band
        return money(lo) if lo==hi else money(lo)+'–'+money(hi)
    if guide and amount(guide.get('lo')):
        return money(guide['lo'])+' lower end · upper not recorded'
    return 'Not captured before the sale'

def guide_result(sold,guide):
    if not amount(sold):return None,'Price undisclosed · no gap'
    band=guide_band(guide)
    if not band:return None,'No complete earlier guide to compare'
    lo,hi=band
    if sold<lo:return 'below',money(lo-sold)+(' below guide' if lo==hi else ' below guide floor')
    if sold>hi:return 'above',money(sold-hi)+(' above guide' if lo==hi else ' above guide ceiling')
    if lo==hi:return 'inside','At the guide'
    if sold==lo:return 'inside','At the bottom of guide'
    if sold==hi:return 'inside','At the top of guide'
    return 'inside','Inside guide · '+money(sold-lo)+' above its floor'

def sale_row(raw):
    s=raw.get('_sold',raw)
    return {**s,'listing_id':str(s.get('listing_id') or s.get('id') or ''),
            'sold_price':amount(s.get('sold_price',s.get('price'))) if s.get('status')=='SOLD' else None,
            'source_url':s.get('source_url',s.get('url')),
            'recorded_at':s.get('recorded_at') or s.get('check_done')}

def key(s):
    return s.get('dwelling_key',''),str(s.get('listing_id') or ''),s.get('sold_date','')

def models(A,rows):
    import sold_program_history as PH,sold_ai_history as AIH
    sales=[sale_row(r) for r in rows]
    if not sales:return []
    program=PH.build(A,sales);ai=AIH.build(A,sales)
    return [{'sale':s,**program.get(key(s),{}),'ai':ai.get(key(s))} for s in sales]

def detail_label(assessment):
    if not assessment:return 'Program rating not recorded before sale'
    rank=assessment.get('rank')
    group=assessment.get('group')
    points=assessment.get('points')
    reasons={'Under offer':'Under offer','Range over $1m':'Guide above the ceiling','Auction or open guide':'Auction / open guide',
             'Status or occupancy':'Availability or occupancy','Commute over limit':'Commute too long','Verify first':'Verify first',
             'Hold':'On hold','Title or attached':'Title / attached dwelling','Works or land':'Major works / land'}
    text=(f"#{rank[1:]} among {'houses' if rank[0]=='H' else 'townhouses'} (old ranking)" if str(rank)[:1] in 'HT' and str(rank)[1:].isdigit() else f'Rank {rank}') if rank else 'Not ranked'+(' · '+reasons.get(group,str(group)) if group and group not in ('House','Townhouse') else '')
    if type(points) in (int,float):text+=f' · {points:g} points'
    return text

def ai_rating(ai):
    if not ai:return '<span class="rating ai-rating"><b>AI rating</b> Not recorded before sale</span>'
    rank=ai.get('rank')
    dates=when(ai.get('at') or ai.get('date'),clock=False)
    prefix=f' · AI rank {rank}' if type(rank) is int and rank>0 else ''
    if dates=='date not recorded':dates=when(ai.get('date'))
    return '<span class="rating ai-rating"><b>AI rating</b> '+E(ai.get('fit'))+E(prefix)+' · '+E(dates)+'</span>'

def rating_rows(model):
    a=model.get('assessment')
    ai=model.get('ai')
    d=when(a.get('at'),clock=True) if a else None
    return ('<div class="ratings sold-ratings">'+ai_rating(ai)
            +'<span class="rating program-rating"><b>Program rating</b> '+E(detail_label(a))
            +(f'<small>{E(d)}</small>' if d else '')+'</span></div>')

def number_block(label,value,sold):
    cmp=delta(sold,value)
    return (f'<div><dt>{E(label)}</dt><dd><strong>{E(money(value))}</strong>'
            +(f'<small>Sale {E(cmp.lower())}</small>' if cmp else '')+'</dd></div>')

def value_block(p,sold):
    est=amount(p.get('fair'))
    lo,hi=amount(p.get('fair_low')),amount(p.get('fair_high'))
    if not est and not (lo and hi and lo<=hi):
        return '<p class="sold-value"><b>Program fair value:</b> Not recorded in this snapshot.</p>'
    confidence=p.get('fair_conf')
    conf=f' · {confidence.lower()} confidence' if isinstance(confidence,str) and confidence in ('Low','Medium','High') else ''
    point='Value point '+money(est)+conf if est else 'Value point not recorded'
    line=f'{point}'
    if lo and hi and lo<=hi:
        line+=f'. Range {money(lo)}–{money(hi)}'
        if amount(sold):line+=' · sale '+('inside range' if lo<=sold<=hi else 'below range' if sold<lo else 'above range')
    return '<p class="sold-value"><b>Program fair value:</b> '+E(line)+'.</p>'

def offer_block(model):
    p=model.get('snapshot')
    sold=model['sale'].get('sold_price')
    ai=model.get('ai')
    if p:
        recorded=when(p.get('recorded_at'),clock=True) if p.get('recorded_at') else when(p.get('saved_on'))
        mode=p.get('tier')
        name={'open':'Program numbers saved while ranked', 'under_offer':'Program scenario recorded while under offer',
              'scenario':'Program scenario, not an actionable recommendation'}.get(mode,'Program numbers')
        caveat={'open':'Dated figures, not an offer that was made.',
                'under_offer':'Already under offer. These were reference figures, not buy advice.',
                'scenario':'Outside active ranking criteria. These figures were not buy advice.'}.get(mode,'')
        group=p.get('assessment',{}).get('group')
        if group=='Range over $1m':caveat='Guide exceeded the $1m ceiling at this capture. Not buy advice.'
        cells=[]
        for label,k in (('Opening','offer_first'),('Aim','offer_aim'),('Walk-away','walk_away')):
            cells.append(number_block(label,p.get(k),sold))
        program=('<div class="sold-numbers"><p class="sold-scenario-title"><strong>'+E(name)+'</strong> · '+E(recorded)+'.</p>'
                 +'<p class="sold-scenario-note">The opening, aim, walk-away and the gaps to the sale are in the block above.</p>'
                 +value_block(p,sold)+'</div>')
    else:
        program='<p class="sold-scenario-note"><b>Saved before the sale:</b> no plan was saved for this home before it sold.</p>'
    target=amount(ai.get('target')) if ai else None
    if target:
        d=delta(sold,target)
        ai_note='<p class="sold-ai-target"><b>AI target:</b> '+E(money(target))+(f' · sale {E(d.lower())}' if d else '')+'</p>'
    else:
        ai_note='<p class="sold-ai-target"><b>AI target:</b> No independent amount recorded before sale.</p>'
    return program+ai_note

def panel(model, rule=True):
    """Compact same-run comparison; every core available number is visible, not behind Details."""
    guide=model.get('guide');s=model['sale'];sold=s.get('sold_price')
    bucket,comp=guide_result(sold,guide)
    when_guide=when(guide.get('seen_at'),clock=True) if guide else ''
    ad=guide.get('state') if guide else ''
    guide_doc=(f'<p class="sold-source">REA capture: {E(when_guide)} Sydney · {E(ad)}.</p>' if guide else '')
    try:
        age=(datetime.fromisoformat(str(s.get('sold_date'))[:10])-datetime.fromisoformat(str(guide.get('seen_at'))[:10])).days if guide else None
    except Exception:
        age=None
    if age is not None and age>7:
        guide_doc+=f'<p class="guide-old">This guide was seen {age} days before the sale. The asking price may have changed since, so treat the comparison with care.</p>'
    elif age is not None:
        guide_doc+=f'<p class="sold-source">Guide seen {age} day{"s" if age!=1 else ""} before the sale.</p>'
    return (verdict(model, rule)+'<section class="sold-decision" aria-label="What was known before the sale">'
            +'<div class="sold-guide-row"><div><b>Last verified earlier guide</b><strong>'+E(guide_words(guide))+'</strong></div>'
            +'<p class="sold-guide-gap" data-bucket="'+E(bucket or 'unknown')+'">'+E(comp)+'</p></div>'
            +guide_doc+rating_rows(model)+offer_block(model)+'</section>')

def summary(ms, *, scope='this search run'):
    """Cohort summary. Guide alignment is not model accuracy, and scenario gaps do not calibrate performance."""
    if not ms:return ''
    sales=[m['sale'] for m in ms]
    priced=sum(amount(s.get('sold_price')) is not None for s in sales)
    guides=sum(bool(m.get('guide')) for m in ms)
    buckets=[guide_result(m['sale'].get('sold_price'),m.get('guide'))[0] for m in ms]
    comparable=sum(x is not None for x in buckets)
    n=open_count=0
    fair_errors=[];aim_hits=[]
    for m in ms:
        p=m.get('snapshot') or {}
        if p.get('tier') in ('under_offer','scenario'):n+=1
        sold=m['sale'].get('sold_price')
        if p.get('tier')!='open' or not amount(sold):continue
        if amount(p.get('fair')):fair_errors.append(100*abs(p['fair']-sold)/sold)
        if amount(p.get('offer_aim')):aim_hits.append(sold<=p['offer_aim'])
        if amount(p.get('fair')) or amount(p.get('offer_aim')):open_count+=1
    ai_count=sum(bool(m.get('ai')) for m in ms)
    text=f'{len(ms)} REA sales found · {priced} prices reported'
    if priced<len(ms):text+=f' · {len(ms)-priced} undisclosed'
    guide=f'{guides} of {len(ms)} have an earlier exact-listing guide.'
    if comparable:
        guide+=f' Of {comparable} with both numbers, {buckets.count("inside")} sold at or within guide'
        for kind in ('below','above'):
            count=buckets.count(kind)
            if count:guide+=f', {count} {kind}'
        guide+='.'
    else:guide+=' No complete guide and sale-price pairs to compare.'
    prog=(f'{open_count} open-listing Program comparison'+('s' if open_count!=1 else '')+' with a reported price.'
          if open_count else 'No open-listing Program figures qualify for an accuracy check.')
    if n:prog+=f' {n} clearly separate reference scenario'+('s' if n!=1 else '')+' shown.'
    ai=f'{ai_count} verifiable pre-sale AI review'+('s' if ai_count!=1 else '')+'.' if ai_count else 'No AI reviews verified before these sale dates.'
    # Use separate denominators: forecast accuracy and offer outcomes answer different questions.
    out='<section class="sold-review-summary" aria-label="Decision review summary"><h3>How did our numbers compare?</h3><p class="sold-cohort">'+E(text)+'</p>'
    out+='<p><b>Guides:</b> '+E(guide)+' This measures asking guides, not model accuracy.</p><p><b>Advice evidence:</b> '+E(prog+' '+ai)+'</p>'
    if fair_errors:out+='<p>Saved Program value point · '+E(f'{len(fair_errors)} case' + ('s' if len(fair_errors)!=1 else '') + f', {median(fair_errors):.1f}% median absolute gap. Descriptive only.')+'</p>'
    if aim_hits:out+='<p>Saved Program aim · '+E(f'{sum(aim_hits)} of {len(aim_hits)} sold at or below the aim.')+'</p>'
    return out+'<p class="sold-source">Only campaign-matched evidence saved before the REA sale date for '+E(scope)+'. Same-day, later and retrospective estimates do not count.</p></section>'



# ---- Owner 18 Dec 2026: "which one should we match and calibrate?" ----
# Measured on 72 sold homes with a full plan: the AIM missed the sale price by a typical 1.8%,
# the asking guide by about 2%, and the program FAIR VALUE by about 8%. So the plan (aim and
# walk-away) is what we judge and calibrate against the sale; fair value is a background check.
_CAL = {}


def calibration():
    """Typical miss of each number against real sale prices, from accuracy.json rows that have a plan."""
    if _CAL.get('v') is not None:
        return _CAL['v']
    try:
        import accuracy as AC, statistics as st
        rows = [r for r in (AC.load() or {}).get('rows', []) if r.get('aim') and r.get('price')]
        def miss(f):
            e = [abs(100 * (f(r) / r['price'] - 1)) for r in rows if f(r)]
            return round(st.median(e), 1) if e else None
        mid = lambda r: (r['ask_lo'] + (r.get('ask_hi') or r['ask_lo'])) / 2 if r.get('ask_lo') else None
        v = {'n': len(rows), 'aim': miss(lambda r: r['aim']), 'value': miss(lambda r: r.get('est')),
             'guide': miss(mid), 'walk': miss(lambda r: r.get('walk')),
             'under_walk': sum(r['price'] <= r['walk'] for r in rows if r.get('walk')),
             'under_aim': sum(r['price'] <= r['aim'] for r in rows)}
    except Exception:
        v = {}
    _CAL['v'] = v
    return v


def _k(x):
    if x and (x % 1000) and x >= 100000:
        return f'${x:,.0f}'
    return f'${x/1e6:.2f}m' if x >= 1e6 and not x % 10000 else (f'${x:,.0f}' if x >= 1e6 else f'${x/1e3:.0f}k')


def _gap(x):
    return f'${x:,.0f}' if x < 5000 else _k(x)


def verdict(model, rule=True):
    """One block at the top of a sold page: what we said, what it sold for, and what that means."""
    s = model['sale']; sold = amount(s.get('sold_price')); p = model.get('snapshot') or {}
    first, aim, walk, fair = (amount(p.get(k)) for k in ('offer_first', 'offer_aim', 'walk_away', 'fair'))
    rebuilt = False
    if not aim:
        try:
            import accuracy as AC
            r = next((x for x in (AC.load() or {}).get('rows', []) if x.get('k') == s.get('dwelling_key') and x.get('aim') and (not x.get('date') or str(x['date']) == str(s.get('sold_date'))[:10])), None)
        except Exception:
            r = None
        if r:
            first, aim, walk = (amount(r.get(k)) for k in ('first', 'aim', 'walk'))
            fair = amount(int(r['est'])) if r.get('est') else None
            rebuilt = True
    band = guide_band(model.get('guide'))
    if not sold:
        return ('<section class="verdict"><h2>Our call against the result</h2><p>The price was not disclosed, '
                'so this sale cannot be checked.</p></section>')
    if not aim:
        why = ('<p>No plan was saved before this sale, so there is nothing to check it against.'
               + (f' The last asking guide was {E(guide_words(model.get("guide")))}.' if band else '') + '</p>')
        return '<section class="verdict"><h2>Our call against the result</h2>' + why + '</section>'
    gap = 100 * (sold / aim - 1)
    if first and sold <= first:
        tone, head = 'good', 'Our plan would have won at the opening offer.'
    elif sold <= aim:
        tone, head = 'good', 'Our plan would have won at or under the aim.'
    elif sold <= aim * 1.005:
        tone, head = 'good', f'The sale landed at our aim (within {_gap(sold - aim)}).'
    elif walk and sold == walk:
        tone, head = 'fair', f'The sale landed exactly on our walk-away, {_gap(sold - aim)} past the aim. A tie may not have won.'
    elif walk and sold < walk:
        tone, head = 'fair', f'Our plan would have won, but only by going {_gap(sold - aim)} past the aim, close to the walk-away.'
    else:
        tone, head = 'bad', f'Our plan would have lost: it sold {_gap(sold - (walk or aim))} above our walk-away.'
    if rebuilt:
        p = {'tier': 'rebuilt'}
    sd = when(p.get('recorded_at') or p.get('saved_on')) if not rebuilt and (p.get('recorded_at') or p.get('saved_on')) else ''
    saved = f'Saved {sd}, before the sale' if sd else 'Saved before the sale'
    why = {'under_offer': 'already under offer, so a buyer could not have acted', 'scenario': 'outside the search limits'}.get(p.get('tier'))
    if p.get('assessment', {}).get('group') == 'Range over $1m':
        why = 'guide over the $1m ceiling'
    kind = ('Rebuilt after the sale', 'k-rebuilt') if rebuilt else ((saved + ' · reference only: ' + why, 'k-ref') if why else (saved, 'k-saved'))
    tag = {'rebuilt': 'rebuilt after the sale with the same rules (no plan was saved before it), so they test the method, not advice anyone had', 'open': 'saved while ranked', 'under_offer': 'saved while already under offer',
           'scenario': 'saved outside the search limits'}.get(p.get('tier'), 'saved before the sale')
    pts = [(n, v, c) for n, v, c in (('Open', first, 'o'), ('Aim', aim, 'a'), ('Walk away', walk, 'w'),
                                      ('Our value', fair, 'v')) if v]
    lo = min([v for _, v, _ in pts] + [sold] + ([band[0]] if band else []))
    hi = max([v for _, v, _ in pts] + [sold] + ([band[1]] if band else []))
    pad = (hi - lo) * 0.08 or 20000; lo -= pad; hi += pad
    X = lambda v: max(48, min(632, 20 + 640 * (v - lo) / (hi - lo)))
    svg = ['<svg class="vline" viewBox="0 0 680 124" role="img" aria-label="Our numbers against the sale price">',
           '<line class="vl-axis" x1="20" y1="54" x2="660" y2="54"/>']
    top_labels = []
    bot_labels = []
    if band:
        bx0 = max(20, min(660, 20 + 640 * (band[0] - lo) / (hi - lo)))
        bx1 = max(20, min(660, 20 + 640 * (band[1] - lo) / (hi - lo)))
        albl = f'Asking {_k(band[0])}' + (f'–{_k(band[1])}' if band[1] != band[0] else '')
        svg.append(f'<rect class="vl-ask" x="{bx0:.0f}" y="48" width="{max(4, bx1 - bx0):.0f}" height="12" rx="3"/>')
        bot_labels.append((max(62, min(618, (bx0 + bx1) / 2)), 'vl-task', albl))
    for i, (n, v, c) in enumerate(pts):
        xv = 20 + 640 * (v - lo) / (hi - lo)
        svg.append(f'<line class="vl-{c}" x1="{xv:.0f}" y1="42" x2="{xv:.0f}" y2="66"/>')
        lbl = f'{n} {_k(v)}'
        if c == 'v' or i % 2 == 1:
            bot_labels.append((X(v), f'vl-t{c}', lbl))
        else:
            top_labels.append((X(v), f'vl-t{c}', lbl))
    xsold = 20 + 640 * (sold - lo) / (hi - lo)
    svg.append(f'<circle class="vl-sold" cx="{xsold:.0f}" cy="54" r="8"/>')
    top_labels.append((X(sold), 'vl-tsold', f'Sold {_k(sold)}'))
    # Assign the first non-colliding row using text-width estimate (never wraps back onto row 0).
    def place(items, ys):
        items.sort(key=lambda z: z[0])
        placed = []
        for x, cls, text in items:
            hw = max(46, len(text) * 4.4)
            chosen = len(ys) - 1
            for r_i in range(len(ys)):
                if all(abs(x - px) > (hw + phw + 6) or pr != r_i for px, phw, pr in placed):
                    chosen = r_i
                    break
            placed.append((x, hw, chosen))
            svg.append(f'<text class="vl-t {cls}" x="{x:.0f}" y="{ys[chosen]}" text-anchor="middle">{E(text)}</text>')
    place(top_labels, (36, 21, 8))
    place(bot_labels, (78, 96, 114))
    svg.append('</svg>')
    c = calibration()
    rows = ([f'<li><b>Open {E(_k(first))}</b>: sale {_k(abs(sold - first))} {"above" if sold > first else "below" if sold < first else "at"} it</li>'] if first else []) + [f'<li><b>Aim {E(_k(aim))}</b>: sale {abs(gap):.1f}% {"above" if gap > 0 else "below" if gap < 0 else "at"} it'
            + (f'. In the rebuilt test on {c["n"]} sold homes, half sold within {c["aim"]}% of their aim' if c.get('aim') and rule else '') + '</li>']
    if walk:
        rows.append(f'<li><b>Walk away {E(_k(walk))}</b>: sale {"at" if sold == walk else "under" if sold < walk else "over"} it'
                    + (f' ({c["under_aim"]} of {c["n"]} sold at or under the aim, {c["under_walk"]} at or under the walk-away, {c["n"] - c["under_walk"]} above it)' if c.get('n') and rule else '')
                    + ('. Here the walk-away is the top of the asking guide, because the plan never bids above what the seller asked' if band and walk == band[1] else '') + '</li>')
    if fair:
        rows.append(f'<li><b>Our value {E(_k(fair))}</b>: sale {abs(100 * (sold / fair - 1)):.0f}% {"above" if sold > fair else "below"} it'
                    + '. This is a background price check from past sales, not an offer target.</li>')
    rule = ('<p class="vrule"><b>Which number to judge by:</b> the plan (aim, then walk-away). '
            + (f'Across {c["n"]} sold homes the aim was off by a typical {c["aim"]}% and the asking guide by {c["guide"]}%, '
               f'while our value was off by {c["value"]}%. ' if c.get('aim') else '')
            + 'So the offer plan is what we check and tune against sales. Our value only flags homes priced far from past sales. '
            + 'The aim is only a little closer than the asking guide itself, because the plan starts from the guide; '
            + 'what the plan adds is the opening offer and a firm stop.</p>') if rule else ''
    note = ('<p class="muted">These figures were ' + E(tag) + '.</p>') if rebuilt else ''
    return (f'<section class="verdict v-{tone} {kind[1]}"><h2>Our call against the result <span class="vkind">{E(kind[0])}</span></h2><p class="vhead">{E(head)}</p>'
            + ''.join(svg) + '<ul class="vlist">' + ''.join(rows) + '</ul>' + rule + note + '</section>')
