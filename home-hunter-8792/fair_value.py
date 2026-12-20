"""Fair-value estimates from NSW registered sales. Read only; writes fair_value.json in this folder when run directly.
Three kinds of evidence, each moved to today's prices with a repeat-sales index (same home sold twice):
 own   - this home's own last sale
 site  - sales in the same complex (townhouses) or same street (houses)
 area  - suburb sales of the same kind
Comparable sales are adjusted for recorded land, bedrooms, bathrooms and parking where both sides are known.
Weights and confidence come from a test on past sales of homes with known layouts, using only earlier sales."""
import collections,datetime as dt,json,math,re,sqlite3,statistics as stat
import hazard as HZ
from pathlib import Path
import numpy as np
HERE=Path(__file__).parent
D=lambda s:dt.date.fromisoformat(s[:10])
def q_of(d):return d.year*4+(d.month-1)//3
def key(u,h,b,t,s):return (u or '',h or '',b or '',t or '',s or '')
class Model:
 def __init__(m,root,today,layouts,reported=()):
  m.today=today;m.lay=layouts;v=sqlite3.connect(f"file:{root/'data/search_twice_weekly/vg_sales.sqlite'}?mode=ro",uri=True)
  m.S=[];seen=set()
  for s,u,h,b,t,c,p,a,x,l in v.execute("select suburb,unit,house,street_base,street_type,contract,price,area,strata,legal from sales where purpose='Residence' and price between 250000 and 4000000 and contract>='2019' and house!=''"):
   k=key(u,h,b,t,s)
   if (k,c,p) in seen:continue
   seen.add((k,c,p));d=D(c)
   if d>today:continue
   m.S.append(dict(k=k,d=d,p=p,a=a if a and a>0 else None,x=int(x or 0),plan=(l or '').split('/')[-1] if 'SP' in (l or '') else None))
  v.close();m.add_reported(reported);m.by=collections.defaultdict(list);m.sub=collections.defaultdict(list);m.st=collections.defaultdict(list);m.pl=collections.defaultdict(list)
  for z in m.S:
   m.by[z['k']].append(z);m.sub[z['k'][4],z['x']].append(z);m.st[z['k'][4],z['k'][2],z['x']].append(z)
   if z['plan']:m.pl[z['plan']].append(z)
  for g in(m.by,m.sub,m.st,m.pl):
   for l in g.values():l.sort(key=lambda z:z['d'])
 def add_reported(m,reported):
  """Owner's choice, 17 Dec 2026 ("Count them"): sales reported by REA, Domain or his own auction notes count as comparable
  sales until the NSW register lists them. A reported sale is dropped once the register holds a sale of the same home within
  120 days, so no sale counts twice. Reported sales never feed the price index or the layout adjustments, and never stand in
  as a home's own last sale. reported = [(key, date, price, area or None, strata 0/1 or None, label)]."""
  reg=collections.defaultdict(list);plans=collections.defaultdict(collections.Counter)
  for z in m.S:
   reg[z['k']].append(z['d'])
   if z['plan']:plans[z['k'][4],z['k'][2],z['k'][3],z['k'][1] if z['k'][0] else ''][z['plan']]+=1;plans[z['k'][4],z['k'][2],z['k'][3],'*'][z['plan']]+=1
  m.reported=[]
  for k,d,p,a,x,label in reported:
   if not d or d>m.today or not 250000<=p<=4000000 or any(abs((d-e).days)<=120 for e in reg.get(k,[])):continue
   if x is None:x=int(bool(k[0]))
   plan=None
   if x:
    c=plans.get((k[4],k[2],k[3],k[1] if k[0] else ''))
    if not c:
     c=plans.get((k[4],k[2],k[3],'*'))   # townhouses with their own street numbers: use the street's plan when nearly all its strata sales share one
     c=c if c and c.most_common(1)[0][1]>=.8*sum(c.values()) else None
    plan=c.most_common(1)[0][0] if c else None
   z=dict(k=k,d=d,p=p,a=a,x=x,plan=plan,rep=label);m.S.append(z);m.reported.append(z)
 def index(m,upto):
  """Quarterly log price index per title type from homes sold twice before `upto`, ignoring extreme changes."""
  out={}
  for x in(0,1):
   P=[]
   for l in m.by.values():
    l=[z for z in l if z['x']==x and z['d']<upto and not z.get('rep')]
    if x and not any((z['a'] or 0)>=150 for z in l) and m.lay.get(l[0]['k'] if l else None,(0,))[0]<3:continue
    for a,b in zip(l,l[1:]):
     y=(b['d']-a['d']).days/365.25;g=math.log(b['p']/a['p'])
     if y>=.5 and abs(g)<=.12+.11*y:P.append((q_of(a['d']),q_of(b['d']),g))
   q0=q_of(dt.date(2019,1,1));q1=q_of(upto)
   # The newest sales are still being registered. Stop the index at the last quarter with enough sales, then hold it level.
   cnt=collections.Counter(q_of(z['d']) for z in m.S if z['x']==x and z['d']<upto and not z.get('rep'));typical=stat.median(cnt.values())
   while q1>q0+4 and cnt[q1]<.3*typical:q1-=1
   P=[p for p in P if p[1]<=q1];n=q1-q0+1
   M=np.zeros((len(P)+n-2,n));Y=np.zeros(len(P)+n-2)
   for i,(a,b,g) in enumerate(P):M[i,a-q0]-=1;M[i,b-q0]+=1;Y[i]=g
   for i in range(n-2):M[len(P)+i,i:i+3]=np.array([1,-2,1])*4
   w=np.linalg.lstsq(M[:,1:],Y,rcond=None)[0];out[x]=(q0,np.r_[0,w],len(P))
  return out
 def move(m,I,x,d,to):
  q0,w,_=I[x];i=lambda e:w[max(0,min(len(w)-1,q_of(e)-q0))];return i(to)-i(d)
 def coefs(m,I,upto):
  """Effect of beds, baths, parking and land on log price, inside a suburb."""
  out={}
  for x in(0,1):
   R=collections.defaultdict(list)
   for k,y in m.lay.items():
    for z in [s for s in m.by.get(k,[]) if not s.get('rep')][-1:]:
     if z['x']==x and z['d']<upto and (z['a'] or x):R[k[4]].append([y[0],y[1],y[2],math.log(z['a']) if z['a'] and not x else 0,math.log(z['p'])+m.move(I,x,z['d'],upto)])
   A=[np.array(r,float)-np.median(np.array(r,float),axis=0) for r in R.values() if len(r)>=3]
   if not A:out[x]=np.zeros(4);continue
   A=np.vstack(A);A=A[abs(A[:,4])<.5];out[x]=np.linalg.solve(A[:,:4].T@A[:,:4]+np.diag([8,8,8,1]),A[:,:4].T@A[:,4])
   out[x]=np.clip(out[x],0,[.12,.1,.06,.4])
  return out
 def adjust(m,C,x,sub,cmpk,a1,a2):
  b=m.lay.get(cmpk);v=0
  if sub and b:v+=sum(c*max(-2,min(2,i-j)) for c,i,j in zip(C[x][:3],sub,b))
  if not x and a1 and a2:v+=C[x][3]*max(-.7,min(.7,math.log(a1/a2)))
  return v
 def evidence(m,I,C,k,x,area,lay,at,plan=None):
  ev={};own=[z for z in m.by.get(k,[]) if z['d']<at and not z.get('rep')]
  plan=plan or next((z['plan'] for z in own if z['plan']),None);area=area or next((z['a'] for z in reversed(own) if z['a']),None)
  if own:
   z=own[-1];ev['own']=dict(v=math.log(z['p'])+m.move(I,x,z['d'],at),n=1,rows=[(z,math.log(z['p'])+m.move(I,x,z['d'],at))],age=(at-z['d']).days/365.25)
  def pick(rows,years):
   o=[]
   for z in rows:
    if z['k']==k or not 0<(at-z['d']).days<=365*years or z['x']!=x:continue
    if not x and area and z['a'] and not .6<=z['a']/area<=1.67:continue
    b=m.lay.get(z['k']);known=bool(lay and b)
    if known and abs(b[0]-lay[0])>1:continue
    w=(1.0 if known else .45)*(1.25 if known and b[0]==lay[0] else 1)*math.exp(-(at-z['d']).days/540)
    if area and z['a']:w*=math.exp(-2*abs(math.log(z['a']/area)))
    o.append((z,math.log(z['p'])+m.move(I,x,z['d'],at)+m.adjust(C,x,lay,z['k'],area,z['a']),w))
   last={}
   for t in o:last[t[0]['k']]=t
   return list(last.values())
  def mid(o):
   o=sorted(o,key=lambda t:t[1]);W=sum(t[2] for t in o);c=0
   for t in o:
    c+=t[2]
    if c>=W/2:return t[1]
  if x and plan:
   q=[math.log(z['p'])+m.move(I,x,z['d'],at) for z in m.pl.get(plan,[]) if 0<(at-z['d']).days<=1095];c=stat.median(q) if q else 0
   even=bool(q) and stat.median(abs(v-c) for v in q)<.1
   # A complex can mix small units and townhouses. Without a layout, use a sale only if its size matches or the whole complex sells at similar prices.
   pool=[z for z in m.pl.get(plan,[]) if z['k'] in m.lay or even or (area and z['a'] and .7<=z['a']/area<=1.43)]
  else:pool=[]
  s=pick(pool if x and plan else [z for z in m.st[k[4],k[2],x] if not x and (z['k'][3]==k[3] or not z['k'][3])],3)
  if len(s)>=(2 if x else 3):ev['site']=dict(v=mid(s),n=len(s),known=sum(t[0]['k'] in m.lay for t in s),rows=[t[:2] for t in sorted(s,key=lambda t:-t[2])])
  elif s:ev['few']=dict(rows=[t[:2] for t in s])
  r=pick(m.sub[k[4],x],1.5)
  if x:r=[t for t in r if m.lay.get(t[0]['k'])]   # strata sales mix units and townhouses, so only known layouts are compared
  if len(r)>=(4 if x else 8):ev['area']=dict(v=mid(r),n=len(r),known=sum(t[0]['k'] in m.lay for t in r),rows=[t[:2] for t in sorted(r,key=lambda t:-t[2])][:12])
  return ev
