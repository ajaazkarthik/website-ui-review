"""Official NSW Government railway & major-road noise corridor proximity screening.

Queries free NSW Spatial Services FeatureServer layers:
- Layer 7 (Railway): operational tracks within 200 m
- Layer 5 (RoadSegment): operational Motorway (1), Primary (2), and Arterial (3) roads within 150 m

Caches results in redesign_site_data/noise_corridors.json so web page loads are instant and read-only.
Distances are straight-line approximations from mapped dwelling points to centreline segments;
not acoustic measurements or legal clearance.

Run manually to refresh cache:
    /opt/homebrew/bin/python3 redesign_site/noise_corridor.py --refresh
"""
import argparse, datetime as dt, json, math, os, sys, time, urllib.parse, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get('HOME_HUNTER_ROOT') or HERE.parent)
CACHE_PATH = HERE.parent / 'redesign_site_data' / 'noise_corridors.json'

BASE = 'https://portal.spatial.nsw.gov.au/server/rest/services/NSW_Transport_Theme_multiCRS/FeatureServer'
RAIL_URL = f'{BASE}/7/query'
ROAD_URL = f'{BASE}/5/query'
ROAD_CLASSES = {1: 'Motorway', 2: 'Primary road', 3: 'Arterial road'}

RAIL_BAD_M = 60
RAIL_OK_M = 150
ROAD_BAD_M = 50
ROAD_OK_M = 120

_MEM = {'mtime': None, 'data': {}}


def _line_dist(p, paths):
    x, y = p
    scale = 111320 * math.cos(math.radians(y))
    best = float('inf')
    for path in paths:
        for a, b in zip(path, path[1:]):
            ax, ay = (a[0] - x) * scale, (a[1] - y) * 111132
            bx, by = (b[0] - x) * scale, (b[1] - y) * 111132
            dx, dy = bx - ax, by - ay
            t = max(0.0, min(1.0, -(ax * dx + ay * dy) / (dx * dx + dy * dy))) if (dx or dy) else 0.0
            d = math.hypot(ax + t * dx, ay + t * dy)
            if d < best:
                best = d
    return best


def _query_batch(url, pts, distance_m, where, retries=2):
    geom = json.dumps({'points': [[lon, lat] for lon, lat in pts], 'spatialReference': {'wkid': 4326}})
    data = urllib.parse.urlencode({
        'f': 'json',
        'geometry': geom,
        'geometryType': 'esriGeometryMultipoint',
        'inSR': '4326',
        'spatialRel': 'esriSpatialRelIntersects',
        'distance': str(distance_m),
        'units': 'esriSRUnit_Meter',
        'where': where,
        'outFields': '*',
        'returnGeometry': 'true',
        'outSR': '4326',
    }).encode()
    last_err = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, data=data, headers={'User-Agent': 'NSW-First-Home-Hunter/1.0'})
            with urllib.request.urlopen(req, timeout=35) as resp:
                obj = json.loads(resp.read().decode())
            if 'error' in obj:
                raise RuntimeError(str(obj['error']))
            if obj.get('exceededTransferLimit'):
                raise RuntimeError('exceededTransferLimit')
            return obj.get('features') or []
        except Exception as e:
            last_err = e
            if attempt < retries:
                time.sleep(1.5 * (attempt + 1))
    raise last_err


def _load_cache():
    try:
        st = CACHE_PATH.stat()
    except OSError:
        return {}
    if _MEM['mtime'] != st.st_mtime:
        try:
            _MEM['data'] = json.loads(CACHE_PATH.read_text())
            _MEM['mtime'] = st.st_mtime
        except (OSError, ValueError):
            return {}
    return _MEM['data']


def of(key):
    if not key:
        return None
    items = _load_cache().get('items') or {}
    return items.get(key)


def _road_label(rec):
    cls = rec.get('road_class') or 'Major road'
    if 'motorway' in cls.lower():
        return 'Motorway'
    if 'arterial' in cls.lower():
        return 'Arterial'
    return 'Primary rd'


def level_of(rec):
    if not rec:
        return 'none'
    rm = rec.get('rail_m')
    rdm = rec.get('road_m')
    if (rm is not None and rm <= RAIL_BAD_M) or (rdm is not None and rdm <= ROAD_BAD_M):
        return 'bad'
    if (rm is not None and rm <= RAIL_OK_M) or (rdm is not None and rdm <= ROAD_OK_M):
        return 'ok'
    return 'good'


