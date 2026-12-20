"""Read-only Program history for an exact REA sale campaign.

No amount is reconstructed or borrowed from another listing or review. Sydney
calendar dates must be strictly before the sale, even when the sale time is unknown.
"""
from contextlib import closing
from datetime import date, datetime
from functools import lru_cache
import json
import re
import sqlite3
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

ZONE=ZoneInfo('Australia/Sydney')
OPEN=('House','Townhouse')
FIELDS=('ask_lo','ask_hi','offer_first','offer_aim','walk_away','offer_note','fair','fair_low','fair_high','fair_conf')

def day(s):
 try:return date.fromisoformat(s) if re.fullmatch(r'\d{4}-\d{2}-\d{2}',s or '') else None
 except (TypeError,ValueError):return None

def stamp(s):
 try:
  t=datetime.fromisoformat(s)
  return t.astimezone(ZONE) if t.tzinfo and 'T' in s else None
 except (TypeError,ValueError):return None

def identity(s):
 return (s.get('dwelling_key',''),str(s.get('listing_id') or ''),s.get('sold_date',''))

def rea(url,lid):
 u=urlsplit(url or '')
 return (u.scheme=='https' and u.hostname in ('realestate.com.au','www.realestate.com.au')
         and bool(re.search(r'(?:-|/)'+re.escape(lid)+r'/?$',u.path)))

def priced(lo,hi):
 return type(lo) is int and lo>0 and (hi is None or type(hi) is int and hi>=lo)

def ad_state(banner):
 s=' '.join((banner or '').casefold().split())
 if s in ('under offer','under contract','offer accepted'):return 'Under offer'
 if (not s or re.fullmatch(r'(?:added|listed) (?:today|yesterday|\d+ days? ago)',s)
     or s.startswith(('inspection ','auction ','open home ','new listing'))):return 'Advertised'
 return None

def guide(c,key,lid,cut,address_key,*,before_review=None):
 rows=[]
 for o in c.execute("""select o.seen_at,o.source,o.banner,o.price_low,o.price_high,m.address,g.dwelling_key
    from observations o join monitor_search_cards m on m.listing_id=o.listing_id and m.run_at=o.seen_at
    join monitor_intake_gate g on g.listing_id=o.listing_id and g.run_at=o.seen_at
    where o.listing_id=? and o.source='twice_weekly_search'""",(lid,)):
  t=stamp(o['seen_at']); state=ad_state(o['banner'])
  if (t and t.date()<cut and (before_review is None or t<=before_review) and state and o['dwelling_key']==key and address_key(o['address'] or '')==key
      and priced(o['price_low'],o['price_high'])):
   rows.append((t,dict(lo=o['price_low'],hi=o['price_high'],seen_at=o['seen_at'],source=o['source'],state=state)))
 rows.sort(key=lambda v:v[0],reverse=True)
 if not rows:return None
 top=rows[0]
 if any(t==top[0] and v!=top[1] for t,v in rows):return None
 return top[1]

@lru_cache(maxsize=3)
def original_card_file(path,signature):
 # Keep verified archive reads bounded and share them across morning and property pages.
 if signature[1]>8*1024*1024:return None
 try:return json.loads(path.read_text())
 except (OSError,ValueError):return None

def original_guide(c,root,key,lid,cut,address_key,cache):
 """Use an older first-party search card only if its original dated artifact still proves the same REA ID, address and guide."""
 from twice_weekly import prices
 found=[]
 for o in c.execute("""
   select seen_at,source,price_low,price_high from observations
   where listing_id=? and source like 'seed:rea_filtered_ui_%'
   """,(lid,)):
  m=re.fullmatch(r'seed:(rea_filtered_ui_[a-z0-9_]+_\d{8}\.json)',o['source'] or '')
  t=stamp(o['seen_at'])
  if not m or not t or t.date()>=cut or not priced(o['price_low'],o['price_high']):continue
  name=m[1]
  if name not in cache:
   path=root/'data'/name
   try:
    st=path.stat()
    cache[name]=original_card_file(path,(st.st_mtime_ns,st.st_size))
   except OSError:cache[name]=None
  d=cache[name]
  if not isinstance(d,dict) or stamp(d.get('captured_on'))!=t or not str(d.get('source') or '').lower().startswith('realestate.com.au'):continue
  matches=[r for r in d.get('properties') or [] if isinstance(r,dict) and str(r.get('property_id') or '')==lid]
  if len(matches)!=1:continue
  card=matches[0]
  if address_key(card.get('address') or '')!=key or not rea(card.get('url'),lid):continue
  if prices.parse(card.get('price_text') or '')!=(o['price_low'],o['price_high']):continue
  found.append((t,dict(lo=o['price_low'],hi=o['price_high'],seen_at=o['seen_at'],
                       source='Original archived REA search card',state='Original REA search archive')))
 found.sort(key=lambda r:r[0],reverse=True)
 if not found:return None
 t,row=found[0]
 if any(u==t and row!=v for u,v in found):return None
 return row

