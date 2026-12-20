"""Street and aerial map shared by every page. Free NSW Government tiles, Leaflet served locally, stored coordinates only."""
import gzip,html,json,threading
from contextlib import closing
from urllib.parse import urlencode
import control_centre as cc
import listing_movement_map as LM
E=lambda x:html.escape(str(x if x is not None else ''),quote=True)
CACHE={};LOCK=threading.Lock()
def gmaps(address):return 'https://www.google.com/maps/search/?'+urlencode({'api':1,'query':address+' NSW Australia'})
def coords(A):
 """{key:((lon,lat),'exact'|'site')} using the same address checks as the price-movement map."""
 with closing(cc.ro()) as c:
  s=cc.state(c);sig=(s['inventory_review_id'],s['current_search_run'])
  with LOCK:
   if CACHE.get('sig')==sig:return CACHE['v']
   raw=c.execute('select json_gzip from monitor_documents join monitor_reviews on digest=document_digest where review_id=?',(s['inventory_review_id'],)).fetchone()
   ds=json.loads(gzip.decompress(raw[0]))['dossiers']
   def cache(t,w=''):
    if not c.execute('select 1 from sqlite_master where name=?',(t,)).fetchone():return {}
    return {k:json.loads(v) for k,v in c.execute('select dwelling_key,payload from '+t+w)}
   rec=cache('monitor_site_address_evidence'," where status='EXACT_MATCH'");sc=cache('monitor_address_scope_recovery');out={}
   try:
    import soldhomes as SH;extra=SH.records(A)
   except Exception:extra=[]
   older={}
   def dossier(r):
    d=ds.get(r['_key'])
    if d is not None or not r.get('_review'):return d or {}
    if r['_review'] not in older:
     try:
      z=c.execute('select json_gzip from monitor_documents join monitor_reviews on digest=document_digest where review_id=?',(r['_review'],)).fetchone()
      older[r['_review']]=json.loads(gzip.decompress(z[0]))['dossiers'] if z else {}
     except Exception:older[r['_review']]={}
    return older[r['_review']].get(r['_key'],{})
   for r in list(A.data()[0])+[x for x in extra if x.get('_key')]:
    xy,q=LM.point(dossier(r),rec,sc,r['_key'],r['a'])
    if xy:out[r['_key']]=(xy,q)
   CACHE.update(sig=sig,v=out);return out
def widget(points,label,cls='',layers=(),zoom=0,route=None):
 b=''
 if layers:b='<div class="maplayers" role="group" aria-label="Colour pins by"><span>Colour by</span>'+''.join(f'<button type="button" data-layer="{E(n)}" aria-pressed="{"true" if i==0 else "false"}">{E(n)}</button>' for i,n in enumerate(layers))+'</div>'
 ra=f' data-route="{E(json.dumps(route,separators=(",",":")))}"' if route else ''
 return b+f'<div class="realmap {cls}" role="region" aria-label="{E(label)}" data-zoom="{zoom}" data-points="{E(json.dumps(points,separators=(",",":")))}"{ra}><noscript>The map needs JavaScript.</noscript></div><script src="/vendor/leaflet.js" defer></script><script src="/real-map.js" defer></script>'
def pin(A,r,xy,q):
 import glance as G
 street,sub=G.where(r);sg=G.signals(r);b=[str(x) if x is not None else '–' for x in r['b']]
 return dict(y=round(xy[1],6),x=round(xy[0],6),n=A.badge(r) if r['g'] in('House','Townhouse') else '',t=street,s=(sub+' · ' if sub else '')+G.span(r),d=' · '.join((b+['–']*3)[i]+z for i,z in enumerate((' bed',' bath',' car'))),sig=[[n,l,v] for n,l,v,_ in sg if n!='Built'],u=A.propurl(r['_key']),g=gmaps(r['a']),q=q)
def mini(A,r):
 hit=coords(A).get(r['_key']);link='<p><a class="button secondary" href="'+E(gmaps(r['a']))+'" target="_blank" rel="noopener noreferrer">Open in Google Maps</a></p>'
 if not hit:return '<section class="panel" id="where"><h2>Where it is</h2><p>The exact position of this home is not confirmed yet.</p>'+link+'</section>'
 return '<section class="panel" id="where"><h2>Where it is</h2>'+widget([pin(A,r,*hit)],'Map of this home','mini',zoom=17)+('<p class="muted">The pin marks the development or street number, not the exact unit.</p>' if hit[1]!='exact' else '')+link+'</section>'
def render(A,q):
 rr,st=A.data();show=q.get('homes',['ranked'])[0];show=show if show in('ranked','all') else 'ranked'
 hs=[r for r in rr if (r['g'] in('House','Townhouse') if show=='ranked' else r['g']!='Under offer')];co=coords(A);on=[(r,*co[r['_key']]) for r in hs if r['_key'] in co];off=[r for r in hs if r['_key'] not in co]
 b='<div class="heading"><h1>Map of homes</h1></div><div class="chips">'+''.join(f'<a href="/map?homes={k}"'+(' class="on" aria-current="true"' if k==show else '')+f'>{t}</a>' for k,t in(('ranked','Ranked homes'),('all','All active homes')))+'</div>'
 b+=f'<p class="result-count">{len(on)} homes on the map'+(f' · {len(off)} without a confirmed position' if off else '')+'</p><section class="panel mapwrap">'+widget([pin(A,*x) for x in on],'Map of homes for sale','big',('Price','Travel','Crime','Schools'))
 import glance as G
 b+=G.key()+'<p class="muted">H3 or T2 on a pin is the program’s rank among houses or townhouses. Tap a pin for details. Switch to Aerial at the top right of the map. The exact unit is not confirmed for some pins.</p></section>'
 if off:b+='<details class="panel"><summary>Homes without a confirmed position ('+str(len(off))+')</summary>'+''.join('<p><a href="'+E(A.propurl(r['_key']))+'">'+E(r['a'])+'</a></p>' for r in off)+'</details>'
 return A.page('Map of homes',b)
