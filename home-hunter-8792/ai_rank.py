"""AI recommended order, kept beside the program's rank. Shows the dated reports that ai_review.py saves after each search. See AI_RANKING.md."""
import datetime as dt
import json,sqlite3,threading
from contextlib import closing
from urllib.parse import urlencode
from html import escape
import ai_packets as P,ai_review as RV
from ownership_budget_scenarios import duty
E=lambda x:escape(str(x if x is not None else ''),quote=True)
_REPORT_LOCK=threading.Lock()
_REPORT_CACHE=(None,[])
def reports():
 """Parse once per directory fingerprint, including atomic or in-place report replacement."""
 global _REPORT_CACHE
 with _REPORT_LOCK:
  paths=[]
  for f in sorted(RV.RUNS.glob('20*.json')):
   try:
    st=f.stat()
    paths.append((str(f),st.st_mtime_ns,st.st_size,st.st_ino))
   except FileNotFoundError:continue
  key=(str(RV.RUNS),tuple(paths))
  if _REPORT_CACHE[0]!=key:_REPORT_CACHE=(key,RV.runs())
  return _REPORT_CACHE[1]
def load(run=None,A=None):
 """The newest saved report, or the one asked for. With the site (A), his rules are applied after the AI picks (gate())."""
 X=reports();d=next((d for d in X if d['id']==run),None) if run else (X[0] if X else {'picks':[],'near':[]})
 return gate(A,d) if A is not None and d is not None else d
def held_out(r):
 """His rules, applied after the AI has picked (review 2, 17 Dec): a KNOWN build year before 1996, or a dwelling type the
 program could not confirm. An unknown build year is never a reason (his words, 15 Dec). Returns the plain reason or None."""
 if not r:return None
 try:y=int(r.get('yr') or 0)
 except (TypeError,ValueError):y=0
 if y and y<1996:return f'older home: built {y}, before your 1996 rule'
 if r.get('g')=='Outside or type check':return 'dwelling type unconfirmed: the advert says '+str(r.get('t') or 'another type')+', not a plain house or townhouse'
 return None
def onhold(r):
 """On hold is our own warning (a check found points to clear before any offer), not his rule and not the seller's."""
 return 'on hold: our own checks found points to clear before any offer' if r and r.get('g')=='Hold' else None
def gate(A,d):
 """A copy of the report with his rules applied after the AI's choice. A top pick that breaks them leaves places 1 to N and
 is listed further down with the reason (d['held']: [(AI's own place, pick, reason)]). Nothing is deleted."""
 if not d or d.get('gated'):return d
 by={r['_key']:r for r in A.data()[0]};d=dict(d,gated=True);ok,held=[],[]
 for i,p in enumerate(d['picks'],1):
  why=held_out(by.get(p['key'])) or onhold(by.get(p['key']))
  (held.append((i,p,why)) if why else ok.append(p))
 d['picks']=ok;d['held']=held;d['ai_picks']=len(ok)+len(held);return d
def unavailable(r):return not r or not r['active'] or r['g']=='Under offer'
def state(p,r):
 if unavailable(r):return 'gone'
 return 'same' if P.digest_for(r,p.get('dv'))==p['digest'] else 'changed'
SAY={'gone':'Not shown as available in the latest search; it may be under offer or missing from this capture.','changed':'The price, a main fact or the evidence (crime, schools, flood, strata fee, advert, value estimate or a contract finding) has changed since the AI read this home. It needs a new look.'}
_LOOK={}
def look(A):
 """The latest report with his rules applied, AI rank by home and the AI's entry by home. Cached per report and data load,
 because numbers() takes about half a second and cards call this many times on one page."""
 global _LOOK
 rr=A.data()[0];d=load() or {'picks':[],'near':[]};k=(id(d) if d.get('id') else None,id(rr),len(rr))
 if _LOOK.get('k')!=k:
  d=gate(A,d)
  num,tot=numbers(A,d) if d.get('picks') or d.get('every') else ({},0)
  ent={p['key']:p for p in d.get('every') or []};ent.update({p['key']:p for p in d.get('near') or []})
  for i,p,why in d.get('held') or []:ent[p['key']]=p
  ent.update({p['key']:p for p in d.get('picks') or []})
  _LOOK=dict(k=k,d=d,num=num,tot=tot,ent=ent,fit={p['key']:p.get('fit') for p in d.get('every') or []},pick={p['key']:i for i,p in enumerate(d.get('picks') or [],1)},held={p['key']:(i,why) for i,p,why in d.get('held') or []})
 return _LOOK
