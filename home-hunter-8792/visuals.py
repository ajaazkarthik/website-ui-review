"""Buyer-first graphics: red rises, green falls. No network or JavaScript dependency."""
import datetime, html, math, collections
import presentation as P
def E(x):return html.escape(str(x),quote=True)
def number(x):return isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x)
def direction(reduction):
 if not number(reduction):return 'unknown'
 return 'down' if reduction>0 else 'up' if reduction<0 else 'flat'
def change(reduction):
 d=direction(reduction)
 if d=='unknown':return '<span class="trend unknown">— Not available</span>'
 if d=='flat':return '<span class="trend flat">→ 0.00% <small>No net change recorded</small></span>'
 return '<span class="trend '+d+'">'+('↓ ' if d=='down' else '↑ ')+f'{-reduction:+.2f}%</span>'
def legend():
 return '<div class="legend"><span><i class="swatch down"></i> Asking price falls</span><span><i class="swatch up"></i> Asking price rises</span><span><i class="swatch flat"></i> No net change recorded</span><span><i class="swatch unknown"></i> Unknown</span></div>'
def net_counts(rows):return collections.Counter(direction(r.get('pct')) for r in rows)
def donut(rows,caption='Net lower-guide direction'):
 counts=net_counts(rows);total=len(rows);circ=2*math.pi*58;offset=0
 out=['<div class="donut-wrap"><svg class="donut" viewBox="0 0 160 160" role="img" aria-label="'+E(caption)+'"><circle class="donut-track" cx="80" cy="80" r="58" fill="none" stroke-width="22"/>']
 for k in ('down','up','flat','unknown'):
  n=counts[k]
  if total and n:
   length=n/total*circ;out.append(f'<circle class="stroke-{k}" cx="80" cy="80" r="58" fill="none" stroke-width="22" stroke-dasharray="{length:.4f} {circ-length:.4f}" stroke-dashoffset="{-offset:.4f}" transform="rotate(-90 80 80)"><title>{E(k)}: {n}</title></circle>');offset+=length
 out.append(f'<text x="80" y="77" text-anchor="middle" class="donut-number">{total:,}</text><text x="80" y="96" text-anchor="middle" class="svg-small">records</text></svg><div class="donut-labels">')
 for k,label in [('down','Net decrease'),('up','Net increase'),('flat','No net change recorded'),('unknown','Unknown')]:
  n=counts[k];out.append(f'<div><span><i class="swatch {k}"></i>{label}</span><strong class="text-{k}">{n:,}</strong><small>{n/total:.1%}' if total else f'<div><span>{label}</span><strong>0</strong><small>0%')
  out.append('</small></div>')
 return ''.join(out)+'</div></div>'
def diverging(reduction,limit=20):
 if not number(reduction):return '<span class="muted">Not available</span>'
 # Numeric reduction >0 maps to negative price change (left).
 value=-reduction;w=min(abs(value)/limit,1)*68;x=80-w if value<0 else 80
 return '<svg class="diverging" viewBox="0 0 160 20" role="img" aria-label="'+E(f'Actual net lower-guide change {value:+.2f}%')+'"><rect x="12" y="6" width="136" height="8" rx="4" class="chart-track"/><line x1="80" y1="2" x2="80" y2="18" class="zero-line"/><rect x="'+f'{x:.2f}'+'" y="4" width="'+f'{max(w,1) if value else 0:.2f}'+'" height="12" rx="3" class="fill-'+direction(reduction)+'"/></svg>'
def parse_date(s):
 try:return datetime.datetime.fromisoformat(str(s).replace('Z','+00:00')).date()
 except (ValueError,TypeError):return None
