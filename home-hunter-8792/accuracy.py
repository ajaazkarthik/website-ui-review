"""How close our numbers came to real sale prices. Read only on the framework database and the NSW sales register;
writes accuracy.json in this folder (a cache, rebuilt when the sales or the code change).
Sales come from the framework table monitor_liquidity_sale_evidence (REA sold prices saved by the search's sold
step and earlier audits). For each sale we use two kinds of number, never anything known after the sale:
 saved   - the last numbers the site saved for the home (table estimates) on a day before the sale
 rebuilt - today's value model and offer rules run as if on the sale date: only register sales before that day,
           and none within 120 days of the sale itself (the register may already hold this same sale)
The asking price is the last price REA showed before the sale date (table observations), else the saved guide.
Error = our number minus the sale price, as % of the sale price. Positive means we were too high.
Run directly to rebuild:  python3 accuracy.py [--print]"""
import datetime as dt, json, math, os, re, sqlite3, statistics as stat, sys
from contextlib import closing
from pathlib import Path
HERE=Path(__file__).parent
CACHE=HERE/'accuracy.json'
D=lambda s:dt.date.fromisoformat(str(s)[:10])
SAME_SALE_DAYS=120
def sales(db):
 """One row per priced sale: {k, address, kind, listing_id, date, price, guide_lo, guide_hi}."""
 from listing_facts import address_key
 out={}
 with closing(sqlite3.connect(f'file:{db}?mode=ro',uri=True,timeout=10)) as c:
  for p, in c.execute('select payload from monitor_liquidity_sale_evidence order by sold_date'):
   z=json.loads(p)
   if not z.get('price') or not z.get('address') or not z.get('sold_date'):continue
   k=address_key(z['address']);d=D(z['sold_date'])
   out[k,d]=dict(k=k,address=z['address'],kind=z.get('kind') or '',listing_id=str(z.get('listing_id') or ''),date=d,price=int(z['price']),
    guide_lo=z.get('guide_low'),guide_hi=z.get('guide_high'))
 return sorted(out.values(),key=lambda s:(s['date'],s['address']))
def asking(c,s):
 """(lo, hi, first seen, net cut %, where from) using only REA prices seen before the sale day."""
 rows=c.execute('select seen_at,price_low,price_high from observations where listing_id=? and seen_at<? order by seen_at',(s['listing_id'],s['date'].isoformat())).fetchall() if s['listing_id'] else []
 first=rows[0][0] if rows else None;pr=[(lo,hi) for _,lo,hi in rows if lo]
 if pr:
  lo,hi=pr[-1];cut=max(0,100*(1-lo/pr[0][0]))
  return lo,hi or lo,first,cut,'REA price before the sale'
 if s['guide_lo']:return s['guide_lo'],s['guide_hi'] or s['guide_lo'],first,0,'saved price guide'
 return None,None,first,0,None
def layout(c,s):
 r=c.execute('select beds,baths,cars,property_type from listings where listing_id=?',(s['listing_id'],)).fetchone() if s['listing_id'] else None
 if r and r[0] and r[1] and 1<=r[0]<=7 and 1<=r[1]<=5:return (int(r[0]),int(r[1]),int(r[2] or 0)),(r[3] or '')
 return None,(r[3] if r else '') or ''
def saved(fb,k,day):
 """Last row the site saved for this home on a day before the sale, or None."""
 if not fb or not Path(fb).exists():return None
 with closing(sqlite3.connect(f'file:{fb}?mode=ro',uri=True,timeout=10)) as c:
  c.row_factory=sqlite3.Row
  try:r=c.execute("select * from estimates where property_key=? and saved_on<? and date(saved_on)=saved_on and grp not in ('Under offer','Sold') order by saved_on desc limit 1",(k,day.isoformat())).fetchone()
  except sqlite3.Error:return None
 return dict(r) if r else None