def airank(A,r):
 """'AI rank N of T' for a home, or ''."""
 L=look(A);n=L['num'].get((r or {}).get('_key'))
 return f'AI rank {n} of {L["tot"]}' if n else ''
def box(n,name,cls=''):
 """A rank box that says which rank it is (review 2: AI rank and Your rank must not be confused)."""
 return f'<span class="rank{" "+cls if cls else ""}" title="{E(name)}"><small>{E(name)}</small>{E(n)}</span>'
def brief(A,r):
 """The AI's verdict on one home for the Compare page: (headline, why, main worry, flag or '')."""
 L=look(A);k=r['_key'];p=L['ent'].get(k)
 if not p:return ('Not read by the AI yet','','','')
 s=state(p,r);flag=SAY[s] if s!='same' else ''
 if r.get('g')=='Hold':flag=('On hold is our own warning, so this home is kept apart from the AI verdict groups. The verdict is a note only. '+flag).strip()
 if k in L['pick']:head=f'AI pick {L["pick"][k]} · {p.get("fit","")} fit'
 elif k in L['held']:i,why=L['held'][k];head=f'AI picked it (its place {i}), moved down: {why}'
 elif p.get('fit'):head=f'{p["fit"]} fit'
 else:f=L['fit'].get(k);head=(f'{f} fit · ' if f else '')+'looked at closely, not picked'
 return (head,p.get('why',''),p.get('worry',''),flag)
def numbers(A,d=None):
 """AI rank: one number per home in a report. The AI's top picks keep places 1 to N in the AI's own order (a place is never
 reused when a home sells). From N+1 on, every other home inside the limits follows the AI's verdict (Strong, Good, Fair,
 Weak, Avoid) and, inside one verdict, Your rank (prefrank.py). Homes that break his rules (held_out(): known build year
 before 1996, dwelling type unconfirmed) come after those, top picks included, then homes on hold (his own warning) last.
 A home no longer for sale gets no new number.
 Returns ({key: number}, total)."""
 d=gate(A,d or load());by={r['_key']:r for r in A.data()[0]};out={p['key']:i for i,p in enumerate(d['picks'],1)};n=len(out);F=list(FITSAY)
 rest=[p for p in d.get('every') or [] if p['key'] not in out and not unavailable(by.get(p['key']))]
 for p in sorted(rest,key=lambda p:((by.get(p['key']) or {}).get('g')=='Hold',held_out(by.get(p['key'])) is not None,F.index(p['fit']) if p['fit'] in F else len(F),(by.get(p['key']) or {}).get('prank') or 10**6,p['key'])):n+=1;out[p['key']]=n
 return out,n
def rule(d,tot):
 """The numbering rule in one plain paragraph, shown on the page."""
 k=len(d['picks']);fits=[f for f in FITSAY if any(p['fit']==f for p in d.get('every') or [])]
 if tot<=k:return f'AI rank: 1 to {k} are the AI’s top picks, in its own order.'
 v=(fits[0]+', then '+', '.join(fits[1:-1])+(' and ' if len(fits)>2 else '')+fits[-1]) if len(fits)>1 else (fits[0] if fits else 'its verdict')
 return f'AI rank: 1 to {k} are the AI’s top picks, in its own order. From {k+1} on, every other home inside your limits follows the AI’s verdict ({v}), and inside one verdict the program rank. Homes that break your rules (a known build year before 1996, or a dwelling type the program could not confirm) come after those, even when the AI picked them, then homes you put on hold. One number for each home, {tot} in all.'
def picks(A,d=None):
 """[(AI place, pick, row or None, state)], in the AI's order; a place is never reused when a home sells."""
 by={r['_key']:r for r in A.data()[0]};return [(i,p,by.get(p['key']),state(p,by.get(p['key']))) for i,p in enumerate(gate(A,d or load())['picks'],1)]