def combine(ev,W):
 u={n:W[n] for n in('own','site','area') if n in ev}
 if not u:return None
 t=sum(u.values());return sum(ev[n]['v']*w for n,w in u.items())/t
def backtest(m,W=None,start=dt.date(2025,1,1)):
 """Predict each home's latest sale using only earlier sales. Index and adjustments are refitted each half-year."""
 res=[];cuts=[start+dt.timedelta(days=182*i) for i in range(5)];cuts=[c for c in cuts if c<m.today]
 for i,c in enumerate(cuts):
  I=m.index(c);C=m.coefs(I,c);end=cuts[i+1] if i+1<len(cuts) else m.today
  for k,lay in m.lay.items():
   l=[z for z in m.by.get(k,[]) if c<=z['d']<end and not z.get('rep')]
   if not l:continue
   z=l[-1];e=m.evidence(I,C,k,z['x'],z['a'],lay,z['d'],z['plan'])
   if e:res.append((k,z,e,math.log(z['p'])))
 return res
def load_layouts(root,split):
 m=sqlite3.connect(f"file:{root/'data/search_twice_weekly/listing_history.sqlite'}?mode=ro",uri=True);L={}
 def put(a,b,ba,c):
  try:p=split(a)
  except Exception:p=None
  if p and b and ba and 1<=b<=7 and 1<=ba<=5:L[key(p[0],p[1],*p[2],p[3])]=(int(b),int(ba),int(c or 0))
 for a,b,ba,c in m.execute('select address,beds,baths,cars from listings where beds is not null order by last_seen'):put(a or '',b,ba,c)
 for a,b,ba,c in m.execute('select address,beds,baths,cars from monitor_search_cards where beds is not null order by run_at'):put(a or '',b,ba,c)
 for (p,) in m.execute('select payload from monitor_liquidity_registered_comparables'):
  z=json.loads(p);put(z.get('registry_address') or z['address'],z['beds'],z['baths'],z['cars'])
 f=HERE/'public_layouts.json'
 if f.exists():
  for z in json.loads(f.read_text()):put(z['registry_address'],*z['layout'])
 m.close();return L
