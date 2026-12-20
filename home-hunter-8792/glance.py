"""At-a-glance buyer visuals. Presentation only: reads existing fields, never changes ranks."""
import html, re
from urllib.parse import urlencode
import visuals as V
import sold as S
import fair_value as FV
import negotiate as NG
import hazard as HZ
import evidence as EV
import decision as D
import control_centre as cc
def E(x):return html.escape(str(x if x is not None else ''),quote=True)
def field(r,label):return next((str(v) for k,v in r['data'] if k==label),'')
WORDS={'good':'Good','ok':'Fair','bad':'Weak','none':'Unknown'}
SAY={'Price':{'good':'On goal','ok':'Near goal','bad':'Over goal'},'Travel':{'good':'Short','ok':'Medium','bad':'Long'},'Crime':{'good':'Lower','ok':'Mixed','bad':'Higher'},'Schools':{'good':'Above avg','ok':'Near avg','bad':'Below avg'},'Built':{'good':'1996 or newer','bad':'Older'},'Flood':{'good':'Point only','bad':'Warning','none':'Not cleared'},'Noise':{'good':'Away from rail/hwy','ok':'Near corridor','bad':'High noise risk','none':'Not checked'}}
_GAP=None
def school_gap(r):
 """Why a home has no school zone: from the 16 Dec NSW address register check (reports/school_street_probe_20261216.json)."""
 global _GAP
 if _GAP is None:
  import json,pathlib
  f=cc.A.ROOT/'reports/school_street_probe_20261216.json'
  try:_GAP={x['address']:x['result'] for x in json.loads(f.read_text())}
  except (OSError,ValueError):_GAP={}
 why=_GAP.get(r.get('a'))
 if why=='POINTS_SPLIT_ACROSS_CATCHMENTS':return 'sits on a school zone border · ask the agent which zone'
 if why in ('NO_RECORD_FOR_BUILDING_NUMBER','SOURCE_ERROR','UNPARSED'):return 'address not in the NSW address register yet · zone not checked'
 return 'school zone not found'
def word(n,l):return SAY.get(n,{}).get(l,WORDS[l])
def short(v):
 if not isinstance(v,(int,float)):return '–'
 return f'${v/1e6:.2f}m' if v>=1e6 else f'${v/1000:,.0f}k'
def span(r):
 lo,hi=r['lo'],r['hi']
 return short(lo)+('–'+short(hi) if hi and hi!=lo else '')
def crime(r):
 m=re.match(r'At point (.*?) · within 200 m (.*?) · suburb vs NSW ([+-]?[\d.]+)%',field(r,'High-density contours'))
 if not m:return None
 # Hotspots at the home and within 200 m. None means that check is unknown.
 at=None if m[1]=='unknown' else [] if m[1]=='none' else m[1].split(', ')
 near=None if m[2]=='unknown' else [] if m[2]=='none' else [x for x,d in re.findall(r'([A-Z]\w+) ([\d.]+) m',m[2]) if x not in (at or [])]
 return at,near,float(m[3])
def crime_level(c):
 if not c:return 'none'
 at,near,s=c
 return 'bad' if at or s>=100 else 'ok' if near or (s>0 and at is not None) else 'none' if at is None or near is None else 'good'
def mark(n,l,d):
 if n=='Value':return d.split(' | ')[-1]
 if n=='Schools' and l=='none':return d.split(' · ')[0]
 return d.split(' · ')[0] if n=='Built' and 'predicted' in d else word(n,l)
