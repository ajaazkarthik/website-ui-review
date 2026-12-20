"""Past sales of each home from the stored NSW sales register. Read only; exact address and unit match."""
import datetime, html, json, sqlite3, sys, threading
from contextlib import closing
from urllib.parse import urlencode
import plan_age as PA
E=lambda x:html.escape(str(x if x is not None else ''),quote=True)
CACHE={};LOCK=threading.Lock()
def day(s):
 try:return datetime.date.fromisoformat(str(s)[:10])
 except ValueError:
  try:return datetime.date.fromisoformat(str(s)[:7]+'-01')
  except ValueError:return None
def key(root):
 p=root/'data/search_twice_weekly/vg_sales.sqlite';return (str(p),p.stat().st_mtime_ns,p.stat().st_size)
def _with_sold(A,rr):
 """Owner 18 Dec 2026: a home keeps its earlier-sale evidence after it sells."""
 try:
  import soldhomes as SH
  have={r['_key'] for r in rr};return list(rr)+[x for x in SH.records(A) if x.get('_key') and x['_key'] not in have]
 except Exception:return rr
def load(A,rr,st):
 """{'homes':{key:[sale]},'since','through'}; cached until register or inventory changes."""
 rr0=rr;rr=_with_sold(A,rr)
 sig=key(A.ROOT)+(st['inventory_review_id'],)
 with LOCK:
  if CACHE.get('sig')==sig:return CACHE['v']
  from twice_weekly import sales as S
  from listing_facts import address_key
  homes={}
  with closing(sqlite3.connect(f'file:{sig[0]}?mode=ro',uri=True)) as c:
   c.row_factory=sqlite3.Row
   through=c.execute("select max(contract) from sales").fetchone()[0]
   for r in rr:
    p=S.split_address(r['a']);out=[]
    if p:
     unit,house,(base,typ),sub=p
     for z in c.execute('select * from sales where suburb=? and house=? and street_base=?',(sub,house,base)):
      if typ and z['street_type'] and z['street_type']!=typ or (z['unit'] or '')!=unit:continue
      d=day(z['contract']) or day(z['settlement'])
      if d and z['price']:out.append(dict(date=d,price=z['price'],land='vacant' in (z['purpose'] or '').lower(),lot=z['legal'],src='NSW sales register'))
    # Several lots at one address means the unit is not identified: do not attribute them.
    homes[r['_key']]=[] if len({x['lot'] for x in out})>2 else out
  p2=A.ROOT/'data/valuer_general/subject_suburbs_sales.sqlite';by={}
  for k in homes:by.setdefault(k,k)
  if p2.exists():
   subs={p[3] for p in (S.split_address(r['a']) for r in rr) if p}
   with closing(sqlite3.connect(f'file:{p2}?mode=ro',uri=True)) as c:
    c.row_factory=sqlite3.Row;found={}
    for z in c.execute('select * from sales where date_error=0 and parcels_in_sale=1 and price>0'):
     if (z['suburb'] or '').upper() not in {str(x).upper() for x in subs}:continue
     k=by.get(address_key(z['property_address']));d=day(z['contract_date']) or day(z['settlement_date'])
     if k and d:found.setdefault(k,[]).append((d,z))
   for k,zs in found.items():
    if len({z['legal'] for d,z in zs})>2:continue
    for d,z in zs:
     odd='Part share' if z['part_interest'] else 'Non-market transfer' if z['nonmarket'] else ''
     same=next((y for y in homes[k] if y['price']==z['price'] and abs((y['date']-d).days)<200),None)
     if same:same['odd']=same.get('odd') or odd;same['land']=same['land'] or 'vacant' in (z['nature'] or '').lower()
     else:homes[k].append(dict(date=d,price=z['price'],land='vacant' in (z['nature'] or '').lower(),lot=z['legal'],src='NSW sales register',odd=odd))
  for f,get in (('reviewed_subject_price_history.json',lambda d:d),('additional_sale_history_20261117.json',lambda d:d['rows'])):
   try:items=get(json.loads((A.ROOT/'data'/f).read_text()))
   except (OSError,ValueError,KeyError):continue
   for x in items:
    k=address_key(x['address'])
    for s in x.get('sales',[]) if k in homes else []:
     d=day(s.get('date'))
     if d and s.get('amount') and not any(abs((d-y['date']).days)<200 and y['price']==int(s['amount']) for y in homes[k]):homes[k].append(dict(date=d,price=int(s['amount']),land=False,lot='',mon=len(str(s.get('date')))<10,src='Earlier research'))
  for k,v in homes.items():
   seen=set();homes[k]=[x for x in sorted(v,key=lambda x:x['date']) if not ((x['date'],x['price']) in seen or seen.add((x['date'],x['price'])))]
  ask={r['_key']:r['lo'] for r in rr}
  for k,v in homes.items():
   for x in v:
    x.setdefault('odd','')
    # A recent price under 45% of today's asking price is not a believable whole-home sale.
    if not x['odd'] and not x['land'] and ask.get(k) and x['date'].year>=2017 and x['price']<.45*ask[k]:x['odd']='Unusually low: may be land or a part share'
  CACHE.update(sig=sig,v=dict(homes=homes,through=through,plans=PA.load(A,rr0,st,sig[0])));return CACHE['v']