WEIGHTS={0:dict(own=.4,site=.4,area=.2),1:dict(own=.2,site=.5,area=.3)}
# 80% of tested estimates were within this distance of the real price, by confidence
SPREAD={'Good':.12,'Medium':.15,'Low':.28}
NAMES={'own':'its own last sale','site':'nearby sales','area':'suburb sales'}
_C={}
def confidence(x,ev,est):
 v=[ev[n]['v'] for n in('own','site','area') if n in ev];gap=max(v)-min(v) if len(v)>1 else None
 s=ev.get('site')
 if s and s['n']>=3 and s.get('known',0)>=1 and gap is not None and gap<.15:return 'Good'
 if (s and (gap is None or gap<.25)) or (len(v)>1 and gap<.12):return 'Medium'
 return 'Low'
def title(k):
 u,h,b,t,s=k;return (u+'/' if u else '')+h+' '+(b+' '+t).title().strip()
def bring_forward(I,u=None):
 """Add the published price change since the last quarter with enough registered sales. Skipped once newer sales are in."""
 u=u or json.loads((HERE/'market_update.json').read_text());q=u['index_quarter'][0]*4+u['index_quarter'][1]-1;out={}
 for x,(q0,w,n) in I.items():
  out[x]=(q0,np.r_[w,w[-1]+math.log(1+u['strata' if x else 'house'])],n) if q0+len(w)-1==q else (q0,w,n)
 return out