def listing_history(c,k,before):
 """Dated listing events (Listed, Relisted, Drop, Rise, Withdrawn) for one home from the dated DropBee page timelines in
 monitor_home_frozen_history, keeping only events dated before the sale. Returns (events, counts, origin price), origin
 being the price at the last listing or relisting, as home_evidence.timeline does. Added 16 Dec 2026 (offer calibration)."""
 try:row=c.execute('select payload from monitor_home_frozen_history where dwelling_key=?',(k,)).fetchone()
 except sqlite3.Error:return [],{},None
 if not row:return [],{},None
 ev=[];n={};origin=None
 for e in sorted(json.loads(row[0]).get('price_history') or [],key=lambda z:z.get('date') or ''):
  d=e.get('date');t=(e.get('event') or '').lower()
  if not d or d>=before.isoformat() or t not in('listed','relisted','drop','rise','withdrawn'):continue
  ev.append((d,t));n[t]=n.get(t,0)+1
  if t in('listed','relisted'):origin=e.get('price')
  elif t=='withdrawn':origin=None
 return ev,n,origin
def rebuild(root,rows):
 """Value and offer for each sale as of its sale date. Adds keys v (value dict or None), why (reason when None), offer."""
 import fair_value as FV, negotiate as N, seller as SP, market_regime as MR
 from twice_weekly import sales as T
 today=max(s['date'] for s in rows)+dt.timedelta(days=1)
 L=FV.load_layouts(root,T.split_address);m=FV.Model(root,today,L);fits={}
 db=root/'data/search_twice_weekly/listing_history.sqlite'
 with closing(sqlite3.connect(f'file:{db}?mode=ro',uri=True,timeout=10)) as c:
  for s in rows:
   s['ask_lo'],s['ask_hi'],s['first_seen'],s['cut'],s['ask_src']=asking(c,s)
   s['lay'],s['ptype']=layout(c,s)
   s['was']=SP.provider_was(c,s['date']).get(s['k'])  # another site's earlier price, only if seen before the sale
   s['hist']=listing_history(c,s['k'],s['date'])  # dated listing events that happened before the sale
 for s in rows:
  s['v']=None;s['offer']=None;s['why']=None
  p=T.split_address(s['address'])
  if not p:s['why']='street number is a range, which the value model cannot read' if re.search(r'\d+-\d+',s['address']) else 'address could not be read';continue
  k=FV.key(p[0],p[1],*p[2],p[3]);at=s['date']
  cut=at-dt.timedelta(days=at.weekday())  # index and size effects refitted each week, from sales before that Monday
  if cut not in fits:
   I=m.index(cut)
   if at>=dt.date(2026,12,1):I=FV.bring_forward(I)  # the Sep-Nov published price change was out by early December
   fits[cut]=(I,m.coefs(I,cut))
  I,C=fits[cut]
  whole=m.by.get(k,[]);m.by[k]=[z for z in whole if abs((z['d']-at).days)>SAME_SALE_DAYS]
  try:
   own=[z for z in m.by[k] if z['d']<at]
   house=s['kind']=='house' or 'house' in s['ptype'].lower()
   x=own[-1]['x'] if own else int(not house or bool(p[0]))
   if x==0 and house and p[0]:s['why']='house with a unit number (skipped by the value model)';continue
   lay=s['lay'] or L.get(k)
   ev=m.evidence(I,C,k,x,None,lay,at);e=FV.combine(ev,FV.WEIGHTS[x])
   if e is None:s['why']='not enough earlier sales nearby';continue
   cf=FV.confidence(x,ev,e);w=FV.SPREAD[cf]
   s['v']=dict(est=round(math.exp(e),-3),low=round(math.exp(e-w),-3),high=round(math.exp(e+w),-3),conf=cf,strata=x,
    ev={n:dict(v=round(math.exp(ev[n]['v']),-3),n=ev[n]['n']) for n in('own','site','area') if n in ev},own_date=own[-1]['d'].isoformat() if own else None)
   if s['ask_lo']:
    ev,cn,origin=s['hist'];cut=s['cut']
    if origin and s['ask_lo']:cut=max(cut or 0,round(100*(origin-s['ask_lo'])/origin,2))
    r=dict(lo=s['ask_lo'],hi=s['ask_hi'],_history=dict(events=ev+([(s['first_seen'],'seen')] if s['first_seen'] else []),net_pct=cut,counts=cn))
    n,least=N.days_listed(r,at);sale=dict(date=own[-1]['d'],price=own[-1]['p']) if own else None
    reg=MR.historical([z for z in rows if z['date']<at and z.get('ask_lo')],at)
    q=N.plan(r,s['v'],at,SP.rate(r,n,least,sale=sale,was=s['was']),regime=reg)
    if q:s['offer']=dict(first=q['first'],aim=q['target'],walk=q['walk'],days=n)
  finally:m.by[k]=whole
 return rows
