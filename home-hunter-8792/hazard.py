"""Flood, bushfire and document warnings read from exact labelled fields, never by searching a sentence for a word.
Every check has three answers: hit, clear or unknown. Unknown is never shown as clear."""
import json,re
from pathlib import Path
C=json.loads((Path(__file__).parent/'flood_coverage.json').read_text())
SCREEN=re.compile(r'Flood (hit|no point hit|review|unknown) · bushfire (hit|no point hit|review|unknown)(?: ·|$)')
NAMES={'flood':'flood warning','bushfire':'bushfire warning','mapping':'flood and bushfire check that did not finish','document':'warning in the contract'}
def field(r,l):return next((str(v) for k,v in r.get('data') or [] if k==l),'')
def plan_name(r):
 """Planning instrument at the address point, for example 'Parramatta Local Environmental Plan 2023'."""
 z=field(r,'Mapped zoning at address point').split(' · ');return z[1] if len(z)>2 else ''
def flood(r,findings=()):
 """(answer, short text, detail). 'clear' needs a map that covers the home's council. A saved contract finding comes first."""
 f=[x for x in findings if x['topic']=='Flood' and x['level']=='hold']
 if f:
  if all('not a confirmation of 9.1' in str(x.get('finding','')) for x in f):return 'hit','Flood controls (PMF)','the planning certificate identifies wider flood controls; 9.1 is not confirmed'
  return 'hit','In flood area','the contract says so'
 m=SCREEN.match(field(r,'Map screening'));a=m[1] if m else 'unknown';p=plan_name(r)
 if a=='hit':return 'hit','On flood map','the official map marks this point'
 if a!='no point hit':return 'unknown','Not checked','the map check did not finish'
 if p in C['full']:return 'clear','No mapped hit','address point only, not lot clearance'
 if p in C['part']:return 'unknown','Part checked','the map covers only part of this area'
 return 'unknown','Not checked','the official map has no data for this council' if p else 'council area not confirmed'
def holds(r,contract=False):
 """Warnings that must be cleared before an offer."""
 out=set();m=SCREEN.match(field(r,'Map screening'))
 if m:
  if m[1]=='hit':out.add('flood')
  if m[2]=='hit':out.add('bushfire')
  if 'review' in m.groups():out.add('mapping')
 # Entries made from map results start with '{' and are covered above. Availability and guide conflicts are not property warnings.
 if contract or any(k=='Property-specific hold' and re.match(r'Lot \d+ ',str(v)) for k,v in r.get('data') or []):out.add('document')
 return out
def say(h):
 n=[NAMES[k] for k in NAMES if k in h];return ' and '.join([', '.join(n[:-1]),n[-1]] if len(n)>1 else n)