def build(A,rr,st):
 import plan_age as PA,sold as S
 from twice_weekly import sales as T
 import recentsales as RS
 today=S.day(st['current_search_run']);L=load_layouts(A.ROOT,T.split_address);m=Model(A.ROOT,today,L,RS.for_model(A.ROOT));I=bring_forward(m.index(today));C=m.coefs(I,today);plans=S.load(A,rr,st)['plans'];out={}
 for r in rr:
  p=T.split_address(r['a'])
  if not p or r['g']=='Works or land':continue
  k=key(p[0],p[1],*p[2],p[3]);pl=plans.get(r['_key'],{});own=m.by.get(k,[]);x=own[-1]['x'] if own else int(r['t']!='house' and (pl.get('kind')=='strata' or bool(p[0])))
  if x==0 and r['t']=='house' and p[0]:continue
  z=re.search(r'recorded ([\d.]+) m',dict(r['data']).get('Title & area',''));area=float(z[1]) if z else None
  b=r['b'];lay=(b[0],b[1],b[2] or 0) if len(b)>2 and b[0] and b[1] else L.get(k)
  ev=m.evidence(I,C,k,x,area,lay,today,pl.get('plan') if pl.get('kind')=='strata' else None);e=combine(ev,WEIGHTS[x])
  if e is None:continue
  c=confidence(x,ev,e);w=SPREAD[c];rows=[]
  for n in('own','site','few','area'):
   for t in ev.get(n,{}).get('rows',[])[:8 if n!='area' else 6]:
    s=t[0]
    if any(q['a']==title(s['k']) and q['d']==str(s['d']) for q in rows):continue
    rows.append(dict(kind='site' if n=='few' else n,a=title(s['k']),d=str(s['d']),p=s['p'],now=round(math.exp(t[1])),area=s['a'],lay=list(L[s['k']]) if s['k'] in L else None,rep=s.get('rep')))
  out[r['_key']]=dict(est=round(math.exp(e),-3),low=round(math.exp(e-w),-3),high=round(math.exp(e+w),-3),conf=c,strata=x,area=area,lay=list(lay) if lay else None,ev={n:dict(v=round(math.exp(ev[n]['v']),-3),n=ev[n]['n'],known=ev[n].get('known')) for n in('own','site','area') if n in ev},rows=rows)
 return out