def archived(c,key,lid,cut,files,grouped,address_key):
 out={}
 for r in c.execute("""select d.review_id,d.disposition,d.assessment,v.reviewed_at,v.review_date
    from monitor_home_decisions d join monitor_reviews v on v.review_id=d.review_id
    where d.dwelling_key=? and exists (select 1 from monitor_review_inputs i join monitor_review_links l
     on l.review_id=i.review_id and l.input_number=i.input_number
     where i.review_id=d.review_id and i.dwelling_key=d.dwelling_key and l.listing_id=?)
    and not exists (select 1 from monitor_review_inputs i join monitor_review_links l
     on l.review_id=i.review_id and l.input_number=i.input_number
     where i.review_id=d.review_id and i.dwelling_key=d.dwelling_key and l.listing_id<>?)""",(key,lid,lid)):
  rid=r['review_id']; reviewed=stamp(r['reviewed_at']); rd=day(r['review_date'])
  if not reviewed or not rd or reviewed.date()!=rd or not rd<cut:continue
  matches=[(pth,prefix) for pth,ds,prefix in files if ds==rd.isoformat() and rid.startswith(prefix)]
  if len(matches)!=1:continue
  pth,prefix=matches[0]
  for p in c.execute('select review_id from monitor_reviews where review_id like ?', (prefix+'%',)):
   if p['review_id']!=rid:break
  else:
   items=grouped(pth).get(key,[])
   if len(items)!=1:continue
   report=items[0]
   if str(report.get('id') or '')!=lid or report.get('g')!=r['disposition']:continue
   try:a=json.loads(r['assessment'])
   except (TypeError,ValueError):continue
   if address_key(a.get('a') or '')!=key:continue
   rank=report.get('rank');group=r['disposition']
   rank=(('H' if group=='House' else 'T')+str(rank)
         if group in OPEN and type(rank) is int and rank>0 and rank==a.get('scorerank') else None)
   points=a.get('score')
   out[rid]=(reviewed,dict(at=r['reviewed_at'],review_id=rid,rank=rank,
       points=points if type(points) in (int,float) else None,group=group,
       source=pth.name,ask_lo=report.get('lo'),ask_hi=report.get('hi')))
 return out

def snapshot(c,key,cut,archives,address_key,offerable,listing_id=None):
 if c is None:return None
 try: rows=c.execute('select * from estimates where property_key=? and saved_on<? order by saved_on desc',(key,cut.isoformat()))
 except sqlite3.OperationalError:return None
 for s in rows:
  saved=day(s['saved_on']); version=archives.get(s['review_id'])
  if not saved or saved>=cut or not version or version[0].date()>saved or address_key(s['address'] or '')!=key:continue
  _,v=version
  # Forward captures retain exact identity/time. A conflicting receipt cannot fall back to legacy matching.
  receipt=dict(s)
  if any(receipt.get(k) is not None for k in ('campaign_id','recorded_at','source_run')):
   t=stamp(receipt.get('recorded_at')); seen=stamp(receipt.get('source_run'))
   if not (t and seen and seen<=t and t.date()==saved and t.date()<cut
           and str(receipt.get('campaign_id') or '')==str(listing_id or '')):continue
  if (s['grp']!=v['group'] or s['ask_lo']!=v['ask_lo'] or s['ask_hi']!=v['ask_hi']
      or not any(s[k] is not None for k in ('fair','offer_aim','offer_first','walk_away'))):continue
  tier='open' if v['group'] in OPEN and v['rank'] and not s['offer_note'] and not receipt.get('scenario_kind') and offerable(v) else 'under_offer' if v['group']=='Under offer' else 'scenario'
  return {**{k:s[k] for k in FIELDS},'saved_on':s['saved_on'],'recorded_at':receipt.get('recorded_at'),'tier':tier,'review_id':v['review_id'],'assessment':v}
 return None

def build(A,sales):
 """Map each (dwelling key, exact listing ID, sale day) to audited earlier facts."""
 from listing_facts import address_key
 import soldhomes as SH
 files=SH.reports(A); cache={}; originals={}
 def grouped(path):
  if path not in cache:
   hits={}
   for r in SH.rows_of(path):hits.setdefault(address_key(r['a']),[]).append(r)
   cache[path]=hits
  return cache[path]
 def read(c,fb):
  c.row_factory=sqlite3.Row
  if fb:fb.row_factory=sqlite3.Row
  result={}
  for s in sales:
   key,lid,ds=identity(s);cut=day(ds)
   empty=dict(guide=None,assessment=None,snapshot=None)
   result[(key,lid,ds)]=empty
   if (not key or not lid.isdecimal() or not cut or not rea(s.get('source_url'),lid)
       or address_key(s.get('address') or '')!=key):continue
   listings=c.execute('select address,url from listings where listing_id=?',(lid,)).fetchall()
   if len(listings)!=1 or address_key(listings[0]['address'] or '')!=key or not rea(listings[0]['url'],lid):continue
   versions=archived(c,key,lid,cut,files,grouped,address_key)
   def offerable(v):
    reviewed=stamp(v['at'])
    g=guide(c,key,lid,cut,address_key,before_review=reviewed)
    return (g and g['state']=='Advertised' and stamp(g['seen_at']).date()==reviewed.date()
            and (g['lo'],g['hi'])==(v['ask_lo'],v['ask_hi']))
   snap=snapshot(fb,key,cut,versions,address_key,offerable,listing_id=lid)
   assessment=max(versions.values(),key=lambda v:v[0])[1] if versions else None
   observed=guide(c,key,lid,cut,address_key) or original_guide(c,A.ROOT,key,lid,cut,address_key,originals)
   result[(key,lid,ds)]=dict(guide=observed,assessment=assessment,snapshot=snap)
  return result
 with closing(sqlite3.connect(A.DB.resolve().as_uri()+'?mode=ro',uri=True,timeout=10)) as c:
  if not A.FEEDBACK.exists():return read(c,None)
  with closing(sqlite3.connect(A.FEEDBACK.resolve().as_uri()+'?mode=ro',uri=True,timeout=10)) as fb:return read(c,fb)
