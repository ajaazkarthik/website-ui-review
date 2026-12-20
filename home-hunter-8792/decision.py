"""Buyer-facing decision facts. Evidence and readiness do not change either rating or offer model."""
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from html import escape
import re
from zoneinfo import ZoneInfo

import evidence as EV
import hazard as HZ
import seller as SP

SYDNEY = ZoneInfo('Australia/Sydney')
GOAL = 800_000
CEILING = 1_000_000
BUS = '\u00b7'
MONTHS = {m.casefold(): i for i, m in enumerate(
    'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split(), 1)}
WEEKDAYS = 'Mon Tue Wed Thu Fri Sat Sun'.split()
TENANCY = re.compile(r'\b(?:currently leased|current lease|tenanted|existing tenant|subject to tenancy|'
                     r'tenant in place|lease expires|leased until|lease ends|lease until|'
                     r'check possession|leased at|rented at|fixed.term tenancy)\b', re.I)
INSPECTION = re.compile(r'^Inspection\s+(?:(today|tomorrow)|'
                        r'(Mon|Tue|Wed|Thu|Fri|Sat|Sun)\s+(\d{1,2})\s+([A-Za-z]{3}))'
                        r'[ ,]+\s*(\d{1,2}):(\d{2})\s*([ap]m)$', re.I)


def E(value):
    return escape(str(value if value is not None else ''), quote=True)


def now():
    return datetime.now(SYDNEY)


def fmt_day(d):
    return d.strftime('%a %d %b').replace(' 0', ' ')


def fmt_time(d):
    return d.strftime('%I:%M %p').lstrip('0').lower()


def short(value):
    if not isinstance(value, (int, float)):
        return 'Not available'
    if value >= 1_000_000 and value % 1000 == 0:
        return '$' + f'{value / 1_000_000:.3f}'.rstrip('0').rstrip('.') + 'm'
    if value % 1000 == 0:
        return f'${value / 1000:,.0f}k'
    return f'${value:,.0f}'


def money(value):
    return f'${value:,.0f}'


def guide(r):
    lo, hi = r.get('lo'), r.get('hi')
    if lo and hi and hi != lo:
        return f'{short(lo)}–{short(hi)}'
    return short(hi or lo)


def goal(r):
    lo, hi = r.get('lo'), r.get('hi')
    hi = hi or lo
    lo = lo or hi
    if not hi:
        return 'Asking price not known'
    if lo > CEILING:
        return 'Above the $1m ceiling'
    if hi > CEILING:
        return 'Guide crosses the $1m ceiling'
    if hi <= GOAL:
        return 'Within $800k goal'
    if lo <= GOAL:
        return f'Up to {short(hi-GOAL)} above $800k goal'
    return (f'{short(lo-GOAL)}–{short(hi-GOAL)} above $800k goal' if hi != lo
            else f'{short(hi-GOAL)} above $800k goal')


def bedrooms(r):
    b = list(r.get('b') or []) + [None] * 3
    type_name = str(r.get('t') or 'Dwelling type not confirmed')
    if r.get('g') == 'Outside or type check':
        type_name = f'{type_name.capitalize()} (type unverified)'
    else:
        type_name = type_name.capitalize()
    return f'{type_name} {BUS} ' + ' / '.join(
        f'{v if v is not None else "?"} {unit}' for v, unit in zip(b, ('bed', 'bath', 'car')))


def area(r, *, detail=False):
    value = HZ.field(r, 'Title & area')
    m = re.search(r'\brecorded ([\d.]+) m²', value)
    if m:
        n = float(m[1])
        return f'{n:g} m² recorded land' if (r.get('t') or '').casefold() == 'house' else (f'{n:g} m² recorded area (scope unverified)' if detail else f'{n:g} m² recorded area')
    m = re.search(r'\bad ([\d.]+) m²', value)
    return f'{float(m[1]):g} m² advertised (scope unverified)' if m else ''


def travel(r):
    n = r.get('trip')
    if not isinstance(n, (int, float)):
        return 'Parramatta travel not verified'
    return f'{n:.0f} min to Parramatta (slower trip)'


def school(r):
    mask = r.get('ratings') or []
    items = [f'{name} {x:g}' for name, x in zip(('Primary', 'high school'), mask)
             if isinstance(x, (int, float))]
    return ('School index: ' + ' · '.join(items)
            + (' · one result missing' if len(items) == 1 else '')) if items else 'School index not available'


def recurring_costs(r):
    """Known parts only, strictly separate from assumptions and from a total cost of ownership."""
    annual = (r.get('_costs') or {}).get('annual') or {}
    known = []
    missing = []
    for k in ('strata', 'council', 'water', 'insurance'):
        row = annual.get(k) or {}
        n, basis = row.get('amount'), (row.get('basis') or '').casefold()
        if isinstance(n, (int, float)) and n > 0 and ('reported' in basis or 'verified' in basis and 'unverified' not in basis):
            known.append((k, n))
        else:
            missing.append(k)
    return known, missing


def costs_text(r, *, all_charges=False):
    known, missing = recurring_costs(r)
    if not known:
        return 'Annual charges not confirmed'
    if all_charges:
        items = ' · '.join(f'{k.capitalize()} {money(n)}/yr' for k, n in known)
        return f'{items} (reported)' + (' · Not confirmed: ' + ', '.join(missing) if missing else '')
    k, n = known[0]
    return f'{k.capitalize()} {money(n)}/yr reported' + (' · more costs unconfirmed' if missing else '')


def captured_at(r):
    try:
        x = datetime.fromisoformat(r.get('_capture') or '')
        if x.tzinfo is not None:
            return x.astimezone(SYDNEY)
    except ValueError:
        pass
    return None


def inspection_start(raw, captured):
    """Parse only a REA inspection label, not an auction. Relatives refer to the recorded Sydney capture day."""
    if not raw or captured is None:
        return None
    m = INSPECTION.fullmatch(' '.join(raw.split()))
    if not m:
        return None
    relative, weekday, day, mon, hour, minute, period = m.groups()
    try:
        if relative:
            d = captured.date() + timedelta(days=int(relative.casefold() == 'tomorrow'))
        else:
            month = MONTHS[mon.casefold()]
            # The next advertised day may cross December; do not silently move some old dates into the next year.
            year = captured.year + int(captured.month == 12 and month == 1)
            d = date(year, month, int(day))
            if WEEKDAYS[d.weekday()].casefold() != weekday.casefold():
                return None
        hour = int(hour)
        if not 1 <= hour <= 12:
            return None
        t = time(hour % 12 + (12 if period.casefold() == 'pm' else 0), int(minute))
    except (ValueError, KeyError):
        return None
    return datetime.combine(d, t, tzinfo=SYDNEY)


def inspection(r, at=None):
    latest = captured_at(r)
    v = inspection_start(r.get('_inspection'), latest)
    at = at or now()
    if v and v > at:
        return f'{fmt_day(v)} {fmt_time(v)} · REA capture {fmt_day(latest)} {fmt_time(latest)} · recheck before travel'
    if v:
        return 'No upcoming time confirmed · last advertised time has passed'
    if r.get('_inspection'):
        return 'Inspection not confirmed · saved time could not be dated'
    return 'No upcoming time confirmed'


@dataclass(frozen=True)
class Readiness:
    label: str
    tone: str
    reasons: tuple[str, ...]
    next: str
    link: str
    can_show_offer: bool
    flood: tuple[str, str, str]


def readiness(A, r, *, at=None, findings=None):
    """One presentation decision across home, ranked, AI, followed, comparison and detail."""
    at = at or now()
    findings = EV.rows(A, 'contract_findings', r['_key']) if findings is None else findings
    flood = HZ.flood(r, findings)
    link = A.propurl(r['_key'])
    original = A.safe_listing(r)
    g = r.get('g') or ''
    if r.get('_sold') or g == 'Sold':
        return Readiness('Sold', 'historic', ('Historical figures only.',), 'Review sale evidence', link + '#sold', False, flood)
    holds = HZ.holds(r, any(x.get('level') == 'hold' for x in findings))
    reasons = []
    saved = [x for x in findings if x.get('level') == 'hold']
    saved_label = ', '.join(dict.fromkeys(f"{x['topic']} (p. {x['pages']})" for x in saved))
    report_hold = HZ.field(r, 'Property-specific hold')
    if saved:
        reasons.append('Saved contract hold: ' + saved_label + '.')
    elif report_hold and not report_hold.startswith('{'):
        reasons.append(report_hold)
    elif g == 'Hold':
        reasons.append('An unresolved buyer-side safety or legal finding is on file.')
    if flood[0] == 'hit' and not saved:
        reasons.append(f'Flood: {flood[1].lower()} · {flood[2]}.')
    if 'bushfire' in holds:
        reasons.append('An official map has a bushfire hit at the recorded point.')
    elif 'mapping' in holds and not reasons:
        reasons.append('Flood or bushfire mapping is unresolved.')
    if g == 'Hold' or saved or holds.intersection({'document', 'flood', 'bushfire', 'mapping'}):
        if g == 'Under offer':
            reasons.append('Seller-side status: under offer in the most recent capture.')
        elif not r.get('active', True):
            reasons.append('Not in the latest active set; this is not proof of sale.')
        return Readiness('On hold (our check)', 'hold', tuple(reasons) or ('See the saved evidence.',),
                         'Review hold before any offer', link + '#hold', False, flood)

    if g == 'Under offer':
        return Readiness('Under offer', 'caution', ('Latest captured status says under offer.',),
                         'Check the original listing', original or link + '#facts', False, flood)
    if not r.get('active', True):
        return Readiness('Availability unverified', 'caution', ('Not in the latest active set; this is not proof of sale.',),
                         'Check the original listing', original or link + '#facts', False, flood)

    verify = []
    deadline = SP.load(A).get('close', {}).get(r['_key'])
    if deadline and deadline.get('day') and deadline['day'] < at.date():
        captured = deadline.get('copied')
        verify.append(f"Advertised offers deadline passed {fmt_day(deadline['day'])}"
                      + (f" (advert captured {fmt_day(captured)})" if captured else '')
                      + '; availability is unverified.')
    notes = list(r.get('_checks') or [])
    notes.append(HZ.field(r, 'Checks'))
    if TENANCY.search(' '.join(str(x) for x in notes)):
        verify.append('Leased or tenancy noted; lease end and vacant possession are not verified.')
    caps = r.get('hi') or r.get('lo')
    if g in ('Older dwelling', 'Works or land', 'Outside or type check', 'Address unresolved', 'Commute over limit'):
        why = {'Older dwelling': 'Reported build is older than your 1996 preference.',
               'Works or land': 'Description suggests major works or a land opportunity, not a move-in home.',
               'Outside or type check': 'Detached house or townhouse status is not confirmed.',
               'Address unresolved': 'Exact dwelling address is not confirmed.',
               'Commute over limit': 'Recorded commute is outside your limit.'}[g]
        return Readiness('Outside criteria', 'caution', tuple([why] + verify),
                         'Review the screening evidence', link + '#facts', False, flood)
    if not caps or caps > CEILING:
        verify.append('Current numeric guide is missing.' if not caps else 'Guide goes above your $1m ceiling.')
    if g in ('Verify first', 'Title or attached', 'Status or occupancy') and not verify:
        verify.append({'Verify first': 'One or more listing facts need a check before acting.',
                       'Title or attached': 'Title or attached-dwelling details are not verified.',
                       'Status or occupancy': 'Availability or possession is unresolved.'}[g])
    if verify:
        next_step = ('Check current listing and lease status' if any('possession' in x for x in verify)
                     else 'Check the current listing' if any('availability' in x for x in verify)
                     else 'Review the evidence')
        href = original if next_step.startswith('Check') and original else link + '#facts'
        return Readiness('Verify first', 'caution', tuple(verify), next_step, href, False, flood)
    if r.get('auction') or g == 'Auction or open guide':
        return Readiness('Check sale method', 'caution', ('An auction or an open guide needs separate checks.',),
                         'Check the auction and terms', link + '#negotiation', False, flood)
    if not captured_at(r):
        return Readiness('Source needs recheck', 'caution', ('No matched REA card in the latest capture.',),
                         'Check the original listing', original or link + '#facts', False, flood)
    return Readiness('Review before acting', 'review', (), 'Open home details', link, True, flood)


def offer_allowed(A, r):
    return readiness(A, r).can_show_offer


def ratings(A, r, *, placement='card', include_your=False):
    from ai_rank import brief, airank
    g = r.get('g') or ''
    h, _, _, flag = brief(A, r)
    rank = airank(A, r)
    # The assessment may say an auction/hold is not a fit. That does not replace the independent point program.
    ai = h if rank or h != 'Not read by the AI yet' else 'Not assessed yet'
    stale = 'evidence changed since AI read' if ('has changed' in (flag or '') or 'needs a new look' in (flag or '')) else ''
    program = A.PR.word(r) if r.get('prank') else 'Not ranked · ' + A.badge(r)
    score = r.get('_program_score')
    if isinstance(score, (int, float)):
        program += f' · {score:.1f} points'
    your = ''
    return ('<div class="ratings ratings-' + E(placement) + '"><span class="rating ai-rating"><b>AI rating</b> '
            + E(ai) + (f' <small>{E(rank)}</small>' if rank else '')
            + (f' <small>{E(stale)}</small>' if stale else '')
            + '</span><span class="rating program-rating"><b>Program rating</b> ' + E(program)
            + '</span>' + (f'<small class="preference-order">{E(your)} <span>(preference order)</span></small>' if your else '') + '</div>')


def readiness_html(A, r, *, d=None, linked=True):
    d = d or readiness(A, r)
    s = f'<div class="readiness readiness-{E(d.tone)}"><strong>{E(d.label)}</strong>'
    if d.reasons:
        s += ''.join(f'<span>{E(reason)}</span>' for reason in d.reasons)
    if linked and d.reasons:
        s += f'<a href="{E(d.link)}">{E(d.next)}</a>'
    return s + '</div>'


def capture_text(r):
    d = captured_at(r)
    return f'REA listing captured {fmt_day(d)} {fmt_time(d)}' if d else 'No matched latest REA capture'


def market_facts(r):
    h = r.get('_history') or {}
    p = h.get('net_pct')
    bits = []
    if isinstance(p, (int, float)) and abs(p) >= .5:
        bits.append(f'{abs(p):.1f}% net guide {"cut" if p > 0 else "rise"} recorded')
    try:
        import negotiate as NG, datetime as _dt
        n, least = NG.days_listed(r, _dt.date.today())
        bits.append(f'{n}{"+" if least else ""} days for sale')
    except Exception:
        local = re.search(r'\b(\d+) days observed locally\b', HZ.field(r, 'Budget'))
        if local:
            bits.append(f'{local[1]} days for sale (at least)')
    return ' · '.join(bits)


def render(A, r, *, detail=False, d=None):
    """An address-free decision summary, shared by current list/card and detail headers."""
    d = d or readiness(A, r)
    out = ['<div class="decision-summary">', readiness_html(A, r, d=d, linked=False),
           f'<p class="guide-line"><span>Asking guide</span> <strong>{E(guide(r))}</strong> <small>{E(goal(r))}</small></p>',
           f'<p class="decision-specs">{E(bedrooms(r))}'
           + (f' · {E(r["yr"])} reported' if r.get('yr') else '')
           + (f' · {E(area(r, detail=detail))}' if area(r) else '') + '</p>',
           f'<p class="decision-line">{E(travel(r))}'
           + (f' · {E(market_facts(r))}' if market_facts(r) else '') + '</p>']
    if d.flood[0] == 'unknown':
        out.append(f'<p class="decision-line">Flood: {E(d.flood[1].lower())} · {E(d.flood[2])}</p>')
    elif detail:
        out.append(f'<p class="decision-line">Flood: {E(d.flood[1].lower())} · {E(d.flood[2])}</p>')
    if detail:
        out.append(f'<p class="decision-line">{E(school(r))} · {E(costs_text(r, all_charges=True))}</p>')
    else:
        known, _ = recurring_costs(r)
        line = ' · '.join(x for x in (school(r) if any(isinstance(x, (int,float)) for x in (r.get('ratings') or [])) else '',
                                     costs_text(r) if known and known[0][0] == 'strata' else '') if x)
        if line:
            out.append(f'<p class="decision-line">{E(line)}</p>')
    out.append(f'<p class="inspection-line"><b>Inspection</b> {E(inspection(r) if d.tone != "historic" else "No upcoming inspection")}</p>')
    if not detail or d.reasons:
        out.append(f'<p class="decision-next"><a href="{E(d.link)}">{E(d.next)}</a></p>')
    if detail:
        out.append(f'<p class="capture-note">{E(capture_text(r))} · Not a live availability confirmation.</p>')
    return ''.join(out) + '</div>'