def load(A,rr,st):
 import sold as S
 import recentsales as RS
 sig=[st['inventory_review_id'],(A.ROOT/'data/search_twice_weekly/vg_sales.sqlite').stat().st_mtime,Path(__file__).stat().st_mtime,(HERE/'market_update.json').stat().st_mtime,RS.signature(A.ROOT)]
 if _C.get('sig')==sig:return _C['v']
 f=HERE/'fair_value.json';v=None
 if f.exists():
  z=json.loads(f.read_text());v=z['v'] if z['sig']==sig else None
 if v is None:v=build(A,rr,st);f.write_text(json.dumps(dict(sig=sig,v=v)))
 _C.update(sig=sig,v=v);return v
def of(A,r):
 rr,st=A.data();return load(A,rr,st).get(r['_key'])
def gap(r,z):
 """Asking price against the estimate, in percent. Uses the middle of a price range."""
 a=[v for v in(r['lo'],r['hi']) if v];return 100*(sum(a)/len(a)/z['est']-1) if a else None
def verdict(r,z):
 """(level, word, gap). Within 10% counts as fair, because typical test error was 8 to 9%."""
 g=gap(r,z)
 if g is None:return 'none','No asking price',None
 if abs(g)>30:return 'none','Check details',g # too far apart to be a bargain or a rip-off; more likely the sales do not match this home
 if z['conf']=='Low':return 'none','Maybe low' if g<-10 else 'Maybe high' if g>10 else 'Maybe fair',g
 return ('good','Looks underpriced',g) if g<-10 else ('bad','Looks overpriced',g) if g>10 else ('ok','Fair price',g)
def signal(A,r):
 z=of(A,r)
 if not z:return 'Value','none','–','not enough similar sales','Not enough sales'
 l,w,g=verdict(r,z);v=f"${z['est']/1e6:.2f}m" if z['est']>=1e6 else f"${z['est']/1e3:.0f}k"
 return 'Value',l,'~'+v,f"{z['conf'].lower()} confidence"+(f", asking {abs(g):.0f}% {'below' if g<0 else 'above'}" if g is not None else ''),w
