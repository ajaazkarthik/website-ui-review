"""Project-wide read-only views. Schedule changes are the sole operational mutation."""
import collections, datetime, json, os, re, sqlite3, subprocess, time
from contextlib import closing
from pathlib import Path
from urllib.parse import urlencode, urlsplit
import scheduler
import criteria_page as CP
import visuals as V
import suburb_movements as SM
import listing_movement_map as LM
import presentation as P
A=None
def init(app):
 global A
 A=app
def E(x):return A.esc(x)
def link(path,label,cls='',**q):
 c=' class="'+E(cls)+'"' if cls else ''
 return '<a'+c+' href="'+E(path+('?' + urlencode(q) if q else ''))+'">'+E(label)+'</a>'
def get(q,k,d=''):return q.get(k,[d])[0]
def ro(p=None):
 c=sqlite3.connect((p or A.DB).resolve().as_uri()+'?mode=ro',uri=True,timeout=5)
 c.row_factory=sqlite3.Row;c.execute('PRAGMA query_only=ON');return c
def state(c):return dict(c.execute('select name,value from monitor_state'))
def money(n):return A.money(n)
def guide(lo,hi):return money(lo)+(' – '+money(hi) if hi is not None and hi!=lo else '')
def title(h,desc=''):return '<div class="heading"><div><p class="eyebrow">Project control centre</p><h1>'+E(h)+'</h1><p class="muted">'+E(desc)+'</p></div></div>'
def panel(h,b):return '<section class="panel"><h2>'+E(h)+'</h2>'+b+'</section>'
def stat(n,label,href):
 return '<a class="stat" href="'+E(href)+'"><strong>'+E(n)+'</strong><span>'+E(label)+'</span></a>'
def table(head,rows):
 return '<div class="table-scroll"><table><thead><tr>'+''.join('<th>'+E(x)+'</th>' for x in head)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+str(x)+'</td>' for x in row)+'</tr>' for row in rows)+'</tbody></table></div>'
def opt(v,l,s):return A.option(v,l,s)
def cell(v):
 if v is None:return '<span class="muted">Not available</span>'
 if isinstance(v,bytes):return E('Binary archive ('+str(len(v))+' bytes); metadata only')
 if not isinstance(v,str):return E(v)
 if len(v)>180:
  return '<details class="cell-detail"><summary>'+E(v[:130])+'…</summary><pre>'+E(v[:65000])+('</pre><p class="muted">Preview limited to 65,000 characters.</p>' if len(v)>65000 else '</pre>')+'</details>'
 return E(v)
def bars(items):
 maxn=max([n for l,n in items]+[1])
 return '<div class="bars">'+''.join('<div class="bar"><span>'+E(l)+'</span><meter min="0" max="'+str(maxn)+'" value="'+str(n)+'">'+str(n)+'</meter><strong>'+E(n)+'</strong></div>' for l,n in items)+'</div>'