def of(A,r):
 rr,st=A.data();return load(A,rr,st)['homes'].get(r['_key'],[])
def last(A,r):
 """Latest sale of the built home; land-only and nominal transfers are not used for comparison."""
 return next((x for x in reversed(of(A,r)) if not x['land'] and not x['odd'] and x['price']>=100000),None)
def gain(A,r):
 x=last(A,r);return None if not x or not r['lo'] else 100*(r['lo']-x['price'])/x['price']
def money(v):return f'${v/1e6:.2f}m' if v>=1e6 else f'${v/1000:,.0f}k'
def age(A,r):
 """Predicted age when no build year is recorded: (short text, reason) or None. An estimate only."""
 rr,st=A.data();v=load(A,rr,st);p=estimate(v['homes'].get(r['_key'],[]),day(st['current_search_run']),v['plans'].get(r['_key']))
 return p[:2] if p else None
def estimate(s,now,plan=None):
 """(text, reason, latest possible build year or None). Strata plan date first, then land and home sales, then new-estate evidence."""
 yrs=lambda d:int((now-d).days/365.25)
 land=next((x['date'] for x in reversed(s) if x['land']),None)
 home=next((x['date'] for x in s if not x['land'] and not x['odd'] and x['price']>=15000 and (not land or x['date']>land)),None)
 if plan and plan['kind']=='strata':
  y=plan['year'];n=now.year-y
  if not(home and home.year<y-2):return (f'{n}+ yrs predicted' if plan['flag'] else f'about {n} yrs predicted' if n>1 else 'near new, predicted'),f'strata plan registered {y}',y
 if land and home:
  a,b=yrs(home),max(yrs(land),1);return (f'{a}–{b} yrs predicted' if a<b else f'about {b} yrs predicted'),f'land sold {land.year}, home sold {home.year}',home.year
 if land:return f'under {yrs(land)+1} yrs predicted',f'land sold {land.year}',None
 if plan and plan['kind']=='estate':return f"under {now.year-plan['year']+1} yrs predicted",f"new estate, land first sold {plan['year']}",None
 if home and yrs(home)>=1:return f'{yrs(home)}+ yrs predicted',f'already sold in {home.year}',home.year
 return None
def age_points(r,s,now,plan=None):
 """An unverified build year is neutral. Date proxies are shown separately as evidence only."""
 return 0,''
def recorded(A):
 """Build years stated in earlier reports but missing from the main evidence. Homes before 1996 leave the ranked list, as in the main rules."""
 from listing_facts import address_key
 from pathlib import Path
 return {address_key(k):v for k,v in json.loads((Path(__file__).parent/'recorded_build_years.json').read_text()).items()}
def school_extra(A,rr):
 """Published Year 5 results found after the last import, scored with the project's own formula."""
 from pathlib import Path
 for e in json.loads((Path(__file__).parent/'school_scores_extra.json').read_text()):
  for r in rr:
   f=r.get('school_fallback') or {}
   if any(z['code']==e['code'] for z in f.get('primary') or []) and r.get('ratings') and r['ratings'][0] is None:r['ratings'][0]=e['score'];r['_schoolnote']=e['note']
def apply_age(A,rr,st,decisions):
 """Keep the stored score neutral for unverified age and retain within-type ranking. No database changes."""
 by_year=recorded(A)
 for r in rr:
  z=by_year.get(r['_key'])
  if z and not r.get('yr'):
   r['yr']=z['year']
   if z['year']<1996 and r['g'] in ('House','Townhouse'):r['g'],r['rank']='Older dwelling',0
  d=decisions.get(r['_key'],{});r['_rank0']=r['rank'];r['_agepts'],r['_agenote']=0,'';r['_score']=(d.get('score') or 0)
 for g in ('House','Townhouse'):
  for i,r in enumerate(sorted((r for r in rr if r['g']==g),key=lambda r:(-r['_score'],r['hi'] or 1e9,r['a'])),1):r['rank']=i
