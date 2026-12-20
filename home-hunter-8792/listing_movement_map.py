"""Read-only individual dwelling map using canonical unified asking-price histories."""
import collections,gzip,json,math
from contextlib import closing
from urllib.parse import urlencode
from listing_facts import address_key
import suburb_map as M
import visuals as V

# Fixed thresholds permit comparisons across filters and refreshes.
GREENS=('#90cfaa','#4caf78','#21864e','#07552d')
REDS=('#f4a6a9','#e46b70','#bd3039','#7f1424')
def colour(p):
 if not V.number(p):return '#b8c2ca'
 if p==0:return '#86959e'
 band=sum(abs(p)>=t for t in (5,10,20))
 return (GREENS if p>0 else REDS)[band]
def coords(x):
 try:
  lon,lat=map(float,x)
  return (lon,lat) if math.isfinite(lon) and math.isfinite(lat) and 140<lon<154 and -38<lat<-27 else None
 except (ValueError,TypeError):return None
def point(d,recovered,scope,k,address):
 # Equivalent to canonical address point selection, without opening a writable DB.
 ps=collections.defaultdict(set)
 for n in d.get('notes',[]):
  p=n.get('summary')
  if n.get('check')!='parcel' or not isinstance(p,dict) or not str(p.get('verification','')).startswith('ADDRESS_POINT_MATCHED'):continue
  if p.get('address') and address_key(p['address'])!=k:continue
  xy=coords((p.get('lon'),p.get('lat')))
  if xy:ps[xy].add(str(p.get('official_address') or ''))
 if len(ps)==1:
  xy,labels=next(iter(ps.items()))
  return xy,'exact' if any(address_key(x)==k for x in labels) else 'site'
 r=recovered.get(k,{})
 if (xy:=coords(r.get('xy'))):return xy,'exact'
 z=scope.get(k,{})
 if z.get('address')==address and z.get('status') in ('EXACT_ADDRESS_POINT','DEVELOPMENT_OR_STREET_NUMBER_MATCH'):
  if (xy:=coords((z.get('point') or {}).get('xy'))):return xy,'exact' if z['status']=='EXACT_ADDRESS_POINT' else 'site'
 return None,'unmapped'
def load(cc):
 with closing(cc.ro()) as c:
  s=cc.state(c);d=cc.decision_map(c,s)
  raw=c.execute('select json_gzip from monitor_documents join monitor_reviews on digest=document_digest where review_id=?',(s['inventory_review_id'],)).fetchone()
  dossiers=json.loads(gzip.decompress(raw[0]))['dossiers']
  cards={str(i):(str(sub or ''),str(t or '').lower()) for i,sub,t in c.execute('select listing_id,suburb,property_type from monitor_search_cards where run_at=?',(s['current_search_run'],))}
  def cache(table,where=''):
   if not c.execute('select 1 from sqlite_master where name=?',(table,)).fetchone():return {}
   return {k:json.loads(v) for k,v in c.execute('select dwelling_key,payload from '+table+where)}
  recovered=cache('monitor_site_address_evidence'," where status='EXACT_MATCH'")
  scoped=cache('monitor_address_scope_recovery')
  rr=[]
  for k,(g,h,a) in d.items():
   co=h.get('counts',{})
   other=sum(co.get(z,0) for z in ('mixed','withdrawn','relisted','withheld'))
   if not (co.get('drop',0) or co.get('rise',0) or other):continue
   xy,quality=point(dossiers.get(k,{}),recovered,scoped,k,a['a'])
   ss={cards[str(i)][0] for i in a['ids'] if str(i) in cards and cards[str(i)][0]}
   tt={cards[str(i)][1] for i in a['ids'] if str(i) in cards and cards[str(i)][1]}
   rr.append(dict(key=k,address=a['a'],suburb=next(iter(ss)) if len(ss)==1 else 'Unverified suburb',kind=next(iter(tt)) if len(tt)==1 else 'other',group=g,rank=a.get('scorerank') if g in ('House','Townhouse') else None,active=g!='Under offer',pct=h.get('net_pct'),initial=h.get('initial'),lo=a.get('lo'),hi=a.get('hi'),cuts=co.get('drop',0),rises=co.get('rise',0),other=other,xy=xy,quality=quality,events=h.get('events',[])))
 return rr,s
def filtered(cc,rows,q):
 status=cc.get(q,'status','all');kind=cc.get(q,'type','all');move=cc.get(q,'move','all');query=cc.get(q,'q','')[:120].casefold();loc=cc.get(q,'location','all');minimum=cc.get(q,'min','0')
 try:minimum=max(0,min(100,float(minimum)))
 except ValueError:minimum=0
 if not math.isfinite(minimum):minimum=0
 return [r for r in rows if (status!='active' or r['active']) and (kind=='all' or r['kind']==kind) and (move=='all' or V.direction(r['pct'])==move) and (not query or query in (r['address']+' '+r['suburb']).casefold()) and (loc=='all' or r['quality']==loc) and (minimum==0 or V.number(r['pct']) and abs(r['pct'])>=minimum)]