def layout(l):return f'{l[0]} / {l[1]} / {l[2]}' if l else 'Not known'
def panel(A,r):
 from html import escape as E
 M=lambda v:f'${v:,.0f}';z=of(A,r);b='<section class="panel" id="value"><h2>Is the price fair?</h2>'
 if not z:return b+'<p>There are not enough similar sales to estimate a fair price for this home.</p>'+newer(A,r)+'</section>'
 l,w,g=verdict(r,z);ask=[v for v in(r['lo'],r['hi']) if v]
 b+=f'<p class="lead"><span class="sig {l}"><i aria-hidden="true"></i> <strong>{E(w)}</strong></span>'+(f". The asking price is <strong>{abs(g):.0f}% {'below' if g<0 else 'above'}</strong> our estimate of <strong>{M(z['est'])}</strong>." if g is not None else f". Our estimate is <strong>{M(z['est'])}</strong>.")+'</p>'
 lo=min([z['low']]+ask)*.95;hi=max([z['high']]+ask)*1.05;X=lambda v:20+(v-lo)/(hi-lo)*660
 b+=f'<svg class="valuebar" viewBox="0 0 700 120" role="img" aria-label="Likely range {M(z["low"])} to {M(z["high"])}"><rect class="track" x="20" y="52" width="660" height="10" rx="5"/><rect class="range" x="{X(z["low"]):.0f}" y="52" width="{X(z["high"])-X(z["low"]):.0f}" height="10" rx="5"/><circle class="est" cx="{X(z["est"]):.0f}" cy="57" r="10"/><text x="{min(max(X(z["est"]),95),605):.0f}" y="34" text-anchor="middle">Estimate {M(z["est"])}</text>'
 if ask:a=sum(ask)/len(ask);b+=f'<path class="ask" d="M{X(a):.0f} 44V72"/><text x="{min(max(X(a),95),605):.0f}" y="98" text-anchor="middle">Asking {M(ask[0])+"–"+M(ask[-1]) if len(ask)>1 and ask[0]!=ask[-1] else M(a)}{" (middle "+M(a)+")" if len(ask)>1 and ask[0]!=ask[-1] else ""}</text>'
 b+='</svg>'
 why={'Good':'Several nearby sales agree with the other evidence.','Medium':'There is useful evidence, but it is limited or does not fully agree.','Low':'There is little close evidence, so treat this as a rough guide only.'}[z['conf']]
 b+=f"<p><strong>Likely range:</strong> {M(z['low'])} to {M(z['high'])}. <strong>Confidence: {z['conf']}.</strong> {why}</p>"
 lab={'own':'This home’s own last sale, moved to today’s prices','site':('Sales in this complex' if z['strata'] else 'Similar homes on this street'),'area':'Similar homes in the suburb'}
 b+='<ul class="evidence">'+''.join(f"<li><span>{lab[n]}"+(f" ({e['n']} sale{'s' if e['n']!=1 else ''})" if n!='own' else '')+f"</span><strong>{M(e['v'])}</strong></li>" for n,e in z['ev'].items())+'</ul>'
 if {'flood','document'}&HZ.holds(r):b+='<p class="note"><strong>Flood or drainage is flagged for this home.</strong> That can lower the true value, and the estimate does not include it.</p>'
 b+='<h3>Sales we compared</h3><div class="table-scroll"><table><thead><tr><th>Address</th><th>Sold</th><th>Price</th><th>Bed / bath / car</th><th>Land</th><th>Worth today, matched to this home</th></tr></thead><tbody>'
 b+=f"<tr class=\"me\"><td><strong>This home</strong></td><td>For sale</td><td>{M(sum(ask)/len(ask)) if ask else '–'}</td><td>{layout(z['lay'])}</td><td>{format(z['area'],'.0f')+' m²' if z['area'] else '–'}</td><td><strong>{M(z['est'])}</strong></td></tr>"
 tag={'own':'this home, last sale','site':'same complex' if z['strata'] else 'same street','area':'same suburb'}
 b+=''.join(f"<tr><td>{E(q['a'])}<small>{tag[q['kind']]}{', reported sale, not yet in the register' if q.get('rep') else ''}</small></td><td>{dt.date.fromisoformat(q['d']).strftime('%b %Y')}</td><td>{M(q['p'])}</td><td>{layout(z['lay'] if q['kind']=='own' and not q['lay'] else q['lay'])}</td><td>{format(q['area'],'.0f')+' m²' if q['area'] else '–'}</td><td>{M(round(q['now'],-3))}</td></tr>" for q in z['rows'])
 return b+'</tbody></table></div><p class="muted">Sold prices and land come from the NSW sales register, plus newer sales reported by REA, Domain or your own auction notes, which count until the register lists them. Layouts come from saved adverts and public sold listings. The last column moves each sale to today’s market, using published Sydney price changes for September to November 2026, and adjusts for known differences in size and layout. '+_acc_line()+' Condition, renovations and views are not included. This is not a valuation.</p>'+newer(A,r)+'</section>'
def newer(A,r):
 """Newer street sales not yet in the register (recentsales.py). The estimate counts them until the register lists them (owner, 17 Dec 2026)."""
 try:
  import recentsales as RS,sold as S
  rr,st=A.data();return RS.table(A,r,S.day(S.load(A,rr,st)['through']))
 except Exception:return ''


def _acc_line():
    """The one accuracy figure (accuracy.json summary), same as the side column and Home."""
    try:
        import accuracy as AC
        v = (AC.load() or {}).get('summary', {}).get('value') or {}
        return f"Rebuilt as of each sale date, our values missed {v['n']} real sale prices by about {v['median_abs']:.0f}% (half were closer)." if v else ''
    except Exception:
        return ''