def line(A,r):
 x=last(A,r)
 if not x:
  land=next((y for y in reversed(of(A,r)) if y['land']),None);odd=next((y for y in reversed(of(A,r)) if y['odd']),None)
  return '<p class="sold none">'+('Land sold '+land['date'].strftime('%b %Y')+' · '+money(land['price']) if land else 'Check sale '+odd['date'].strftime('%b %Y')+' · '+money(odd['price'])+' (unusually low)' if odd else 'No sale found since 2019')+'</p>'
 g=gain(A,r);n=len([y for y in of(A,r) if not y['land']])
 return '<p class="sold"><span>Last sold '+x['date'].strftime('%b %Y')+'</span><strong>'+money(x['price'])+'</strong><em>'+(f'asking {g:.0f}% more' if g>=.5 else f'asking {-g:.0f}% less' if g<=-.5 else 'asking the same')+'</em></p>'
def _sold_point(r):
 s=r.get('_sold') or {}
 try:
  p=s.get('sold_price');d=datetime.date.fromisoformat(str(s.get('sold_date'))[:10])
  return (d,p) if isinstance(p,(int,float)) and p>0 else None
 except Exception:return None
def chart(A,r,asof):
 s=of(A,r);pts=[(x['date'],x['price'],'land' if x['land'] or x['odd'] else 'sale') for x in s if x['price']>=100000]
 if not pts:return ''
 _sd=_sold_point(r)
 if _sd:asof=_sd[0]
 pts.append((asof,_sd[1] if _sd else r['lo'],'sold' if _sd else 'ask'));W,H,L,R,T,B=820,270,64,70,34,40
 d0,d1=pts[0][0],max(asof,pts[-2][0]);span=max((d1-d0).days,1);hi=max(p[1] for p in pts)*1.1;lo=min(p[1] for p in pts)*.8
 X=lambda d:L+(W-L-R)*(d-d0).days/span;Y=lambda v:T+(H-T-B)*(hi-v)/(hi-lo)
 o=[f'<svg class="soldchart" viewBox="0 0 {W} {H}" role="img" aria-label="Past sale prices and the current lower asking price">']
 for i in range(4):
  v=lo+(hi-lo)*i/3;o.append(f'<line class="gridline" x1="{L}" x2="{W-R}" y1="{Y(v):.1f}" y2="{Y(v):.1f}"/><text class="axis" x="{L-8}" y="{Y(v)+4:.1f}" text-anchor="end">{money(v)}</text>')
 o.append('<path class="soldline" d="M'+' L'.join(f'{X(d):.1f} {Y(v):.1f}' for d,v,k in pts)+'"/>')
 show=set();edge=9999
 for i in range(len(pts)-1,-1,-1):
  if edge-X(pts[i][0])>=130:show.add(i);edge=X(pts[i][0])
 for i,(d,v,k) in enumerate(pts):
  x=X(d);o.append(f'<circle class="sp {k}" cx="{x:.1f}" cy="{Y(v):.1f}" r="7"><title>{d:%d/%m/%Y} · {money(v)}</title></circle>')
  if i in show:o.append(f'<text class="spl" x="{x:.1f}" y="{Y(v)-14:.1f}" text-anchor="middle">{money(v)}</text><text class="axis" x="{x:.1f}" y="{H-14}" text-anchor="middle">{"Asking now" if k=="ask" else ("Sold " + format(d,"%b %Y")) if k=="sold" else format(d,"%b %Y")}</text>')
 return ''.join(o)+'</svg>'
def street(A,r,n=6):
 from twice_weekly import sales as S
 p=S.split_address(r['a'])
 if not p:return []
 unit,house,(base,typ),sub=p;strata=r['t']!='house'
 with closing(sqlite3.connect(f'file:{key(A.ROOT)[0]}?mode=ro',uri=True)) as c:
  c.row_factory=sqlite3.Row
  rows=c.execute("select * from sales where suburb=? and street_base=? and strata=? and purpose like 'Residence%' and price>=100000 and contract!='' order by contract desc limit 60",(sub,base,int(strata))).fetchall()
 return [z for z in rows if (not typ or z['street_type'] in (typ,None,'')) and not(z['house']==house and (z['unit'] or '')==unit)][:n]