def chip_text(r):
    rec = of((r or {}).get('_key'))
    if not rec:
        return '?'
    rm, rdm = rec.get('rail_m'), rec.get('road_m')
    parts = []
    if rm is not None and rm <= RAIL_OK_M:
        parts.append(f'Rail {rm:.0f} m')
    if rdm is not None and rdm <= ROAD_OK_M:
        parts.append(f'{_road_label(rec)} {rdm:.0f} m')
    if parts:
        return ' · '.join(parts)
    return 'Clear'


def signal(r):
    """Return ('Noise', level, big_value, detail) for glance.signals(r)."""
    rec = of((r or {}).get('_key'))
    if not rec:
        return ('Noise', 'none', '?', 'Corridor distance not checked yet')
    rm, rdm = rec.get('rail_m'), rec.get('road_m')
    lvl = level_of(rec)
    if lvl == 'bad':
        if rm is not None and rm <= RAIL_BAD_M:
            extra = f' · {_road_label(rec)} {rdm:.0f} m' if (rdm is not None and rdm <= ROAD_OK_M) else ''
            return ('Noise', 'bad', f'Railway {rm:.0f} m', f'Operational railway track {rm:.0f} m away{extra} — train & night noise risk')
        return ('Noise', 'bad', f'{_road_label(rec)} {rdm:.0f} m', f'{rec.get("road_class") or "Major road"} {rdm:.0f} m away — traffic noise risk')
    if lvl == 'ok':
        if rm is not None and rm <= RAIL_OK_M:
            extra = f' · {_road_label(rec)} {rdm:.0f} m' if (rdm is not None and rdm <= ROAD_OK_M) else ''
            return ('Noise', 'ok', f'Rail {rm:.0f} m', f'Check train noise/vibration at inspection{extra}')
        return ('Noise', 'ok', f'{_road_label(rec)} {rdm:.0f} m', f'Near {rec.get("road_class") or "major road"} — check traffic noise')
    return ('Noise', 'good', 'Quiet corridor', 'No mapped railway (150 m) or motorway/arterial (120 m)')


def caution(r):
    rec = of((r or {}).get('_key'))
    if not rec:
        return ''
    rm, rdm = rec.get('rail_m'), rec.get('road_m')
    msgs = []
    if rm is not None and rm <= RAIL_BAD_M:
        msgs.append(f'Railway track {rm:.0f} m away — high train & night-noise risk')
    elif rm is not None and rm <= RAIL_OK_M:
        msgs.append(f'Railway track {rm:.0f} m away — check train noise at inspection')
    if rdm is not None and rdm <= ROAD_BAD_M:
        msgs.append(f'{rec.get("road_class") or "Major road"} {rdm:.0f} m away — high traffic noise risk')
    elif rdm is not None and rdm <= ROAD_OK_M:
        msgs.append(f'{rec.get("road_class") or "Major road"} {rdm:.0f} m away — check traffic noise at inspection')
    return ' · '.join(msgs)


def facts_text(r):
    rec = of((r or {}).get('_key'))
    if not rec:
        return 'Not checked yet (coordinates unavailable or corridor scan pending).'
    rm, rdm = rec.get('rail_m'), rec.get('road_m')
    rail_s = f'Operational railway track {rm:.1f} m away' if rm is not None else 'No mapped operational railway within 200 m'
    if rdm is not None:
        rn = f' ({rec["road_name"]})' if rec.get('road_name') else ''
        road_s = f'{rec.get("road_class") or "Major road"}{rn} {rdm:.1f} m away'
    else:
        road_s = 'No mapped motorway, primary or arterial road within 150 m'
    return f'{rail_s} · {road_s} · NSW Spatial Services (checked {rec.get("checked_at", "")[:10]}).'


