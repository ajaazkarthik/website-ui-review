"""AI's read of the Daily changes (the buyer 17 Dec 2026: "make it visually better so that the user can catch the details
within a few seconds ... AI also should be able to make sense out of it and it recommend").

facts(A) gathers the figures from the framework database (data/search_twice_weekly/listing_history.sqlite, read only) and
the site's own data (limits test, AI fits, his rank). The AI (the Claude app on this Mac, no tools, the same call the home
verdicts use: ai_review.ask) writes a short market read and what to do, from those facts only. Every number in its answer
is checked against the facts (ai_review.unsupported); numbers not found are shown as a warning, never hidden.
Saved with its date in ai_runs/market/<id>.json. ai_runs/market/latest.json is the structured form for other AI parts of
the site (verdicts, ranking) to read later. Nothing reads it for ranking or offers yet.

python3 market_read.py            make a read now
python3 market_read.py --if-new   only when the newest search run has no read yet (the morning search starts this)
Display and advice only: nothing here changes the framework, the ranking, the offers or his limits."""
import argparse, collections, datetime as dt, fcntl, json, subprocess, sys
from contextlib import closing
from pathlib import Path
import dailychanges as DC
VERSION = 1
SCHEMA = 'home-hunter.market-read/1'
MOMENTUM = ['Softening', 'Steady', 'Firming', 'Too early to tell']
RULES = '''You are an independent buyer's adviser for one first-home buyer family in western Sydney. You read the daily figures from their own home search and tell them, in plain English, what the market for homes like theirs is doing and what they should do next.
Rules:
- Use only the facts given. Every number you write must appear in the facts. Do not work out new totals, differences or percentages, and do not forecast prices.
- When a figure is small, or the facts say a comparison is not ready, say so plainly. A few homes can swing an average.
- A price cut is the lower guide price falling since the home was last seen in their search. Cuts and rises are asking prices, not sale prices.
- Softening means more homes cutting or deeper cuts. Firming means fewer cuts and more rises. Choose "Too early to tell" when there is no previous period to compare and the signs are mixed.
- Homes you name must come from the lists given, by their exact key. Prefer homes inside the family's limits that cut their price, new homes inside their limits, and homes with a good AI fit or a high AI rank or your rank (1 is best).
- Two ranks are given for each home. ai_rank is the AI rank shown on the AI picks page. your_rank is the family's own preference rank. Whenever you mention a rank, name it: write "AI rank 10" or "your rank 57", never a bare "ranks 57". Prefer the AI rank when you mention only one.
- Advice is about where to look and how hard to negotiate. Never suggest paying more than their limit. Never say a home is safe or cleared. When you suggest an offer, say title, strata, flood and building checks come first.
- Do not mention the social background of an area or its residents.
- Write for a busy person on a phone. Short full sentences. Simple words. No jargon, no dashes used as punctuation, no semicolons.'''
def obj(**k): return {'type': 'object', 'properties': k, 'required': list(k), 'additionalProperties': False}
T = {'type': 'string'}
READ = obj(headline=T, momentum={'type': 'string', 'enum': MOMENTUM}, momentum_why=T, read=T, where_cuts=T,
           homes={'type': 'array', 'items': obj(key=T, why=T)}, actions={'type': 'array', 'items': obj(do=T, why=T)}, data_limits=T)
def folder():
    import ai_review as RV
    f = RV.RUNS / 'market'; f.mkdir(parents=True, exist_ok=True); return f
def r1(v): return None if v is None else round(v, 1)
def day(s): t = DC.T(s); return t.strftime('%a ') + str(t.day) + t.strftime(' %b')
def guide(lo, hi):
    if lo and hi and hi != lo: return f'${lo:,} to ${hi:,}'
    return f'${(lo or hi):,}' if (lo or hi) else 'no price'