def panel(A,r):
 rr,st=A.data();info=load(A,rr,st);s=info['homes'].get(r['_key'],[]);asof=day(st['current_search_run']);x=last(A,r);g=gain(A,r)
 b='<section class="panel" id="sold"><h2>What this home sold for before</h2>'
 if x:
  sp=_sold_point(r)
  if sp:
   yrs=(sp[0]-x['date']).days/365.25;gg=100*(sp[1]-x['price'])/x['price']
   b+='<p class="lead">Before this sale, it last sold for <strong>'+money(x['price'])+'</strong> in '+x['date'].strftime('%B %Y')+'. The '+sp[0].strftime('%B %Y')+' sale at <strong>'+money(sp[1])+'</strong> is <strong>'+f'{abs(gg):.0f}% '+('higher' if gg>=0 else 'lower')+'</strong>'+(f', or {((sp[1]/x["price"])**(1/yrs)-1)*100:.1f}% a year' if yrs>=1 else '')+'.</p>'
  else:
   yrs=(asof-x['date']).days/365.25;b+='<p class="lead">Last sold for <strong>'+money(x['price'])+'</strong> in '+x['date'].strftime('%B %Y')+'. The lower asking price is <strong>'+(f'{abs(g):.0f}% '+('higher' if g>=0 else 'lower'))+'</strong>'+(f', or {((r["lo"]/x["price"])**(1/yrs)-1)*100:.1f}% a year' if yrs>=1 else '')+'.</p>'
 b+=chart(A,r,asof)
 if s:b+='<div class="table-scroll"><table><thead><tr><th>Contract date</th><th>Price</th><th>Type</th><th>Source</th></tr></thead><tbody>'+''.join(f'<tr><td>{y["date"].strftime("%b %Y" if y.get("mon") else "%d/%m/%Y")}</td><td><strong>{A.money(y["price"])}</strong></td><td>{"Land only" if y["land"] else E(y["odd"]) if y["odd"] else "Possible non-market transfer" if y["price"]<100000 and y["date"].year>=2000 else "Home"}</td><td>{E(y["src"])}</td></tr>' for y in reversed(s))+'</tbody></table></div>'
 else:
  import re as _re
  rep=next((v for k,v in (r.get('data') or []) if isinstance(r.get('data'),list) and k=='Past sale records'),'') if isinstance(r.get('data'),list) else ''
  hits=_re.findall(r'(\d{4}-\d{2}-\d{2}|\d{2}/\d{2}/\d{4})\s+\$([\d,]+)',rep or '')
  hits=[(datetime.datetime.strptime(d,'%Y-%m-%d').strftime('%d/%m/%Y') if '-' in d else d,p) for d,p in hits]
  if hits:b+='<p class="lead">From the listing report: '+' · '.join(f'sold for <strong>${p}</strong> on {d}' for d,p in hits)+'.</p><p class="muted">These sales are not matched in the stored NSW register yet, so check the address and title before relying on them.</p>'
  else:b+='<p>No sale of this exact address was found. It may have last sold before 2019.</p>'
 b+='<p class="muted">The stored NSW register mostly covers sales from 2019 to '+(day(info['through']) or asof).strftime('%d/%m/%Y')+'. Older or very recent sales may be missing. Renovations between sales are not known.</p>'
 near=street(A,r)
 import fair_value as FV
 from twice_weekly import sales as T
 L=FV.load_layouts(A.ROOT,T.split_address) if near else {};lay=lambda z:FV.layout(L.get(FV.key(z['unit'],z['house'],z['street_base'],z['street_type'],z['suburb'])))
 if near:b+='<h3>Other '+('strata homes' if r['t']!='house' else 'homes')+' sold on this street</h3><div class="table-scroll"><table><thead><tr><th>Address</th><th>Contract date</th><th>Price</th><th>Bed / bath / car</th><th>Recorded area</th></tr></thead><tbody>'+''.join('<tr><td>'+E((z['unit']+'/' if z['unit'] else '')+z['house']+' '+z['street'])+'</td><td>'+day(z['contract']).strftime('%d/%m/%Y')+'</td><td><strong>'+A.money(z['price'])+'</strong></td><td>'+lay(z)+'</td><td>'+(f"{z['area']:.0f} m²" if z['area'] else '–')+'</td></tr>' for z in near)+'</tbody></table></div><p class="muted">Size, bedrooms and condition may differ. These are NSW register sales with no page on this site, so they are not linked.</p>'
 return b+'</section>'
