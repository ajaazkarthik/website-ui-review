"""Newer sales on the same street that the stored NSW sales register does not hold yet (owner ask, 17 Dec 2026:
"check the recent 44 house, add this in recent sale" on 49 Vasanta Glade, Woodcroft).

Read only. Sources, all already saved by the framework:
 - monitor_liquidity_reconciled_sales, newest liquidity run (market_liquidity_agent.py): portal-reported sales,
   each with its sources (REA saved card, Domain profile ...)
 - monitor_tracked_home_sold (twice_weekly/rea_sold.py): REA sold listings for homes our search followed
Only sales after the register's newest contract date, on the same street and suburb, of the same kind (strata or house).
Layouts (bed / bath / car) come from the sale record or public_layouts.json, the same file the value model reads.
Owner's "Count them" (17 Dec 2026): for_model() feeds these sales to the value model (fair_value.py) until the register lists them."""
import datetime as dt, html, json, sqlite3, threading
from contextlib import closing
from pathlib import Path
E=lambda x:html.escape(str(x if x is not None else ''),quote=True)
HERE=Path(__file__).parent
LOCK=threading.Lock();CACHE={}
def _day(s):
 try:return dt.date.fromisoformat(str(s)[:10])
 except (TypeError,ValueError):return None
def _extra():
 """{registry address key: entry} from public_layouts.json (layout, optional area_m2 and source)."""
 from listing_facts import address_key
 f=HERE/'public_layouts.json'
 try:return {address_key(z['registry_address']):z for z in json.loads(f.read_text())}
 except (OSError,ValueError,KeyError):return {}
def load(root):
 """All reported sales: [dict(key,address,date,price,kind,beds,src,dom,method)], cached until the database changes."""
 db=root/'data/search_twice_weekly/listing_history.sqlite'
 pe=root/'data/pipeline_evidence.sqlite'
 sig=(db.stat().st_mtime_ns,(HERE/'public_layouts.json').stat().st_mtime_ns if (HERE/'public_layouts.json').exists() else 0,pe.stat().st_mtime_ns if pe.exists() else 0)
 with LOCK:
  if CACHE.get('sig')==sig:return CACHE['v']
  out={}
  with closing(sqlite3.connect(f'file:{db}?mode=ro',uri=True,timeout=30)) as c:
   try:
    run=c.execute('select run_id from monitor_liquidity_runs order by created_at desc limit 1').fetchone()
    for (p,) in (c.execute('select payload from monitor_liquidity_reconciled_sales where run_id=?',(run[0],)) if run else []):
     z=json.loads(p)
     if not z.get('price') or z.get('price_conflict'):continue
     ev=z.get('evidence') or []
     beds=next((e.get('beds') for e in ev if e.get('beds')),None)
     src=sorted({('Domain' if 'domain.com.au' in (e.get('source') or '') else 'REA' if 'realestate.com.au' in (e.get('source') or '') else 'PropRadar' if 'propradar' in (e.get('source') or '') else 'other') for e in ev})
     method=next((e.get('sale_method') for e in ev if e.get('sale_method')),'')
     out[(z['key'],z['sold_date'])]=dict(key=z['key'],address=z['address'],date=_day(z['sold_date']),price=int(z['price']),kind=z.get('kind') or '',beds=beds,src=', '.join(src)+' (reported sale)',dom=z.get('reported_dom_days'),method=method)
   except sqlite3.OperationalError:pass
   try:
    for k,a,stt,p,d in c.execute("select dwelling_key,address,status,sold_price,sold_date from monitor_tracked_home_sold where status='SOLD' and sold_price>0"):
     if (k,d) in out:continue
     kind=(c.execute('select property_type from listings where lower(address)=lower(?) order by last_seen desc limit 1',(a,)).fetchone() or [''])[0] or ''
     out[(k,d)]=dict(key=k,address=a,date=_day(d),price=int(p),kind=kind.lower(),beds=None,src='REA sold listing',dom=None,method='')
   except sqlite3.OperationalError:pass
  # His own auction notes (pipeline_evidence.sqlite), until the register shows the sale. Merged with a portal record of the same sale.
  ev=root/'data/pipeline_evidence.sqlite'
  if ev.exists():
   from twice_weekly import sales as T
   import re
   sk=lambda a:T.split_address(a or '')
   have={(sk(x['address']),x['date']):x for x in out.values() if sk(x['address'])}
   try:
    with closing(sqlite3.connect(f'file:{ev}?mode=ro',uri=True,timeout=30)) as c:
     for a,d,p in c.execute("select address,auction_date_local,final_price_aud from observed_property_auction_sales where status like 'SOLD%' and settled_in_nsw_vg=0 and final_price_aud>0"):
      a=re.sub(r'\s+NSW\s*\d{4}\s*$','',a or '',flags=re.I).strip();d=_day(d)
      x=have.get((sk(a),d))
      if x:x['src']=x['src'].replace(' (reported sale)','')+' and your auction note';continue
      out[(a.lower(),str(d))]=dict(key=a.lower(),address=a,date=d,price=int(p),kind='',beds=None,src='Your auction note',dom=None,method='auction')
   except sqlite3.OperationalError:pass
  v=[x for x in out.values() if x['date']]
  CACHE.update(sig=sig,v=v);return v