def pager(path,q,total,p,size=75):
 pages=max(1,(total+size-1)//size);q={k:v[0] for k,v in q.items() if k!='page'}
 return '<div class="pager"><span>Page '+str(p)+' of '+str(pages)+' · '+str(total)+' records</span>'+ (link(path,'← Previous',**q,page=p-1) if p>1 else '')+(link(path,'Next →',**q,page=p+1) if p<pages else '')+'</div>'
def page_num(q): 
 try:return max(1,min(100000,int(get(q,'page','1'))))
 except ValueError:return 1
def card_scope(c,s):
 return [dict(x) for x in c.execute("""select c.*,l.url,l.first_seen,l.last_seen,g.reason as gate_reason,g.lane,g.dwelling_key from monitor_search_cards c left join listings l on l.listing_id=c.listing_id left join monitor_intake_gate g on g.run_at=c.run_at and g.listing_id=c.listing_id where c.run_at=?""",(s['current_search_run'],))]
def links(c,s):
 out=collections.defaultdict(set)
 for lid,k in c.execute('select q.listing_id,i.dwelling_key from monitor_review_links q join monitor_review_inputs i on i.review_id=q.review_id and i.input_number=q.input_number where q.review_id=? and i.dwelling_key is not null',(s['inventory_review_id'],)):
  out[lid].add(k)
 return out
def decision_map(c,s):
 out={k:(g,json.loads(h),json.loads(a)) for k,g,h,a in c.execute('select dwelling_key,disposition,history,assessment from monitor_home_decisions where review_id=?',(s['inventory_review_id'],))}
 for k,z in A.G.S.recorded(A).items():
  if k in out and z['year']<1996 and out[k][0] in ('House','Townhouse'):out[k]=('Older dwelling',)+tuple(out[k][1:])
 return out
def card_group(r,ln,dec):
 keys=ln.get(r['listing_id'],set());k=next(iter(keys)) if len(keys)==1 else None
 if k in dec:return dec[k][0],k
 return {'NO_NUMERIC_PRICE':'No numeric price','NO_USABLE_ADDRESS':'Address unavailable','CRIME_THRESHOLD':'Suburb threshold','ABOVE_LOWER_GUIDE_CAP':'Above cap','ELIGIBLE':'Not linked to assessment'}.get(r.get('gate_reason'),'Not assessed'),None
def home():
 with closing(ro()) as c:
  s=state(c);current=c.execute('select count(*) from monitor_search_cards where run_at=?',(s['current_search_run'],)).fetchone()[0];hist=c.execute('select count(*) from listings').fetchone()[0];observed=c.execute('select count(*) from observations').fetchone()[0];d=decision_map(c,s)
  groups=collections.Counter(g for g,_,_ in d.values())
  reductions=sum(bool(h.get('counts',{}).get('drop')) for g,h,a in d.values())
  active_moves=[{'pct':h.get('net_pct'),'address':a['a'],'url':link('/property',a['a'],key=k)} for k,(g,h,a) in d.items() if g!='Under offer']
  raw=c.execute('select count(*) from monitor_campaign_events').fetchone()[0]
  latest=c.execute('select payload from monitor_liquidity_runs order by created_at desc limit 1').fetchone();sales=json.loads(latest[0]) if latest else {}
 active=len(d)-groups['Under offer'];rank=groups['House']+groups['Townhouse']
 body=title('Home Hunter control centre','Everything in one place · latest stored capture '+s['current_search_run'])
 body+='<div class="stats">'+stat(f'{active:,}','Active assessed dwellings','/buyers?group=all')+stat(f'{current:,}','Latest captured listing cards','/inventory')+stat(f'{hist:,}','All tracked listing IDs','/inventory?scope=history')+stat(f'{rank:,}','Ranked homes','/buyers')+'</div>'
 body+='<div class="dashboard-grid visual-grid">'+panel('Active homes · net price direction',V.donut(active_moves)+V.legend()+'<p>'+link('/suburbs','Explore suburb price movements')+'</p>')+panel('Buying shortlist',V.countbars([('Ranked houses',groups['House'],'blue'),('Ranked townhouses',groups['Townhouse'],'teal'),('Other active',active-rank,'flat'),('Under offer',groups['Under offer'],'amber')]))+'</div>'
 body+='<div class="dashboard-grid">'+panel('Find your next home','<p>Compare current recommendations and open the original buyer assessments. Review pending properties without mixing them into ranked lists.</p>'+link('/buyers','Browse recommended houses and townhouses')+'<p>'+link('/buyers','Other active properties',group='other')+' · '+link('/buyers','Under offer',group='Under offer')+'</p>')+panel('Price movements','<p><strong>'+str(reductions)+'</strong> assessed dwellings with at least one recorded reduction. <strong>'+str(raw)+'</strong> raw campaign price-change events in the separate historical observation view.</p>'+link('/movements','Explore price reductions and increases'))+panel('Market intelligence','<p><strong>'+str(sales.get('reported_sales','Not available'))+'</strong> reconciled reported sale records; <strong>'+str(sales.get('registered_layout_verified_sample','Not available'))+'</strong> registered layout-qualified comparables. Samples, not market totals.</p>'+link('/market','Explore sales and liquidity'))+panel('Project operations','<p>View actual launchd schedules, last exit codes, run receipts and pipeline steps. Change frequency or time from the scheduler.</p>'+link('/schedules','Schedules & runs')+' · '+link('/coverage','Evidence coverage')+' · '+link('/database','Database explorer'))+'</div>'
 body+=panel('Assessment groups',bars([(A.TITLES.get(g,g),groups[g]) for g in A.ORDER if groups[g]])+'<p class="muted">Group totals count assessed dwellings, not advertising campaigns. Historical listing IDs include older apartment searches and are not current stock.</p>')
 return A.page('Control centre',body)
def inventory(q):
 ranks={x['_key']:x['rank'] for x in A.data()[0]}
 scope=get(q,'scope','current');query=get(q,'q')[:120].strip();typ=get(q,'type');group=get(q,'group');sort=get(q,'sort','address');p=page_num(q);size=75
 with closing(ro()) as c:
  s=state(c);d=decision_map(c,s);ln=links(c,s);cards=card_scope(c,s);current={r['listing_id']:r for r in cards}
  if scope=='history':
   rows=[dict(r) for r in c.execute('select * from listings')]
   obs={}
   for r in c.execute('select listing_id,price_low,price_high,price_text,seen_at from observations order by seen_at,source'):obs[r['listing_id']]=dict(r)
   for r in rows:
    lid=r['listing_id'];r.update(obs.get(lid,{}));r.update(current.get(lid,{}))
  else:scope='current';rows=cards
  for r in rows:
   r['present']=r['listing_id'] in current
   r['group'],r['key']=card_group(r,ln,d) if r['present'] else ('Not in latest capture',None)
   r['rank']=ranks.get(r['key'],d[r['key']][2].get('scorerank',0)) if r['key'] else 0
  groups=collections.Counter(r['group'] for r in rows);types=sorted({(r.get('property_type') or 'Unknown').casefold() for r in rows})
  total_scope=len(rows)
  rows=[r for r in rows if (not query or query.casefold() in ((r.get('address') or '')+' '+(r.get('suburb') or '')+' '+r['listing_id']).casefold()) and (not typ or (r.get('property_type') or 'Unknown').casefold()==typ) and (not group or r['group']==group)]
  if sort=='price':rows.sort(key=lambda r:(r.get('price_low') or float('inf'),r['listing_id']))
  elif sort=='new':rows.sort(key=lambda r:(r.get('last_seen') or '',r['listing_id']),reverse=True)
  else:rows.sort(key=lambda r:((r.get('address') or '').casefold(),r['listing_id']))
  p=min(p,max(1,(len(rows)+size-1)//size));visible=rows[(p-1)*size:p*size]
 body=title('Listing inventory',f'{total_scope:,} listing IDs in this scope · {s["current_search_run"]}')
 body+='<div class="tabs">'+link('/inventory','Latest capture',cls='on' if scope=='current' else '',scope='current')+link('/inventory','All historical listing IDs',cls='on' if scope=='history' else '',scope='history')+link('/buyers','Buyer rankings')+'</div>'
 body+='<div class="callout">Each listing ID opens its own source record. Multiple advertising campaigns can link to the same assessed dwelling. Absence from a newer search is not proof of sale, withdrawal or relisting.</div>'
 body+='<form class="filters" action="/inventory"><input type="hidden" name="scope" value="'+E(scope)+'"><label>Address, suburb or listing ID<input name="q" value="'+E(query)+'"></label><label>Dwelling type<select name="type">'+opt('','All types',typ)+''.join(opt(t,t.title(),typ) for t in types)+'</select></label><label>Assessment group<select name="group">'+opt('','All groups',group)+''.join(opt(g,A.TITLES.get(g,g)+' ('+str(n)+')',group) for g,n in groups.items())+'</select></label><label>Sort<select name="sort">'+''.join(opt(v,l,sort) for v,l in [('address','Address'),('price','Lowest guide'),('new','Last observed')])+'</select></label><button>Apply filters</button></form>'
 body+=pager('/inventory',q,len(rows),p,size)
 body+=table(['Address / listing ID','Type / layout','Guide','Assessment','Last observed'],[[link('/listing',r.get('address') or 'Address not published',id=r['listing_id'])+'<small class="subline">'+E(r['listing_id'])+'</small>',E((r.get('property_type') or 'Not available').replace('_',' ').title())+'<small class="subline">'+E('/'.join(str(r.get(k) or '–') for k in ('beds','baths','cars')) )+'</small>',E(guide(r.get('price_low'),r.get('price_high'))),link('/property',A.TITLES.get(r['group'],r['group'])+(' · program’s rank '+str(r['rank']) if r['rank'] and r['group'] in ('House','Townhouse') else ''),key=r['key']) if r['key'] else E(r['group']),E(r.get('last_seen') or r.get('run_at'))] for r in visible])
 body+=pager('/inventory',q,len(rows),p,size)
 return A.page('Inventory',body)
def record_dict(d):
 return '<dl class="facts evidence">'+''.join('<div><dt>'+E(k.replace('_',' ').title())+'</dt><dd>'+cell(v)+'</dd></div>' for k,v in d.items())+'</dl>'
def listing_key(lid):
 """Return the single linked property key for a listing ID, or None."""
 lid=str(lid or '').strip()
 if not lid or len(lid)>32:return None
 try:
  with closing(ro()) as c:
   s=state(c);d=decision_map(c,s);ln=links(c,s);keys=set(ln.get(lid,set()))
   if not keys:
    row=c.execute('select address from listings where listing_id=?',(lid,)).fetchone()
    if row and row['address']:
     k=A.address_key(row['address'])
     if k in d and lid in {str(i) for i in d[k][2].get('ids',[])}:keys={k}
   if len(keys)==1:
    k=next(iter(keys))
    if k in d:return k
 except Exception:
  return None
 return None
def listing(q):
 lid=get(q,'id')
 if not lid or len(lid)>32:return None
 with closing(ro()) as c:
  s=state(c);l=c.execute('select * from listings where listing_id=?',(lid,)).fetchone();cards=[dict(x) for x in c.execute('select * from monitor_search_cards where listing_id=? order by run_at desc',(lid,))];obs=[dict(x) for x in c.execute('select * from observations where listing_id=? order by seen_at desc,source',(lid,))]
  if not l and not cards:return None
  l=dict(l) if l else {};r=cards[0] if cards else {};cur=bool(r.get('run_at')==s['current_search_run']);d=decision_map(c,s);ln=links(c,s);keys=ln.get(lid,set())
  if not keys and l.get('address'):
   k=A.address_key(l['address'])
   if k in d and lid in {str(i) for i in d[k][2].get('ids',[])}:keys={k}
  gates=[dict(x) for x in c.execute('select * from monitor_intake_gate where listing_id=? order by run_at desc',(lid,))]
  desc=[dict(x) for x in c.execute('select listing_id,captured_at,coverage,source,description from monitor_listing_detail_captures where listing_id=? order by captured_at desc',(lid,))]
  other={}
  if len(keys)==1 and next(iter(keys)) in d:
   k=next(iter(keys));g,h,a=d[k];other={'key':k,'g':g,'h':h,'a':a}
 body='<p>'+link('/inventory','← Back to inventory')+'</p>'+title(l.get('address') or r.get('address') or 'Address not published','Listing '+lid+' · '+('Present in latest capture' if cur else 'Historical listing; not present in latest capture'))
 if other:body+='<div class="callout"><strong>Linked dwelling:</strong> '+link('/property','Open full buyer assessment, facts and feedback',key=other['key'])+' · '+E(A.TITLES.get(other['g'],other['g']))+'</div>'
 elif len(keys)>1:body+='<div class="callout">Multiple linked dwelling identities; no automatic assessment link.</div>'
 else:body+='<div class="callout">No current individual buyer assessment for this listing. Missing information is not clearance.</div>'
 if cur:
  bits=[str(r.get('property_type') or '').title() or 'Home']
  if r.get('beds') is not None:bits.append(f"{r['beds']} bed")
  if r.get('baths') is not None:bits.append(f"{r['baths']} bath")
  if r.get('cars') is not None:bits.append(f"{r['cars']} car")
  if r.get('inspection'):bits.append('Inspect: '+str(r['inspection']))
  if r.get('auction'):bits.append('Auction')
  if r.get('run_at'):bits.append('Captured '+str(r['run_at'])[:10])
  body+=panel('Latest captured listing','<p class="price">'+E(guide(r.get('price_low'),r.get('price_high')))+'</p><p class="listing-summary-line">'+E(' · '.join(bits))+'</p>')
 if obs:
  o=obs[0];body+=panel('Latest observed guide','<p class="price">'+E(o.get('price_text') or guide(o['price_low'],o['price_high']))+'</p><p>'+E(o['seen_at'])+' · '+E(o['source'])+'</p>')
 if l.get('url') and urlsplit(l['url']).scheme=='https' and urlsplit(l['url']).hostname in ('realestate.com.au','www.realestate.com.au'):body+='<p><a href="'+E(l['url'])+'" target="_blank" rel="noopener noreferrer">Original listing ↗</a></p>'
 body+=panel('Listing facts',record_dict(l))
 body+=panel('Linked database records','<p>'+link('/database','All listing observations',db='main',table='observations',column='listing_id',value=lid)+' · '+link('/database','All source search cards',db='main',table='monitor_search_cards',column='listing_id',value=lid)+('</p><p>'+link('/database','Dwelling field evidence',db='main',table='monitor_dwelling_field_state',column='dwelling_key',value=other['key'])+' · '+link('/database','Site-context records',db='main',table='monitor_site_context_evidence',column='dwelling_key',value=other['key']) if other else '')+'</p>')
 if other:body+=panel('Current dwelling facts and price history',V.change(other['h'].get('net_pct'))+V.history(other['h'].get('events',[]))+record_dict({k:other['a'].get(k) for k in ('year','age_source','tr','station','bus','condition','reasons','contract_blockers')})+history_table(other['h'].get('events',[]))+'<p>'+link('/property','Open complete evidence and recommendation',key=other['key'])+'</p>')
 raw_events=[[o['seen_at'],'observed',o['price_low'],o['price_high'],o['source']] for o in reversed(obs)]
 body+=panel('Campaign price timeline',V.history(raw_events)+history_table(raw_events)+'<details><summary>Raw collection observations (including unchanged dates)</summary>'+table(['Observed','Source','Guide','Status / banner'],[[E(x['seen_at']),E(x['source']),E(x['price_text'] or guide(x['price_low'],x['price_high'])),E(x.get('banner') or 'Not stated')] for x in obs])+'</details>' if obs else '<p>No stored campaign observations.</p>')
 body+=panel('Search captures', ''.join('<details><summary>'+E(x['run_at'])+' · '+E(guide(x['price_low'],x['price_high']))+'</summary>'+record_dict(x)+'</details>' for x in cards) or '<p>No captured search cards.</p>')
 body+=panel('Intake screening history',''.join('<details><summary>'+E(x['run_at'])+' · '+E(x['reason'])+'</summary>'+record_dict(x)+'</details>' for x in gates) or '<p>No intake screening record.</p>')
 body+=panel('Captured descriptions',''.join('<details><summary>'+E(x['captured_at'])+' · '+E(x['coverage'])+'</summary>'+record_dict(x)+'</details>' for x in desc) or '<p>No captured full description.</p>')
 return A.page('Listing details',body)
def history_table(events):
 visible=[x for x in P.buyer_events(events) if x[0] and x[1]!='end of id']
 def event(x):
  k='down' if x[1]=='drop' else 'up' if x[1]=='rise' else 'flat'
  return '<span class="trend '+k+'">'+E(P.label(x[1]))+'</span>'
 return table(['Date','Event','Lower guide','Upper guide','Source / campaign'],[[E(P.date_text(x[0])),event(x),E(money(x[2])),E(money(x[3])),E(x[4])] for x in visible]) if visible else '<p>No dated price events.</p>'

def movements(q):
 scope=get(q,'scope','assessed');move=get(q,'move','any');query=get(q,'q')[:120];p=page_num(q);size=75;status=get(q,'status','all')
 with closing(ro()) as c:
  s=state(c);d=decision_map(c,s);current={r['listing_id'] for r in card_scope(c,s)}
  rr=[]
  if scope=='assessed':
   for k,(g,h,a) in d.items():
    co=h.get('counts',{});events=h.get('events',[]);recent=next((x[0] for x in reversed(events) if x[1] in ('drop','rise','mixed','withdrawn','relisted','withheld')),None)
    rr.append(dict(address=a['a'],url=link('/property',a['a'],key=k),group=g,active=g!='Under offer',drop=co.get('drop',0),rise=co.get('rise',0),other=sum(co.get(z,0) for z in ('mixed','withdrawn','relisted','withheld')),pct=h.get('net_pct'),low=a.get('lo'),high=a.get('hi'),initial=h.get('initial'),recent=recent,events=events,current_cuts=h.get('current',0),last=h.get('last')))
  else:
   scope='history' if scope=='history' else 'current'; ls=[dict(x) for x in c.execute('select * from listings')]
   obs=collections.defaultdict(list);ev=collections.defaultdict(list)
   for x in c.execute('select listing_id,seen_at,source,price_low,price_high from observations order by seen_at,source'):obs[x['listing_id']].append(x)
   for x in c.execute('select listing_id,seen_at,source,price_low,price_high,event_type from monitor_campaign_events order by seen_at,source'):ev[x['listing_id']].append(x)
   for l in ls:
    lid=l['listing_id'];present=lid in current
    if scope=='current' and not present:continue
    os_=obs[lid];es=ev[lid];nums=[o for o in os_ if o['price_low'] is not None];first=nums[0]['price_low'] if nums else None;last=os_[-1] if os_ else {};low=last['price_low'] if os_ else None
    co=collections.Counter(x['event_type'] for x in es)
    rr.append(dict(address=l.get('address') or lid,url=link('/listing',l.get('address') or lid,id=lid),group='In latest capture' if present else 'Not in latest capture',active=present,drop=co['DECREASE'],rise=co['INCREASE'],other=sum(co[x] for x in ('UPPER_BOUND_CHANGE','PRICE_RESTORED','PRICE_WITHHELD')),pct=round((first-low)/first*100,2) if first and low is not None else None,low=low,high=last['price_high'] if os_ else None,initial=first,recent=es[-1]['seen_at'] if es else None,events=[[x['seen_at'],'observed',x['price_low'],x['price_high'],x['source']] for x in os_],current_cuts=None,last=es[-1]['event_type'] if es else None))
 scope_rows=[r for r in rr if (not query or query.casefold() in r['address'].casefold()) and (status!='active' or r['active'])]
 counts=[('With reductions',sum(r['drop']>0 for r in scope_rows)),('With increases',sum(r['rise']>0 for r in scope_rows)),('Other changes',sum(r['other']>0 for r in scope_rows)),('No recorded changes',sum(not(r['drop'] or r['rise'] or r['other']) for r in scope_rows))]
 total=len(scope_rows);rr=[r for r in rr if (not query or query.casefold() in r['address'].casefold()) and (status!='active' or r['active']) and (move=='all' or move=='any' and (r['drop'] or r['rise'] or r['other']) or move=='down' and r['drop'] or move=='up' and r['rise'] or move=='other' and r['other'] or move=='netdown' and V.direction(r['pct'])=='down' or move=='netup' and V.direction(r['pct'])=='up' or move=='flat' and V.direction(r['pct'])=='flat' or move=='unknown' and V.direction(r['pct'])=='unknown')]
 sort=get(q,'sort','drop');rr.sort(key=lambda r: (-(r['pct'] if r['pct'] is not None else -999999),r['address']) if sort=='pct' else ((r['pct'] if r['pct'] is not None else 999999),r['address']) if sort=='pctup' else (-(r['rise'] if sort=='rise' else r['drop']),-(r['pct'] or 0),r['address']))
 p=min(p,max(1,(len(rr)+size-1)//size))
 body=title('Price movements','Independent view of asking-price history — not sale prices or buyer rankings')
 body+='<div class="mv-ctas"><a class="button" href="/suburbs">Explore price movements by suburb →</a><a class="button" href="/listing-map">Individual property movement map →</a></div>'
 body+='<div class="tabs">'+link('/movements','Unified dwelling histories',cls='on' if scope=='assessed' else '',scope='assessed')+link('/movements','Latest listing campaigns',cls='on' if scope=='current' else '',scope='current')+link('/movements','All historical campaigns',cls='on' if scope=='history' else '',scope='history')+'</div>'
 body+='<div class="callout">'+('Uses frozen DropBee history plus subsequent verified REA events from the canonical dwelling history. Relisting, increases, withdrawals and withheld/mixed changes are separate; a lower guide is not a sale price.' if scope=='assessed' else 'Raw listing-ID observations only. This is a separate scope, not added to the unified dwelling totals. Campaign counts can include repeated or overlapping source observations; do not treat them as confirmed unique seller events.')+'</div>'
 body+='<div class="dashboard-grid visual-grid">'+panel('Net lower-guide direction',V.donut(scope_rows)+V.legend())+panel('Recorded event groups',V.countbars([(label,n,k) for (label,n),k in zip(counts,('down','up','amber','flat'))])+'<p class="chart-caption">Event groups can overlap. Net direction is a separate calculation.</p>')+'</div>'+V.top_moves(scope_rows)
 unit='assessed dwellings (exact-property histories)' if scope=='assessed' else 'listing campaigns (one per listing ID)'
 scope_label=('active only, excluding under offer' if status=='active' else 'including under offer') if scope=='assessed' else ('latest capture only' if scope=='current' or status=='active' else 'all historical captures')
 body+='<p class="muted">Movement overview · '+E(f'{total:,} {unit}; {scope_label}.')+' Latest search: '+E(s.get('current_search_run'))+'. Net change spans first to latest recorded guide, not the seven-day trend. Charts reflect address and status filters, before event/direction filtering. Negative price change is green; positive is red.</p>'
 body+='<form class="filters" action="/movements"><input type="hidden" name="scope" value="'+E(scope)+'"><label>Address / suburb<input name="q" value="'+E(query)+'"></label><label>Movement<select name="move">'+''.join(opt(v,l,move) for v,l in [('any','Any change'),('netdown','Net price decreases'),('netup','Net price increases'),('down','Any reduction event'),('up','Any increase event'),('other','Other changes'),('flat','No net change recorded'),('unknown','Unknown'),('all','All records')])+'</select></label><label>Scope<select name="status">'+opt('all','All in selected dataset',status)+opt('active','Active / latest capture only',status)+'</select></label><label>Sort<select name="sort">'+''.join(opt(v,l,sort) for v,l in [('drop','Most reductions'),('rise','Most increases'),('pct','Largest net lower-guide reduction %'),('pctup','Largest net price increase %')])+'</select></label><button>Apply filters</button></form>'
 body+=pager('/movements',q,len(rr),p,size)
 mv_head=['Property','Status','First / current lower guide','Cuts / rises / other','Net lower-guide change','Price history / latest change']
 mv_rows=[]
 for r in rr[(p-1)*size:p*size]:
  cells=[r['url'],E(A.TITLES.get(r['group'],r['group'])),E(money(r['initial']))+' → '+E(money(r['low']))+'<small class="subline">Upper: '+E(money(r['high']))+'</small>',E(str(r['drop'])+' / '+str(r['rise'])+' / '+str(r['other']))+('<small class="subline">'+E(r['current_cuts'])+' current-campaign cuts</small>' if r['current_cuts'] is not None else ''),V.change(r['pct'])+V.diverging(r['pct']),V.history(r['events'],small=True)+('<small class="subline">'+E(r['recent'])+'</small>' if r['recent'] else '')]
  mv_rows.append('<tr class="mv-summary-row">'+''.join('<td>'+str(x)+'</td>' for x in cells)+'</tr>')
  ev_vis=P.buyer_events(r['events'])
  if ev_vis:
   mv_rows.append('<tr class="mv-drawer-row"><td colspan="6"><details class="row-fold"><summary>Full timeline ('+str(len(ev_vis))+' events)</summary><div class="mv-drawer-grid"><div class="mv-chart">'+V.history(r['events'])+'</div><div class="mv-events">'+history_table(r['events'])+'</div></div></details></td></tr>')
 body+='<div class="table-scroll"><table class="mv-table"><thead><tr>'+''.join('<th>'+E(x)+'</th>' for x in mv_head)+'</tr></thead><tbody>'+''.join(mv_rows)+'</tbody></table></div>'
 body+=pager('/movements',q,len(rr),p,size);return A.page('Price movements',body)
def schedules(token,message=''):
 body=title('Schedules & runs','Actual Mac launchd configuration · Australia/Sydney local time')
 if message:body+='<div class="callout success">'+E(message)+'</div>'
 body+='<div class="callout">Calendar changes are applied only when you explicitly save. Existing commands and source permissions are unchanged. Active jobs block changes; backups and rollback protect the previous schedule. The saved-list refresh remains fixed until its existing coordination guard is redesigned.</div>'
 for job in scheduler.JOBS:
  j=scheduler.info(job);h,m,ds=scheduler.normal_calendar(j['schedule'])
  status_box='<div class="sched-status"><p><strong>'+E(scheduler.label(j['schedule']))+'</strong></p><p class="muted">Loaded: '+E('Yes' if j['loaded'] else 'No')+' · '+E(j['state'])+' · runs: '+E(j['runs'])+' · last exit: '+E(j['exit'])+'</p><p class="sched-log-link">'+link('/job-log','View latest job log →',job=job)+'</p></div>'
  if job!='weekly':
   form_box='<form method="post" action="/schedule-change" class="feedbackform"><input type="hidden" name="csrf" value="'+E(token)+'"><input type="hidden" name="job" value="'+job+'"><input type="hidden" name="digest" value="'+E(j['digest'])+'"><label>Run time<input type="time" name="time" value="'+f'{h:02}:{m:02}'+'" required></label><fieldset><legend>Run on selected days (select all seven for daily)</legend><div class="weekdays">'+''.join('<label><input type="checkbox" name="day" value="'+str(d)+'"'+(' checked' if d in ds else '')+'>'+E(scheduler.DAYS[d])+'</label>' for d in (1,2,3,4,5,6,0))+'</div></fieldset><label class="check"><input type="checkbox" name="confirm" value="yes" required> Apply this schedule to the existing job</label><button>Save schedule</button></form>'
   out='<div class="split-2 sched-grid"><div>'+status_box+(CP.summary(__import__(__name__)) if job=='search' else '')+'</div><div>'+form_box+'</div></div>'
  else:
   out='<div class="split-2 sched-grid"><div>'+status_box+'</div><div><p class="callout">Read-only calendar: Monday coordination dependency in the current runner.</p></div></div>'
  body+=panel(j['name'],out)
 body+=panel('Recent search pipeline runs',run_receipts())
 body+=panel('Saved-list refresh receipt',read_json_panel(A.ROOT/'data/pipeline_run_current.json'))
 return A.page('Schedules and runs',body)
def read_json_panel(p):
 try:
  j=json.loads(p.read_text())
  if 'steps' in j:
   return '<p class="muted">Started '+E(j.get('started'))+' · '+E('Complete' if j.get('completed') else 'Incomplete / not confirmed')+'</p>'+table(['Step','Status','Seconds'],[[E(' '.join(x['step']) if isinstance(x['step'],list) else x['step']),E(x.get('status')),E(x.get('seconds'))] for x in j['steps']])
  return '<pre>'+E(json.dumps(j,ensure_ascii=False,indent=2)[:20000])+'</pre>'
 except (OSError,ValueError):return '<p>No receipt available.</p>'
def run_receipts():
 p=A.ROOT/'data/search_twice_weekly/runs.jsonl'
 try:lines=p.read_text().splitlines()[-30:]
 except OSError:return '<p>No run receipts.</p>'
 out=[]
 for line in reversed(lines):
  try:r=json.loads(line)
  except ValueError:continue
  out.append('<details><summary>'+E(r.get('started'))+' · '+('<span class="trend '+('down' if r.get('ok') else 'up')+'">'+E('Succeeded' if r.get('ok') else 'Failed / incomplete')+'</span>')+'</summary><p>Finished: '+E(r.get('finished'))+'</p>'+table(['Step','Status','Seconds'],[[E(x.get('step')),E(x.get('status')),E(x.get('seconds'))] for x in r.get('steps',[])])+'</details>')
 return ''.join(out)
def job_log(q):
 job=get(q,'job')
 if job not in scheduler.JOBS:return None
 j=scheduler.info(job);body=title(j['name']+' logs','Latest stored log tail; no job started.')
 for label,k in [('Standard output','stdout'),('Errors','stderr')]:
  path=Path(j[k] or '')
  if path.is_file() and path.resolve().is_relative_to((A.ROOT/'reports').resolve()):
   with path.open('rb') as f:f.seek(max(0,path.stat().st_size-30000));text=f.read().decode(errors='replace')
  else:text='No log available.'
  body+=panel(label,'<pre>'+E(text)+'</pre>')
 return A.page('Job log',body)
def coverage():
 with closing(ro()) as c:
  s=state(c);fields=collections.defaultdict(dict)
  for f,st,n in c.execute('select field,status,count(*) from monitor_active_field_coverage where run_at=? group by field,status',(s['current_search_run'],)):fields[f][st]=n
  d=decision_map(c,s);active=[a for g,h,a in d.values() if g!='Under offer'];ranked=[a for g,h,a in d.values() if g in ('House','Townhouse')]
  # Review 2 (17 Dec): the summary was empty because it counted only recheck rows tagged with the current review id, and the
  # recheck (15 Dec) predates each new daily review. Count the outcome stored on every current home's own assessment instead.
  hazards=collections.defaultdict(collections.Counter)
  for a in active:
   for f in ('flood','bushfire'):hazards[f][((a.get('hazard_evidence') or {}).get(f) or {}).get('code') or 'R']+=1
  rechk=c.execute("select max(json_extract(payload,'$.checked_at')) from monitor_hazard_reconciliation").fetchone()[0]
  n_year=sum(bool(a.get('year')) for a in active)
  n_rank_year=sum(bool(a.get('year')) for a in ranked)
  sources=[dict(x) for x in c.execute('select * from monitor_source_catalog')]
 body=title('Evidence coverage','Stored facts, available fields and source gaps. Unknown is not clearance.')
 body+='<div class="stats">'+stat(str(len(active)),'Active assessed dwellings','/buyers?group=all')+stat(str(n_year),'Reported construction years','/database?db=main&table=monitor_age_summary')+stat(str(n_rank_year),'Ranked homes with year','/buyers')+stat(str(len(fields)),'Tracked evidence fields','/database?db=main&table=monitor_active_field_coverage')+'</div>'
 enum_map={'CHECKED_NOT_STATED':'Checked — not stated','CONFLICT_REVIEW':'Conflict — review','UNAVAILABLE':'Unavailable','VERIFIED':'Verified','REPORTED':'Reported','PRESENT':'Present','MISSING':'Missing','UNKNOWN':'Unknown','CLEAR':'Clear','HIT':'Mapped hit','NO_POINT_HIT':'No point hit','PARTIAL':'Partial','NOT_CHECKED':'Not checked'}
 human_st=lambda k:enum_map.get(str(k).upper(),str(k).replace('_',' ').title())
 body+=panel('Flood / bushfire recheck','<div class="dashboard-grid">'+''.join('<div><h3>'+E(f.title())+'</h3>'+V.countbars([('No point intersection',co['N'],'blue'),('Mapped intersection',co['H'],'up'),('Not checked or unresolved',co['R'],'unknown')])+'</div>' for f,co in sorted(hazards.items()))+'</div><p class="muted">Counted from each current home’s own stored map result ('+E(len(active))+' homes for sale, under-offer homes left out). Unresolved means the map was not checked or gave no answer at the home’s exact point: treat it as not checked and ask the council. Last full recheck of the NSW hazard maps: '+E((rechk or 'not recorded')[:10])+'. Contract and council-certificate findings are shown on each home’s page, not here.</p>')
 body+=panel('Field-by-field coverage',table(['Field','Stored status counts','Records'],[[link('/database',f.replace('_',' ').title(),db='main',table='monitor_active_field_coverage',column='field',value=f),'<div class="compact-bars">'+bars([(human_st(sk),sn) for sk,sn in sorted(st.items(),key=lambda x:-x[1])])+'</div>',E(sum(st.values()))] for f,st in sorted(fields.items())]))
 body+=panel('Source catalogue',table(['Database / source','Rows at last catalogue check','Checked','Purpose'],[[E(x['path']),E(x['row_count']),E(x['checked_at']),E(x['purpose'])] for x in sources]))
 return A.page('Evidence coverage',body)
def market(q):
 with closing(ro()) as c:
  row=c.execute('select * from monitor_liquidity_runs order by created_at desc limit 1').fetchone()
  if not row:return A.page('Market','<h1>Market intelligence</h1><p>No liquidity receipt available.</p>')
  r=dict(row);p=json.loads(r['payload']);scope=r['run_id'];subs=[json.loads(x[0]) for x in c.execute('select payload from monitor_liquidity_suburb where run_id=?',(scope,))]
  sales=[json.loads(x[0]) for x in c.execute('select payload from monitor_liquidity_reconciled_sales where run_id=? order by sold_date desc',(scope,))]

 query=get(q,'q').casefold()[:120];kind=get(q,'type');mode=get(q,'evidence');evidence=mode in ('sales','liquidity')
 subs=[x for x in subs if (not query or query in str(x.get('suburb','')).casefold()) and (not kind or x.get('kind')==kind)]
 sales=[x for x in sales if (not query or query in str(x.get('address','')).casefold()) and (not kind or x.get('kind')==kind)]
 subs.sort(key=lambda x:(-int(x.get('filtered_active',0)),str(x.get('suburb'))))
 body=title('Market intelligence','Latest completed liquidity run · '+r['created_at'])
 body+='<div class="stats">'+stat(p.get('reported_sales','—'),'Distinct reported sales','/database?db=main&table=monitor_liquidity_reconciled_sales')+stat(p.get('registered_layout_verified_sample','—'),'Layout-qualified registered sales','/database?db=main&table=monitor_liquidity_registered_comparables')+stat(p.get('benchmark_rows','—'),'Qualified provider benchmarks','/database?db=main&table=monitor_liquidity_benchmarks')+stat(p.get('active_signals','—'),'Active negotiation signals','/database?db=main&table=monitor_liquidity_properties')+'</div>'
 body+=panel('Reported sales sample',V.countbars([(str(n)+' days',p.get('reported_sales_windows',{}).get(str(n),0),'blue') for n in (30,60,90)])+'<p>Latest contract date in the frozen NSW registry cache: '+E(p.get('registry_latest'))+' · samples only, not complete market sales. Search inventory and reported sales are samples, not whole-suburb totals. Days on market are not shown where evidence is insufficient.</p>')
 body+='<form class="filters" action="/market">'+('<input type="hidden" name="evidence" value="'+E(mode)+'">' if evidence else '')+'<label>Suburb / address<input name="q" value="'+E(query)+'"></label><label>Property type<select name="type">'+opt('','All types',kind)+opt('house','House',kind)+opt('townhouse','Townhouse',kind)+'</select></label><button>Apply filters</button></form>'
 body+=panel('Most filtered active listings by suburb and type',V.countbars([(str(x.get('suburb') or '').title()+' · '+str(x.get('kind') or '').title(),int(x.get('filtered_active',0)),'teal') for x in subs[:12]]))
 links='<p>'+link('/market','View suburb evidence ('+str(len(subs))+')',q=query,type=kind,evidence='liquidity')+' · '+link('/market','View reported sale evidence ('+str(len(sales))+')',q=query,type=kind,evidence='sales')+'</p>'
 body+=links
 if not evidence:
  body+=panel('Suburb and dwelling-type liquidity',table(['Suburb','Type','Filtered active','Under offer','Benchmark'],[[E(str(x.get('suburb') or '').title()),E(str(x.get('kind') or '').title()),E(x.get('filtered_active')),E(x.get('filtered_under_offer')),E(x.get('benchmark_display'))] for x in subs[:12]])+'<p>First 12 matching groups. Source rows are loaded only when opened.</p>')
  return A.page('Market intelligence',body)
 sel=subs if mode=='liquidity' else sales
 size=20;np=max(1,(len(sel)+size-1)//size);pg=min(page_num(q),np)
 body+='<p class="muted">'+str(len(sel))+' matching rows · Page '+str(pg)+' of '+str(np)+'</p>'
 nav=' · '.join(link('/market',label,q=query,type=kind,evidence=mode,page=str(x)) for label,x in [('Previous',pg-1),('Next',pg+1)] if 1<=x<=np)
 if nav:body+='<p>'+nav+'</p>'
 if mode=='liquidity':
  subs=sel[(pg-1)*size:pg*size]
  body+=panel('Suburb and dwelling-type liquidity',table(['Suburb','Type','Filtered active','Under offer','Benchmark','Evidence'],[[E(x.get('suburb')),E(x.get('kind')),E(x.get('filtered_active')),E(x.get('filtered_under_offer')),E(x.get('benchmark_display')), '<details><summary>Details</summary>'+record_dict(x)+'</details>'] for x in subs]))
 else:
  sales=sel[(pg-1)*size:pg*size]
  body+=panel('Reported sale evidence',table(['Address','Type','Reported price','Date','Evidence'],[[E(x.get('address')),E(x.get('kind')),E(money(x.get('price') or x.get('sold_price'))),E(x.get('sold_date') or x.get('date')),'<details><summary>Source records</summary>'+record_dict(x)+'</details>'] for x in sales]))
 if nav:body+='<p>'+nav+'</p>'
 return A.page('Market intelligence',body)
DBS={'main':('Main property database','data/search_twice_weekly/listing_history.sqlite'),'age':('Building age evidence','data/building_age_cache.sqlite'),'intake':('Property due diligence','data/housing_intake.sqlite'),'pipeline':('Pipeline source receipts','data/pipeline_evidence.sqlite'),'audit':('Independent quality audit','data/property_quality_audit.sqlite'),'vg':('Registered government sales','data/search_twice_weekly/vg_sales.sqlite'),'vg_mirror':('Historical registry mirror (overlaps registry)','data/valuer_general/subject_suburbs_sales.sqlite'),'feedback':('Owner feedback','data/buyer_website_feedback.sqlite')}
def dbpath(k):return A.ROOT/DBS[k][1]
def table_group(n):
 if n in ('listings','observations','runs') or any(x in n for x in ('search','inventory','campaign','price_change','intake_gate','review_inputs','review_links','frozen_history')):return 'Inventory & price history'
 if any(x in n for x in ('school','crime','seifa','tenure','neighbourhood')):return 'Schools & neighbourhood'
 if any(x in n for x in ('liquidity','sale','rent','market','comparable','land_value')):return 'Market & valuations'
 if any(x in n for x in ('size','age','parcel','building','strata','characteristic')):return 'Dwelling & title'
 if any(x in n for x in ('fee','outgoing')):return 'Ownership costs'
 if any(x in n for x in ('site','hazard','enrichment','field_','priority_recovery','overlay','address_evidence')):return 'Site & planning evidence'
 if any(x in n for x in ('home_','recommendation','audit','mobile','dossier')):return 'Review & outcomes'
 return 'Sources & system records'
def ident(s):return '"'+s.replace('"','""')+'"'
def schema(c):
 return {x['name']:x['type'] for x in c.execute("select name,type from sqlite_master where type in ('table','view') and name not like 'sqlite_%'")}
def db_browser(q):
 db=get(q,'db','main');t=get(q,'table')
 if db not in DBS:return None
 body=title('Database explorer','Read-only source browser. All registered property databases, grouped by purpose.')
 body+='<div class="tabs db-tabs">'+''.join(link('/database',n,cls='on' if k==db else '',db=k) for k,(n,p) in DBS.items())+'</div>'
 with closing(ro(dbpath(db))) as c:
  sch=schema(c)
  if not t:
   groups=collections.defaultdict(list)
   for n,kind in sorted(sch.items()):groups[table_group(n)].append((n,kind))
   body+='<h2>'+E(DBS[db][0])+'</h2><div class="dashboard-grid">'
   for g,v in sorted(groups.items()):body+=panel(g,'<ul class="table-links">'+''.join('<li>'+link('/database',n.removeprefix('monitor_').replace('_',' '),db=db,table=n)+' <small>'+E(kind)+'</small></li>' for n,kind in v)+'</ul>')
   body+='</div>';return A.page('Database explorer',body)
  if t not in sch:return None
  cols=[x['name'] for x in c.execute('pragma table_info('+ident(t)+')')];col=get(q,'column');val=get(q,'value')[:250];p=page_num(q);size=40
  if col and col not in cols:return None
  where=' where cast('+ident(col)+' as text)=?' if col and val else ''
  args=[val] if where else []
  count=c.execute('select count(*) from '+ident(t)+where,args).fetchone()[0];p=min(p,max(1,(count+size-1)//size))
  # Do not load compressed archive blobs or multi-MB text fields into the browser.
  fields=[f'case when typeof({ident(x)})=\'blob\' then \'[Binary archive: \'||length({ident(x)})||\' bytes]\' when typeof({ident(x)})=\'text\' and length({ident(x)})>65000 then substr({ident(x)},1,65000)||\' [preview truncated]\' else {ident(x)} end as {ident(x)}' for x in cols]
  data=c.execute('select '+','.join(fields)+' from '+ident(t)+where+' limit ? offset ?',args+[size,(p-1)*size]).fetchall()
 body+='<p>'+link('/database','← Back to table groups',db=db)+'</p><h2>'+E(t)+' · '+f'{count:,}'+' rows</h2><form class="filters" action="/database"><input type="hidden" name="db" value="'+E(db)+'"><input type="hidden" name="table" value="'+E(t)+'"><label>Exact filter column<select name="column">'+opt('','No filter',col)+''.join(opt(x,x,col) for x in cols)+'</select></label><label>Value<input name="value" value="'+E(val)+'"></label><button>Filter</button></form>'
 body+=pager('/database',q,count,p,size)
 body+=table(cols,[[cell(x) for x in row] for row in data])+pager('/database',q,count,p,size)
 body+='<p class="muted">Raw source tables may contain multiple dated observations and overlapping sources. Binary archives are represented by metadata; long fields have bounded previews. No edits or arbitrary SQL are accepted.</p>'
 return A.page('Database explorer',body)
def dispatch(path,q,token):
 if path=='/':return A.G.home(A)
 if path=='/inventory':return inventory(q)
 if path=='/listing':return listing(q)
 if path=='/movements':return movements(q)
 if path=='/listing-map':return LM.render(__import__(__name__),q)
 if path=='/suburbs':return SM.render(__import__(__name__),q)
 if path=='/market':return market(q)
 if path=='/coverage':return coverage()
 if path=='/database':return db_browser(q)
 if path=='/schedules':return schedules(token)
 if path=='/criteria':return CP.render(__import__(__name__),token,q=q)
 if path=='/job-log':return job_log(q)
 return None