def tax(r):
 lo,hi=[duty(int(v))['conditional_first_home_aud'] for v in (r['lo'] or r['hi'],r['hi'] or r['lo'])];k=lambda v:f'${round(v,-3):,.0f}'
 return 'No stamp duty at this price, if you qualify as a first-home buyer' if hi<1 else 'Stamp duty about '+(k(hi) if round(lo,-3)==round(hi,-3) else ('$0' if lo<1 else k(lo))+' to '+k(hi))+', if you qualify as a first-home buyer'
def program(A,r):
 """Your rank and the program's rank, both named, next to an AI rank box (owner, 17 Dec 2026: both AI and program rank)."""
 import glance as G;return G.ranks(A,r,skip=('ai',))
def reasons(p):return '<dl class="aiwhy"><dt>Why</dt><dd>'+E(p['why'])+'</dd><dt>Main worry</dt><dd>'+E(p['worry'])+'</dd><dt>Check first</dt><dd>'+E(p['check'])+'</dd></dl>'
def switch(on):return '<div class="chips" role="group" aria-label="Choose a ranking">'+''.join('<a'+(' class="on" aria-current="true"' if k==on else '')+f' href="{h}">{t}</a>' for k,h,t in(('ai','/ai','AI recommended'),('program','/buyers','Program rank')))+'</div>'
def rank_heading(n,content):
 """Keep the labelled numeral before the property name in DOM and visual order."""
 return '<div class="ai-rank-heading">'+(box(n,'AI rank','ai-rank-prefix') if n else '')+content+'</div>'
def full(A,i,p,r,s,use_live_rating=True):
 """Unified preview card (look.card inside .vgrid) matching Home & Program ranks. Full AI reasoning lives on /property."""
 import look as L
 if s=='gone' or not r:return L.gone_card(p['address'],SAY.get(s,'No longer listed'))
 note=f'{p["fit"]} fit'+(f' · {SAY[s]}' if s=='changed' else '')
 return L.card(A,r,ai=(i if use_live_rating else False),back='/ai',note=note)

def when(x):
 d=dt.datetime.fromisoformat(x['made_at']);return f"{d:%a} {d.day} {d:%b %Y}, {d:%I:%M %p}".replace(', 0',', ')
WHY={'new search':'ran by itself after a new search','facts changed':'ran by itself because facts changed','asked':'you asked for it','first':'first review, made by hand'}
def live(token,s):
 """Is one running, did the last one fail, and a button to run it now."""
 if s.get('state')=='running':return '<p class="callout" role="status"><strong>The AI is reading the homes now.</strong> It started at '+E(s['at'][11:16])+' and can take 10 to 20 minutes. Reload this page to see the new report.</p>'
 b='<p class="flag">The last AI review did not finish: '+E(s.get('error'))+' The report below is the last good one.'+(' It tries again by itself after '+E(s['after'][11:16])+'.' if s.get('after') and s.get('tries',0)<RV.TRIES else '')+'</p>' if s.get('state')=='failed' else ''
 return b+'<form method="post" action="/ai-run"><input type="hidden" name="csrf" value="'+E(token)+'"><button type="submit">Run the AI review again now</button></form>'
def used(d):
 """What the AI was told and what it read, with how many homes really had each fact."""
 c=d.get('coverage')
 if not c:return ''
 n=d['homes_read'];return '<section class="panel" id="data"><h2>What the AI looked at</h2><h3>Your needs, as told to the AI</h3><ul>'+''.join('<li>'+E(x)+'</li>' for x in d['buyer'])+'</ul><h3>Facts it was given</h3><p class="muted">Where a fact is missing, the AI is told it is unknown.</p><ul class="aifacts">'+''.join(f'<li><span><b>{E(a)}</b><small>{E(b)}</small></span><span>{E(k)} of {E(n)} homes</span></li>' for a,b,k in c)+'</ul></section>'
def rank_snapshot(A,d):
 """Capture the active published AI shortlist only; raw model list is not a historical baseline."""
 num,_=numbers(A,d)
 return {p['key']:num[p['key']] for _,p,_,state_ in picks(A,d)
         if state_!='gone' and p['key'] in num}

