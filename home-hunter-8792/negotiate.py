"""Suggested first offer, target and walk-away price. Display only: no ranking points.
Time and price-cut points follow twice_weekly/enrich.py negotiation(), with a base that reflects the current market."""
import datetime as dt,json
from html import escape as E
from pathlib import Path
import fair_value as FV
import seller as SP
import evidence as EV
import hazard as HZ
from ownership_budget_scenarios import duty
HERE=Path(__file__).parent
D=json.loads((HERE/'negotiation.json').read_text())
M=lambda v:f'${v:,.0f}'
near=lambda v:int(round(v/5000)*5000)
def days_listed(r,today):
 """Days since the current campaign was first seen. A relisting starts a new count. Returns (days, is_a_minimum)."""
 start=None;known=False
 for d,k,*_ in r['_history'].get('events',[]):
  if k in('listed','relisted'):start,known=d,True
  elif start is None:start=d
 return (max(0,(today-dt.date.fromisoformat(start[:10])).days),not known) if start else (None,True)
def blocked(r,auc=None,result=None,today=None,coming=None):
 """Plain reason why this home gets no offer, or None. auc is (auction day, last seen) for an auction that passed unsold."""
 top=r.get('hi') or r.get('lo');today=today or dt.date.today()
 if r.get('g')=='Under offer' or not r.get('active',True):return 'This home is already under offer.'
 if result and result['outcome'] in('sold','sold_before'):return 'A recorded result says this home has sold.'
 if top and top>D['limit']:return f"The price guide goes above your {M(D['limit'])} limit."
 over=auc or (result and result['outcome'] in('passed_in','no_bids','withdrawn'))
 if coming and coming>=today and not(result and result['auction_date']>=coming.isoformat() and over):return f'This home goes to auction on {coming:%A %-d %B}. Bidding sets the price.'
 if r.get('auction') and not over:return 'This home is for sale by auction. Bidding sets the price.'
 return None
def plan(r,z,today,p=None,held=frozenset(),regime=None):
 """Offer numbers anchored to the price guide and calibrated dynamically to the market regime when provided.
 When `regime` is None, uses baseline `negotiation.json` calibration (aim 2% under mid, open 4% lower, walk <= top).
 When `regime` is provided (from `market_regime.py`), shifts aim/open/walk monotonically for Buyer vs Balanced vs Seller markets,
 still hard-capped at $1m and lowered when a hazard/contract hold is open."""
 ask=r['hi'] or r['lo']
 if not ask:return None
 lo=r['lo'] or ask;C=D['calibration'];mid=(lo+ask)/2
 if regime:
  aim_less=float(regime['aim_less']);first_gap=float(regime['first_gap']);walk_bump=float(regime.get('walk_bump') or 0.0)
 else:
  aim_less=float(C['aim_less']);first_gap=float(C['first_gap']);walk_bump=0.0
 why=[f"Homes in our search sold a middle {C['sale_vs_low']:+.0f}% from the bottom of their price guide and {-C['sale_vs_top']:.0f}% below the top ({C['n']} sales, {C['period']}; {C['below_low']} sold below the bottom)."]
 if regime:
  why.append(f"Market-aware calibration ({regime['label']}, {regime['score']}/100): aims {abs(aim_less):.1f}% {'under' if aim_less>=0 else 'above'} guide midpoint, opens {first_gap:g}% lower, and caps walk-away at {'the guide top' if walk_bump<=0 else f'+{walk_bump:.1f}% above guide top (within your $1m cap)'}.")
 else:
  why.append(f"Baseline calibration aims {aim_less:g}% under the middle of the guide and opens {first_gap:g}% lower.")
 why.append(f"Sydney sellers are settling for less. The typical discount from the first asking price was {D['market']['discount']}% in the {D['market']['period']}, up from {D['market']['discount_year_ago']}% a year earlier. Only about {D['auctions']['sold_pct']:.0f} in 100 Sydney auctions sold in the {D['auctions']['period']}, against {D['auctions']['year_ago_pct']:.0f} a year earlier.")
 n,least=days_listed(r,today);p=p or SP.rate(r,n,least);pts=p['points']
 if pts:why.append(f"Seller pressure is {p['level'].lower()} ({'adds' if pts>0 else 'takes off'} {abs(pts):g} point{'s' if abs(pts)!=1 else ''} to the discount). The signs are listed below.")
 gap=100*(ask/z['est']-1) if z else None;usable=bool(z) and z['conf']!='Low' and abs(gap)<=30;sure=usable and not held
 if usable and abs(gap)>5:why.append(f"The top of the guide is {abs(gap):.0f}% {'above' if gap>0 else 'below'} our value estimate. That does not change the offer: our values missed sale prices by a typical {C['value_miss']:g}%, the guide by about {C['guide_miss']:g}%.")
 room=max(-3.0,min(12.0,aim_less+pts))
 walk_cap=min(ask if walk_bump<=0 else near(ask*(1+walk_bump/100)),D['limit'])
 target=min(near(mid*(1-room/100)),walk_cap,D['limit'])
 walk=min(max(near(ask*(1+walk_bump/100-max(0,pts)/200)),target),walk_cap,D['limit'])
 basis=('the top of the price guide' if walk_bump<=0 else f'+{walk_bump:g}% above the price guide (seller’s market adjustment)')+(', less half the seller-pressure points' if pts>0 else '')
 if held and usable and z['low']<walk:
  walk=max(near(z['low']),near(lo*.85));target=min(target,walk);basis='the low end of our value range, because the warning on this home is not cleared'
 first=min(near(target*(1-first_gap/100)),target)
 return dict(ask=ask,first=first,target=target,walk=walk,room=100*(1-target/ask),why=why,basis=basis,conf='Medium' if not held and not least else 'Low',far=False,hold=sorted(held),days=n,pressure=p,
  wide=bool(z) and z['conf']!='Low' and not usable,regime=regime)
