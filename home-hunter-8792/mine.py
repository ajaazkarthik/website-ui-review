"""Homes the buyer follows, and why a home is on hold. Display only: nothing here changes a rank."""
import re
from contextlib import closing
from html import escape
import evidence as EV,hazard as HZ,decision as D
import contract_library as CL
E=lambda x:escape(str(x if x is not None else ''),quote=True)
SAY={'flood':'The official map marks this address as flood-prone.','bushfire':'The official map marks this address as bushfire-prone land.','mapping':'The official flood and bushfire map check did not finish.'}
def init(c):c.execute('CREATE TABLE IF NOT EXISTS followed(property_key TEXT PRIMARY KEY,address TEXT NOT NULL,active INTEGER NOT NULL,changed_at TEXT NOT NULL)')
def keys(A):
 """Followed by button, or the buyer saved a note, an auction result or a contract finding. 'Stop following' wins."""
 with closing(A.connect_feedback()) as c:
  if not c.execute("select 1 from sqlite_master where name='followed'").fetchone():f={}
  else:f=dict(c.execute('select property_key,active from followed'))
  own={k for t in('feedback','auction_results','contract_findings') for k,in c.execute(f'select property_key from {t}')}
 own.update(d['property_key'] for d in CL.rows())
 return {k for k in own|set(f) if k!='__general__' and f.get(k,1)}
def follow(A,r,on):
 with closing(A.connect_feedback()) as c,c:init(c);c.execute('insert or replace into followed values(?,?,?,?)',(r['_key'],r['a'],int(on),EV.now()))
def homes(A):
 k=keys(A);return [r for r in A.data()[0] if r['_key'] in k]
def why(A,r):
 """Plain reasons this home is on hold, or []."""
 findings=EV.rows(A,'contract_findings',r['_key'])
 saved=[x for x in findings if x['level']=='hold']
 if r['g']!='Hold' and not saved and not HZ.holds(r):return []
 f=[f"{x['topic']}: {x['finding']} (contract page {x['pages']})" for x in saved]
 if f:return f
 h=HZ.holds(r);d=HZ.field(r,'Property-specific hold')
 return [x for x in(*(t for k,t in SAY.items() if k in h),re.sub(r'\s+',' ',d)[:300] if d and not d.startswith('{') else '') if x] or ['A check found a warning that must be cleared first.']
def panel(A,r):
 w=why(A,r)
 return '' if not w else '<section class="panel hold" id="hold"><h2>Why this home is on hold</h2><p><strong>“On hold” is our warning to you, not a confirmation of the seller’s status.</strong> Do not make an offer until these points are cleared:</p><ul>'+''.join('<li>'+E(x)+'</li>' for x in w)+'</ul><p><a href="#contract">See contract findings and page references</a></p><p>This warning takes precedence over either rating. Review the linked evidence with the relevant professional before making an offer.</p></section>'
def button(A,r,token):
 on=r['_key'] in keys(A)
 return '<form method="post" action="/follow" class="follow"><input type="hidden" name="csrf" value="'+E(token)+'"><input type="hidden" name="key" value="'+E(r['_key'])+'"><input type="hidden" name="on" value="'+('0' if on else '1')+'"><button>'+('Stop following this home' if on else 'Add to My homes')+'</button></form>'
def cards(A,rr):
 import glance as G
 return '<div class="vgrid">'+''.join(G.card(A,r) for r in rr)+'</div>'
def warning_rows(A):
 out=[]
 for r in homes(A):
  d=D.readiness(A,r)
  if d.reasons and not d.tone=='historic':
   out.append((r,d))
 return sorted(out,key=lambda v:(v[1].tone!='hold',v[0]['a']))
def warnings(A,entries=None):
 if entries is None:entries=warning_rows(A)
 if not entries:return ''
 out=['<p><a href="'+E(A.propurl(r['_key']))+'"><strong>'+E(r['a'])+'</strong></a>: '+E(d.label)+'. '+E(d.reasons[0])+'</p>' for r,d in entries[:5]]
 return ('<section class="panel" id="warn"><h2>Warnings on homes you follow ('+str(len(entries))+')</h2>'
  +''.join(out)+(f'<p><a href="/mine">See all {len(entries)}</a></p>' if len(entries)>5 else '')+'</section>')
def rows(A):
 import glance as G
 rr=homes(A)
 if not rr:return ''
 return ('<section class="panel" id="mine"><div class="row"><h2>My homes ('+str(len(rr))+')</h2><a href="/mine">See all</a></div><p class="muted">Homes you follow or saved something about.</p>'+'<div class="vgrid">'+''.join(G.card(A,r) for r in rr[:6])+'</div>'+'</section>')
def lane(A):
 rr=homes(A)
 return '' if not rr else '<h3 class="lane">My homes</h3><p class="muted">Homes you follow or saved something about. <a href="/mine">See all</a></p>'+cards(A,rr[:3])
def page(A):
 rr=homes(A);here={r['_key'] for r in rr}
 b='<div class="heading"><div><h1>My homes</h1><p class="muted">Every home you follow, or saved a note, auction result or contract finding about. They stay here whatever their rank.</p></div></div>'
 b+='<p><a href="/inspected">Inspected log &amp; scorecard →</a> · <a href="/contracts">Property document library (including archived homes)</a></p>'
 b+=cards(A,rr) if rr else '<p>No homes yet. Open a home and choose “Add to My homes”.</p>'
 gone=len(keys(A)-here)
 return A.page('My homes',b+(f'<p class="muted">{gone} of your homes are no longer in the latest search.</p>' if gone else ''))