def signals(r):
 """(name, level, big value, small detail). Level bands are display bands, not safety or value findings."""
 out=[];hi=r['hi'] or r['lo']
 if hi:out.append(('Price','good' if hi<=800000 else 'ok' if hi<=900000 else 'bad',short(r['lo'])+'–'+short(hi) if r.get('lo') and r['lo']!=hi else short(hi),'within $800k goal' if hi<=800000 else 'top is '+short(hi-800000)+' over $800k goal'))
 else:out.append(('Price','none','–','no guide'))
 t=r['trip'];out.append(('Travel','none','–','not available') if t is None else ('Travel','good' if t<=45 else 'ok' if t<=60 else 'bad',f'{t:.0f} min','to Parramatta, slower way'))
 c=crime(r)
 if not c:out.append(('Crime','none','–','not checked'))
 else:
  at,near,s=c;lev=crime_level(c)
  big=f'{abs(s):.0f}% '+('above NSW' if s>0 else 'below NSW')
  out.append(('Crime',lev,big,('hotspot at home' if at else 'hotspot within 200 m' if near else 'suburb only, street not checked' if at is None else 'none at home, nearby not checked' if near is None else 'no hotspot within 200 m')))
 known=[x for x in (r.get('ratings') or []) if x is not None]
 if not known:
  f=r.get('school_fallback') or {};z=((f.get('primary') or f.get('secondary') or [None]))[0]
  out.append(('Schools','none','Not rated',f"background {z['value']:.0f} · {z['name'].replace(' Public School',' PS')} · average 1000") if z else ('Schools','none','–',school_gap(r)))
 else:
  a=sum(known)/len(known);out.append(('Schools','good' if a>=100 else 'ok' if a>=94 else 'bad',f'{a:.0f}','NSW average = 100'+(' · '+r['_schoolnote'] if r.get('_schoolnote') else ' · 1 of 2 scored' if len(known)==1 else '')))
 y=r.get('yr');p=None if y else S.age(cc.A,r);out.append(('Built','none','Unknown',' · '.join(p) if p else 'ask the agent') if not y else ('Built','good' if int(y)>=1996 else 'bad',str(y),'reported, not certified'))
 a,b,d=HZ.flood(r,EV.rows(cc.A,'contract_findings',r['_key']));out.append(('Flood',{'hit':'bad','clear':'good'}.get(a,'none'),b,d))
 try:
  import noise_corridor as NC
  out.append(NC.signal(r))
 except Exception:
  pass
 v=FV.signal(cc.A,r);out.insert(1,(v[0],v[1],v[2],v[3]+' | '+v[4]));return out
def alerts(r,A=None):
 w=(r.get('warn') or '').lower();out=[r['_agenote']] if r.get('_agenote') else []
 try:
  import noise_corridor as NC
  nc=NC.caution(r)
  if nc:out.insert(0,nc)
 except Exception:
  pass
 if A is not None:
  import seller as SL
  d=SL.deadline(A,r)
  if d:out.insert(0,d)
 if 'leased' in w or 'tenanted' in w:out.append('Has a tenant')
 h=HZ.holds(r)
 if 'bushfire' in h:out.append('Bushfire-prone land')
 if 'mapping' in h:out.append('Flood and bushfire not checked')
 return out
def rows(r):
 return '<ul class="signals">'+''.join(f'<li class="sig {l}"><i aria-hidden="true"></i><span>{E(n)}</span><strong>{E(b)}</strong><em>{E(mark(n,l,d))}</em></li>' for n,l,b,d in signals(r))+'</ul>'
def tiles(r):
 return '<div class="glance">'+''.join(f'<div class="tile {l} tile-{n.lower()}"><span>{E(n)}</span><strong>{E(b)}</strong><small>{E(d.split(' · ')[-1] if 'predicted' in d else d.split(' | ')[0])}</small><em>{E(mark(n,l,d))}</em></div>' for n,l,b,d in signals(r))+'</div>'
def key():return '<p class="sigkey"><span class="sig good"><i></i>Good</span><span class="sig ok"><i></i>Fair</span><span class="sig bad"><i></i>Weak</span><span class="sig none"><i></i>Unknown</span></p>'
def where(r):
 street,_,suburb=r['a'].rpartition(', ');return (street or r['a']).title() if street.isupper() else (street or r['a']),suburb
def verdict(r):
 z=(r.get('_curated') or {}).get('analysis') or {}
 return z.get('verdict','') if r.get('_current_analysis') else ''
def holdflag(A,r,link):
 """On hold is our own warning, never the seller's. Name what it is about so the card says it without a click."""
 t=[]
 for x in EV.rows(A,'contract_findings',r['_key']):
  if x['level']=='hold' and x['topic'] not in t:t.append(x['topic'])
 if not t:t=[n.capitalize() for n in ('flood','bushfire') if n in HZ.holds(r)]
 about=(' about '+', '.join(E(x).lower() for x in t[:4])) if t else ''
 return '<p class="flag">On hold is our own warning, not the seller’s: still for sale, but our checks found points'+about+' to clear before any offer. <a href="'+link+'#hold">See why</a></p>'