def of(A,r):
 t=dt.date.today();n,least=days_listed(r,t);result=EV.latest(A,r['_key']);p=SP.of(A,r,n,least,result)
 obs=SP.load(A)['obs'].get(str(r.get('id')),[]);stop=blocked(r,SP.passed(obs),result,None,SP.named_day(obs))
 try:
  import market_regime as MR;reg=MR.current(A)
 except Exception:reg=None
 q=plan(r,FV.of(A,r),t,p,HZ.holds(r,any(x['level']=='hold' for x in EV.rows(A,'contract_findings',r['_key']))),regime=reg)
 if not stop:return q
 if not q:return dict(stop=stop,pressure=p)
 # Still give our numbers, so auction homes get a bid limit and under-offer, sold or over-limit homes can be compared later.
 q.update(note=stop,kind='auction' if 'auction' in stop else 'gone' if 'under offer' in stop or 'sold' in stop else 'over');return q
def sure_of(p):return f'<small>{p["conf"]} confidence'+('' if p['walk'] else ' · no walk-away price')+'</small>'
def line(A,r):
 p=of(A,r)
 if not p:return ''
 tag='' if p['pressure']['level']=='Low' else f' <span class="press {"high" if p["pressure"]["level"]=="High" else "some"}">{p["pressure"]["level"]} seller pressure</span>'
 if p.get('stop'):return f'<p class="offer none"><b>No offer suggested.</b> {E(p["stop"])}</p>'
 k=p.get('kind')
 if k=='auction':return f'<p class="offer">Auction: bid up to about <b>{M(p["target"])}</b>'+(f', stop above <b>{M(p["walk"])}</b>' if p['walk'] else '')+f'{tag}{sure_of(p)}</p>'
 if k=='gone':return f'<p class="offer none">Under offer. We would have aimed for <b>{M(p["target"])}</b>{sure_of(p)}</p>'
 if k=='over':return f'<p class="offer">Guide is above your limit. Offer <b>{M(p["first"])}</b>, aim for <b>{M(p["target"])}</b>{tag}{sure_of(p)}</p>'
 if p['far']:return f'<p class="offer">Asking looks too high. Walk away above <b>{M(p["walk"])}</b>{tag}{sure_of(p)}</p>'
 return f'<p class="offer">Offer <b>{M(p["first"])}</b>, aim for <b>{M(p["target"])}</b>{" once the warning is cleared" if p["hold"] else ""}{tag}{sure_of(p)}</p>'
