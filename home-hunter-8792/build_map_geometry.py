"""Prepare simplified geographic council outlines from the existing local archive."""
from pathlib import Path
import json,hashlib
from shapely.geometry import shape,box,mapping
ROOT=Path(__file__).resolve().parent.parent
p=ROOT/'data/building_age_lga_boundaries.geojson';raw=p.read_bytes()
extent=box(150.35,-34.25,151.36,-33.45)
out=[]
for f in json.loads(raw)['features']:
 g=shape(f['geometry'])
 if not g.is_valid:g=g.buffer(0)
 g=g.intersection(extent).simplify(.00065,preserve_topology=True)
 if not g.is_empty and g.geom_type in ('Polygon','MultiPolygon'):
  out.append({'name':f['properties']['LGANAME'],'geometry':mapping(g)})
dst=ROOT/'local_buyer_site/map_geometry.json'
dst.write_text(json.dumps({'source':str(p.relative_to(ROOT)),'sha256':hashlib.sha256(raw).hexdigest(),'features':out},separators=(',',':')))
print('Prepared',len(out),'council outlines;',dst.stat().st_size,'bytes')
