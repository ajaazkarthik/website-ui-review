"""Loan, income and price outlook for one home. Display only: no ranking points. Figures and sources are in macro.json."""
import json,math
from html import escape as E
from pathlib import Path
import fair_value as FV
from ownership_budget_scenarios import duty,repayment
HERE=Path(__file__).parent
PILOT={'20 / 46 stewart st ermington':'Ermington'}
M=lambda v:f'${v:,.0f}'
K=lambda v:f'${v/1e6:.2f}m' if v>=999500 else M(round(v,-3))[:-4]+'k'
def tax(y):
 """2026-27 resident income tax plus the 2% Medicare levy. Ignores offsets, study loans and the surcharge."""
 t=0
 for lo,hi,r in((18200,45000,.15),(45000,135000,.30),(135000,190000,.37),(190000,1e12,.45)):t+=max(0,min(y,hi)-lo)*r
 return t+.02*y
def income_needed(loan,rate,living,earners):
 """Smallest before-tax household income that covers the loan at `rate` plus living costs. Rounded up to $1,000."""
 need=12*(repayment(loan,1,rate)+living);lo,hi=0,2e6
 while hi-lo>1:
  y=(lo+hi)/2
  if y-earners*tax(y/earners)>=need:hi=y
  else:lo=y
 return math.ceil(hi/1000)*1000
def share_earning(d,place,income):
 """Share of households at or above `income` today. 2021 Census bands are raised by NSW wage growth."""
 w=income/52/(d['income']['wage_index_now']/d['income']['wage_index_census']);n=d['income'][place];c=0
 for (lo,hi),k in zip(d['income']['bands'],n):
  if lo>=w:c+=k
  elif hi is None:return None
  elif hi+1>w:c+=k*(hi+1-w)/(hi+1-lo)
 return c/sum(n)
def forecast(d,now):
 o=d['outlook'];a=now*(1+o['year1']);b=a*(1+o['year2_growth'])
 return [('Today',now,None,None),('December 2027',a,a*math.exp(-o['error1']),a*math.exp(o['error1'])),('December 2028',b,b*math.exp(-o['error2']),b*math.exp(o['error2']))]
def loans(d,price):
 r=d['rates'];l=d['living'];out=[]
 for dep in(.20,.10,.05):
  loan=price*(1-dep);out.append(dict(dep=dep,deposit=price*dep,loan=loan,month=repayment(loan,1,r['used']),up=repayment(loan,1,r['used']+1),down=repayment(loan,1,r['used']-1),
   couple=income_needed(loan,r['used']+r['buffer'],l['couple']+l['home'],2),single=income_needed(loan,r['used']+r['buffer'],l['single']+l['home'],1)))
 return out
def chart(F,ask):
 lo=min(f[2] or f[1] for f in F)*.96;hi=max(f[3] or f[1] for f in F)*1.03;Y=lambda v:190-(v-lo)/(hi-lo)*160;X=[110,340,570]
 b='<svg class="outlook" viewBox="0 0 700 240" role="img" aria-label="Estimated value today and in December 2027 and 2028, with likely ranges">'
 b+=f'<path class="ask" d="M40 {Y(ask):.0f}H660"/><text x="40" y="{Y(ask)+22:.0f}">Asking {K(ask)}</text>'
 for x,(n,v,a,z) in zip(X,F):
  if a:b+=f'<rect class="range" x="{x-9}" y="{Y(z):.0f}" width="18" height="{Y(a)-Y(z):.0f}" rx="9"/><text x="{x+18}" y="{Y(z)+10:.0f}">{K(z)}</text><text x="{x+18}" y="{Y(a)+12:.0f}">{K(a)}</text>'
  b+=f'<circle cx="{x}" cy="{Y(v):.0f}" r="7"/><text class="mid" x="{x-18}" y="{Y(v)+5:.0f}" text-anchor="end">{K(v)}</text><text x="{x}" y="228" text-anchor="middle">{n}</text>'
 return b+'</svg>'
