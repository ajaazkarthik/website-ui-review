"""Buyer-facing suburb analytics; unified current dwellings, no duplicate campaign totals."""
import collections,statistics,datetime,json,math
from contextlib import closing
from urllib.parse import urlencode
import visuals as V
import presentation as P
import suburb_map as MAP
def load(cc):
 with closing(cc.ro()) as c:
  s=cc.state(c);d=cc.decision_map(c,s)
  cards={i:(str(sub or '').strip(),str(t or '').lower()) for i,sub,t in c.execute('select listing_id,suburb,property_type from monitor_search_cards where run_at=?',(s['current_search_run'],))}
  rr=[]
  for k,(g,h,a) in d.items():
   subs={cards[i][0] for i in a['ids'] if i in cards and cards[i][0]};kinds={cards[i][1] for i in a['ids'] if i in cards and cards[i][1]}
   sub=next(iter(subs)) if len(subs)==1 else 'Unverified suburb'
   kind=next(iter(kinds)) if len(kinds)==1 else 'other'
   kind=kind if kind in ('house','townhouse') else 'other'
   rr.append(dict(key=k,address=a['a'],suburb=sub,kind=kind,group=g,active=g!='Under offer',lo=a.get('lo'),hi=a.get('hi'),pct=h.get('net_pct'),initial=h.get('initial'),events=h.get('events',[]),cuts=h.get('counts',{}).get('drop',0),rises=h.get('counts',{}).get('rise',0),current_cuts=h.get('current',0),url=cc.link('/property',a['a'],key=k)))
 return rr,s
def stats(rows):
 n=len(rows);counts=V.net_counts(rows);ds=[r for r in rows if V.direction(r['pct'])=='down'];us=[r for r in rows if V.direction(r['pct'])=='up']
 known=[r['pct'] for r in rows if V.number(r['pct'])]
 return dict(n=n,down=counts['down'],up=counts['up'],flat=counts['flat'],unknown=counts['unknown'],repeat=sum(r['cuts']>=2 for r in rows),median=statistics.median([r['pct'] for r in ds]) if ds else None,median_all=statistics.median(known) if known else None,share=counts['down']/n if n else 0,net_balance=(counts['down']-counts['up'])/n if n else 0,down_rows=ds,up_rows=us)
def grouped(rows):
 groups=collections.defaultdict(list)
 for r in rows:groups[r['suburb']].append(r)
 return {k:stats(v) for k,v in groups.items()}
def stack(cc,s):
 n=max(1,s['n']);x=0;parts=[]
 for key in ('down','up','flat','unknown'):
  w=300*s[key]/n
  if w:parts.append(f'<rect x="{x:.3f}" y="0" width="{w:.3f}" height="12" class="fill-{key}"><title>{key}: {s[key]}</title></rect>')
  x+=w
 return '<svg class="sub-stack" viewBox="0 0 300 12" preserveAspectRatio="none" role="img" aria-label="'+cc.E(str(s['down'])+' decreases, '+str(s['up'])+' increases, '+str(s['flat'])+' no recorded change, '+str(s['unknown'])+' unknown')+'">'+''.join(parts)+'</svg>'
def fmt(p):return '—' if p is None else f'{-p:+.1f}%'
def controls(cc,kind,status,sort,query,minimum,sub):
 return '<form class="filters suburb-filters" action="/suburbs"><label>Suburb<input name="q" value="'+cc.E(query)+'" placeholder="Find Blacktown, St Marys…"></label><label>Property type<select name="type">'+''.join(cc.opt(v,l,kind) for v,l in [('all','All types'),('house','Houses'),('townhouse','Townhouses'),('other','Other / attached')])+'</select></label><label>Availability<select name="status">'+cc.opt('active','Active only',status)+cc.opt('all','Include under offer',status)+'</select></label><label>Minimum sample<select name="min">'+''.join(cc.opt(str(n),str(n)+' homes',str(minimum)) for n in (1,3,5,10))+'</select></label><label>Order<select name="sort">'+''.join(cc.opt(v,l,sort) for v,l in [('count','Most net decreases'),('share','Highest reduction share'),('median','Largest median reduction'),('rise','Most net increases'),('stock','Most homes'),('name','Suburb A–Z')])+'</select></label>'+('<input type="hidden" name="suburb" value="'+cc.E(sub)+'">' if sub else '')+'<button>Apply filters</button></form>'