def render(cc,q):
 rows,s=load(cc);rr=filtered(cc,rows,q);rr.sort(key=lambda r:(-(r['pct'] if V.number(r['pct']) else -1e9),r['address']))
 valid=[r for r in rr if r['xy']];missing=[r for r in rr if not r['xy']]
 counts=V.net_counts(rr)
 body=cc.title('Individual property price-movement map','One marker per assessed dwelling with recorded movement · '+s['current_search_run'])
 body+='<p class="muted">'+('Active assessed dwellings only, excluding under offer.' if cc.get(q,'status','all')=='active' else 'Assessed dwellings with a recorded movement, including under offer.')+' Net direction compares first and latest recorded lower guides; this is not a seven-day sample or a listing-campaign count.</p>'
 body+='<div class="stats">'+cc.stat(len(rr),'Movement records','#listing-map')+cc.stat(len(valid),'Mapped locations','#listing-map')+cc.stat(counts['down'],'Net price decreases','#listing-map')+cc.stat(counts['up'],'Net price increases','#listing-map')+'</div>'
 body+='<form action="/listing-map" class="filters listing-map-filters"><label>Address or suburb<input name="q" value="'+cc.E(cc.get(q,'q',''))+'"></label>'
 for name,label,default,options in [('move','Net direction','all',[('all','All recorded movements'),('down','Reductions only'),('up','Increases only'),('flat','No net change'),('unknown','Unknown')]),('type','Property type','all',[('all','All types'),('house','House'),('townhouse','Townhouse')]),('status','Availability','all',[('all','Include under offer'),('active','Active only')]),('location','Location confidence','all',[('all','All locations'),('exact','Exact address points'),('site','Site / development only'),('unmapped','Unmapped only')]),('min','Minimum absolute change','0',[(str(x),str(x)+'%') for x in (0,5,10,20)])]:
  body+='<label>'+label+'<select name="'+name+'">'+''.join(cc.opt(v,l,cc.get(q,name,default)) for v,l in options)+'</select></label>'
 body+='<button>Apply filters</button></form>'
 import homes_map as HM
 ps=[]
 for r in valid:
  p=r['pct'];delta=r['lo']-r['initial'] if V.number(r['lo']) and V.number(r['initial']) and V.number(p) else None
  band=sum(abs(p)>=t for t in (5,10,20)) if V.number(p) and p else 0
  ps.append(dict(y=round(r['xy'][1],6),x=round(r['xy'][0],6),c=('g' if p>0 else 'r')+str(band) if V.number(p) and p else 'none',r=6+min(6,math.sqrt(abs(delta or 0)/10000)),t=r['address'],s=(f'{-p:+.1f}%' if V.number(p) else 'Unknown change')+' · '+cc.money(r['initial'])+' to '+cc.guide(r['lo'],r['hi']),l=[f"{r['cuts']} cuts, {r['rises']} rises"],u='/property?'+urlencode({'key':r['key']}),g=HM.gmaps(r['address']),q=r['quality']))
 body+='<section class="panel mapwrap" id="listing-map"><div class="row"><h2>Where are the biggest price reductions?</h2><span class="map-coverage">'+str(len(valid))+' mapped · '+str(len(missing))+' unmapped</span></div>'+HM.widget(ps,'Property price movement map','big')+'<div class="legend listing-colours">'
 for palette,label in ((GREENS,'Reduction'),(REDS,'Increase')):
  body+='<div><strong>'+label+'</strong><svg viewBox="0 0 160 16" width="160" height="16" aria-hidden="true">'+''.join(f'<rect x="{i*40}" y="0" width="40" height="16" fill="{col}"/>' for i,col in enumerate(palette))+'</svg><span> &lt;5% · 5–&lt;10% · 10–&lt;20% · ≥20%</span></div>'
 body+='</div><p class="chart-caption">Grey = unchanged net or unknown. Darker = larger percentage change; pin size reflects absolute lower-guide dollar movement. Tap a pin for details.</p></section>'
 body+=cc.panel('All matching properties · largest net reduction first',cc.table(['Property','Original → current guide','Net change','Events','Location'],[[cc.link('/property',r['address'],key=r['key']),cc.E(cc.money(r['initial'])+' → '+cc.guide(r['lo'],r['hi'])),V.change(r['pct']),cc.E(f"{r['cuts']} cuts / {r['rises']} rises / {r['other']} other"),cc.E({'exact':'Exact address point','site':'Site-level only','unmapped':'Not mapped'}[r['quality']])] for r in rr]))
 if missing:body+=cc.panel('Unmapped — retained for review',''.join('<p>'+cc.link('/property',r['address'],key=r['key'])+' · '+V.change(r['pct'])+'</p>' for r in missing)+'<p>No reliable address or development point. No invented coordinates.</p>')
 return cc.A.page('Individual price movement map',body)
