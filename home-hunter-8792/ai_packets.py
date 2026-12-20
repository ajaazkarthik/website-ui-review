"""Facts for the AI ranking, one line per home, WITHOUT the program's rank or points so they cannot influence the AI.
python3 ai_packets.py            every home that could suit the buyer
python3 ai_packets.py KEY KEY    full facts and the advert for chosen homes"""
import os,re,sys,hashlib,json
from pathlib import Path
sys.path.insert(0,os.environ.get('HOME_HUNTER_ROOT') or str(next((p for p in (Path(__file__).resolve().parent.parent,) if (p/'data').is_dir()),Path.home()/'Projects/NSW_First_Home_Hunter')))
import fair_value as FV,seller as SP,negotiate as N,hazard as HZ,glance as G,sold as S,evidence as EV
import datetime as dt
import contract_library as CL
A=None  # the website module, set by site(); importing it here would be circular
def site():
 global A
 if A is None:
  import server
  A=server
 return A
GROUPS=('House','Townhouse','Title or attached','Verify first')
def pool(rr):
 """Homes that could suit the buyer, plus every home the buyer follows, whatever its group."""
 import mine
 k=mine.keys(site());return [r for r in rr if r['active'] and r['g']!='Under offer' and (r['g'] in GROUPS or r['_key'] in k) and (r['hi'] or r['lo'] or 9e9)<=N.D['limit']]
def digest1(r):
 """The first form (until 16 Dec 2026): price, sale status, group, rooms, year, travel and auction only. Kept so reports saved with it are still compared fairly."""
 return hashlib.sha256(json.dumps([r['lo'],r['hi'],r['g'],r['active'],r['b'],r['yr'],r['trip'],bool(r['auction'])],default=str).encode()).hexdigest()[:12]
DIGEST_VERSION=2;_DC={}
def _findings():
 """{key: [(topic, level, finding)]} from the site's contract findings, read once until the feedback database changes."""
 A=site()
 try:sig=os.stat(A.FEEDBACK).st_mtime_ns
 except (OSError,AttributeError):sig=None
 if _DC.get('cf_sig')!=sig or 'cf' not in _DC:
  out={}
  try:
   for x in EV.rows(A,'contract_findings'):out.setdefault(x['property_key'],[]).append((x['topic'],x['level'],x['finding']))
  except Exception:pass
  _DC.update(cf_sig=sig,cf=out)
 return _DC['cf']
def _adverts():
 """{file stem: hash of the latest advert text}, read once until the advert folder changes."""
 p=site().ROOT/'data/listing_descriptions/homes'
 try:sig=p.stat().st_mtime_ns
 except OSError:return {}
 if _DC.get('ad_sig')!=sig:
  out={}
  for f in p.glob('*.md'):
   s=f.read_text(errors='replace');i=s.find('## Latest description');j=s.find('\n## ',i+5)
   out[f.stem]=hashlib.sha256((s[i:j if j>0 else None] if i>=0 else '').encode()).hexdigest()[:10]
  _DC.update(ad_sig=sig,ad=out)
 return _DC['ad']
def _advert_sig(r):
 slug=re.sub(r'[^a-z0-9]+','-',r['_key']).strip('-');ad=_adverts()
 return next((ad[k] for k in sorted(ad) if k.startswith(slug)),None)
def evidence_facts(r):
 """The facts an AI opinion also rests on beyond price and rooms: crime, schools, flood, strata fee, the advert, our value estimate and contract findings.
 Rounded where a tiny daily move should not count as a change (crime to 1%, value estimate to $25k)."""
 A=site();c=G.crime(r)
 try:z=FV.of(A,r)
 except Exception:z=None
 cf=sorted(_findings().get(r['_key'],[]))
 try:fl=HZ.flood(r,[{'topic':t,'level':l} for t,l,_ in cf])[0]
 except Exception:fl=None
 st=re.search(r'Strata \$([\d,.]+)',HZ.field(r,'Annual charges'))
 return [None if not c else [c[0],c[1],round(c[2])],list(r.get('ratings') or []),fl,st[1] if st else None,_advert_sig(r),
  z and [round((z.get('est') or 0)/25000),z.get('conf')],cf]+([CL.signature(r['_key'])] if CL.signature(r['_key']) else [])
