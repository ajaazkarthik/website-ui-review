"""Presentation only: preserve evidence, show buyer-relevant events and Australian dates."""
import datetime,re
DATE=re.compile(r'(?<![\w/.-])(\d{4})-(\d{2})-(\d{2})(?![\d-])')
ISO_DT=re.compile(r'(?<![\w/.-])(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})?')
def date_text(value):
 def fmt_dt(m):
  try:
   d=datetime.date(int(m[1]),int(m[2]),int(m[3]))
   h,mm=int(m[4]),int(m[5])
   ap='am' if h<12 else 'pm'
   return f'{d.day} {d:%b %Y}, {h%12 or 12}:{mm:02d} {ap}'
  except ValueError:return m[0]
 def fmt(m):
  try:return datetime.date(int(m[1]),int(m[2]),int(m[3])).strftime('%d/%m/%Y')
  except ValueError:return m[0]
 return DATE.sub(fmt,ISO_DT.sub(fmt_dt,str(value)))
def html_dates(markup):
 # Convert only displayed text, never hrefs, form values, source identities or database fields.
 return re.sub(r'>([^<>]+)<',lambda m:'>'+date_text(m[1])+'<',markup)
LABELS={'listed':'Listed','drop':'Price reduction','rise':'Price increase','withdrawn':'Withdrawn','relisted':'Relisted','mixed':'Guide range changed','withheld':'Price withheld','first observed guide':'Starting guide (first observed)','guide range first observed':'Guide range recorded (source change)','guide first observed':'Guide recorded (source change)','guide restored':'Guide restored','observed':'Observed guide'}
def label(event):return LABELS.get(str(event).lower(),str(event).replace('_',' ').capitalize())
def buyer_events(events):
 """Hide redundant acquisition baselines; retain price boundaries without inventing seller events."""
 out=[];prev=None
 for raw in events:
  if len(raw)<5:continue
  day,typ,lo,hi,source=raw[:5];typ=str(typ).lower();pair=(lo,hi)
  if typ=='end of id':
   out.append([day,typ,lo,hi,source]);prev=None;continue
  if typ in ('withdrawn','withheld','price_withheld'):
   if typ=='price_withheld':typ='withheld'
   if typ=='withdrawn' or prev is None or prev[2:4]!=[None,None] or prev[1]!=typ:
    out.append([day,typ,None if typ=='withdrawn' else lo,None if typ=='withdrawn' else hi,source])
   prev=out[-1] if out else None;continue
  if typ=='first rea':
   if prev and prev[1] not in ('withdrawn','withheld','end of id') and tuple(prev[2:4])==pair:
    continue
   if prev and prev[1] not in ('withdrawn','withheld','end of id'):
    typ='guide range first observed' if prev[2]==lo else 'guide first observed'
   else:typ='first observed guide'
  elif typ=='observed':
   if prev and tuple(prev[2:4])==pair:continue
   if lo is None and hi is None:typ='withheld'
   elif prev is None:typ='first observed guide'
   elif prev[2] is None:typ='guide restored'
   elif lo is not None:
    if hi!=prev[3] and (hi is None or prev[3] is None or (lo-prev[2])*(hi-prev[3])<0):typ='mixed'
    elif lo<prev[2]:typ='drop'
    elif lo>prev[2]:typ='rise'
    else:typ='mixed'
   else:typ='mixed'
  # Never discard a genuine listed, withdrawn or relisted status even at the same price.
  # Explicit movement with identical numeric guide is not a movement.
  if typ in ('drop','rise','mixed') and prev and tuple(prev[2:4])==pair:continue
  row=[day,typ,lo,hi,source];out.append(row);prev=row
 return out
