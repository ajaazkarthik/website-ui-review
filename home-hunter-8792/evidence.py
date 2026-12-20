"""Dated evidence a listing search cannot give us: auction results and contract findings.
Stored in the owner's notes database, never in the canonical property database."""
import datetime as dt,sys
from contextlib import closing
from html import escape as E
import seller as SP
import contract_web as CW
OUT={'sold':'Sold at auction','sold_before':'Sold before auction','passed_in':'Passed in','no_bids':'Passed in with no bids','withdrawn':'Auction cancelled','postponed':'Auction moved'}
SRC={'published':'Published result page','attended':'I was at the auction','agent':'The agent told me','other':'Someone else told me'}
TOPIC=['Title','Possession','Rent','Flood','Drainage','Bushfire','Strata','Easement','Finance','Deposit','Settlement','Repairs','Other']
LEVEL={'hold':'Do not buy until cleared','check':'Ask the solicitor','ok':'No issue found in the cited scope'}
def init(c):
 c.executescript('''CREATE TABLE IF NOT EXISTS auction_results(id INTEGER PRIMARY KEY,property_key TEXT NOT NULL,address TEXT NOT NULL,auction_date TEXT NOT NULL,outcome TEXT NOT NULL,source TEXT NOT NULL,url TEXT,note TEXT,recorded_at TEXT NOT NULL);
 CREATE TABLE IF NOT EXISTS contract_findings(id INTEGER PRIMARY KEY,property_key TEXT NOT NULL,address TEXT NOT NULL,topic TEXT NOT NULL,level TEXT NOT NULL,pages TEXT NOT NULL,finding TEXT NOT NULL,wording TEXT,document TEXT,recorded_at TEXT NOT NULL);
 CREATE INDEX IF NOT EXISTS ar_key ON auction_results(property_key);CREATE INDEX IF NOT EXISTS cf_key ON contract_findings(property_key);''')
now=lambda:dt.datetime.now().astimezone().isoformat(timespec='seconds')
def rows(A,table,k=None):
 assert table in('auction_results','contract_findings')
 with closing(A.connect_feedback()) as c:return [dict(x) for x in c.execute(f'select * from {table}'+(' where property_key=?' if k else '')+' order by id',(k,) if k else ())]
def add_auction(A,r,day,outcome,source,url='',note='',today=None):
 try:d=dt.date.fromisoformat(day)
 except ValueError:raise ValueError('Choose the auction date.')
 if outcome not in OUT or source not in SRC:raise ValueError('Choose the result and where you got it.')
 if d>(today or dt.date.today()) and outcome not in('sold_before','withdrawn','postponed'):raise ValueError('That auction has not happened yet.')
 url=url.strip()
 if url and not url.startswith('https://'):raise ValueError('The link must start with https://')
 if source=='published' and not url:raise ValueError('Add the link to the published result.')
 if len(url)>500 or len(note)>1000:raise ValueError('The link or note is too long.')
 with closing(A.connect_feedback()) as c,c:c.execute('insert into auction_results(property_key,address,auction_date,outcome,source,url,note,recorded_at) values(?,?,?,?,?,?,?,?)',(r['_key'],r['a'],day,outcome,source,url,note.strip(),now()))
def add_finding(A,r,topic,level,pages,finding,wording='',document=''):
 if topic not in TOPIC or level not in LEVEL:raise ValueError('Choose a topic and what it means.')
 if not pages.strip() or not finding.strip():raise ValueError('Enter the page number and what the contract says.')
 if len(pages)>60 or len(finding)>1500 or len(wording)>600 or len(document)>200:raise ValueError('One of the answers is too long.')
 with closing(A.connect_feedback()) as c,c:c.execute('insert into contract_findings(property_key,address,topic,level,pages,finding,wording,document,recorded_at) values(?,?,?,?,?,?,?,?,?)',(r['_key'],r['a'],topic,level,pages.strip(),finding.strip(),wording.strip(),document.strip(),now()))
def latest(A,k):
 """Latest auction's newest record. A published or witnessed result outranks hearsay about the same auction."""
 v=rows(A,'auction_results',k)
 if not v:return None
 day=max(x['auction_date'] for x in v);return max((x for x in v if x['auction_date']==day),key=lambda x:(x['source'] in('published','attended'),x['id']))
def opt(d):return ''.join(f'<option value="{E(k)}">{E(v)}</option>' for k,v in d.items())
def auction_form(r,token):
 return f'<details class="addev"><summary>Add an auction result</summary><form method="post" action="/auction-result" class="feedbackform"><input type="hidden" name="csrf" value="{E(token)}"><input type="hidden" name="key" value="{E(r["_key"])}"><label>Auction date<input type="date" name="day" required></label><label>Result<select name="outcome">{opt(OUT)}</select></label><label>Where did this come from?<select name="source">{opt(SRC)}</select></label><label>Link to the result, if published<input type="url" name="url" maxlength="500"></label><label>Note<input name="note" maxlength="1000"></label><button type="submit">Save result</button></form></details>'