def panel(A,r,token=''):
 p=of(A,r);b='<section class="panel" id="negotiate"><h2>Why these numbers and how to negotiate</h2>'
 if not p:return b+'<p>No asking price is shown, so there is nothing to negotiate from yet. Ask the agent for a price guide.</p></section>'
 if p.get('stop'):return b+f'<p class="lead"><strong>No offer suggested.</strong> {E(p["stop"])}</p>'+SP.panel(p['pressure'])+(EV.auction_form(r,token) if token else '')+'</section>'
 off=p['ask']-p['target'];k=p.get('kind')
 if k:b+='<p class="note"><strong>'+E(p['note'])+'</strong> '+{'auction':'Our numbers below are a bid limit: the most this home looks worth to you. You can also offer before the auction.','gone':'These are the numbers we would have given, kept so you can compare them with the sale price.','over':'These numbers are capped at your limit, so the seller would need to come down.'}[k]+'</p>'
 if p['far']:b+=f'<p class="lead">The asking price is well above what the sales support. Wait for a price cut, or offer no more than <strong>{M(p["walk"])}</strong>.</p>'
 else:b+=f'<p class="lead">Aim to pay about <strong>{M(p["target"])}</strong>, which is <strong>{M(off)} ({p["room"]:.0f}%) below</strong> '+('the top of the asking range, ' if r.get('lo') and r.get('hi') and r['lo']!=r['hi'] else 'the asking price of ')+f'{M(p["ask"])}.</p>'
 b+='<div class="offers">'+''.join(f'<div class="{c}"><span>{n}</span><strong>{M(v)}</strong><small>{100*(1-v/p["ask"]):.0f}% below asking</small></div>' for n,v,c in((('Opening bid' if k=='auction' else 'First offer'),p['first'],''),('Aim for',p['target'],'aim'),(('Stop bidding above' if k=='auction' else 'Walk away above'),p['walk'],'')) if v)+('' if p['walk'] else '<div><span>Walk away above</span><strong>Not known</strong><small>'+('Sales do not match' if p['wide'] else 'Too few close sales')+'</small></div>')+'</div>'
 if p['hold']:b+='<p class="note"><strong>Do not offer yet.</strong> This home has an unresolved '+E(HZ.say(p['hold']))+'. Details are under <a href="#contract">What the contract says</a> or at the top of this page. Clear it with your solicitor and an insurer first, then use it to ask for more off.</p>'
 nc_lv,nc_msg='none',''
 try:
  import noise_corridor as NC
  nc_lv=NC.level_of(NC.of(r.get('_key')));nc_msg=NC.caution(r)
 except Exception:pass
 if nc_lv=='bad' and nc_msg:b+=f'<p class="note"><strong>Noise hazard:</strong> {E(nc_msg)}. Our offer numbers do not auto-deduct for adjacent rail or highway noise — inspect at peak/evening time, check double glazing, and use this nuisance to negotiate lower or lower your walk-away limit.</p>'
 elif nc_lv=='ok' and nc_msg:b+=f'<p class="note"><strong>Noise caution:</strong> {E(nc_msg)}. Listen for train or traffic noise during inspection and factor it into your offer.</p>'
 b+=f'<p><strong>Confidence: {p["conf"]}.</strong> {"The walk-away price is based on "+p["basis"] if p["walk"] else "We have no walk-away price, because "+("the asking price is too far from what similar homes sold for" if p["wide"] else "there are not enough close sales to judge the value")+". The offer is only the usual discount from the asking price. Get sale prices for similar homes before you offer"}.</p><h3>Why these numbers</h3><ul>'+''.join(f'<li>{E(w)}</li>' for w in p['why'])
 if 387000<=p['target']<p['ask']<=1290000:
  s=duty(int(p['ask']))['conditional_first_home_aud']-duty(int(p['target']))['conditional_first_home_aud']
  if s>=1000:b+=f'<li>Paying {M(p["target"])} would also cut your stamp duty by about {M(round(s,-2))}, if you qualify for the first-home discount.</li>'
 if nc_lv in ('bad','ok') and nc_msg:b+=f'<li>Noise corridor: {E(nc_msg)} — not auto-deducted from the guide-based figures above; factor this nuisance into your bid and walk-away limit.</li>'
 q=D['pairs'];m=D['market'];b+='</ul>'+SP.panel(p['pressure'])+(EV.auction_form(r,token) if token else '')
 return b+f'<p class="muted">We only have {q["n"]} past sales where we know both the asking price and the sold price ({q["period"]}). They sold a middle {-q["median_pct"]}% below the top of the guide. {q["at_or_below_4"]} sold at least 4% below, {q["at_or_below_7"]} sold at least 7% below, and {q["above_guide"]} sold above it. Sellers can refuse, and other buyers can push the price up. Market figures: <a href="{E(m["url"])}" rel="noreferrer" target="_blank">{E(m["source"])}</a> and <a href="{E(D["auctions"]["url"])}" rel="noreferrer" target="_blank">auction results</a>. This is an estimate, not advice.</p></section>'