def weekly(cc,rows,asof):
 # Count recorded events among this cohort, not historic market-wide stock.
 end=datetime.date.fromisoformat(asof[:10]);start=end-datetime.timedelta(days=end.weekday()+7*11)
 weeks=[start+datetime.timedelta(days=7*i) for i in range(12)];bins={d:collections.Counter() for d in weeks}
 for r in rows:
  for e in P.buyer_events(r['events']):
   if e[1] not in ('drop','rise'):continue
   try:d=datetime.date.fromisoformat(str(e[0])[:10])
   except ValueError:continue
   wk=d-datetime.timedelta(days=d.weekday())
   if d<=end and wk in bins:bins[wk][e[1]]+=1
 maxn=max([1]+[v[k] for v in bins.values() for k in ('drop','rise')]);out=['<svg class="weekly-chart" viewBox="0 0 720 218" role="img" aria-label="Weekly recorded reductions and increases in selected cohort">']
 for i in range(3):
  y=22+i*34;out.append(f'<line x1="38" x2="707" y1="{y}" y2="{y}" class="gridline"/>')
 out.append('<line x1="38" x2="707" y1="105" y2="105" class="zero-line"/>')
 for i,d in enumerate(weeks):
  x=46+i*55;v=bins[d];h1=v['drop']/maxn*76;h2=v['rise']/maxn*76
  out.append(f'<rect x="{x}" y="{105-h1:.2f}" width="30" height="{h1:.2f}" rx="3" class="fill-down"><title>{d:%d/%m/%Y}: {v["drop"]} reductions</title></rect><rect x="{x}" y="105" width="30" height="{h2:.2f}" rx="3" class="fill-up"><title>{d:%d/%m/%Y}: {v["rise"]} increases</title></rect>')
  if v['drop']:out.append(f'<text x="{x+15}" y="{100-h1:.2f}" text-anchor="middle" class="svg-small">{v["drop"]}</text>')
  if v['rise']:out.append(f'<text x="{x+15}" y="{119+h2:.2f}" text-anchor="middle" class="svg-small">{v["rise"]}</text>')
  if i%2==0 or i==11:out.append(f'<text x="{x+15}" y="211" text-anchor="middle" class="svg-small">{d:%d/%m}</text>')
 return ''.join(out)+'</svg><p class="chart-caption">Weekly recorded cut and rise events for these same homes, not all historical suburb sales. Latest week may be partial. No event is not proof of complete historic coverage.</p>'
def cards(cc,rows):
 out=['<div class="sub-property-grid">']
 for r in sorted(rows,key=lambda r:(-(r['pct'] if V.number(r['pct']) else -1e9),r['address'])):
  ch=V.change(r['pct']);delta=(r['lo']-r['initial']) if V.number(r['lo']) and V.number(r['initial']) and V.number(r['pct']) else None
  col=V.direction(r['pct'])
  out.append('<article class="property movement-card '+col+'"><div class="row"><span class="tag">'+cc.E(r['kind'].title())+'</span>'+('<span class="cut-badge">'+str(r['cuts'])+'× cuts</span>' if r['cuts']>=2 else '')+'</div><h2>'+r['url']+'</h2><div class="movement-price"><span class="old-guide">'+cc.E(cc.money(r['initial']))+'</span><span>→</span><strong>'+cc.E(cc.money(r['lo']))+'</strong></div><div class="row">'+ch+('<strong class="text-'+col+'">'+('−' if delta<0 else '+' if delta>0 else '')+cc.E(cc.money(abs(delta)))+'</strong>' if delta is not None else '')+'</div>'+V.history(r['events'],small=True)+'<div class="factsline">'+str(r['cuts'])+' cuts · '+str(r['rises'])+' rises · '+cc.E(cc.A.TITLES.get(r['group'],r['group']))+'</div>'+cc.link('/property','Open full property details →',key=r['key'])+'</article>')
 return ''.join(out)+'</div>'