def facts(A, rows=None, tr=None):
    """Everything the AI may use, as plain numbers and words. None when there is no full search run yet."""
    if rows is None: rows, _, tr = DC.compute(A, True)
    runs = [r for r in rows if not r['base']]
    if not runs: return None
    L = runs[0]; end = DC.T(L['run']); a = end - dt.timedelta(days=7)
    rr, st = A.data(); by_id = {str(r['id']): r for r in rr if r.get('id')}; by_key = {r['_key']: r for r in rr}
    try:
        import ai_review as RV; fits = RV.final_fits()
    except Exception: fits = {}
    try:  # review 2, 17 Dec: give both ranks, named, so the read never quotes a bare rank
        import ai_rank as AIR; airank = AIR.numbers(A)[0]
    except Exception: airank = {}
    def home(r, **extra):
        return dict(key=r['_key'], address=r['a'], type=r['t'], guide=guide(r.get('lo'), r.get('hi')),
                    trip_minutes=round(r['trip']) if r.get('trip') else None, ai_fit=fits.get(r['_key']), your_rank=r.get('prank'), ai_rank=airank.get(r['_key']), **extra)
    with closing(DC.ro(A)) as c:
        kd = DC.kinds(c); sub = dict(c.execute('select listing_id,suburb from listings'))
        seen = set(); ev = []
        for lid, s, p, pl, lo, t in c.execute("select listing_id,seen_at,previous_seen,previous_low,price_low,event_type from monitor_campaign_events where source='twice_weekly_search' and event_type in ('DECREASE','INCREASE') and previous_low>0 order by seen_at"):
            if (lid, s) in seen or not (a <= DC.T(p) and a < DC.T(s) <= end): continue
            seen.add((lid, s)); ev.append(dict(id=lid, seen=s, was=pl, now=lo, pct=100.0 * (lo - pl) / pl, up=t == 'INCREASE', kind=kd.get(lid, 'Other')))
        sold_db = {}
        for lid, ad, sp, lgl, lgh, sd in c.execute('select listing_id,address,sold_price,last_guide_low,last_guide_high,sold_date from monitor_tracked_home_sold'):
            sold_db[lid or ad] = (sp, lgl, lgh)
    cuts = [x for x in ev if not x['up']]
    by_sub = collections.defaultdict(list)
    for x in cuts: by_sub[(sub.get(x['id']) or 'Unknown').title()].append(x)
    suburbs = sorted(({'suburb': s, 'homes_cut': len(v), 'average_cut_pct': r1(sum(x['pct'] for x in v) / len(v)),
                       'inside_your_limits': sum(1 for x in v if (by_id.get(x['id']) or {}).get('_inside'))} for s, v in by_sub.items()),
                     key=lambda d: (-d['homes_cut'], d['suburb']))[:8]
    inside_cuts = sorted((home(by_id[x['id']], was=x['was'], now=x['now'], change_pct=r1(x['pct']), seen=day(x['seen']))
                          for x in cuts if (by_id.get(x['id']) or {}).get('_inside')), key=lambda d: d['change_pct'])[:12]
    new_inside = [home(by_key[k]) for k in L.get('inside_keys') or [] if k in by_key]
    sold = []
    for x in L.get('sold_list') or []:
        sp, lgl, lgh = sold_db.get(x.get('listing_id')) or sold_db.get(x.get('address')) or (None, None, None)
        sp = sp or x.get('price')
        sold.append(dict(address=x.get('address'), sold_price=sp, price_text=x.get('price_text') or 'price withheld', sold_on=x.get('sold_date'),
                         last_guide=guide(lgl, lgh) if (lgl or lgh) else 'not recorded',
                         sold_vs_lower_guide_pct=r1(100.0 * (sp - lgl) / lgl) if sp and lgl else None))
    def S(s):
        return None if s is None else dict(homes_compared=s['tracked'], homes_cut=s['cuts'], share_cut_pct=r1(s['share']), average_cut_pct=r1(s['cut_avg']),
                                           biggest_cut_pct=r1(s['cut_max']), homes_rose=s['rises'], average_rise_pct=r1(s['rise_avg']))
    trend = [dict(period=f"last {x['days']} days", type=dict(DC.KINDS)[x['kind']], now=S(x['cur']), previous_period=S(x['prev']),
                  comparison_ready_about=None if x['prev'] else day(x['ready'].isoformat() + 'T12:00:00'),
                  includes_12_dec_catch_up=bool(x['catchup'] and x['since'] < tr['first'])) for x in (tr or {}).get('rows', [])]
    morning = [dict(run=day(r['run']), new_to_search=r.get('new'), new_inside_your_limits=r.get('inside'), price_cuts=r.get('cuts'),
                    average_cut_pct=r1(r.get('cut_avg')), price_rises=r.get('rises'), left_the_search=r.get('left'),
                    sold_found=r.get('sold') if 'checked' in r else None) for r in runs[:7]]
    import ai_review as RV
    pol = None
    try: pol = RV.P.policy()
    except Exception: pass
    return dict(
        made_from=L['run'], latest_run=day(L['run']),
        family_limits=(dict(price_limit=pol['limit'], preferred_price=pol['goal'], trip_minutes_limit=RV.trip_limit(None, pol), min_bed_bath_car=list(pol['layout'])) if pol else None),
        homes_inside_your_limits_now=sum(1 for r in rr if r.get('_inside')),
        latest=dict(homes_with_price=L['priced'], new_to_search=L.get('new'), new_inside_your_limits=L.get('inside'), price_cuts=L.get('cuts'),
                    average_cut_pct=r1(L.get('cut_avg')), price_rises=L.get('rises'), average_rise_pct=r1(L.get('rise_avg')),
                    left_the_search=L.get('left'), sold_found=L.get('sold'), sold_price_withheld=L.get('withheld'), off_the_market=L.get('gone')),
        each_morning=morning, trend=trend, cuts_by_suburb_last_7_days=suburbs,
        homes_inside_limits_that_cut_last_7_days=inside_cuts, new_homes_inside_limits_latest_run=new_inside, sold_found_latest_run=sold,
        notes=['The daily search started on 12 Dec. Our data starts with the 24 Nov lists, so the first 30-day figures include one catch-up step over 18 days.',
               'A cut or rise counts in a period only when both sightings are inside it.'])