def contract(A,r,token,forms=True):
 """forms=False (sold homes): show saved findings and documents, no forms."""
 v=rows(A,'contract_findings',r['_key']);o='<section class="panel" id="contract"><h2>What the contract says</h2>'
 if v:
  o+=f'<p class="muted">Page-linked findings from the saved documents. A solicitor should confirm these points; the cited checks do not establish legal clearance.</p>'
  for l in LEVEL:
   z=[x for x in v if x['level']==l]
   if z:o+=f'<h3>{E(LEVEL[l])}</h3>'+''.join(f'<article class="finding f-{l}"><h4>{E(x["topic"])} <small>{CW.finding_link(A,x)}</small></h4><p>{E(x["finding"])}</p>'+(f'<blockquote>{E(x["wording"])}</blockquote>' if x['wording'] else '')+'</article>' for x in z)
 else:o+='<p>No page-cited findings saved yet. A PDF may already be archived below.</p>'
 o+=CW.panel(A,r,token,forms)
 if not forms:return o+'</section>'
 return o+f'<details class="addev"><summary>Add a contract finding</summary><form method="post" action="/contract-finding" class="feedbackform"><input type="hidden" name="csrf" value="{E(token)}"><input type="hidden" name="key" value="{E(r["_key"])}"><label>Topic<select name="topic">{opt({t:t for t in TOPIC})}</select></label><label>What it means<select name="level">{opt(LEVEL)}</select></label><label>Page<input name="pages" required maxlength="60"></label><label>In plain words<textarea name="finding" required maxlength="1500"></textarea></label><label>Exact wording, if useful<textarea name="wording" maxlength="600"></textarea></label><label>Document name<input name="document" maxlength="200"></label><button type="submit">Save finding</button></form></details></section>'
def auctions(A,today=None):
 """Auctions named in saved adverts, split into ones that need a result and ones still to come."""
 today=today or dt.date.today();rr,_=A.data();ob=SP.load(A)['obs'];need=[];soon=[]
 for r in rr:
  o=ob.get(str(r.get('id')),[]);day=None
  for s,b,a in o:day=SP.auction_day(a,s) or day
  if not day:continue
  x=latest(A,r['_key']);x=x if x and x['auction_date']>=day.isoformat() else None
  if day>=today and not x:soon.append((day,r,None))
  else:need.append((day,r,x))
 return sorted(need,key=lambda z:(z[2] is not None,-z[0].toordinal(),z[1]['a'])),sorted(soon,key=lambda z:(z[0],z[1]['a']))
def page(A):
 import glance as G
 need,soon=auctions(A);ob=SP.load(A)['obs']
 def row(d,r,x):
  last=ob[str(r['id'])][-1];uo='under offer' in last[1].lower()
  st=f'<strong>{E(OUT[x["outcome"]])}</strong><br><small>{E(SRC[x["source"]])}'+(f' · <a href="{E(x["url"])}" rel="noreferrer" target="_blank">link</a>' if x['url'] else '')+'</small>' if x else ('Probably sold or sale agreed' if uo else 'Probably did not sell' if last[0]>d else 'Not known')+f'<br><small>{"Under offer" if uo else "Still advertised" if last[0]>d else "Last seen"} on {last[0]:%-d %b}</small>'
  return f'<tr><td>{d:%a %-d %b}</td><td><a href="{E(A.propurl(r["_key"]))}#negotiate">{E(r["a"])}</a></td><td>{E((r.get("t") or "").capitalize() or "–")}</td><td><strong>{E(G.span(r))}</strong></td><td>{st}</td></tr>'
 t=lambda h,z:f'<section class="panel"><h2>{h} ({len(z)})</h2>'+('<div class="table-scroll"><table><thead><tr><th>Date</th><th>Home</th><th>Type</th><th>Asking guide</th><th>Result</th></tr></thead><tbody>'+''.join(z)+'</tbody></table></div>' if z else '<p>None.</p>')+'</section>'
 b='<div class="heading"><div><h1>Auction results</h1><p class="muted">Auction dates come from the adverts we save. “Probably” means we worked it out from the advert staying up, so check it before you rely on it.</p></div><a class="button" href="https://www.domain.com.au/auction-results/sydney/" rel="noreferrer" target="_blank">Check on Domain</a></div>'
 return A.page('Auction results',b+t('Auction day has passed',[row(*z) for z in need])+t('Coming up',[f'<tr><td>{d:%a %-d %b}</td><td><a href="{E(A.propurl(r["_key"]))}">{E(r["a"])}</a></td><td>{E((r.get("t") or "").capitalize() or "–")}</td><td><strong>{E(G.span(r))}</strong></td><td>Not held yet</td></tr>' for d,r,_ in soon]))