def render(cc,q):
 rows,s=load(cc);kind=cc.get(q,'type','all');status=cc.get(q,'status','active');sort=cc.get(q,'sort','count');query=cc.get(q,'q')[:100];sub=cc.get(q,'suburb')[:100]
 try:minimum=int(cc.get(q,'min','1'))
 except ValueError:minimum=1
 if minimum not in (1,3,5,10):minimum=1
 rr=[r for r in rows if (status=='all' or r['active']) and (kind=='all' or r['kind']==kind)]
 base=dict(type=kind,status=status,min=minimum,sort=sort)
 if sub:
  selected=[r for r in rr if r['suburb']==sub]
  ss=stats(selected);body=cc.title(sub+' · price movements','Selected cohort · latest inventory '+s['current_search_run'])+'<p>'+cc.link('/suburbs','← All suburbs',**base)+'</p>'
  body+='<p>'+cc.link('/listing-map','Individual property movement map →',q=sub,type=kind,status=status)+'</p>'
  body+=controls(cc,kind,status,sort,query,minimum,sub)
  body+='<div class="stats suburb-stats">'+cc.stat(ss['n'],'Tracked dwellings','#homes')+cc.stat(ss['down'],'Net decreases','#homes')+cc.stat(ss['up'],'Net increases','#homes')+cc.stat(fmt(ss['median']),'Median net cut among decreases','#homes')+'</div>'
  body+=MAP.render(cc,list(grouped(rr).items()),base,sub)
  body+='<div class="dashboard-grid">'+cc.panel('Direction',V.donut(selected)+V.legend())+cc.panel('Recorded weekly activity',weekly(cc,selected,s['current_search_run']))+'</div>'
  body+=cc.panel('Houses versus townhouses', ''.join('<div class="sub-type"><strong>'+cc.E(t.title())+'</strong>'+stack(cc,z)+'<span>'+str(z['down'])+' down · '+str(z['up'])+' up · '+str(z['n'])+' total</span></div>' for t in ('house','townhouse','other') if (z:=stats([r for r in selected if r['kind']==t]))['n']))
  body+='<h2 id="homes">Individual properties</h2><p class="muted">Sorted by net lower-guide reduction. Click any home for full evidence and timeline.</p>'+cards(cc,selected)
  body+='<p>'+cc.link('/market','Separate suburb sales / liquidity evidence',q=sub)+'</p>'
 else:
  gs=grouped(rr);ss=stats(rr);display=[(k,v) for k,v in gs.items() if v['n']>=minimum and query.casefold() in k.casefold()]
  sortkey={'count':lambda x:(-x[1]['down'],-x[1]['share'],x[0]),'share':lambda x:(-x[1]['share'],-x[1]['n'],x[0]),'median':lambda x:(-(x[1]['median'] or 0),-x[1]['n'],x[0]),'rise':lambda x:(-x[1]['up'],-x[1]['n'],x[0]),'stock':lambda x:(-x[1]['n'],x[0]),'name':lambda x:x[0]}
  display.sort(key=sortkey.get(sort,sortkey['count']))
  body=cc.title('Suburb price movements','Find negotiating opportunities across your tracked inventory · '+s['current_search_run'])
  body+='<div class="suburb-hero"><div><p class="eyebrow">Buyer intelligence</p><h2>Where are asking prices falling?</h2><p>Compare suburbs by share of homes with cuts, net direction and repeated reductions.</p></div><div class="hero-metric"><strong>'+str(ss['down'])+'</strong><span>net reductions / '+str(ss['n'])+(' active dwellings, excluding under offer' if status=='active' else ' assessed dwellings, including under offer')+'</span></div></div><p class="muted">Net direction compares first and latest recorded lower guides across each matching dwelling’s history, not the seven-day trend.</p>'
  body+='<p>'+cc.link('/listing-map','Individual property movement map →',type=kind,status=status,q=query)+'</p>'
  body+=controls(cc,kind,status,sort,query,minimum,'')
  body+='<div class="stats suburb-stats">'+cc.stat(len(gs),'Suburbs tracked','#suburb-grid')+cc.stat(ss['down'],'Net decreases','#suburb-grid')+cc.stat(ss['up'],'Net increases','#suburb-grid')+cc.stat(fmt(ss['median']),'Median net cut among decreases','#suburb-grid')+'</div>'
  body+=MAP.render(cc,display,base)
  body+='<div class="dashboard-grid">'+cc.panel('Net direction · selected type and availability',V.donut(rr)+V.legend())+cc.panel('Recorded weekly activity',weekly(cc,rr,s['current_search_run']))+'</div>'
  body+='<h2 id="suburb-grid">Suburb comparison</h2><p class="muted">'+str(len(display))+' suburbs match your filters. Green/red bars show the share of tracked homes, not suburb sale-price growth. Small samples can exaggerate percentages.</p><div class="suburb-grid">'
  for name,z in display:
   href='/suburbs?'+urlencode(dict(base,suburb=name))
   colour='down' if z['net_balance']>0 else 'up' if z['net_balance']<0 else 'flat'
   body+='<a class="suburb-tile '+colour+'" href="'+cc.E(href)+'"><div class="row"><h3>'+cc.E(name)+'</h3><span class="tag">'+str(z['n'])+' homes</span></div><div class="suburb-kpi"><strong class="text-down">'+f'{z["share"]:.0%}'+'</strong><span>net lower</span><strong class="text-'+('down' if z['median'] else 'flat')+'">'+fmt(z['median'])+'</strong><span>median cut</span></div>'+stack(cc,z)+'<div class="tile-counts"><span class="text-down">↓ '+str(z['down'])+'</span><span class="text-up">↑ '+str(z['up'])+'</span><span class="muted">↔ '+str(z['flat'])+'</span><span class="muted">? '+str(z['unknown'])+'</span></div><div class="tile-foot">'+str(z['repeat'])+' with 2+ cuts <span>Explore →</span></div></a>'
  body+='</div>'
 body+='<p class="muted">One record per assessed dwelling, current filtered inventory; source history combines the frozen historical import with subsequent REA evidence without adding overlapping event counts. Net movement compares the canonical baseline and latest lower guide. No recorded change can include a single observation; it is not proof of stable prices. Asking prices are not sold prices or market valuations.</p>'
 return cc.A.page('Suburb price movements',body)