def allowed(F):
    return {h['key']: h for k in ('homes_inside_limits_that_cut_last_7_days', 'new_homes_inside_limits_latest_run') for h in F[k]}
def texts(a): return ' '.join([a['headline'], a['momentum_why'], a['read'], a['where_cuts'], a['data_limits']] + [h['why'] for h in a['homes']] + [x['do'] + ' ' + x['why'] for x in a['actions']])
def tidy(a, ok):
    import ai_review as RV
    name = {h['address'].casefold(): k for k, h in ok.items()}; out = dict(a); hs = []; seen = set()
    for h in a['homes']:
        k = h['key'].strip(); k = k if k in ok else name.get(k.casefold(), k)
        if k in ok and k not in seen: seen.add(k); hs.append({'key': k, 'why': RV.tidy(h['why'])})
    out['homes'] = hs[:5]; out['actions'] = [{'do': RV.tidy(x['do']), 'why': RV.tidy(x['why'])} for x in a['actions']][:3]
    for k in ('headline', 'momentum_why', 'read', 'where_cuts', 'data_limits'): out[k] = RV.tidy(a[k])
    return out
def structured(d):
    """The form other AI parts can read: the AI's call, the homes it points to, and the facts it rests on."""
    F, a = d['facts'], d['read']; t7 = {x['type']: x['now'] for x in F['trend'] if x['period'] == 'last 7 days'}
    return dict(schema=SCHEMA, id=d['id'], made_at=d['made_at'], search_run=d['search_run'], model=d['model'], momentum=a['momentum'],
                headline=a['headline'], homes_to_look=a['homes'], actions=a['actions'], data_limits=a['data_limits'], unchecked_numbers=d['unchecked'],
                signals=dict(latest=F['latest'], last_7_days=t7, cuts_by_suburb=F['cuts_by_suburb_last_7_days']),
                file=d['id'] + '.json', use='advice only; not used by ranking or offers')
def make(A=None, trigger='manual', ask=None):
    import ai_review as RV
    if A is None: import ai_packets as P; A = P.site()
    ask = ask or RV.ask
    F = facts(A)
    if not F: raise RuntimeError('No full search run yet')
    ok = allowed(F); sheet = json.dumps(F, ensure_ascii=False)
    prompt = 'FACTS FROM THE FAMILY\'S OWN HOME SEARCH (JSON)\n' + json.dumps(F, indent=1, ensure_ascii=False) + '\n\nWrite the read for the family.'
    models = set(); a = None; bad = []
    for attempt in range(2):
        x, m = ask(prompt if attempt == 0 else prompt + '\n\nYour last answer used numbers that are not in the facts: ' + ', '.join(bad) + '. Write it again using only numbers that appear in the facts.', READ, timeout=900, system=RULES)
        models.add(m); a = tidy(x, ok); bad = RV.unsupported(texts(a), sheet)
        if not bad: break
    t = dt.datetime.now().astimezone()
    d = dict(version=VERSION, id=t.strftime('%Y-%m-%d_%H%M%S'), made_at=t.isoformat(timespec='seconds'), trigger=trigger, by=RV.by_of(models),
             model=', '.join(sorted(models)), search_run=F['made_from'], facts=F, read=a, unchecked=bad)
    f = folder(); RV.write(f / (d['id'] + '.json'), d); RV.write(f / 'latest.json', structured(d))
    return d
def saved():
    """Every saved read, newest first."""
    out = []
    for f in sorted(folder().glob('20*.json'), reverse=True):
        try: out.append(json.loads(f.read_text()))
        except (OSError, ValueError): continue
    return out
def latest():
    return next(iter(saved()), None)
def start(trigger='after the morning search'):
    """Start a read in the background (used after the morning search, so the search never waits for the AI)."""
    f = folder()
    with (f / 'market.log').open('a') as log:
        subprocess.Popen([sys.executable, str(Path(__file__).resolve()), '--if-new', '--trigger', trigger], stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True, cwd=str(Path(__file__).resolve().parent))
def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--if-new', action='store_true'); ap.add_argument('--trigger', default='manual'); x = ap.parse_args()
    import ai_packets as P
    A = P.site()
    with (folder() / '.lock').open('w') as lk:
        try: fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError: print('A market read is already running'); return 0
        if x.if_new:
            with closing(DC.ro(A)) as c: rs = DC.runs(c)
            old = latest()
            if old and rs and old.get('search_run') == rs[-1]: print('Read already made for', rs[-1]); return 0
        print(dt.datetime.now().astimezone().isoformat(timespec='seconds'), 'market read starting:', x.trigger, flush=True)
        d = make(A, x.trigger)
        print('Saved market read', d['id'], d['read']['momentum'], '| unchecked numbers:', d['unchecked'] or 'none', flush=True)
    return 0
if __name__ == '__main__': sys.exit(main())