def compare(A,q):
 import glance as G,decision as D,ai_rank as AI,mine as MY
 rr,st=A.data();ks=list(dict.fromkeys(q.get('key',[])))[:4];hs=[r for k in ks for r in rr if r['_key']==k]
 if len(hs)<2:
  followed=set(MY.keys(A));ai_L=AI.look(A)
  quick=sorted([r for r in rr if r.get('g')!='Under offer' and (r['_key'] in followed or (ai_L['num'].get(r['_key']) or 999)<=15)],key=lambda r:(r['_key'] not in followed,ai_L['num'].get(r['_key']) or 999))[:12]
  if len(quick)<4:quick=[r for r in rr if r.get('g') in ('House','Townhouse')][:12]
  picks=''.join('<label class="cmp-pick-item"><input type="checkbox" name="key" value="'+E(r['_key'])+'"'+(' checked' if r['_key'] in ks else '')+'><span><strong>'+E(r['a'])+'</strong><small>'+E(G.span(r))+' · '+('Following' if r['_key'] in followed else 'AI #'+str(ai_L['num'].get(r['_key']) or '–'))+'</small></span></label>' for r in quick)
  return A.page('Compare','<div class="heading"><div><h1>Compare homes</h1><p class="muted">Pick 2 to 4 homes side by side — including price, travel, schools, crime, noise corridors and offer plans.</p></div><a class="button secondary" href="/buyers">Browse Program ranks</a></div><form action="/compare" class="panel"><h2>Quick pick from your followed &amp; top AI homes</h2><div class="cmp-pick-grid">'+picks+'</div><p class="cmp-pick-cta"><button type="submit">Compare selected homes</button></p></form>')
 def noise_line(r):
  try:
   import noise_corridor as NC
   _,_,big,det=NC.signal(r);return f'{big} · {det}'
  except Exception:return 'Not checked'
 def card(r):
  link=E(A.propurl(r['_key']))
  d=D.readiness(A,r)
  return ('<article class="home compare-card"><header><h2><a href="'+link+'">'+E(r['a'])+'</a></h2></header>'
          +D.readiness_html(A,r,d=d)
          +'<dl class="compare-facts">'
          +''.join(f'<div><dt>{E(n)}</dt><dd>{E(data)}</dd></div>' for n,data in (
            ('Asking guide',D.guide(r)+' · '+D.goal(r)),('Home',D.bedrooms(r)),('Travel',D.travel(r)),('Annual charges',D.costs_text(r,all_charges=True)),
            ('Flood',d.flood[1]+' · '+d.flood[2]),('Noise corridor',noise_line(r)),('Inspection',D.inspection(r))))
          +'</dl>'+D.ratings(A,r,placement='compare')+'</article>')
 back=E(A.buyers_return(q.get('back',['/buyers'])[0]))
 b='<div class="heading"><h1>Compare homes</h1><a class="button secondary" href="'+back+'">Choose other homes</a></div><div class="compare-grid">'+''.join(card(r) for r in hs)+'</div>'
 sg=[G.signals(r) for r in hs]
 row=lambda n,c:'<tr><th scope="row">'+n+'</th>'+''.join('<td>'+x+'</td>' for x in c)+'</tr>'
 b+='<details class="panel compare-more"><summary>Detailed side-by-side evidence and AI reasoning</summary><p class="muted" id="compare-scroll-note">Scroll the table sideways on a small screen. The key differences are in the cards above.</p><div class="table-scroll" role="region" aria-label="Detailed side-by-side comparison" aria-describedby="compare-scroll-note" tabindex="0"><table class="cmp"><caption>Detailed evidence for the selected homes</caption><thead><tr><th scope="col">Evidence</th>'+''.join('<th scope="col"><a href="'+E(A.propurl(r['_key']))+'">'+E(r['a'])+'</a></th>' for r in hs)+'</tr></thead><tbody>'
 b+=row('Last registered sale',[line(A,r) for r in hs])
 for i in range(len(sg[0])):
  name=sg[0][i][0]
  if name=='Price':continue
  b+=row(name,[f'<span class="sig {s[i][1]}"><i aria-hidden="true"></i> <strong>{E(s[i][2])}</strong></span><small>{E(s[i][3].split(" | ")[0])}</small>' for s in sg])
 b+=row('Preference order',[E(A.PR.word(r)) for r in hs])
 b+=row('AI review',[('<strong>'+E(h)+'</strong>'+(f'<small>{E(w)}</small>' if w else '')+(f'<small>Main worry: {E(m)}</small>' if m else '')+(f'<span class="flag">{E(f)}</span>' if f else '')) for h,w,m,f in (AI.brief(A,r) for r in hs)])
 b+=row('Program negotiation scenario', [G.NG.line(A,r) if D.offer_allowed(A,r) else '<a href="'+E(A.propurl(r['_key']))+'#negotiation">Review scenario after checks are clear</a>' for r in hs])
 z=[G.verdict(r) for r in hs]
 if any(z):b+=row('Separate current written assessment',[E(t or 'No current written assessment') for t in z])
 return A.page('Compare homes',b+'</tbody></table></div></details>')