def panel(A,r):
 place=PILOT.get(r['_key']);z=FV.of(A,r);ask=[v for v in(r['lo'],r['hi']) if v]
 if not place or not z or not ask:return ''
 d=json.loads((HERE/'macro.json').read_text());price=sum(ask)/len(ask);q=d['rates'];F=forecast(d,z['est']);L=loans(d,price);t=L[0];du=duty(int(price))
 g=100*d['outlook']['year1'];s=share_earning(d,place,t['couple']);s2=share_earning(d,'Greater Sydney',t['couple']);ft=d['income']['fulltime_week_nsw']*52
 pc=lambda v:'too few to measure' if v is None else f'about {100*v:.0f} in 100'
 b='<section class="panel" id="loan"><h2>Can we afford it?</h2>'
 b+=f'<p class="lead">With a 20% deposit you would borrow <strong>{M(t["loan"])}</strong> and repay about <strong>{M(t["month"])} a month</strong>. A couple would need to earn about <strong>{M(t["couple"])} a year</strong> together, before tax.</p>'
 b+='<div class="table-scroll"><table><thead><tr><th>Deposit</th><th>Loan</th><th>Monthly repayment</th><th>Couple needs</th><th>One earner needs</th></tr></thead><tbody>'
 b+=''.join(f'<tr><td>{x["dep"]:.0%}<small>{M(x["deposit"])}</small></td><td>{M(x["loan"])}</td><td>{M(x["month"])}<small>{M(x["down"])} if rates fall 1 point, {M(x["up"])} if they rise 1</small></td><td>{M(x["couple"])}</td><td>{M(x["single"])}</td></tr>' for x in L)+'</tbody></table></div>'
 b+=f'<ul><li>You also need about <strong>{M(du["conditional_first_home_aud"])}</strong> in stamp duty. At this price the first-home discount saves only {M(du["conditional_saving_aud"])}. It is full up to $800,000 and ends at $1,000,000.</li>'
 b+=f'<li>{pc(s).capitalize()} Ermington households and {pc(s2)} Greater Sydney households earn {M(t["couple"])} or more. That is the 2021 Census raised by wage growth.</li><li>Average full-time pay in NSW is about {M(round(ft,-2))} a year, so two average full-time wages are about {M(round(2*ft,-2))}.</li>'
 b+='<li>A first-home buyer can use the 5% deposit scheme without mortgage insurance if they qualify. Outside the scheme, a deposit under 20% usually adds insurance, which is not included here.</li></ul>'
 b+=f'<p class="muted">Assumes a 30-year loan at {q["used"]}%. Reserve Bank data shows new loans averaged {q["new_loan_oct"]}% in October, and the November rise added 0.25. Income needed uses the bank test of {q["used"]+q["buffer"]:.2f}%, with our assumed living costs of {M(d["living"]["couple"])} a month for a couple or {M(d["living"]["single"])} for one person, plus {M(d["living"]["home"])} for strata, council and water. This home’s real levies are not known. Children, car loans, cards and study debts raise the income needed.</p></section>'
 b+=f'<section class="panel" id="outlook"><h2>Where could the price go?</h2><p class="lead">Our middle estimate is a further fall of about <strong>{abs(g):.0f}%</strong> by December 2027, then a slow recovery. <strong>Confidence: Low.</strong></p>'+chart(F,price)
 b+=f'<p>The shaded bars are as wide as 8 in 10 of the errors in our tests on past years. They start from our estimate of {M(z["est"])}, which is itself uncertain, and do not allow for the flood and drainage warning on this home.</p>'
 i=d['demand'];iv=100*(i['investor_loans'][1]/i['investor_loans'][0]-1);fh=100*(i['first_home_loans'][1]/i['first_home_loans'][0]-1);p=d['prices'];f=d['inflation'];u=d['supply']
 rows=[('bad','Interest rates',f'The cash rate rose from {q["cash_start_2026"]:.2f}% to {q["cash"]}% in 2026. It was held on 8 December. Higher rates cut what buyers can borrow.'),
  ('bad','Tax change',f'Negative gearing was limited, not abolished. From 1 July 2027 it applies only to new homes. Established homes owned before 12 May 2026 keep it. Budget modelling, as reported in the media, had prices growing about 2% less over a couple of years. This home is established, so an investor buying it now would lose the benefit.'),
  ('bad','Demand',f'NSW investor loans fell {abs(iv):.0f}% from late 2025 to the September quarter. First-home loans fell {abs(fh):.0f}%. Sydney sales are {abs(p["sales_vs_year_ago"])}% lower than a year ago.'),
  ('bad','Recent prices',f'Sydney values are {abs(p["from_peak"])}% below their {p["peak"]} peak. Units, which include most townhouses, fell {abs(p["units_3m"])}% in three months and houses fell {abs(p["houses_3m"])}%.'),
  ('ok','Inflation and pay',f'Inflation is {f["cpi"]}% and NSW wages rose {f["wages_nsw"]}%, so pay is falling behind. The Reserve Bank expects inflation of {f["forecast_dec_2027"]}% by December 2027.'),
  ('good','Supply',f'Sydney approved about {u["approvals_12m"]:,} homes in the year to October, with the monthly rate little changed from 2025. NSW added about {i["population_year"]:,} people in the year to March. Slow building supports prices over time.')]
 b+='<h3>What is pushing the price</h3><dl class="drivers">'+''.join(f'<div><dt><span class="sig {l}"><i aria-hidden="true"></i> {n}</span></dt><dd>{E(v)}</dd></div>' for l,n,v in rows)+'</dl>'
 b+='<details><summary>How we made this outlook</summary><p>NAB expected Sydney to fall about 14% from its peak and CommBank about 13%. NAB later raised its national figure by 3 points. Sydney is already down 11.9%, so we used a further 4% fall to a low around mid-2027, then no change to December, then growth of 2.4% in 2028 to match forecast inflation. These steps are our judgement.</p><p>We tested simple formulas on Sydney townhouse and unit prices since 2003. None beat a plain average, so we do not claim a precise forecast. The ranges come from those tests: 8 in 10 one-year errors were within 9%, and two-year errors within 14%. The tests had few large falls, so a worse result is possible.</p></details>'
 b+='<p class="muted">This is an estimate, not financial advice. A lender or broker can confirm what you can borrow. Sources: '+', '.join(f'<a href="{E(h)}" rel="noreferrer" target="_blank">{E(n)} ({E(o)})</a>' for n,o,h in d['sources'])+f'. Checked {d["as_of"]}.</p></section>'
 return b