def for_model(root):
 """Reported sales for fair_value.Model (owner's "Count them", 17 Dec 2026): [(key, date, price, area or None, strata 1/0/None, source)].
 key is the register key fair_value builds from twice_weekly.sales.split_address."""
 from twice_weekly import sales as T
 from listing_facts import address_key
 ex=_extra();out=[]
 for z in load(root):
  p=T.split_address(z['address'])
  if not p or not p[2][1]:continue   # street type missing = address not split cleanly (e.g. locality left in the street name)
  sk=strata_kind(z['kind']);e=ex.get(address_key(z['address'])) or {}
  out.append(((p[0] or '',p[1] or '',p[2][0] or '',p[2][1] or '',p[3] or ''),z['date'],z['price'],e.get('area_m2'),None if sk is None else int(sk),z['src']))
 return sorted(out,key=lambda t:(t[1],t[0]))
def signature(root):
 import hashlib;return hashlib.sha1(repr(for_model(root)).encode()).hexdigest()[:16]
def strata_kind(kind):
 k=(kind or '').lower()
 return None if not k else not k.startswith('house')
def near(A,r,through):
 """Reported sales on this home's street, after the register's last contract date `through`, same kind, newest first."""
 from twice_weekly import sales as T
 p=T.split_address(r['a'])
 if not p:return []
 unit,house,(base,typ),sub=p;strata=r['t']!='house';ex=_extra();out=[]
 from listing_facts import address_key
 for z in load(A.ROOT):
  q=T.split_address(z['address'])
  if not q or q[3]!=sub or q[2][0]!=base or (typ and q[2][1] and q[2][1]!=typ):continue
  if q[0]==unit and q[1]==house:continue
  if through and z['date']<=through:continue
  sk=strata_kind(z['kind'])
  if sk is not None and sk!=strata:continue
  e=ex.get(address_key(z['address']))
  lay=list(e['layout']) if e else ([z['beds'],None,None] if z['beds'] else None)
  out.append(dict(z,lay=lay,area=(e or {}).get('area_m2'),layout_src=(e or {}).get('source','')))
 return sorted(out,key=lambda z:z['date'],reverse=True)
def lay_text(l):
 return ' / '.join(str(x) if x is not None else '–' for x in l) if l else 'Not known'
def table(A,r,through,where='value'):
 """HTML for the value panel: newer street sales, clearly kept apart from the register sales the estimate uses."""
 z=near(A,r,through)
 if not z:return ''
 M=lambda v:f'${v:,.0f}'
 tag='same complex or street' if r['t']!='house' else 'same street'
 b=('<h3 id="newer">Newer sales, not yet in the NSW register ('+str(len(z))+')</h3>'
  '<div class="table-scroll"><table><thead><tr><th>Address</th><th>Sold</th><th>Price</th><th>Bed / bath / car</th><th>Land</th><th>Source</th></tr></thead><tbody>')
 for s in z:
  extra=' · '.join(x for x in((s['method'] or '').title(),f"{s['dom']} days on market" if s.get('dom') else '') if x)
  b+=(f'<tr><td>{E(s["address"])}<small>{E(tag)}</small></td><td>{s["date"]:%-d %b %Y}</td><td><strong>{M(s["price"])}</strong></td>'
   f'<td>{E(lay_text(s["lay"]))}</td><td>{format(s["area"],".0f")+" m²" if s.get("area") else "–"}</td><td>{E(s["src"])}'+(f'<small>{E(extra)}</small>' if extra else '')+'</td></tr>')
 reg=through.strftime('%-d %b %Y') if through else 'its last update'
 b+=('</tbody></table></div><p class="muted">The NSW register we store runs to '+E(reg)+', so these sales are not in it yet. '
  +'The price estimate counts them as nearby sales until the register lists them (your choice, 17 Dec 2026). Prices come from the sale listings or your own notes.</p>')
 return b