def rankbox(A,r):
 """The program's rank box on a card: says which rank it is. Groups that are not a rank (On hold, Older ...) stay as a plain label."""
 import ai_rank as AI
 return AI.box(A.badge(r),'Program rank') if r.get('prank') else '<span class="rank">'+E(A.badge(r))+'</span>'
def progword(A,r):
 """The program's rank in words: 'Program’s rank H12', or 'No program’s rank (on hold)' for groups that are not a rank."""
 return A.PR.word(r) if r.get('prank') else 'No program rank ('+A.badge(r).lower()+')'
def ranks(A,r,skip=('program',)):
 """Your rank, AI rank and program's rank in one line, each named (owner, 17 Dec 2026: "I need both AI rank and program rank").
 skip leaves out the one already shown in the rank box beside it: 'your', 'ai' or 'program'."""
 import ai_rank as AI
 return ' · '.join(x for k,x in(('ai',AI.airank(A,r)),('program',progword(A,r))) if x and k not in skip)
def card(A,r,notes=0,pick=False,label=None,say=None,kind='AI rank',back=None):
 import look as LK
 return LK.card(A,r,pick=pick,ai=label if kind=='AI rank' and isinstance(label,int) else None,back=back)
def card_words(A,r,notes=0,pick=False,label=None,say=None,kind='AI rank',back=None):
 link=E(A.propurl(r['_key'],back) if back else A.propurl(r['_key']));d=D.readiness(A,r)
 details='<details class="screening"><summary>Evidence and screening</summary>'+rows(r)+S.line(A,r)
 if (say or verdict(r)) and d.can_show_offer:details+='<p class="say">'+E(say or verdict(r))+'</p>'
 details+='</details>'
 if d.can_show_offer:details+='<details class="model-scenario"><summary>Program negotiation scenario</summary>'+NG.line(A,r)+'</details>'
 elif r['g']=='Under offer':
  details+='<details class="model-scenario"><summary>Historical program scenario, not an offer</summary>'+NG.line(A,r)+'</details>'
 return ('<article class="home decision-card"><header><h2><a href="'+link+'">'+E(r['a'])+'</a></h2></header>'
  +D.render(A,r,d=d)+D.ratings(A,r,include_your=True)
  +(f'<p class="flag note">{notes} open note{"s" if notes>1 else ""}</p>' if notes else '')
  +('<label class="pick"><input type="checkbox" name="key" form="cmp" value="'+E(r['_key'])+'"> Compare <span class="sr-only">'+E(r['a'])+'</span></label>' if pick else '')
  +details+'</article>')
def scatter(A,rr):
 pts=[r for r in rr if r['g'] in('House','Townhouse') and r['trip'] is not None and r['hi']]
 W,H,L,R,T,B=860,400,62,18,18,46;x0,x1,y0,y1=600000,1010000,10,92
 X=lambda v:L+(W-L-R)*(min(max(v,x0),x1)-x0)/(x1-x0);Y=lambda v:T+(H-T-B)*(min(max(v,y0),y1)-y0)/(y1-y0)
 o=[f'<svg class="scatter" viewBox="0 0 {W} {H}" role="img" aria-label="Ranked homes by upper guide price and travel time, coloured by crime level"><rect class="sweet" x="{X(x0)}" y="{Y(y0)}" width="{X(800000)-X(x0):.1f}" height="{Y(45)-Y(y0):.1f}"/><text class="sweet-label" x="{X(x0)+10}" y="{Y(y0)+19}">Within $800k and 45 min</text>']
 for v in range(600000,1000001,100000):o.append(f'<line class="gridline" x1="{X(v):.1f}" x2="{X(v):.1f}" y1="{T}" y2="{H-B}"/><text class="axis" x="{X(v):.1f}" y="{H-B+18}" text-anchor="middle">{E("$1m" if v==1000000 else short(v))}</text>')
 for v in(15,30,45,60,75,90):o.append(f'<line class="gridline" x1="{L}" x2="{W-R}" y1="{Y(v):.1f}" y2="{Y(v):.1f}"/><text class="axis" x="{L-8}" y="{Y(v)+4:.1f}" text-anchor="end">{v} min</text>')
 for r in pts:
  l=crime_level(crime(r));cx,cy=X(r['hi']),Y(r['trip'])
  shape=f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="6.5"/>' if r['g']=='House' else f'<rect x="{cx-5.5:.1f}" y="{cy-5.5:.1f}" width="11" height="11" rx="2"/>'
  o.append(f'<a class="pt {l}" href="{E(A.propurl(r["_key"]))}">{shape}<title>{E(("Program rank " if r.get("prank") else "")+A.badge(r)+" · "+r["a"]+" · "+span(r)+" · "+str(round(r["trip"]))+" min")}</title></a>')
 o.append(f'<text class="axis" x="{(L+W-R)/2}" y="{H-6}" text-anchor="middle">Upper asking price</text></svg>')
 return ''.join(o),len(pts)