def record_published(A,c):
 """Record once, and only while this report's original search is still current."""
 d=load(None,A)
 st=A.data()[1]
 if not d.get('id') or d.get('search_run')!=st['current_search_run'] or (st.get('inventory_review_id') and d.get('review')!=st['inventory_review_id']):return
 c.execute('''CREATE TABLE IF NOT EXISTS ai_published_v1 (
            report_id TEXT PRIMARY KEY, search_run TEXT NOT NULL, review_id TEXT NOT NULL,
            report_version INTEGER, published_at TEXT NOT NULL, shortlist TEXT NOT NULL)''')
 if c.execute('SELECT 1 FROM ai_published_v1 WHERE report_id=?',(d['id'],)).fetchone():return
 ranks=rank_snapshot(A,d)
 after=A.data()[1]
 if any(after.get(k)!=st.get(k) for k in ('current_search_run','inventory_review_id')):return
 c.execute('INSERT OR IGNORE INTO ai_published_v1 VALUES (?,?,?,?,?,?)',
           (d['id'],d['search_run'],d.get('review') or '',d.get('version'),
            dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds'),json.dumps(ranks)))

def published_changes(now,previous,names):
 """Compare published positions without treating a shortlist departure as a sale."""
 out=[]
 for k,rank in sorted(now.items(),key=lambda item:item[1]):
  address=names.get(k,'Address no longer in the archived report')
  if k not in previous:out.append(f'New at #{rank}: {address}.')
  elif previous[k]!=rank:out.append(f'{address}: was #{previous[k]}, now #{rank}.')
 for k,rank in sorted(previous.items(),key=lambda item:item[1]):
  if k not in now:out.append(f'{names.get(k,"Address no longer in the archived report")}: left the published shortlist (was #{rank}).')
 return out

def change_panel(A,d,R):
 idx=next((i for i,p in enumerate(R) if p['id']==d['id']),None)
 if idx is None or idx+1==len(R):return ''
 try:
  with closing(A.connect_feedback()) as c:
   def snap(report):
    row=c.execute('SELECT shortlist FROM ai_published_v1 WHERE report_id=? AND search_run=? AND review_id=?',
                 (report['id'],report.get('search_run') or '',report.get('review') or '')).fetchone()
    return json.loads(row[0]) if row else None
   before=snap(R[idx+1]); now=snap(d)
 except (sqlite3.OperationalError,ValueError):
  before=None
 if before is None or now is None:
  return '<p class="muted">What changed: published ranks are unavailable for this pair of reports. The earlier raw AI order is not comparable.</p>'
 prior=R[idx+1]
 names={p['key']:p['address'] for report in (prior,d) for p in report.get('picks',[])}
 names.update({p['key']:p['address'] for _,p,_ in d.get('held',[])})
 changes=published_changes(now,before,names)
 return '<details class="panel"><summary><strong>What changed in the published shortlist ('+str(len(changes))+')</strong></summary>'+('<ul>'+''.join('<li>'+E(x)+'</li>' for x in changes)+'</ul>' if changes else '<p>No change in published top picks.</p>')+'</details>'

def page(A,token='',run=None,register=False):
 R=reports();d=load(run,A);s=RV.status()
 if d is None:return None
 if not d['picks'] and not d.get('every'):return A.page('AI recommended',switch('ai')+'<h1>AI recommended</h1><p>No AI review has been saved yet.</p>'+live(token,s))
 X=picks(A,d);st=A.data()[1];by={r['_key']:r for r in A.data()[0]};old=sum(x[3]!='same' for x in X);latest=d['id']==R[0]['id']
 b=switch('ai')+'<div class="heading"><div><h1>AI recommended for you</h1><p class="muted">Report of <strong>'+E(when(d))+'</strong> · '+E(WHY.get(d['trigger'],d['trigger']))+' · listings captured '+E(d['listings_as_of'])+'</p></div></div>'
 if not latest:b+='<p class="callout">This is an older report. The displayed order applies current rules to the archived picks; it is not a recorded historical ranking. <a href="/ai">Open the latest one</a></p>'
 elif d['search_run']!=st['current_search_run'] and s.get('state')!='running':b+='<p class="flag">There is a newer search than this report. The next AI review has not finished yet.</p>'
 history=""
 if len(R)>1:history+='<details class="panel"><summary>Earlier AI reports</summary><nav class="chips" aria-label="AI reports by date">'+''.join('<a'+(' class="on" aria-current="true"' if x['id']==d['id'] else '')+' href="/ai?run='+E(x['id'])+'">'+E(when(x))+'</a>' for x in R[:12])+'</nav></details>'
 history+=change_panel(A,d,R)
 register_url='/ai?'+urlencode(dict(view='register',**({'run':run} if run else {})))+'#every'
 if register:
  return A.page('Full AI rating register',b+'<p><a href="/ai'+('?'+urlencode({'run':run}) if run else '')+'">Back to AI shortlist</a></p>'+everyone(A,d,current=latest))

 import look as L
 num,tot=numbers(A,d)
 if tot>len(X):b+=f'<p class="muted">AI rating is the preferred view. <a href="{E(register_url)}">Open full AI ratings</a></p>'
 if old:b+=f'<p class="flag">{old} of {len(X)} picks have changed or are not confirmed available since this report.</p>'
 if s.get('state')=='running' and latest:b+=live(token,s)
 b+=L.legend()+'<div class="vgrid">'+''.join(full(A,*x,use_live_rating=latest) for x in X)+'</div>'
 b+='<p class="callout" id="airule">'+E(rule(d,tot))+(f' <a href="{E(register_url)}">Every home inside your limits: AI rank {len(X)+1} onward ({tot-len(X)})</a>' if tot>len(X) else '')+'</p>'
 b+=history+moved(A,d,num,tot,current=latest)
 n=[(p,by.get(p['key'])) for p in d['near']]
 if n:b+='<details class="panel"><summary>In-depth reviews that did not make the shortlist</summary><div class="vgrid">'+''.join(register_row(A,p,r,num,current=latest) for p,r in n)+'</div></details>'
 method='<section class="panel"><p>The AI read the stored facts for '+E(d['homes_read'])+' homes without seeing the program’s points, then read '+E(d.get('sheets_read') or d['adverts_read'])+' of them in full'+', with their adverts.'+(' It did this '+E(d['picks'][0]['passes'])+' separate times, and the order is the average.' if d['picks'] and d['picks'][0].get('passes') else '')+(' Another AI pass checked the sentences against the facts.' if d.get('coverage') else '')+(' <a href="#data">See what it looked at</a>' if d.get('coverage') else '')+'</p><p class="muted">It is an opinion. The AI has not seen the homes. A new report is made after each finished search.</p>'+(live(token,s) if latest and s.get('state')!='running' else '')+'</section>'
 b+=method+used(d)
 return A.page('AI recommended',b)
def moved(A,d,num,tot,*,current=True):
 """The AI's top picks that his rules moved down (gate()), with the reason. Listed, never deleted."""
 H=d.get('held') or []
 if not H:return ''
 by={r['_key']:r for r in A.data()[0]}
 return ('<section class="panel" id="moved"><h2>Picked by the AI, moved down by your rules ('+str(len(H))+')</h2><p>The AI put these in its top '+str(d['ai_picks'])+'. Your rules and the site’s holds apply after the raw AI picks. An unknown build year is not a reason to move a home down.</p>'
  +'<div class="vgrid">'+''.join(register_row(A,p,by.get(p['key']),num,extra=f'Raw AI #{i}; moved down: {why}',current=current) for i,p,why in H)+'</div></section>')
def has_read(A,r):
 """Does the latest AI report say anything about this home (a pick, a moved pick, looked at closely, or a verdict)?"""
 return r['_key'] in look(A)['ent']
def toprows(A,n=3):
 """Today's top AI picks as short rows for the phone home page (review 2): AI rank, home, price, fit, Your rank, one reason."""
 import decision as D
 X=[x for x in picks(A) if x[3]=='same'][:n]
 if not X:return ''
 L=look(A);out=''
 for i,p,r,_ in X:
  out+=('<article class="home ai">'+rank_heading(i,'<h3><a href="'+E(A.propurl(r['_key']))+'">'+E(p['address'])+'</a></h3>')
   +D.render(A,r)+D.ratings(A,r)+'<p class="muted">In-depth AI fit: '+E(p['fit'])+'</p></article>')
 return ('<section class="panel" id="aitop"><div class="row"><h2>Today’s top '+str(len(X))+' AI picks</h2><span class="muted">AI report of '+E(when(L['d']))+'</span></div><div class="homes">'+out+'</div>'
  +'<p><a href="/ai">See all the AI picks and reasons</a></p></section>')

def top(A,n=3):
 """The AI's first picks still for sale and unchanged, for the Home page."""
 import glance as G
 X=[x for x in picks(A) if x[3]=='same'][:n]
 if not X:return ''
 return '<h3 class="lane">AI recommended for you</h3><p class="muted">From the AI report of '+E(when(load(None,A)))+', for your budget, commute and build-year rules. <a href="/ai">See all the AI picks and reasons</a></p><div class="homes">'+''.join(G.card(A,r,label=i,say=p['why'],kind='AI rank') for i,p,r,_ in X)+'</div>'
def panel(A,r):
 """On a home's own page: what the AI said, if it picked or passed on this home."""
 d=load(None,A);s=lambda p:'<p class="flag">'+SAY[state(p,r)]+'</p>' if state(p,r)!='same' else ''
 num,tot=numbers(A,d) if d.get('picks') else ({},0)
 for i,p in enumerate(d['picks'],1):
  if p['key']==r['_key']:return f'<section class="panel" id="ai"><h2>AI recommendation: pick {i} of {len(d["picks"])}</h2><p class="muted">AI rank {i} of {tot} · {E(p["fit"])} fit · {E(program(A,r))} · AI report of {E(when(d))} · <a href="/ai">all AI picks</a></p>{s(p)}{reasons(p)}<p>{E(tax(r))}.</p></section>'
 for i,p,why in d.get('held') or []:
  if p['key']==r['_key']:return f'<section class="panel" id="ai"><h2>AI picked it, moved down by your rules</h2><p class="flag">The AI put it at {i} of {d["ai_picks"]}. It is moved out of the top places because of your rule: {E(why)}.</p><p class="muted">{"AI rank "+str(num[r["_key"]])+" of "+str(tot)+" · " if r["_key"] in num else ""}{E(p["fit"])} fit · {E(program(A,r))} · AI report of {E(when(d))} · <a href="/ai#moved">all AI picks</a></p>{s(p)}{reasons(p)}</section>'
 for p in d['near']:
  if p['key']==r['_key']:return f'<section class="panel" id="ai"><h2>AI recommendation: looked at closely, not picked</h2><p class="muted">{"AI rank "+str(num[r["_key"]])+" of "+str(tot)+" · " if r["_key"] in num else ""}{E(program(A,r))} · AI report of {E(when(d))} · <a href="/ai">all AI picks</a></p>{s(p)}<p>{E(p["why"])}</p></section>'

 return verdict(A,r,d)
FITSAY={'Strong':'Strong: top contenders','Good':'Good: worth a look','Fair':'Fair: could work with trade-offs','Weak':'Weak: clear problems for you','Avoid':'Avoid: a serious problem'}
def vnote(p):return ('<br><small class="muted">A number in this note was not found in the stored facts: '+E(', '.join(p['unchecked']))+'. Check it on the home page.</small>' if p.get('unchecked') else '')
def verdict(A,r,d=None):
 """On a home's own page: the AI's short verdict and AI rank, for any home inside the limits."""
 d=gate(A,d or load());p=next((p for p in d.get('every') or [] if p['key']==r['_key']),None)
 if not p:return ''
 num,tot=numbers(A,d);n=f' · AI rank {num[p["key"]]} of {tot}' if p['key'] in num else ''
 s=state(p,r);return f'<section class="panel" id="ai"><h2>AI verdict: {E(p["fit"])}{n}</h2><p class="muted">{E(program(A,r))} · Fact-sheet verdict of {E(p["at"][:10])}; ordered within its verdict group · <a href="/ai?view=register#every">every home</a></p>'+(f'<p class="flag">Kept below the homes that meet your rules: {E(held_out(r))}.</p>' if held_out(r) else '')+('<p class="flag">On hold is our own warning, so this home is kept apart from the AI verdict groups and comes last in the AI rank. The verdict below is a note only.</p>' if r.get('g')=='Hold' else '')+('<p class="flag">'+SAY[s]+'</p>' if s!='same' else '')+'<dl class="aiwhy"><dt>Why</dt><dd>'+E(p['why'])+vnote(p)+'</dd><dt>Main worry</dt><dd>'+E(p['worry'])+'</dd></dl></section>'
def register_row(A,p,r,num,*,extra='',findings=None,fact_sheet=False,current=True):
 """Unified preview card (look.card inside .vgrid) matching Home & Program ranks. Full AI verdict lives on /property."""
 import look as L
 status=('gone' if unavailable(r) else 'same') if fact_sheet else state(p,r)
 if not r or status=='gone':
  return L.gone_card(p['address'],SAY.get(status,'No longer listed'))
 rank=num.get(p['key']) if current else False
 note=extra.strip() if extra else (f'{p["fit"]} fit' if p.get('fit') else '')
 if len(note)>90:note=note[:87].rstrip()+'…'
 if status=='changed' and 'changed' not in note.lower():
  note=(note+' · changed' if note else SAY[status])
 return L.card(A,r,ai=rank,back='/ai?view=register',note=note or None)

def everyone(A,d,*,current=True):
 """Every home inside the limits after the top picks, grouped by the AI's verdict, each with its AI rank (see numbers())."""
 E2=d.get('every')
 if not E2:return ''
 import evidence as EV,look as L
 findings={}
 for f in EV.rows(A,'contract_findings'):findings.setdefault(f['property_key'],[]).append(f)
 by={r['_key']:r for r in A.data()[0]};pl={p['key']:i for i,p in enumerate(d['picks'],1)};num,tot=numbers(A,d);k=len(pl)
 rest=[p for p in E2 if p['key'] not in pl and p['key'] in num];hold=[p for p in rest if (by.get(p['key']) or {}).get('g')=='Hold'];hk={p['key'] for p in hold};rest=[p for p in rest if p['key'] not in hk]
 out=(f'<section class="panel" id="every"><h2>Every home inside your limits: AI rank {k+1} onward ({len(rest)+len(hold)})</h2>'
  f'<p>{E(rule(d,tot))} The top {k} are on the shortlist, so they are not repeated here.</p>'
  '<p class="muted">Every home for sale with a price shown up to $1,000,000, travel up to 90 minutes or not yet known, and at least 3 bed, 1 bath and 1 car, whatever group the program put it in. Open any home for full AI reasoning and evidence checks.</p>'
  +L.legend())
 first=True
 for fit in FITSAY:
  X=sorted((p for p in rest if p['fit']==fit),key=lambda p:(num.get(p['key']) or 10**9,(by.get(p['key']) or {}).get('prank') or 10**6,p['key']))
  if not X:continue
  out+=f'<details{" open" if first else ""}>';first=False
  out+=f'<summary><strong>{E(FITSAY[fit])} ({len(X)})</strong></summary><div class="vgrid">'
  for p in X:
   r=by.get(p['key'])
   out+=register_row(A,p,r,num,extra=('Moved down: '+held_out(r) if held_out(r) else ''),findings=findings.get(p['key'],[]),fact_sheet=True,current=current)
  out+='</div></details>'
 return out+onhold_list(A,hold,by,num,findings,current=current)+'</section>'
def onhold_list(A,hold,by,num,findings,*,current=True):
 """Homes on hold, our own warning, listed apart from the AI verdict groups (review 2). Their AI verdict is a note only."""
 if not hold:return ''
 X=sorted(hold,key=lambda p:(num.get(p['key']) or 10**9,p['key']))
 out=(f'<details id="onhold"><summary><strong>On hold, kept apart ({len(X)})</strong></summary>'
  '<p class="muted">Our checks flagged these homes. An AI rating is not clearance to offer.</p><div class="vgrid">')
 for p in X:
  r=by.get(p['key'])
  out+=register_row(A,p,r,num,findings=(findings or {}).get(p['key'],[]),fact_sheet=True,current=current)
 return out+'</div></details>'
