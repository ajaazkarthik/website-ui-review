"""Private, locally rendered Sydney geography with clickable suburb markers."""
import os
from pathlib import Path
import json,math,collections
from urllib.parse import urlencode
ROOT=Path(os.environ.get('HOME_HUNTER_ROOT') or next((p for p in (Path(__file__).resolve().parent.parent,) if (p/'data').is_dir()),Path.home()/'Projects/NSW_First_Home_Hunter'))
HERE=Path(__file__).resolve().parent
W,H=1040,790
WEST,EAST,SOUTH,NORTH=150.38,151.33,-34.19,-33.48
def project(lon,lat):
 return ((lon-WEST)/(EAST-WEST)*W,(NORTH-lat)/(NORTH-SOUTH)*H)
def locations():
 data=json.loads((ROOT/'data/suburb_discovery_universe.json').read_text())
 groups=collections.defaultdict(list)
 for r in data['rows']:
  if r.get('government_locality_confirmed') and isinstance(r.get('lat'),(int,float)) and isinstance(r.get('lon'),(int,float)):
   groups[r['suburb'].casefold()].append((r['lon'],r['lat']))
 return {k:next(iter(set(v))) for k,v in groups.items() if len(set(v))==1}
def paths(g):
 polys=[g['coordinates']] if g['type']=='Polygon' else g['coordinates']
 return ' '.join('M '+' L '.join(f'{x:.1f} {y:.1f}' for x,y in [project(*p[:2]) for p in ring])+' Z' for poly in polys for ring in poly if len(ring)>3)
def render(cc,display,base,selected=''):
 loc=locations();valid=[];missing=[]
 for name,z in display:
  pt=loc.get(name.casefold())
  if pt:valid.append((name,z,project(*pt)))
  else:missing.append(name)
 import homes_map as HM
 ps=[]
 for name,z,_ in sorted(valid,key=lambda q:-q[1]['n']):
  lon,lat=loc[name.casefold()];col='down' if z['down']>z['up'] else 'up' if z['up']>z['down'] else 'flat'
  ps.append(dict(y=round(lat,6),x=round(lon,6),c={'down':'g2','up':'r2','flat':'none'}[col],r=10+min(12,math.sqrt(z['n'])*1.8),n=str(z['down'] if col=='down' else z['up'] if col=='up' else z['n']),t=name,s=f"{z['n']} homes tracked",l=[f"{z['down']} price cuts, {z['up']} rises"],u='/suburbs?'+urlencode(dict(base,suburb=name)),lab=1))
 if selected:ps.sort(key=lambda p:p['t']!=selected)
 out=['<section class="panel mapwrap"><div class="row"><h2>Price changes by suburb</h2><span class="map-coverage">'+str(len(valid))+' / '+str(len(display))+' suburbs mapped</span></div>'+HM.widget(ps,'Suburb price change map','big labels',zoom=14 if selected and ps and ps[0]['t']==selected else 0).replace('data-zoom','data-go="Open suburb" data-zoom',1)]
 out.append('<div class="legend map-legend"><span><i class="swatch down"></i>More net decreases than increases</span><span><i class="swatch up"></i>More net increases than decreases</span><span><i class="swatch flat"></i>Equal / no observed movement</span><span>Marker size = tracked homes; number = prevailing direction count (grey = all homes)</span></div><p class="chart-caption">Pins mark suburb centres, not exact homes or street navigation. Marker colour reflects the selected listing sample, not suburb-wide sold-price performance.</p>')
 if missing:out.append('<p class="muted">Not mapped (no unique cached centre): '+cc.E(', '.join(missing))+'</p>')
 out.append('</section>')
 return ''.join(out)