pct=lambda a,b:100*(a/b-1)
def result(root,fb):
 """Per-sale rows and the summary figures."""
 rows=rebuild(root,sales(root/'data/search_twice_weekly/listing_history.sqlite'))
 out=[]
 for s in rows:
  sv=saved(fb,s['k'],s['date']);v=s['v'];o=s['offer'];ask=[a for a in(s['ask_lo'],s['ask_hi']) if a]
  out.append(dict(k=s['k'],address=s['address'],kind='House' if (v and not v['strata']) or (not v and s['kind']=='house') else 'Townhouse or villa',date=s['date'].isoformat(),price=s['price'],
   ask_lo=s['ask_lo'],ask_hi=s['ask_hi'],ask_src=s['ask_src'],ask_err=round(pct(sum(ask)/len(ask),s['price']),1) if ask else None,
   est=v and v['est'],ev=v and v['ev'],own_date=v and v['own_date'],low=v and v['low'],high=v and v['high'],conf=v and v['conf'],why=s['why'],
   err=round(pct(v['est'],s['price']),1) if v else None,inside=bool(v and v['low']<=s['price']<=v['high']) if v else None,
   first=o and o['first'],aim=o and o['aim'],walk=o and o['walk'],aim_err=round(pct(o['aim'],s['price']),1) if o else None,
   saved_on=sv and sv['saved_on'],saved_fair=sv and sv['fair'],saved_aim=sv and sv['offer_aim'],saved_ai=sv and sv['ai_fit'],
   saved_err=round(pct(sv['fair'],s['price']),1) if sv and sv['fair'] else None))
 return dict(made=dt.datetime.now().isoformat(timespec='seconds'),rows=out,summary=summary(out))
def stats(errs):
 if not errs:return None
 a=[abs(e) for e in errs]
 return dict(n=len(errs),median_abs=round(stat.median(a),1),within5=round(100*sum(x<=5 for x in a)/len(a)),within10=round(100*sum(x<=10 for x in a)/len(a)),
  bias=round(stat.median(errs),1),too_high=sum(e>0 for e in errs),too_low=sum(e<0 for e in errs))
def summary(rows):
 v=[r for r in rows if r['err'] is not None]
 l=[r for r in v if r['ask_err'] is not None]
 s=dict(sales=len(rows),valued=len(v),value=stats([r['err'] for r in v]),listed=stats([r['err'] for r in l]),listed_inside=sum(r['inside'] for r in l),
  months={m:stats([r['err'] for r in v if r['date'][:7]==m]) for m in sorted({r['date'][:7] for r in v})},asking=stats([r['ask_err'] for r in rows if r['ask_err'] is not None]),
  asking_same=stats([r['ask_err'] for r in v if r['ask_err'] is not None]),inside=sum(r['inside'] for r in v),
  by_kind={k:stats([r['err'] for r in v if r['kind']==k]) for k in('House','Townhouse or villa')},
  by_conf={c:dict(stats([r['err'] for r in v if r['conf']==c]) or {},inside=sum(r['inside'] for r in v if r['conf']==c)) for c in('Good','Medium','Low')},
  saved=stats([r['saved_err'] for r in rows if r['saved_err'] is not None]),no_value={})
 for r in rows:
  if r['err'] is None:s['no_value'][r['why'] or 'no value']=s['no_value'].get(r['why'] or 'no value',0)+1
 o=[r for r in rows if r['aim'] is not None]
 if o:s['offer']=dict(n=len(o),median_aim=round(stat.median(r['aim_err'] for r in o),1),
  sold_below_aim=sum(r['price']<=r['aim'] for r in o),sold_below_walk=sum(r['walk'] is not None and r['price']<=r['walk'] for r in o),with_walk=sum(r['walk'] is not None for r in o),
  sold_below_first=sum(r['price']<=r['first'] for r in o))
 return s