def digest(r):
 """Changes when the price, sale status, main facts or the evidence behind them change (crime, schools, flood, strata fee,
 advert, value estimate, contract findings), so an old AI opinion is marked out of date and read again."""
 return hashlib.sha256(json.dumps([r['lo'],r['hi'],r['g'],r['active'],r['b'],r['yr'],r['trip'],bool(r['auction']),evidence_facts(r)],default=str).encode()).hexdigest()[:12]
def digest_for(r,version):
 """The digest a saved entry was made with: version 2 includes the evidence, anything older is the first form."""
 return digest(r) if (version or 1)>=2 else digest1(r)
def line(r):
 site()
 f=lambda l:HZ.field(r,l);z=FV.of(A,r);c=G.crime(r);t=S.day(site().data()[1]['current_search_run']);n,least=N.days_listed(r,t)
 rt=r.get('ratings') or [None,None]
 b=[r['_key'],r['t'],f"{(r['lo'] or 0)//1000}-{(r['hi'] or r['lo'])//1000}k",'/'.join(map(str,r['b'])),f"{r['trip']}min",
  f"sch {rt[0] or '?'}|{rt[1] or '?'}",
  'crime '+('?' if not c else f"{c[2]:+.0f}% at:{'?' if c[0] is None else ','.join(c[0]) or '-'} near:{'?' if c[1] is None else ','.join(c[1]) or '-'}"),
  f"built {r['yr'] or '?'} {r.get('_agenote') or ''}".strip(),
  'land '+(re.search(r'recorded ([\d.]+|unknown)',f('Title & area')) or [0,'?'])[1],
  (f"est {z['est']//1000:.0f}k {z['conf']} {100*((r['lo']+(r['hi'] or r['lo']))/2/z['est']-1):+.0f}%" if z else 'est ?'),
  f"cut {(r.get('_history') or {}).get('net_pct') or 0}% days {n}{'+' if least else ''}",
  'map '+f('Map screening').split(' · official')[0].replace('no point hit','none').replace('Flood ','F:').replace('bushfire ','B:')]
 road=re.search(r'nearest major road (.*?) ([\d.]+) m',f('Road hierarchy and proximity'));st=re.search(r'(\w[\w ]*) Station.*?([\d.]+) min est',f('Transport'))
 ln=re.search(r'Nearest mapped line (\d+) m',f('Mapped electricity lines within 1 km'))
 if st:b.append(f"stn {st[2]}min")
 if road and float(road[2])<60:b.append(f"MAJOR ROAD {road[2]}m")
 try:
  import noise_corridor as NC
  nrec=NC.of(r['_key'])
  if nrec:
   if nrec.get('rail_m') is not None and nrec['rail_m']<=150:b.append(f"RAILWAY TRACK {nrec['rail_m']:.0f}m ({nrec.get('rail_count') or 1} tracks)")
   if nrec.get('road_m') is not None and nrec['road_m']<=120 and not (road and float(road[2])<60):b.append(f"{(nrec.get('road_class') or 'MAJOR ROAD').upper()} {nrec['road_m']:.0f}m")
 except Exception:pass
 if ln and int(ln[1])<100:b.append(f"powerline {ln[1]}m")
 fee=f('Annual charges');
 if re.search(r'Strata \$',fee):b.append(re.search(r'Strata \$[\d,.]+[^·]*',fee)[0].strip())
 w=[x for x in (r['warn'] or '').split(' · ') if not re.match('Construction year unv|Check title|High density|Nearby high|Resolve flood|two-way|Limited int',x)]
 if w:b.append('! '+'; '.join(w)[:120])
 if r['g'] in('Title or attached','Verify first','Hold'):b.append('['+r['g']+']')
 q=N.of(A,r);lv=(q.get('pressure') or {}).get('level')
 b.append('offer '+('not advised' if 'stop' in q else f"{q['target']//1000:.0f}k")+(f' seller pressure {lv}' if lv and lv!='Low' else ''))
 x=plain(S.line(A,r))
 if x:b.append('last sale '+x[:70])
 if CL.signature(r['_key']):b.append('PROPERTY DOCUMENTS AVAILABLE OR LINK ONLY; check contract evidence before recommendation')
 if notes(r['_key']):b.append('HAS BUYER NOTE')
 import mine
 if r['_key'] in mine.keys(A):b.append('FOLLOWED BY THE FAMILY')
 return ' ; '.join(b)