def rankrow(A,r):
 d=D.readiness(A,r)
 link=E(A.propurl(r['_key']))
 return ('<div class="quick-home"><strong><a href="'+link+'">'+E(r['a'])+'</a></strong>'
  +f'<p>{E(D.guide(r))} asking · {E(D.bedrooms(r))} · {E(d.label)}</p>'
  +D.ratings(A,r,placement='compact')
  +(f'<p><a href="{E(d.link)}">{E(d.next)}</a></p>' if d.reasons else '')+'</div>')
def GUARD_TITLE(r):
 if not r:return ''
 return str(r.get('a') or 'Home not found')
def buyer_focus(A, picks, warnings):
 """Decision-first navigation only: no new ranking, no new property card template."""
 link=lambda url,text: '<a href="'+E(url)+'">'+E(text)+' <span aria-hidden="true">→</span></a>'
 aligned=next(((i,r) for i,r in picks if r.get('prank') and r['prank']<=20 and i<=5),None)
 top=aligned[1] if aligned else (picks[0][1] if picks else None)
 lead=(GUARD_TITLE(top)+f' (AI #{aligned[0]} · program #{aligned[1]["prank"]})') if aligned else (GUARD_TITLE(top) if top else 'See the AI shortlist')
 step1_url=A.propurl(top['_key']) if top else '/ai'
 important=[]
 if top:
  for name,level,big,detail in signals(top):
   if name in ('Noise','Flood','Built','Schools') and level in ('bad','none'):
    label={'Noise':'street/rail noise','Flood':'flood map','Built':'build year','Schools':'school results'}.get(name,name.lower())
    important.append((0 if level=='bad' else 1,0 if name=='Noise' else 1,label))
  important.sort()
 risk_html=(' <span class="focus-risk">Verify before offer: '+E(' · '.join(lbl for _,_,lbl in important[:2]))+'</span>') if important else ''
 saved_text=(f'{len(warnings)} saved-home warning'+('s' if len(warnings)!=1 else '')+' need checking' if warnings else 'Your saved homes, documents and concerns')
 items=[
   ('01', 'Compare a shared top pick',
    link(step1_url,lead), risk_html,
    'Start with a home both ranking methods favour, then check its evidence.' if aligned else 'Compare overall fit against the program rank; neither is clearance.'),
   ('02', 'Resolve saved-home concerns',
    link('/mine',saved_text), '',
    'Review contract, flood, condition and sale-method checks.'),
   ('03', 'Prepare the next inspection',
    link('/inspections','Open inspection planner'), '',
    'Confirm inspection times and route before travelling.')]
 return ('<section class="buyer-focus" aria-label="Priorities for your first home">'
   '<div class="focus-heading"><div><p class="focus-kicker">Your buying decisions</p>'
   '<h2>Start with what matters</h2>'
   '<p>Target $800k · hard maximum $1m · house or townhouse · 3+ beds · up to 90 min to Parramatta.</p>'
   '</div><a class="focus-explain" href="/about">How recommendations work →</a></div>'
   '<div class="focus-steps">'+''.join(
     '<div class="focus-step"><span class="focus-step-num">'+i+'</span>'
     '<div><strong>'+title+'</strong><p>'+a+'</p>'+extra+'<small>'+desc+'</small></div></div>'
     for i,title,a,extra,desc in items)+'</div></section>')