def history(events,small=False):
 # Source order for same-day observations; calendar spacing otherwise.
 # Break across missing prices, withdrawal/relisting, and campaign resets.
 rows=[]
 for x in P.buyer_events(events):
  if len(x)<5:continue
  date=parse_date(x[0]);lo=x[2];hi=x[3]
  if date:rows.append((date,str(x[1]),lo if number(lo) and lo>0 else None,hi if number(hi) and hi>0 else None,str(x[4])))
  elif str(x[1]).casefold()=='end of id' and rows:rows.append((rows[-1][0],'end of ID',None,None,str(x[4])))
 vals=[n for r in rows for n in r[2:4] if n is not None]
 if not vals:return '<p class="muted">No dated numeric guide to plot.</p>'
 w,h=(155,48) if small else (760,254)
 l,r,t,b=(5,5,6,5) if small else (76,26,20,44)
 minv,maxv=min(vals),max(vals);pad=max((maxv-minv)*.13,maxv*.008,1);mn=minv-pad;mx=maxv+pad
 start=min(z[0] for z in rows);end=max(z[0] for z in rows);span=(end-start).days
 def xy(z,v,i):
  return (l+(w-l-r)*((z[0]-start).days/span if span else i/max(1,len(rows)-1)),t+(h-t-b)*(mx-v)/(mx-mn))
 def fmt(v):return f'${v/1000:,.0f}k' if v<1000000 else f'${v/1000000:.2f}m'
 out=[f'<svg class="{"spark" if small else "price-chart"}" viewBox="0 0 {w} {h}" role="img" aria-label="Dated asking-price history; green down, red up; dashed upper guide">']
 if not small:
  for i in range(5):
   y=t+(h-t-b)*i/4;v=mx-(mx-mn)*i/4
   out.append(f'<line x1="{l}" y1="{y:.1f}" x2="{w-r}" y2="{y:.1f}" class="gridline"/><text x="{l-9}" y="{y+4:.1f}" text-anchor="end" class="svg-small">{E(fmt(v))}</text>')
  out.append(f'<text x="{l}" y="{h-14}" class="svg-small">{E(start.strftime("%d/%m/%Y"))}</text><text x="{w-r}" y="{h-14}" text-anchor="end" class="svg-small">{E(end.strftime("%d/%m/%Y"))}</text>')
 prev=None
 for i,z in enumerate(rows):
  day,event,lo,hi,source=z
  reset=event.casefold() in ('listed','relisted','withdrawn','price_withheld','withheld','end of id','first observed guide','guide range first observed','guide first observed','guide restored') or 'reset' in event.casefold()
  if prev and event.casefold()=='first rea' and prev[1][4]=='archive' and prev[1][2]!=lo:reset=True
  if lo is None or reset:prev=None
  if lo is None:continue
  x,y=xy(z,lo,i)
  if prev:
   j,p=prev;px,py=xy(p,p[2],j);col=direction(p[2]-lo)
   out.append(f'<path d="M {px:.2f} {py:.2f} H {x:.2f} V {y:.2f}" class="guide-line stroke-{col}"><title>{E(day.strftime("%d/%m/%Y"))}: {E(fmt(p[2]))} to {E(fmt(lo))}</title></path>')
   if not small and p[3] and hi and (p[3]!=p[2] or hi!=lo):
    ux,uy=xy(p,p[3],j);vx,vy=xy(z,hi,i);out.append(f'<path d="M {ux:.2f} {uy:.2f} H {vx:.2f} V {vy:.2f}" class="upper-guide"/>')
  col=direction(prev[1][2]-lo) if prev else 'flat'
  out.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="{2.5 if small else 4.5}" class="fill-{col}"><title>{E(day.strftime("%d/%m/%Y"))} · {E(P.label(event))} · {E(fmt(lo))} · {E(source)}</title></circle>')
  prev=(i,z)
 out.append('</svg>')
 if not small:out.append('<p class="chart-caption">Solid line: lower advertised guide. Dashed line: upper guide when available. Dots mark recorded events or meaningful starting guides; unchanged collection dates are omitted. Vertical scale is local to the property. Gaps are not interpolated.</p>')
 return ''.join(out)
def top_moves(rows,n=8):
 down=sorted([x for x in rows if direction(x.get('pct'))=='down'],key=lambda r:-r['pct'])[:n]
 up=sorted([x for x in rows if direction(x.get('pct'))=='up'],key=lambda r:r['pct'])[:n]
 lim=max([abs(r['pct']) for r in down+up]+[1])
 def chart(rs,side):
  if not rs:return '<p class="muted">No matching recorded movement.</p>'
  return '<div class="top-moves">'+''.join('<div class="move-item"><div>'+r['url']+change(r['pct'])+'</div><svg viewBox="0 0 320 12" preserveAspectRatio="none" role="img" aria-label="'+E(f'{-r["pct"]:+.2f}%')+'"><rect x="0" y="1" width="320" height="10" rx="4" class="chart-track"/><rect x="0" y="1" width="'+f'{abs(r["pct"])/lim*320:.2f}'+'" height="10" rx="4" class="fill-'+side+'"/></svg></div>' for r in rs)+'</div>'
 return '<div class="dashboard-grid"><section class="panel visual-panel"><h2>Largest net decreases</h2>'+chart(down,'down')+'</section><section class="panel visual-panel"><h2>Largest net increases</h2>'+chart(up,'up')+'</section></div>'
def countbars(items):
 m=max([n for _,n,_ in items]+[1]);out=[]
 for name,n,k in items:
  width=280*n/m if m else 0
  out.append('<div class="visual-bar"><span>'+E(name)+'</span><svg viewBox="0 0 280 13" preserveAspectRatio="none" aria-hidden="true"><rect x="0" y="1" width="280" height="11" rx="4" class="chart-track"/><rect x="0" y="1" width="'+f'{width:.2f}'+'" height="11" rx="4" class="fill-'+k+'"/></svg><strong>'+E(n)+'</strong></div>')
 return '<div class="visual-bars">'+''.join(out)+'</div>'
def price_delta_from_history(h):return h.get('net_pct')