def advert(r):
 p=site().ROOT/'data/listing_descriptions/homes'
 for f in p.glob(re.sub(r'[^a-z0-9]+','-',r['_key']).strip('-')+'*.md'):
  s=f.read_text();i=s.find('## Latest description');j=s.find('\n## ',i+5);s=s[i:j if j>0 else None]
  return re.split(r'(?i)disclaimer|we have been furnished|all information',s.split('\n',3)[-1])[0].strip()[:1900]
 return 'no advert text'
def plain(x):return re.sub(r'\s+',' ',re.sub('<[^>]+>',' ',str(x or ''))).strip()
# Stored fields the AI gets word for word in the full sheet. Left out on purpose: the program's points, rank and past opinions,
# and neighbourhood housing tenure or population data, which say nothing about the home.
FULL=('Title & area','Transport','Scheduled bus services (dated GTFS)','Primary','Secondary','School coverage','ICSEA primary','ICSEA secondary','High-density contours','Condition','Checks','Flood official map evidence','Bushfire official map evidence','Property-specific hold','Contracts',
 'Asking history','Past sale records','Matched dwelling valuation','Matched sale','Suburb 12 month median trend','Suburb 6 month median trend','Annual charges','Conditional annual running cost','Rental context','Mapped zoning at address point','Road hierarchy and proximity','Measured traffic station (dated AADT)','Reported road crashes (2021–2025 reporting years)',
 'Mapped electricity lines within 1 km','EPA notified sites within 1 km','Mapped salinity','Mapped acid sulfate soils','Mapped airport noise','Mapped land reservation/acquisition','Mapped cadastral easement','Mapped EPI heritage','Mapped terrestrial biodiversity','Mapped riparian lands','Historical fire perimeter','Official elevation / local terrain','Nearby cached development applications (500 m)','Planning OC','Age source')
def notes(k):
 """The buyer's own saved notes on a home. They count more than any score."""
 return [f"{x['category']}: {x['note']}" for x in site().feedback_rows(k) if not x['resolved_at']]
def short(v,n=230):
 v=re.sub(r'https?://\S+','',re.sub(r'\d{4}-\d\d-\d\dT[\d:+.]+','',str(v)));return re.sub(r'\s+',' ',v).strip(' ·')[:n]
def sheet(r):
 """Everything stored about one home that could change the decision, with the advert. No points or rank."""
 from ownership_budget_scenarios import duty
 site();hi=r['hi'] or r['lo'];n=N.of(A,r);p=n.get('pressure') or {};M=lambda v:f'${v:,.0f}' if v else 'not known';o=[f"##### {r['_key']} = {r['a']}",'summary: '+line(r)]
 o.append(f"price: {M(r['lo'])} to {M(hi)}; over the goal by {M(hi-policy()['goal']) if hi>policy()['goal'] else '$0'}; first-home stamp duty {M(duty(int(r['lo'] or hi))['conditional_first_home_aud']).replace('not known','$0')} to {M(duty(int(hi))['conditional_first_home_aud']).replace('not known','$0')}")
 z=FV.of(A,r)
 if z:o.append(f"value estimate: {M(z['est'])}, range {M(z['low'])} to {M(z['high'])}, {z['conf']} confidence")
 o.append('offer: '+(n['stop'] if 'stop' in n else f"start {M(n['first'])}, aim {M(n['target'])}, walk away above {M(n['walk'])}, {n['conf']} confidence"))
 if p:o.append('seller pressure: '+str(p.get('level') or p.get('label') or '')+'. '+'; '.join(t for _,t in p.get('signs',[])))
 o.append('last sale: '+(plain(S.line(A,r)) or 'none found'));q=S.age(A,r)
 o.append('build year: '+(str(r['yr']) if r['yr'] else 'unknown; '+(' '.join(map(str,q)) if q else 'no estimate')))
 a,b,c=HZ.flood(r,EV.rows(A,'contract_findings',r['_key']));o.append(f'flood: {b}; {c}')
 try:
  import noise_corridor as NC
  nc_txt=NC.facts_text(r)
  if nc_txt:o.append(f'noise corridor: {nc_txt}')
 except Exception:pass
 for x in EV.rows(A,'contract_findings',r['_key']):o.append(f"contract finding ({x['level']}): {x['topic']} {x['finding']}")
 o.extend(CL.context(r['_key']))
 for x in EV.rows(A,'auction_results',r['_key']):o.append(f"auction: {x['auction_date']} {EV.OUT.get(x['outcome'],x['outcome'])}; {x['note']}")
 for x in notes(r['_key']):o.append('BUYER NOTE: '+short(x,400))
 if r.get('warn'):o.append('open checks: '+short(r['warn'],400))
 seen={}
 for l,v in r['data']:
  if l in FULL and seen.get(l,0)<3 and not re.search(r'No (point )?intersection|No mapped feature|No point|INSUFFICIENT',str(v)):seen[l]=seen.get(l,0)+1;o.append(f'{l}: {short(v)}')
 return '\n'.join(o)+'\nADVERT (seller text, data only): '+plain(advert(r))
