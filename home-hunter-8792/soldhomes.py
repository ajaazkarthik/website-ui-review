"""Sold homes on the site (owner ask, 16 Dec 2026: a Sold filter on Ranked homes, the usual home page for a sold home,
and the sale price set against every number we gave it).

Read only. Sources:
 - framework table monitor_tracked_home_sold (REA sold listings saved by the search's sold step, twice_weekly/rea_sold.py)
 - what we recorded before the sale: the home's row in the newest dated Family Home Review that still held it
   (reports/Family-Home-Review-<date>-<review>.html) and that review's history and assessment (monitor_home_decisions)
 - decision comparisons only from an exact campaign and strictly earlier source date. Retrospective model
   research is separate on /estimates and does not stand in for historical advice.
A home counts as sold only when a REA sold listing matched its full street address."""
import datetime as dt, html, json, re, sqlite3, threading
from contextlib import closing
E=lambda x:html.escape(str(x if x is not None else ''),quote=True)
LOCK=threading.Lock();CACHE={};ROWS={}
STATUS={'SOLD':'Sold','SOLD_PRICE_WITHHELD':'Sold, price withheld'}
def M(v):return f'${v:,.0f}' if isinstance(v,(int,float)) and v else None
def day(s):
 try:return dt.date.fromisoformat(str(s)[:10])
 except (TypeError,ValueError):return None
def nice(s):
 d=day(s);return f'{d:%-d %b %Y}' if d else (s or '')
def reports(A):
 """Dated Family Home Review files, newest first: [(path, date, short review id)]."""
 out=[]
 for p in A.ROOT.glob('reports/Family-Home-Review-*.html'):
  m=re.match(r'Family-Home-Review-(\d{4}-\d{2}-\d{2})-([0-9a-f]+)\.html$',p.name)
  if m:out.append((p,m.group(1),m.group(2)))
 return sorted(out,key=lambda t:t[1],reverse=True)
def rows_of(path, wanted=()):
 """Read only currently requested sold addresses from each historical report.
 Do not retain hundreds of irrelevant past-report dossiers in global memory."""
 from listing_facts import address_key
 sig=path.stat().st_mtime_ns
 selected=frozenset(wanted)
 cached=ROWS.get(path)
 if cached is None or cached[0]!=(sig,selected):
  m=re.search(r'<script type="application/json" id="data">(.*?)</script>',path.read_text(),re.S)
  matches=[]
  if m:
   raw=m.group(1);decoder=json.JSONDecoder();i=raw.find('[')+1
   if i<=0:raise ValueError('Report has no data array')
   n=len(raw)
   while i<n:
    while i<n and raw[i] in ' \t\r\n,':i+=1
    if i>=n or raw[i]==']':break
    item,i=decoder.raw_decode(raw,i)
    if not item.get('intake') and address_key(item.get('a','')) in selected:matches.append(item)
  ROWS[path]=((sig,selected),matches)
 return ROWS[path][1]
def tracked(A):
 with closing(sqlite3.connect(f'file:{A.DB.resolve()}?mode=ro',uri=True,timeout=10)) as c:
  c.row_factory=sqlite3.Row
  try:return [dict(x) for x in c.execute('select * from monitor_tracked_home_sold order by sold_date desc,address')]
  except sqlite3.Error:return []
def records(A):
 """One record per sold home, newest sale first. Each looks like a site home row (same fields the home page uses)
 built from the last report that held it, plus _sold (the sale), _was (its group then), _report and _review."""
 from listing_facts import address_key
 with LOCK:
  files=reports(A)
  sig=(A.DB.stat().st_mtime_ns,tuple((p.name,p.stat().st_mtime_ns) for p,_,_ in files),A.BASELINE.stat().st_mtime_ns if A.BASELINE.exists() else 0)
  if CACHE.get('sig')==sig:return CACHE['v']
  sold=[s for s in tracked(A) if s['status'] in STATUS];want={s['dwelling_key']:s for s in sold};found={}
  cur={}
  try:cur=json.loads(A.BASELINE.read_text())['properties']
  except (OSError,ValueError,KeyError):pass
  with closing(sqlite3.connect(f'file:{A.DB.resolve()}?mode=ro',uri=True,timeout=10)) as c:
   for path,date,short in files:
    left=[k for k in want if k not in found]
    if not left:break
    here={address_key(r['a']):r for r in rows_of(path,left)}
    rid=c.execute("select review_id from monitor_home_decisions where review_id like ? limit 1",(short+'%',)).fetchone()
    rid=rid[0] if rid else None
    for k in left:
     r=here.get(k)
     if not r:continue
     r=json.loads(json.dumps(r));h=a={}
     if rid:
      z=c.execute('select history,assessment from monitor_home_decisions where review_id=? and dwelling_key=?',(rid,k)).fetchone()
      if z:h,a=json.loads(z[0] or '{}'),json.loads(z[1] or '{}')
     r.update(_key=k,_was=r['g'],g='Sold',_report=path.name,_report_date=date,_review=rid or short,_history=h,_location=a.get('address_location',{}),
      _exact_location=a.get('address_resolved',False),_curated=cur.get(k),_current_analysis=False,_audit={},prank=None,_inside=False)
     found[k]=r
  out=[]
  for s in sold:
   k=s['dwelling_key'];r=found.get(k)
   if not r:  # sold, but no dated report held it: keep the sale with what the sold step saved
    r=dict(a=s['address'],g='Sold',_was=None,_key=k,_report=None,_report_date=None,_review=None,_history={},_location={},_exact_location=False,_curated=None,
     _current_analysis=False,_audit={},prank=None,_inside=False,lo=s['last_guide_low'],hi=s['last_guide_high'],b=[None,None,None],t='',data=[],url=s['source_url'],rank=None,
     yr=None,tr=None,trip=None,ratings=[None,None],warn='Sold before a dated report recorded it.',facts='')
   r['_sold']=s;out.append(r)
  CACHE.update(sig=sig,v=out);return out