def refresh(batch_size=30):
    sys.path.insert(0, str(HERE))
    sys.path.insert(0, str(ROOT))
    import server as S
    import homes_map as HM
    import soldhomes as SH

    rr, _ = S.data()
    try:
        extra = SH.records(S)
    except Exception:
        extra = []
    co = HM.coords(S)
    keys = []
    seen = set()
    for r in list(rr) + list(extra):
        k = r.get('_key')
        if k and k not in seen and k in co:
            seen.add(k)
            keys.append(k)

    # Deduplicate exact coordinates so units in the same complex are queried once
    pt_to_keys = {}
    for k in keys:
        (lon, lat), _ = co[k]
        pt = (round(lon, 6), round(lat, 6))
        pt_to_keys.setdefault(pt, []).append(k)
    pts = list(pt_to_keys.keys())
    today = dt.datetime.now().astimezone().isoformat(timespec='seconds')
    print(f'Scanning {len(keys)} homes ({len(pts)} unique coordinates)...', flush=True)

    results = {}
    errors = 0
    for i in range(0, len(pts), batch_size):
        group = pts[i:i + batch_size]
        rail_feats = []
        road_feats = []
        try:
            rail_feats = _query_batch(RAIL_URL, group, 200, 'operationalstatus=1')
        except Exception as e:
            print(f'  Rail batch {i} error: {e} (retrying size 10)', flush=True)
            for j in range(0, len(group), 10):
                try:
                    rail_feats.extend(_query_batch(RAIL_URL, group[j:j + 10], 200, 'operationalstatus=1'))
                except Exception as e2:
                    errors += 1
                    print(f'    Rail sub-batch {i+j} failed: {e2}', flush=True)
        try:
            road_feats = _query_batch(ROAD_URL, group, 150, 'operationalstatus=1 AND functionhierarchy IN (1,2,3)')
        except Exception as e:
            print(f'  Road batch {i} error: {e} (retrying size 10)', flush=True)
            for j in range(0, len(group), 10):
                try:
                    road_feats.extend(_query_batch(ROAD_URL, group[j:j + 10], 150, 'operationalstatus=1 AND functionhierarchy IN (1,2,3)'))
                except Exception as e2:
                    errors += 1
                    print(f'    Road sub-batch {i+j} failed: {e2}', flush=True)

        rail_paths = [(f.get('geometry') or {}).get('paths') or [] for f in rail_feats]
        road_items = [
            ((f.get('geometry') or {}).get('paths') or [], f.get('attributes') or {})
            for f in road_feats
        ]
        for pt in group:
            best_rail = None
            rail_hits = 0
            for paths in rail_paths:
                if not paths:
                    continue
                d = _line_dist(pt, paths)
                if d <= 200:
                    rail_hits += 1
                    if best_rail is None or d < best_rail:
                        best_rail = d
            best_road = None
            best_road_attr = {}
            for paths, attr in road_items:
                if not paths:
                    continue
                d = _line_dist(pt, paths)
                if d <= 150 and (best_road is None or d < best_road):
                    best_road = d
                    best_road_attr = attr
            rec = {
                'rail_m': round(best_rail, 1) if best_rail is not None else None,
                'rail_count': rail_hits,
                'road_m': round(best_road, 1) if best_road is not None else None,
                'road_class': ROAD_CLASSES.get(best_road_attr.get('functionhierarchy')) if best_road is not None else None,
                'road_name': (best_road_attr.get('roadnamestring') or best_road_attr.get('generalname') or '') if best_road is not None else '',
                'checked_at': today,
            }
            for k in pt_to_keys[pt]:
                results[k] = rec
        if (i // batch_size) % 5 == 0:
            print(f'  Processed {min(i + batch_size, len(pts))}/{len(pts)} coords', flush=True)

    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        'generated_at': today,
        'source': BASE,
        'thresholds': {'rail_bad_m': RAIL_BAD_M, 'rail_ok_m': RAIL_OK_M, 'road_bad_m': ROAD_BAD_M, 'road_ok_m': ROAD_OK_M},
        'errors': errors,
        'items': results,
    }
    tmp = CACHE_PATH.with_suffix('.tmp.json')
    tmp.write_text(json.dumps(payload, indent=1))
    os.replace(tmp, CACHE_PATH)

    rail_bad = sum(1 for r in results.values() if r['rail_m'] is not None and r['rail_m'] <= RAIL_BAD_M)
    rail_ok = sum(1 for r in results.values() if r['rail_m'] is not None and RAIL_BAD_M < r['rail_m'] <= RAIL_OK_M)
    road_bad = sum(1 for r in results.values() if r['road_m'] is not None and r['road_m'] <= ROAD_BAD_M)
    road_ok = sum(1 for r in results.values() if r['road_m'] is not None and ROAD_BAD_M < r['road_m'] <= ROAD_OK_M)
    print(f'DONE: {len(results)} homes cached (errors={errors}). Rail <=60m: {rail_bad}, 60-150m: {rail_ok}. Major road <=50m: {road_bad}, 50-120m: {road_ok}.')
    werr = results.get('10 / 138 - 140 victoria st werrington')
    print('Werrington check:', werr)


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--refresh', action='store_true')
    args = ap.parse_args()
    if args.refresh:
        refresh()
    else:
        print('Use --refresh to scan all active homes.')