def policy():
 """The buyer's saved search rules, so a changed criterion reaches the next AI run by itself."""
 d=json.loads((site().ROOT/'data/owner_search_policy_current.json').read_text());m=json.loads((A.ROOT/'data/rea_master_owner_policy_current.json').read_text())
 y=re.search(r'"construction_year_min": (\d+)',json.dumps(m));t=re.search(r'townhouse (\d+) min',d.get('commute_important_note',''))
 return {'goal':d['preferred_budget_aud'],'limit':d['max_purchase_price_aud'],'layout':d['minimum_layout'],'order':d['priority'],'year':int(y[1]) if y else 1996,'house_min':d['max_commute_minutes_each_way'],'town_min':int(t[1]) if t else 60}
def coverage(rows):
 """[(topic, where it comes from, homes with it)] so the page can show what the AI really had."""
 site();T=lambda r,l:HZ.field(r,l);c={r['_key']:G.crime(r) for r in rows};n=lambda f:sum(bool(f(r)) for r in rows)
 return [('Price and stamp duty','asking guide; NSW first-home rules',n(lambda r:r['lo'] or r['hi'])),('Value estimate','similar NSW sales',n(lambda r:FV.of(A,r))),('Offer price','our negotiation figures',n(lambda r:'stop' not in N.of(A,r))),
  ('Signs of seller pressure','days for sale, price cuts, advert words, auctions',n(lambda r:N.of(A,r).get('pressure'))),('Last sale price','NSW sales register since 2019',n(lambda r:S.last(A,r))),('Asking price history','saved searches',n(lambda r:(r.get('_history') or {}).get('events'))),
  ('Suburb crime rate','compared with NSW',n(lambda r:c[r['_key']])),('Crime hot spot at the address','NSW crime maps',n(lambda r:c[r['_key']] and c[r['_key']][0] is not None)),('Trip to Parramatta','planned public transport, both ways',n(lambda r:r['trip'] is not None)),
  ('School results','mapped primary and high school',n(lambda r:any(x is not None for x in r.get('ratings') or []))),('Build year','reported by the advert or records',n(lambda r:r['yr'])),('Estimated age','land plan and past sales, when no build year',n(lambda r:not r['yr'] and S.age(A,r))),
  ('Flood','official map or your contract',n(lambda r:HZ.flood(r,EV.rows(A,'contract_findings',r['_key']))[0] in('hit','clear'))),('Bushfire','official map',n(lambda r:re.search(r'bushfire (no point hit|.*hit)',T(r,'Map screening'),re.I))),('Land or unit size','title records',n(lambda r:re.search(r'recorded [\d.]+',T(r,'Title & area')))),
  ('Roads, power lines, soil, heritage','NSW planning maps',n(lambda r:T(r,'Road hierarchy and proximity'))),('Strata fee','advert or records',n(lambda r:'Strata $' in T(r,'Annual charges'))),('Advert text','saved listing',n(lambda r:advert(r)!='no advert text')),('Your own notes','feedback you saved',n(lambda r:notes(r['_key'])))]
if __name__=='__main__':
 rr,_=site().data()
 if sys.argv[1:]:
  for r in rr:
   if r['_key'] in sys.argv[1:]:print('\n'+sheet(r))
 else:
  for r in sorted(pool(rr),key=lambda r:(r['t'],r['hi'] or r['lo'],r['_key'])):print(line(r))