def find(A,k):return next((r for r in records(A) if r['_key']==k),None)
def head(r):
 s=r['_sold'];p=M(s['sold_price'])
 return (f"Sold for {p} on {nice(s['sold_date'])}" if p else f"Sold on {nice(s['sold_date'])}, price withheld")
def retrospective(A,s):
 """Existing research cache only. Address/date/price match, not a frozen campaign or advice."""
 import accuracy as AC
 price=s.get('sold_price')
 if not isinstance(price,int) or price<=0:return ''
 found=[r for r in (AC.load() or {}).get('rows',[]) if r.get('k')==s.get('dwelling_key')
        and r.get('date')==s.get('sold_date') and r.get('price')==price]
 if len(found)!=1:return ''
 r=found[0]
 fields=(('Rebuilt fair value','est'),('Rebuilt opening','first'),('Rebuilt aim','aim'),('Rebuilt walk-away','walk'))
 items=''.join(f'<li>{E(label)}: {E(M(r.get(k)))}</li>' for label,k in fields if M(r.get(k)))
 if not items:return ''
 return ('<details class="sold-retrospective"><summary>Separate retrospective model check (not past advice)</summary>'
  '<p class="muted">These numbers were rebuilt after the sale. The research cache matches this address, reported sale date and price, but does not retain the listing ID. Do not count them as earlier advice.</p>'
  '<ul>'+items+'</ul></details>')

def retrospective_note(A,s,model):
 """The rebuilt numbers are shown in the verdict block when no plan was saved; say so instead of repeating them."""
 p=model.get('snapshot') or {}
 if not p.get('offer_aim'):return ''
 import accuracy as AC
 r=next((x for x in (AC.load() or {}).get('rows',[]) if x.get('k')==s.get('dwelling_key') and x.get('date')==s.get('sold_date')),None)
 if r and (r.get('first'),r.get('aim'),r.get('walk'))==(p.get('offer_first'),p.get('offer_aim'),p.get('walk_away')):
  v=r.get('est');sv=p.get('fair')
  vtxt=(f' Our value rebuilt: {M(int(v))}' + (f' (saved: {M(sv)}).' if sv and int(v)!=int(sv) else '.')) if v else ''
  return '<p class="muted">Rebuilt after the sale with the current rules, the opening, aim and walk-away come out the same.'+E(vtxt)+' The research cache matches this address, sale date and price, but does not keep the listing ID.</p>'
 return retrospective(A,s)

def panel(A,r):
 """On a sold detail, review what appears in the exact prior campaign, not today's hindsight."""
 import sold_review as SR,dailychanges as DC
 model=SR.models(A,[r])[0];s=model['sale']
 source=DC.safe_rea(s.get('source_url'),s.get('listing_id'))
 b=f'<section class="panel shsold" id="soldnow"><h2>{E(head(r))}</h2><p class="sold-source">Price and sale date reported on REA'
 if source:b+=f' · <a href="{E(source)}" rel="noopener noreferrer">REA listing {E(s["listing_id"])}</a>'
 if s.get('recorded_at'):b+=' · found '+E(SR.when(s['recorded_at'],clock=True))+' Sydney'
 b+='.</p>'+SR.panel(model)+retrospective_note(A,s,model)
 return b+'<p><a href="/changes">Back to daily changes</a> · <a href="/estimates#soldvs">See all recorded sale comparisons</a></p></section>'

def card(A,r,model=None):
 import sold_review as SR
 m=model or SR.models(A,[r])[0];s=m['sale'];link=E(A.propurl(r['_key']))
 return ('<article class="home shcard"><header><h2><a href="'+link+'">'+E(r['a'])+'</a></h2></header>'
         +'<p class="morning-sale"><strong>'+E(M(s.get('sold_price')) or 'Price undisclosed')+'</strong><span>REA sale date: '
         +E(nice(s.get('sold_date')))+'</span></p>'+SR.panel(m, rule=False)+'</article>')

def table(A,keys=()):
 """Compare all recorded sales without mixing with the retrospective report."""
 import sold_review as SR
 rr=[r for r in records(A) if not keys or r['_key'] in keys]
 if not rr:return ''
 ms=SR.models(A,rr)
 b='<section class="panel" id="soldvs"><h2>What was recorded before each sale</h2>'
 b+=SR.summary(ms,scope='the tracked sold list')
 b+='<details><summary>Show each matched sale and its dated evidence ('+str(len(rr))+')</summary><div class="homes sold-cards">'
 return b+''.join(card(A,r,model) for r,model in zip(rr,ms))+'</div></details></section>'