def home(A):
 """Picture-first home page (18 Dec 2026): today's numbers, then cards for the AI picks, your homes and the program's best.
 The long market read and the counts sit in folded sections."""
 import ai_rank as AI,mine as MY,dailychanges as DC,look as LK,market_regime as MR
 from datetime import datetime
 rr,st=A.data();top=lambda g,n:sorted([r for r in rr if r['g']==g],key=lambda r:r['rank'])[:n]
 dtop,drest=DC.parts(A);captured=datetime.fromisoformat(st['current_search_run']);warnings=MY.warning_rows(A)
 picks=[(i,r) for i,p,r,s in AI.picks(A) if s=='same'][:8]
 b='<div class="heading today-heading"><div><h1>Today</h1><p class="muted">Search of '+E(D.fmt_day(captured))+' · '+E(D.fmt_time(captured))+'</p></div>'
 if warnings:b+=f'<a class="warnpill" href="#warn">⚠ {len(warnings)} on homes you follow</a>'
 b+='</div>'+buyer_focus(A,picks,warnings)+'<div class="hlao"><div class="hcol">'
 if picks:b+='<section class="lane2" id="aitop"><div class="row"><h2>AI picks — consider first</h2><a href="/ai">All AI picks &amp; reasons →</a></div>'+'<div class="vgrid">'+''.join(LK.card(A,r,ai=i) for i,r in picks)+'</div></section>'
 b+=LK.legend()+dtop
 mine=MY.homes(A)
 if mine:b+='<section class="lane2" id="mine"><div class="row"><h2>My homes ('+str(len(mine))+')</h2><a href="/mine">All '+str(len(mine))+' →</a></div>'+LK.grid(A,mine[:8])+'</section>'
 if warnings:b+=MY.warnings(A,warnings)
 ptop=sorted([r for r in rr if r.get('prank') and r.get('_inside')],key=lambda r:r['prank'])[:8]
 shown={r['_key'] for i,r in picks}|{r['_key'] for r in (mine or [])[:8]}
 same=[r for r in ptop if r['_key'] in shown];new=[r for r in ptop if r['_key'] not in shown]
 b+='<section class="lane2" id="progtop"><div class="row"><h2>Program’s top 8</h2><a href="/buyers">All ranked homes →</a></div>'
 if same:b+='<p class="alsoin">Already shown above: '+' · '.join(f'<a href="{E(A.propurl(r["_key"]))}">#{r["prank"]} {E(where(r)[0])}</a>' for r in same)+'</p>'
 b+=LK.grid(A,new)+'</section>'
 svg,n=scatter(A,rr)
 b+='<section class="panel"><div class="row"><h2>Cheaper and closer</h2><span class="muted">● house ■ townhouse · colour = crime</span></div><div class="scatter-wrap">'+svg+'</div></section>'
 b+=drest+'</div><aside class="hside">'+MR.widget(A)+LK.track(A)+LK.factors(A)+'</aside></div>'
 return A.page('Home',b)
SHOW=[('','All'),('safe','Lower crime'),('close','Under 45 min'),('cut','Price cut'),('school','Better schools'),('sold','Asking below last sale'),('value','Looks underpriced')]
def keep(A,r,show):
 if show=='sold':
  g=S.gain(A,r);return g is not None and g<=-.5
 s={x[0]:x[1] for x in signals(r)}
 return {'safe':s['Crime']=='good','close':s['Travel']=='good','cut':(r['_history'].get('net_pct') or 0)>=.5,'school':s['Schools']=='good','value':s['Value']=='good'}.get(show,True)
def chips(q,show):
 base={k:v[0] for k,v in q.items() if k not in('show','page') and v[0]}
 return '<div class="chips">'+''.join('<a'+(' class="on" aria-current="true"' if v==show else '')+' href="/buyers?'+E(urlencode({**base,**({'show':v} if v else {})}))+'">'+l+'</a>' for v,l in SHOW)+'</div>'
def pages(q,n,p,size=24):
 last=max(1,(n+size-1)//size);base={k:v[0] for k,v in q.items() if k!='page' and v[0]}
 a=lambda i,t:'<a class="button secondary" href="/buyers?'+E(urlencode({**base,'page':i}))+'">'+t+'</a>'
 return '<div class="pager">'+(a(p-1,'Previous') if p>1 else '<span></span>')+f'<span>Page {p} of {last}</span>'+(a(p+1,'Next') if p<last else '<span></span>')+'</div>' if last>1 else ''