def sig(root,fb):
 db=root/'data/search_twice_weekly/listing_history.sqlite'
 with closing(sqlite3.connect(f'file:{db}?mode=ro',uri=True,timeout=10)) as c:
  ev=list(c.execute('select count(*),max(sold_date),total(length(payload)) from monitor_liquidity_sale_evidence').fetchone())
 n=None
 if fb and Path(fb).exists():
  with closing(sqlite3.connect(f'file:{fb}?mode=ro',uri=True,timeout=10)) as c:
   try:n=c.execute('select count(*),max(saved_on) from estimates').fetchone()
   except sqlite3.Error:n=None
 code=[(HERE/f).stat().st_mtime for f in('accuracy.py','fair_value.py','negotiate.py','seller.py','market_regime.py','market_update.json','negotiation.json')]
 return [ev,(root/'data/search_twice_weekly/vg_sales.sqlite').stat().st_mtime,list(n) if n else None,code]
def load():
 try:return json.loads(CACHE.read_text())
 except (OSError,ValueError):return None
def refresh(root,fb,force=False):
 """Rebuild accuracy.json when sales, saved numbers or the code changed. Returns True when rebuilt."""
 s=sig(root,fb);z=load()
 if z and z.get('sig')==s and not force:return False
 v=result(root,fb);v['sig']=s
 t=CACHE.with_suffix('.tmp');t.write_text(json.dumps(v));os.replace(t,CACHE);return True
if __name__=='__main__':
 sys.path.insert(0,str(HERE.parent));sys.path.insert(0,str(HERE))
 import server as A
 t=dt.datetime.now();print('rebuilt' if refresh(A.ROOT,A.FEEDBACK,'--force' in sys.argv) else 'up to date',dt.datetime.now()-t)
 if '--print' in sys.argv:print(json.dumps(load()['summary'],indent=1))
def _m(v):return f'${v:,.0f}' if v else '–'
def _p(v):return '–' if v is None else f'{v:+.0f}%'
def _lean(s):return '–' if not s else 'about right' if abs(s['bias'])<1 else ('too high' if s['bias']>0 else 'too low')+f" (typically {abs(s['bias']):.0f}%)"
def section(A,keys=()):
 """HTML for the /estimates page. Reads accuracy.json only; the keeper thread rebuilds it."""
 from html import escape as E
 z=load()
 h='<section class="panel" id="accuracy"><h2>How close our numbers came · sale-date reconstruction</h2>'
 try:
  import market_regime as MR;h+=MR.banner(MR.current(A))
 except Exception:pass
 if not z or not z['summary'].get('value'):return h+'<p class="muted">The accuracy check has not run yet. It runs within an hour of each search.</p></section>'
 s=z['summary'];v=s['value'];li=s.get('listed') or v;a=s.get('asking_same') or s['asking']
 h+=(f"<p>We reconstructed our value and checked it against <strong>{s['valued']}</strong> of the <strong>{s['sales']}</strong> sale prices the search has saved. "
  f"Half our values were within <strong>{v['median_abs']:.0f}%</strong> of the sale price. {v['within5']} in 100 were within 5% and {v['within10']} in 100 within 10%. "
  f"Our value was above the sale price for {v['too_high']} homes and below it for {v['too_low']}. "
  +(f"For the same homes, the last asking price before the sale was closer: half were within {a['median_abs']:.0f}%." if a else '')+'</p>')
 h+=(f'<div class="stats"><div class="stat"><strong>{v["median_abs"]:.0f}%</strong><span>typical miss (half were closer)</span></div>'
  f'<div class="stat"><strong>{v["within5"]}%</strong><span>within 5% of the sale price</span></div>'
  f'<div class="stat"><strong>{v["within10"]}%</strong><span>within 10%</span></div>'
  f'<div class="stat"><strong>{s["inside"]} of {s["valued"]}</strong><span>sold inside our likely range</span></div></div>')
 g=[('Homes that were in our search (had an asking price)',li),('Houses',s['by_kind'].get('House')),('Townhouses and villas',s['by_kind'].get('Townhouse or villa'))]
 g+=[(f'{c} confidence',s['by_conf'][c] if s['by_conf'][c].get('n') else None) for c in('Good','Medium','Low')]
 h+='<div class="table-scroll"><table><thead><tr><th>Group</th><th>Sales</th><th>Typical miss</th><th>Within 10%</th><th>Our value was</th></tr></thead><tbody>'
 h+=''.join(f"<tr><td>{E(n)}</td><td>{x['n']}</td><td>{x['median_abs']:.0f}%</td><td>{x['within10']}%</td><td>{E(_lean(x))}</td></tr>" for n,x in g if x)+'</tbody></table></div>'
 o=s.get('offer')
 if o:h+=(f"<p><strong>Reconstructed Program aim-to-pay:</strong> for {o['n']} homes with an asking price, the price we would have aimed for was typically {abs(o['median_aim']):.0f}% "
  f"{'below' if o['median_aim']<0 else 'above'} what they sold for. {o['sold_below_aim']} sold at or below our aim, and {o['sold_below_walk']} of the {o['with_walk']} with a walk-away price sold at or below it.</p>")
 nv=s.get('no_value') or {}
 if nv:h+='<p class="muted">No value for '+'; '.join(f'{n} ({E(w)})' for w,n in nv.items())+'.</p>'
 rows=sorted([r for r in z['rows'] if r['err'] is not None],key=lambda r:r['date'],reverse=True)
 h+=f'<details><summary>Every sale we checked ({len(rows)})</summary><div class="table-scroll"><table><thead><tr><th>Home</th><th>Sold</th><th>Asking before the sale</th><th>Our value</th><th>Off by</th><th>In our range?</th><th>First offer</th><th>Aim to pay</th><th>Walk-away</th><th>Separate snapshot before the sale</th></tr></thead><tbody>'
 try:
  import soldhomes as SH;keys=set(keys)|{x['_key'] for x in SH.records(A)}
 except Exception:pass
 for r in rows:
  link=f'<a href="{E(A.propurl(r["k"]))}">{E(r["address"])}</a>' if r['k'] in keys else E(r['address'])
  ask=_m(r['ask_lo'])+((' to '+_m(r['ask_hi'])) if r['ask_hi'] and r['ask_hi']!=r['ask_lo'] else '')
  sv=f"{_m(r['saved_fair'])} on {E(r['saved_on'])} ({_p(r['saved_err'])})" if r['saved_fair'] else '–'
  h+=(f"<tr><td>{link}<small>{E(r['kind'])}</small></td><td>{_m(r['price'])}<small>{E(dt.date.fromisoformat(r['date']).strftime('%-d %b %Y'))}</small></td><td>{ask}</td>"
   f"<td>{_m(r['est'])}<small>{_m(r['low'])} to {_m(r['high'])}, {E(r['conf'])}</small></td><td>{_p(r['err'])}</td><td>{'Yes' if r['inside'] else 'No'}</td><td>{_m(r.get('first'))}</td><td>{_m(r['aim'])}</td><td>{_m(r.get('walk'))}</td><td>{sv}</td></tr>")
 h+='</tbody></table></div></details>'
 return h+(f"<p class=\"muted\">How this works: sale prices are REA sold prices saved by the search. Each value is today’s value model run as if on the sale day, using only NSW register sales from before that day, "
  f"and never a register sale within {SAME_SALE_DAYS} days of the sale itself. The site began saving daily snapshots on 16 December 2026; the separate snapshot column is not used in the retrospective statistics. "
  f"Off by = our value minus the sale price; plus means we were too high. Checked {E(z['made'][:16].replace('T',' '))}. This updates within an hour of each search.</p></section>")
