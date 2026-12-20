"""Smart Inspection Planner: AI-rating-first optimal open-home loop starting & ending at West Ryde.

Read-only (zero DB writes). All filters/pins/skips live in GET query parameters so routes
are bookmarkable and shareable across desktop and Tailscale mobile.
"""
import datetime as dt
import html
import math
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import decision as D
import glance as G
import homes_map as HM
import look as L
import mine as MY

SYDNEY = ZoneInfo('Australia/Sydney')
E = lambda x: html.escape(str(x if x is not None else ''), quote=True)

ORIGINS = {
    'west_ryde': ('West Ryde NSW 2114', -33.8075, 151.0897, 'WR'),
    'parramatta': ('Parramatta NSW 2150', -33.8150, 151.0011, 'PA'),
}
DEFAULT_ORIGIN = 'west_ryde'
EXCLUDED_GROUPS = {'Range over $1m', 'Works or land', 'Under offer', 'Sold'}


def haversine_km(lat1, lon1, lat2, lon2):
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(min(1.0, a)))


def estimate_drive(lat1, lon1, lat2, lon2):
    """Return (est_minutes: int, road_km: float) using Sydney suburban speed tiers."""
    straight = haversine_km(lat1, lon1, lat2, lon2)
    if straight < 0.05:
        return 2, round(straight * 1.15, 2)
    road_km = straight * 1.28
    if road_km < 0.25:
        return 2, round(road_km, 2)
    if road_km <= 5.0:
        speed = 36.0
    elif road_km <= 15.0:
        speed = 46.0
    else:
        speed = 56.0
    mins = int(math.ceil((road_km / speed) * 60.0 + 4.0))
    return max(4, mins), round(road_km, 1)


def fmt_min(m):
    m = int(round(m)) % (24 * 60)
    h, mm = divmod(m, 60)
    ap = 'am' if h < 12 else 'pm'
    h12 = h % 12 or 12
    return f'{h12}:{mm:02d} {ap}'


def fmt_dur(mins):
    mins = int(round(mins))
    if mins < 60:
        return f'{mins} min'
    h, m = divmod(mins, 60)
    return f'{h} hr {m} min' if m else f'{h} hr'


def fmt_day_label(d, today):
    base = f'{d:%a} {d.day} {d:%b}'
    if d == today:
        return f'Today · {base}'
    if d == today + dt.timedelta(days=1):
        return f'Tomorrow · {base}'
    return base


def ai_value(item):
    """Strictly AI-rating-first score so higher AI picks ALWAYS win clashes over lower-AI clusters."""
    ar = item.get('ai_rank')
    if ar is None:
        base = 40
    elif ar <= 15:
        base = 2000 - (ar - 1) * 60
    elif ar <= 60:
        base = 900 - (ar - 16) * 10
    elif ar <= 150:
        base = 360 - (ar - 61) * 2
    else:
        base = 80
    return base


def priority_of(item):
    """Legacy/combined priority score keeping AI rank dominant with small followed/program tie-break."""
    score = ai_value(item)
    if item.get('followed'):
        score += 120
    pr = item.get('prank')
    if pr is not None and pr <= 25:
        score += 30
    if item.get('group') in ('House', 'Townhouse'):
        score += 10
    return score


def _google_leg_url(lat1, lon1, lat2, lon2):
    return 'https://www.google.com/maps/dir/?' + urlencode({
        'api': '1',
        'origin': f'{lat1:.6f},{lon1:.6f}',
        'destination': f'{lat2:.6f},{lon2:.6f}',
        'travelmode': 'driving',
    })


def _google_route_url(origin_ll, stops):
    olat, olon = origin_ll
    if not stops:
        return _google_leg_url(olat, olon, olat, olon)
    pts = stops[:9]
    params = {
        'api': '1',
        'origin': f'{olat:.6f},{olon:.6f}',
        'destination': f'{olat:.6f},{olon:.6f}',
        'waypoints': '|'.join(f'{s["lat"]:.6f},{s["lon"]:.6f}' for s in pts),
        'travelmode': 'driving',
    }
    return 'https://www.google.com/maps/dir/?' + urlencode(params)


def _noise_info(r):
    try:
        import noise_corridor as NC
        nrec = NC.of(r.get('_key'))
        lvl = NC.level_of(nrec) if nrec else 'none'
        return lvl, NC.chip_text(r) if lvl in ('bad', 'ok') else '', NC.caution(r)
    except Exception:
        return 'none', '', ''


def _pocket_question(item):
    """One crisp, data-backed question to ask the agent while standing in the doorway."""
    r = item.get('row') or {}
    if item.get('noise_lvl') in ('bad', 'ok') and item.get('noise_chip'):
        return f'Ask: How loud is the {item["noise_chip"].lower()} at night with windows shut, and is there double glazing?'
    h = r.get('_history') or {}
    cuts = sum(1 for e in h.get('events', []) if len(e) > 1 and str(e[1]).lower() in ('drop', 'cut'))
    if cuts >= 2:
        return f'Ask: After {cuts} price cuts, what written offer would the owner accept this week to avoid holding on?'
    if r.get('auction'):
        return 'Ask: Will the vendor take a strong pre-auction offer now, and what is the expected reserve range?'
    w = (r.get('warn') or '').lower()
    if 'leased' in w or 'tenanted' in w:
        return 'Ask: When does the lease end, and will the contract give vacant possession at settlement?'
    is_house = item.get('group') == 'House' or (item.get('type') or '').lower() == 'house'
    rates_q = 'council & water rates' if is_house else 'strata, council & water rates'
    return f'Ask: Have there been any written offers yet, and what are the exact {rates_q}?'


def collect_inspections(A, now=None):
    """Collect every listing with a parseable REA inspection datetime, grouped by Sydney date."""
    import ai_rank as AI
    import inspected as IN

    now = now or dt.datetime.now(SYDNEY)
    rows, _ = A.data()
    coords = HM.coords(A)
    followed = set(MY.keys(A))
    insp_map = IN.all_map(A)
    try:
        ai_num, _ = AI.numbers(A, AI.load(None, A))
    except Exception:
        ai_num = {}

    by_day = {}
    for r in rows:
        captured = D.captured_at(r)
        start_dt = D.inspection_start(r.get('_inspection'), captured)
        if not start_dt:
            continue
        day = start_dt.date()
        if day < now.date():
            continue
        xy_pair = coords.get(r['_key'])
        lat, lon, loc_q = (xy_pair[0][1], xy_pair[0][0], xy_pair[1]) if xy_pair else (None, None, 'missing')
        start_min = start_dt.hour * 60 + start_dt.minute
        street, suburb = G.where(r)
        nlvl, nchip, ncaution = _noise_info(r)
        irec = insp_map.get(r['_key'])
        item = {
            'key': r['_key'],
            'address': r['a'],
            'street': street,
            'suburb': suburb,
            'group': r.get('g') or '',
            'type': (r.get('t') or '').capitalize(),
            'beds': r.get('b') or [],
            'price': G.span(r),
            'prank': r.get('prank'),
            'badge': A.badge(r) if r.get('g') in ('House', 'Townhouse') else '',
            'ai_rank': ai_num.get(r['_key']),
            'followed': r['_key'] in followed,
            'inspected': irec,
            'start_dt': start_dt,
            'start_min': start_min,
            'open_end_min': start_min + 30,
            'is_past': start_dt < now,
            'lat': lat,
            'lon': lon,
            'loc_q': loc_q,
            'noise_lvl': nlvl,
            'noise_chip': nchip,
            'noise_caution': ncaution,
            'photos': L.photo_list(r),
            'row': r,
            'captured_txt': f'{D.fmt_day(captured)} {D.fmt_time(captured)}' if captured else '',
        }
        item['ai_val'] = ai_value(item)
        item['priority'] = priority_of(item)
        item['pocket_q'] = _pocket_question(item)
        by_day.setdefault(day, []).append(item)

    for day in by_day:
        by_day[day].sort(key=lambda x: (x['start_min'], -(x['ai_val']), x['key']))
    return by_day


def filter_scope(items, scope, pinned=(), hide_insp=False):
    pin_set = set(pinned)
    out = []
    for x in items:
        if x['key'] in pin_set:
            out.append(x)
            continue
        if hide_insp and x.get('inspected'):
            continue
        if scope == 'mine':
            if x['followed']:
                out.append(x)
        elif scope == 'shortlist':
            if x['followed'] or (x['ai_rank'] is not None and x['ai_rank'] <= 25) or (x['prank'] is not None and x['prank'] <= 25):
                out.append(x)
        elif scope == 'all':
            out.append(x)
        else:
            if x['group'] not in EXCLUDED_GROUPS:
                out.append(x)
    return out


def _norm_goal(goal):
    if goal == 'priority':
        return 'ai_first'
    return goal if goal in ('ai_first', 'max', 'mine_first') else 'ai_first'


def _better(a, b, goal):
    """a = (pin_hits, ai_sum, follow_hits, count, -drive_min)."""
    if b is None:
        return True
    if a[0] != b[0]:
        return a[0] > b[0]
    if goal == 'max':
        return (a[3], a[1], a[2], a[4]) > (b[3], b[1], b[2], b[4])
    if goal == 'mine_first':
        return (a[2], a[1], a[3], a[4]) > (b[2], b[1], b[3], b[4])
    # Default: ai_first -> maximize AI rating value FIRST, then nearby coverage count, then least drive.
    return (a[1], a[3], a[2], a[4]) > (b[1], b[3], b[2], b[4])


def plan_route(items, origin_ll, visit_min=20, grace_min=15, goal='ai_first', pinned=(), skipped=(), max_nodes=250_000, earliest_leave_min=None):
    """Exact branch-and-bound optimal route solver over open-home time windows.

    In `ai_first` mode (default), AI rating dominates every clash while nearby homes
    around top AI picks are packed in for maximum coverage. When `earliest_leave_min`
    is set (e.g. "Now" mode), stop #1 must be reachable leaving the origin at or after
    that minute before the open ends.
    """
    goal = _norm_goal(goal)
    olat, olon = origin_ll
    pin_set = set(pinned)
    skip_set = set(skipped)

    user_skipped = []
    no_coords = []
    cands = []
    for x in items:
        if x['key'] in skip_set and x['key'] not in pin_set:
            user_skipped.append({'item': x, 'reason': 'Excluded by your skip selection'})
        elif x['lat'] is None or x['lon'] is None:
            no_coords.append({'item': x, 'reason': 'Map coordinates not confirmed yet — cannot estimate drive time'})
        else:
            cands.append(x)

    cands.sort(key=lambda x: (x['start_min'], -int(x['key'] in pin_set), -x.get('ai_val', ai_value(x)), x['key']))
    n = len(cands)
    if n == 0:
        return dict(
            stops=[], leave_min=None, return_min=None, total_drive_min=0, total_km=0.0,
            return_drive_min=0, return_km=0.0, google_url='', skipped_items=user_skipped + no_coords,
            pin_conflicts=[], no_coords=[z['item'] for z in no_coords],
            avg_ai=None, top25_hits=0, ai_sum=0,
        )

    d_orig = [estimate_drive(olat, olon, c['lat'], c['lon']) for c in cands]
    d_mat = [[(0, 0.0)] * n for _ in range(n)]
    for i in range(n):
        for j in range(n):
            if i != j:
                d_mat[i][j] = estimate_drive(cands[i]['lat'], cands[i]['lon'], cands[j]['lat'], cands[j]['lon'])

    is_pin = [1 if c['key'] in pin_set else 0 for c in cands]
    is_fol = [1 if c.get('followed') else 0 for c in cands]
    aiv = [c.get('ai_val', c.get('priority', 40)) for c in cands]
    latest = [c['start_min'] + grace_min for c in cands]
    starts = [c['start_min'] for c in cands]

    best_score = None
    best_path = []

    def remaining_possible(last_idx, depart, visited_mask):
        cnt = pins_left = fol_left = ai_left = 0
        for j in range(n):
            if visited_mask & (1 << j):
                continue
            dt_m = d_orig[j][0] if last_idx == -1 else d_mat[last_idx][j][0]
            if depart + dt_m <= latest[j]:
                cnt += 1
                pins_left += is_pin[j]
                fol_left += is_fol[j]
                ai_left += aiv[j]
        return pins_left, ai_left, fol_left, cnt

    nodes_visited = 0
    memo = {}
    origin_short = 'West Ryde' if origin_ll == ORIGINS['west_ryde'][1:3] else 'Parramatta'

    def dfs(last_idx, depart, visited_mask, path, pin_hits, ai_sum, fol_hits, cnt, drive_sum):
        nonlocal best_score, best_path, nodes_visited
        nodes_visited += 1
        if nodes_visited > max_nodes:
            return

        ret_drive = d_orig[last_idx][0] if last_idx >= 0 else 0
        cur = (pin_hits, ai_sum, fol_hits, cnt, -(drive_sum + ret_drive))
        if cnt > 0 and _better(cur, best_score, goal):
            best_score = cur
            best_path = list(path)

        if best_score is not None:
            pr, air, fr, cr = remaining_possible(last_idx, depart, visited_mask)
            if pin_hits + pr < best_score[0]:
                return
            if pin_hits + pr == best_score[0]:
                if goal == 'max':
                    if cnt + cr < best_score[3]:
                        return
                    if cnt + cr == best_score[3] and ai_sum + air < best_score[1]:
                        return
                elif goal == 'mine_first':
                    if fol_hits + fr < best_score[2]:
                        return
                    if fol_hits + fr == best_score[2] and ai_sum + air < best_score[1]:
                        return
                else:
                    if ai_sum + air < best_score[1]:
                        return
                    if ai_sum + air == best_score[1] and cnt + cr < best_score[3]:
                        return

        if last_idx >= 0 and n <= 20:
            mk = (last_idx, visited_mask)
            prev_best = memo.get(mk)
            if prev_best is not None and depart >= prev_best[0] and drive_sum >= prev_best[1]:
                return
            if prev_best is None or (depart <= prev_best[0] and drive_sum <= prev_best[1]):
                memo[mk] = (depart, drive_sum)

        nxt = []
        for j in range(n):
            if visited_mask & (1 << j):
                continue
            if last_idx == -1:
                dm = d_orig[j][0]
                if earliest_leave_min is not None:
                    arr = max(earliest_leave_min + dm, starts[j])
                    if arr >= cands[j]['open_end_min']:
                        continue
                else:
                    arr = starts[j]
            else:
                dm = d_mat[last_idx][j][0]
                arr = max(depart + dm, starts[j])
            if arr <= latest[j]:
                nxt.append((arr, -is_pin[j], -aiv[j], -is_fol[j], j, dm))
        nxt.sort()

        for arr, _, _, _, j, dm in nxt:
            step_drive = d_orig[j][0] if last_idx == -1 else dm
            path.append((j, arr))
            dfs(
                j, arr + visit_min, visited_mask | (1 << j), path,
                pin_hits + is_pin[j], ai_sum + aiv[j], fol_hits + is_fol[j], cnt + 1, drive_sum + step_drive,
            )
            path.pop()

    dfs(-1, 0, 0, [], 0, 0, 0, 0, 0)

    stops = []
    chosen_indices = set()
    total_drive = 0
    total_km = 0.0
    for step_num, (idx, arr_min) in enumerate(best_path, 1):
        chosen_indices.add(idx)
        item = cands[idx]
        if step_num == 1:
            dm, km = d_orig[idx]
            prev_lat, prev_lon = olat, olon
            from_lbl = 'West Ryde' if origin_ll == ORIGINS['west_ryde'][1:3] else 'Parramatta'
            buffer_min = 0
        else:
            prev_idx, prev_arr = best_path[step_num - 2]
            prev_dep = prev_arr + visit_min
            dm, km = d_mat[prev_idx][idx]
            prev_lat, prev_lon = cands[prev_idx]['lat'], cands[prev_idx]['lon']
            from_lbl = f'Stop #{step_num - 1} ({cands[prev_idx]["suburb"] or cands[prev_idx]["street"]})'
            buffer_min = max(0, arr_min - (prev_dep + dm))
        total_drive += dm
        total_km += km
        stops.append({
            'num': step_num,
            'item': item,
            'arrive_min': arr_min,
            'depart_min': arr_min + visit_min,
            'drive_prev_min': dm,
            'road_prev_km': km,
            'buffer_min': buffer_min,
            'from_label': from_lbl,
            'leg_url': _google_leg_url(prev_lat, prev_lon, item['lat'], item['lon']),
            'late_min': max(0, arr_min - item['start_min']),
        })

    leave_min = stops[0]['arrive_min'] - stops[0]['drive_prev_min'] if stops else None
    if stops:
        last_idx = best_path[-1][0]
        ret_dm, ret_km = d_orig[last_idx]
        return_min = stops[-1]['depart_min'] + ret_dm
        total_drive += ret_dm
        total_km += ret_km
        last_leg_url = _google_leg_url(cands[last_idx]['lat'], cands[last_idx]['lon'], olat, olon)
    else:
        ret_dm, ret_km, return_min, last_leg_url = 0, 0.0, None, ''

    skipped_items = list(user_skipped)
    pin_conflicts = []
    for i, c in enumerate(cands):
        if i in chosen_indices:
            continue
        reason = _explain_skip(i, c, cands, best_path, d_mat, visit_min, grace_min, goal,
                               earliest_leave_min=earliest_leave_min, d_orig=d_orig, origin_short=origin_short)
        if c['key'] in pin_set:
            pin_conflicts.append(f'{c["street"]}, {c["suburb"]} ({fmt_min(c["start_min"])}) could not fit with your other pinned homes — {reason}.')
        skipped_items.append({'item': c, 'reason': reason})
    skipped_items.extend(no_coords)
    skipped_items.sort(key=lambda z: (z['item'].get('ai_rank') or 9999 if goal == 'ai_first' else z['item']['start_min'], z['item']['start_min'], z['item']['key']))

    ranks = [s['item']['ai_rank'] for s in stops if s['item'].get('ai_rank') is not None]
    avg_ai = round(sum(ranks) / len(ranks)) if ranks else None
    top25_hits = sum(1 for r_ in ranks if r_ <= 25)
    ai_sum = sum(s['item'].get('ai_val', ai_value(s['item'])) for s in stops)

    return dict(
        stops=stops,
        leave_min=leave_min,
        return_min=return_min,
        total_drive_min=total_drive,
        total_km=round(total_km, 1),
        return_drive_min=ret_dm,
        return_km=ret_km,
        return_leg_url=last_leg_url,
        google_url=_google_route_url(origin_ll, [s['item'] for s in stops]),
        skipped_items=skipped_items,
        pin_conflicts=pin_conflicts,
        no_coords=[z['item'] for z in no_coords],
        avg_ai=avg_ai,
        top25_hits=top25_hits,
        ai_sum=ai_sum,
    )


def _explain_skip(idx, item, cands, best_path, d_mat, visit_min, grace_min, goal='ai_first', earliest_leave_min=None, d_orig=None, origin_short='West Ryde'):
    if earliest_leave_min is not None and d_orig is not None:
        dm_o = d_orig[idx][0]
        if earliest_leave_min + dm_o > item['start_min'] + grace_min:
            return f'Too soon to reach leaving {origin_short} at {fmt_min(earliest_leave_min)} (~{dm_o} min drive; open {fmt_min(item["start_min"])})'
    if not best_path:
        return 'Outside selected schedule constraints'
    s_i = item['start_min']
    for pos, (p_idx, p_arr) in enumerate(best_path, 1):
        p = cands[p_idx]
        p_dep = p_arr + visit_min
        dm, km = d_mat[p_idx][idx]
        p_ai = f' (AI #{p["ai_rank"]})' if p.get('ai_rank') else ''
        if abs(p['start_min'] - s_i) <= 10:
            if dm <= 4:
                return f'Clashes with Stop #{pos} ({p["street"]}{p_ai}, {fmt_min(p_arr)}) — only {dm} min away; swap with Pin if preferred'
            return f'Clashes with Stop #{pos} ({p["street"]}{p_ai}, {fmt_min(p_arr)}) — {dm} min drive ({km:.1f} km) away in {p["suburb"]}'
        if p_arr <= s_i < p_dep + dm and (p_dep + dm) > s_i + grace_min:
            late = (p_dep + dm) - s_i
            return f'Too tight after Stop #{pos} ({p["street"]}{p_ai}, leaves {fmt_min(p_dep)}) — {dm} min drive ({km:.1f} km); would arrive {late} min late'
    nearest = min(best_path, key=lambda pair: abs(cands[pair[0]]['start_min'] - s_i))
    p_idx, p_arr = nearest
    p = cands[p_idx]
    dm, km = d_mat[p_idx][idx]
    why = 'Lower AI priority cluster than' if goal == 'ai_first' else 'Lower total coverage than'
    return f'{why} Stop #{best_path.index(nearest) + 1} ({p["street"]}, {fmt_min(p_arr)}) — {dm} min drive ({km:.1f} km) away'


def _parse_int(q, name, allowed, default):
    try:
        v = int((q.get(name) or [str(default)])[0])
        return v if v in allowed else default
    except ValueError:
        return default


def _build_map_widget(origin_name, origin_code, origin_ll, plan, day_label):
    olat, olon = origin_ll
    pts = [{
        'y': round(olat, 6), 'x': round(olon, 6), 'n': origin_code, 'c': 'good',
        't': f'Start & End: {origin_name}',
        's': f'Leave {fmt_min(plan["leave_min"])} · Return {fmt_min(plan["return_min"])}' if plan['stops'] else origin_name,
        'd': 'Origin & return point', 'u': '#top', 'r': 16,
    }]
    route = [[round(olat, 6), round(olon, 6)]]
    for s in plan['stops']:
        it = s['item']
        pts.append({
            'y': round(it['lat'], 6), 'x': round(it['lon'], 6), 'n': str(s['num']),
            'c': 'bad' if it['noise_lvl'] == 'bad' else 'good',
            't': f'Stop {s["num"]}: {it["street"]}',
            's': f'{it["suburb"]} · {it["price"]}' + (f' · AI #{it["ai_rank"]}' if it.get('ai_rank') else ''),
            'd': f'Arrive {fmt_min(s["arrive_min"])} · Leave {fmt_min(s["depart_min"])} (open {fmt_min(it["start_min"])})',
            'u': f'/property?key={it["key"]}',
            'g': s['leg_url'],
            'r': 15,
        })
        route.append([round(it['lat'], 6), round(it['lon'], 6)])
    if plan['stops']:
        route.append([round(olat, 6), round(olon, 6)])
    for z in plan['skipped_items']:
        it = z['item']
        if it['lat'] is None or it['lon'] is None:
            continue
        pts.append({
            'y': round(it['lat'], 6), 'x': round(it['lon'], 6), 'n': '·', 'c': 'none',
            't': f'Skipped: {it["street"]}',
            's': f'{it["suburb"]} · {fmt_min(it["start_min"])}' + (f' · AI #{it["ai_rank"]}' if it.get('ai_rank') else ''),
            'd': z['reason'],
            'u': f'/property?key={it["key"]}',
            'r': 11,
        })
    return HM.widget(pts, f'Inspection route map for {day_label}', 'big', route=route if len(route) > 1 else None)


def _rank_badges(it):
    bits = []
    if it['ai_rank'] is not None:
        top_cls = ' ai-top' if it['ai_rank'] <= 15 else ''
        bits.append(f'<span class="ip-badge ai{top_cls}">AI #{it["ai_rank"]}</span>')
    if it.get('inspected'):
        v = it['inspected'].get('verdict', 'maybe')
        vlbl = {'love': 'Love it', 'maybe': 'Maybe', 'pass': 'Pass'}.get(v, v)
        bits.append(f'<span class="ip-badge insp-{E(v)}">✓ Inspected · {E(vlbl)}</span>')
    if it['followed']:
        bits.append('<span class="ip-badge follow">My homes</span>')
    if it['badge']:
        bits.append(f'<span class="ip-badge prog">Program {E(it["badge"])}</span>')
    if it['is_past']:
        bits.append('<span class="ip-badge past">Earlier today</span>')
    if it['noise_lvl'] == 'bad' and it['noise_chip']:
        bits.append(f'<span class="ip-badge bad">⚠ {E(it["noise_chip"])}</span>')
    elif it['noise_lvl'] == 'ok' and it['noise_chip']:
        bits.append(f'<span class="ip-badge ok">{E(it["noise_chip"])}</span>')
    return ' '.join(bits)


def _href_with(base_params, **updates):
    p = {k: v for k, v in base_params.items() if v is not None and v != '' and v != []}
    for k, v in updates.items():
        if v is None or v == '' or v == []:
            p.pop(k, None)
        else:
            p[k] = v
    return '/inspections?' + urlencode(p, doseq=True)


def page(A, q, now=None):
    now = now or dt.datetime.now(SYDNEY)
    today = now.date()
    now_min = now.hour * 60 + now.minute
    by_day = collect_inspections(A, now=now)

    if not by_day:
        return A.page(
            'Inspection planner',
            '<div class="heading"><h1>Inspection planner</h1></div>'
            '<section class="panel"><p>No upcoming REA open-home times are recorded in the latest search yet. '
            'Check back after the next search run.</p></section>',
        )

    days = sorted(by_day.keys())
    raw_day = (q.get('day') or [''])[0]
    try:
        sel_day = dt.date.fromisoformat(raw_day)
        if sel_day not in by_day:
            sel_day = today if today in by_day else days[0]
    except ValueError:
        sel_day = today if today in by_day else days[0]

    scope = (q.get('scope') or ['eligible'])[0]
    if scope not in ('eligible', 'mine', 'shortlist', 'all'):
        scope = 'eligible'
    goal = _norm_goal((q.get('goal') or ['ai_first'])[0])
    visit_min = _parse_int(q, 'visit', (15, 20, 25, 30), 20)
    grace_min = _parse_int(q, 'grace', (0, 15), 15)
    origin_key = (q.get('origin') or [DEFAULT_ORIGIN])[0]
    if origin_key not in ORIGINS:
        origin_key = DEFAULT_ORIGIN
    hide_insp = (q.get('hide_insp') or ['0'])[0] == '1'

    raw_when = (q.get('when') or [''])[0]
    if raw_when == 'now' and sel_day == today:
        when = 'now'
    elif raw_when == 'full':
        when = 'full'
    elif raw_when.isdigit() and 360 <= int(raw_when) <= 1320:
        when = raw_when
    elif 'past' in q:
        when = 'full' if (q.get('past') or ['1'])[0] != '0' else ('now' if sel_day == today else 'full')
    else:
        when = 'now' if sel_day == today else 'full'

    if sel_day == today and when == 'now':
        earliest_leave_min = now_min
    elif when.isdigit():
        earliest_leave_min = int(when)
    else:
        earliest_leave_min = None

    pinned = [k for k in (q.get('pin') or []) if k]
    skipped = [k for k in (q.get('skip') or []) if k]

    origin_name, olat, olon, origin_code = ORIGINS[origin_key]
    origin_ll = (olat, olon)
    origin_short = 'West Ryde' if origin_key == 'west_ryde' else 'Parramatta'
    all_day_items = by_day[sel_day]

    past_items = []
    too_soon_items = []
    if earliest_leave_min is not None:
        day_items = []
        for x in all_day_items:
            if x['open_end_min'] <= earliest_leave_min:
                past_items.append(x)
                continue
            if x['lat'] is not None and x['lon'] is not None:
                dm_o, _ = estimate_drive(olat, olon, x['lat'], x['lon'])
                if earliest_leave_min + dm_o > x['start_min'] + grace_min:
                    too_soon_items.append(x)
                    continue
            day_items.append(x)
    else:
        day_items = list(all_day_items)

    # Compute remaining reachable count for Today's day pill regardless of selected tab.
    today_left_n = None
    if today in by_day:
        cnt_left = 0
        for x in by_day[today]:
            if x['open_end_min'] <= now_min:
                continue
            if x['lat'] is not None and x['lon'] is not None:
                dm_t, _ = estimate_drive(olat, olon, x['lat'], x['lon'])
                if now_min + dm_t > x['start_min'] + grace_min:
                    continue
            cnt_left += 1
        today_left_n = cnt_left

    scoped = filter_scope(day_items, scope, pinned=pinned, hide_insp=hide_insp)
    plan = plan_route(
        scoped, origin_ll, visit_min=visit_min, grace_min=grace_min,
        goal=goal, pinned=pinned, skipped=skipped, earliest_leave_min=earliest_leave_min,
    )
    # Run alternative route to show real trade-off between AI-first & Maximum coverage.
    alt_goal = 'max' if goal != 'max' else 'ai_first'
    alt_plan = plan_route(
        scoped, origin_ll, visit_min=visit_min, grace_min=grace_min,
        goal=alt_goal, pinned=pinned, skipped=skipped, earliest_leave_min=earliest_leave_min,
    )
    day_label = fmt_day_label(sel_day, today)
    base_params = {
        'day': sel_day.isoformat(), 'scope': scope, 'goal': goal,
        'visit': str(visit_min), 'grace': str(grace_min),
        'origin': origin_key, 'when': when,
        'hide_insp': '1' if hide_insp else '0',
        'pin': pinned, 'skip': skipped,
    }

    # Upcoming top AI picks opening on OTHER days.
    soon_top = []
    for d in days:
        if d == sel_day:
            continue
        for x in by_day[d]:
            if x.get('ai_rank') is not None and x['ai_rank'] <= 20 and not x.get('inspected'):
                soon_top.append((d, x))
    soon_top.sort(key=lambda z: (z[1]['ai_rank'], z[0]))
    soon_bar = ''
    if soon_top:
        links_s = ' · '.join(
            f'<a href="{E(_href_with(base_params, day=d.isoformat(), pin=[], skip=[]))}">'
            f'<strong>AI #{x["ai_rank"]}</strong> {E(x["street"])}, {E(x["suburb"])} ({E(fmt_day_label(d, today))} {E(fmt_min(x["start_min"]))})</a>'
            for d, x in soon_top[:4]
        )
        soon_bar = f'<div class="ip-soon-bar"><span>Upcoming top AI opens:</span> {links_s}</div>'

    # Live Field Cockpit or honest Empty-Now banner when in Today + Now mode.
    live_bar = ''
    empty_now_shown = False
    if sel_day == today and when == 'now' and plan['stops']:
        nxt = next((s for s in plan['stops'] if s['depart_min'] > now_min and not s['item'].get('inspected')), None)
        if nxt:
            it = nxt['item']
            mins_to = it['start_min'] - now_min
            when_s = f'starts in {fmt_dur(mins_to)}' if mins_to > 0 else f'open now (ends {fmt_min(it["open_end_min"])})'
            drive_s = f'~{nxt["drive_prev_min"]} min drive from {origin_short}'
            live_bar = (
                '<section class="panel ip-live">'
                '<div class="ip-live-main">'
                f'<span class="ip-live-eyebrow">LIVE · LEAVING NOW ({E(fmt_min(now_min))})</span>'
                f'<h2>Next reachable: Stop #{nxt["num"]} — {E(it["street"])}, {E(it["suburb"])}</h2>'
                f'<p>{E(when_s)} · {E(drive_s)} · {E(it["price"])}' + (f' · <strong>AI #{it["ai_rank"]}</strong>' if it.get('ai_rank') else '') + f' · {E(it["pocket_q"])}</p>'
                '</div>'
                '<div class="ip-live-actions">'
                f'<a class="button" href="{E(nxt["leg_url"])}" target="_blank" rel="noopener noreferrer">Navigate now →</a>'
                f'<a class="button secondary" href="{E(A.propurl(it["key"], "/inspections"))}#inspect-log">Mark Inspected ✓</a>'
                f'<a class="ip-live-toggle" href="{E(_href_with(base_params, when="full"))}">Show full day (incl. earlier opens)</a>'
                '</div></section>'
            )
    elif sel_day == today and when == 'now' and not plan['stops']:
        empty_now_shown = True
        next_day = next((d for d in days if d > today), None)
        detail_bits = []
        if past_items:
            detail_bits.append(f'{len(past_items)} open home{"s" if len(past_items) != 1 else ""} already finished')
        if too_soon_items:
            detail_bits.append(f'{len(too_soon_items)} too soon to reach from {origin_short}')
        if not detail_bits and not day_items:
            detail_bits.append('no opens scheduled after this time')
        elif not detail_bits:
            detail_bits.append('no remaining opens match your current home filter')
        next_cta = ''
        if next_day is not None:
            next_lbl = fmt_day_label(next_day, today)
            next_cta = f'<a class="button" href="{E(_href_with(base_params, day=next_day.isoformat(), when="full", pin=[], skip=[]))}">Plan next open day → {E(next_lbl)} ({len(by_day[next_day])} opens)</a>'
        live_bar = (
            '<section class="panel ip-empty-now">'
            '<div class="ip-empty-now-main">'
            f'<span class="ip-now-kicker">NOW MODE · {E(fmt_min(now_min))}</span>'
            f'<h2>No inspections left today (as of {E(fmt_min(now_min))})</h2>'
            f'<p>{E(" · ".join(detail_bits).capitalize())}. Earlier morning slots are hidden so you only see homes you can actually reach now.</p>'
            '</div>'
            '<div class="ip-empty-now-actions">'
            + next_cta
            + f'<a class="button secondary" href="{E(_href_with(base_params, day=today.isoformat(), when="full"))}">View today’s earlier opens ({len(all_day_items)})</a>'
            '</div></section>'
        )
    elif sel_day == today and when == 'full' and plan['stops']:
        live_bar = (
            '<section class="panel ip-live">'
            '<div class="ip-live-main">'
            f'<span class="ip-live-eyebrow">FULL DAY PREVIEW · NOW {E(fmt_min(now_min))}</span>'
            f'<h2>Showing all {len(all_day_items)} open homes scheduled today (including earlier slots)</h2>'
            '<p>Switch back to <strong>Now</strong> to hide opens that have already ended or are too far to reach.</p>'
            '</div>'
            '<div class="ip-live-actions">'
            f'<a class="button" href="{E(_href_with(base_params, day=today.isoformat(), when="now"))}">Switch to Now ({E(fmt_min(now_min))})</a>'
            '</div></section>'
        )

    now_pill = ''
    if today in by_day:
        now_on = ' on' if (sel_day == today and when == 'now') else ''
        now_pill = f'<a class="ip-now-pill{now_on}" href="{E(_href_with(base_params, day=today.isoformat(), when="now", pin=[], skip=[]))}">⚡ Go now ({E(fmt_min(now_min))})</a>'

    def _day_pill(d):
        if d == today and today_left_n is not None:
            txt = f'{fmt_day_label(d, today)} ({today_left_n} left of {len(by_day[d])})'
            on = 'on' if (d == sel_day and when != 'now') else ''
            return f'<a class="{on}" href="{E(_href_with(base_params, day=d.isoformat(), when="full", pin=[], skip=[]))}">{E(txt)}</a>'
        on = 'on' if d == sel_day else ''
        return f'<a class="{on}" href="{E(_href_with(base_params, day=d.isoformat(), when="full", pin=[], skip=[]))}">{E(fmt_day_label(d, today))} ({len(by_day[d])})</a>'

    day_pills = '<div class="chips ip-days" role="group" aria-label="Choose inspection day">' + now_pill + ''.join(_day_pill(d) for d in days) + '</div>'

    when_opts = []
    if sel_day == today:
        when_opts.append(('now', f'Now ({fmt_min(now_min)})'))
        when_opts.append(('full', 'Full day (from morning)'))
    else:
        when_opts.append(('full', 'Full day (any time)'))
    for hr in range(9, 19):
        when_opts.append((str(hr * 60), fmt_min(hr * 60)))

    controls = (
        '<form method="get" action="/inspections" class="panel ip-controls" id="top">'
        f'<input type="hidden" name="day" value="{E(sel_day.isoformat())}">'
        '<div class="ip-ctrl-grid">'
        '<label><span>Optimise for</span><select name="goal">'
        + ''.join(f'<option value="{k}"{" selected" if k == goal else ""}>{lbl}</option>' for k, lbl in (
            ('ai_first', 'AI rating first + nearby'),
            ('max', 'Maximum homes covered'),
            ('mine_first', 'My homes first + AI'),
        )) + '</select></label>'
        '<label><span>Which homes</span><select name="scope">'
        + ''.join(f'<option value="{k}"{" selected" if k == scope else ""}>{lbl}</option>' for k, lbl in (
            ('eligible', 'All eligible (<= $1m)'),
            ('shortlist', 'Shortlist (Top 25 + Follow)'),
            ('mine', 'My homes (Following only)'),
            ('all', 'Every inspection that day'),
        )) + '</select></label>'
        '<label><span>Leave at</span><select name="when">'
        + ''.join(f'<option value="{k}"{" selected" if k == when else ""}>{E(lbl)}</option>' for k, lbl in when_opts)
        + '</select></label>'
        '<label><span>Time at each home</span><select name="visit">'
        + ''.join(f'<option value="{v}"{" selected" if v == visit_min else ""}>{v} min</option>' for v in (15, 20, 25, 30))
        + '</select></label>'
        '<label><span>Arrival flexibility</span><select name="grace">'
        + ''.join(f'<option value="{v}"{" selected" if v == grace_min else ""}>{lbl}</option>' for v, lbl in (
            (15, 'Flexible (+15 min)'),
            (0, 'Strict (on time)'),
        )) + '</select></label>'
        '<label><span>Start &amp; return</span><select name="origin">'
        + ''.join(f'<option value="{k}"{" selected" if k == origin_key else ""}>{E(v[0])}</option>' for k, v in ORIGINS.items())
        + '</select></label>'
        '<label><span>Already inspected</span><select name="hide_insp">'
        + f'<option value="0"{" selected" if not hide_insp else ""}>Include</option>'
        + f'<option value="1"{" selected" if hide_insp else ""}>Skip inspected</option></select></label>'
        + '<div class="ip-ctrl-btn"><button type="submit" class="button">Re-plan route</button></div>'
        '</div>'
    )
    for pk in pinned:
        controls += f'<input type="hidden" name="pin" value="{E(pk)}">'
    for sk in skipped:
        controls += f'<input type="hidden" name="skip" value="{E(sk)}">'
    controls += '</form>'

    # Trip summary ribbon.
    if plan['stops']:
        origin_short = 'West Ryde' if origin_key == 'west_ryde' else 'Parramatta'
        gmaps_note = ' (first 9 stops in link — Google Maps URL limit)' if len(plan['stops']) > 9 else ''
        avg_ai_s = f'avg AI #{plan["avg_ai"]}' if plan['avg_ai'] is not None else 'no AI rank'
        summary = (
            '<section class="panel ip-summary">'
            '<div class="ip-sum-stats">'
            f'<div class="ip-stat"><span>Leave {E(origin_short)} by</span><strong>{E(fmt_min(plan["leave_min"]))}</strong><small>first leg ~{plan["stops"][0]["drive_prev_min"]} min</small></div>'
            f'<div class="ip-stat"><span>Return {E(origin_short)} by</span><strong>{E(fmt_min(plan["return_min"]))}</strong><small>last leg ~{plan["return_drive_min"]} min</small></div>'
            f'<div class="ip-stat"><span>Homes covered</span><strong>{len(plan["stops"])} of {len(scoped)}</strong><small>{plan["top25_hits"]} in AI top 25 · {E(avg_ai_s)}</small></div>'
            f'<div class="ip-stat"><span>Est. total driving</span><strong>{E(fmt_dur(plan["total_drive_min"]))}</strong><small>~{plan["total_km"]:.1f} km round-trip</small></div>'
            '</div>'
            '<div class="ip-sum-cta">'
            f'<a class="button" href="{E(plan["google_url"])}" target="_blank" rel="noopener noreferrer">Open full route in Google Maps</a>'
            f'<span class="muted">Estimated suburban drive times with parking buffer{E(gmaps_note)}. Always recheck live traffic &amp; REA times before leaving.</span>'
            '</div></section>'
        )
    elif empty_now_shown:
        summary = ''
    else:
        summary = (
            '<section class="panel ip-summary">'
            '<p><strong>No stops match the current filter.</strong> Try switching "Which homes" to '
            '<em>All eligible</em>, changing <em>Leave at</em>, or choosing another day above.</p></section>'
        )

    # Smart AI-First vs Max-Coverage comparison bar.
    compare_bar = ''
    if plan['stops'] and alt_plan['stops']:
        cur_lbl = {'ai_first': 'AI-first', 'max': 'Max coverage', 'mine_first': 'My homes first'}[goal]
        alt_lbl = 'Max coverage' if alt_goal == 'max' else 'AI-first'
        cur_avg = f'avg AI #{plan["avg_ai"]}' if plan['avg_ai'] is not None else '–'
        alt_avg = f'avg AI #{alt_plan["avg_ai"]}' if alt_plan['avg_ai'] is not None else '–'
        same_route = [s['item']['key'] for s in plan['stops']] == [s['item']['key'] for s in alt_plan['stops']]
        if same_route:
            compare_bar = (
                f'<div class="ip-compare-bar same"><strong>Best of both worlds:</strong> '
                f'{cur_lbl} and {alt_lbl} produce the exact same optimal loop ({len(plan["stops"])} stops, {plan["top25_hits"]} in AI top 25, {E(cur_avg)}).</div>'
            )
        else:
            compare_bar = (
                f'<div class="ip-compare-bar"><span><strong>{cur_lbl} (active):</strong> '
                f'{len(plan["stops"])} stops · {plan["top25_hits"]} top-25 AI · {E(cur_avg)} · {E(fmt_dur(plan["total_drive_min"]))} drive</span>'
                f'<span><strong>{alt_lbl} alternative:</strong> '
                f'{len(alt_plan["stops"])} stops · {alt_plan["top25_hits"]} top-25 AI · {E(alt_avg)} · {E(fmt_dur(alt_plan["total_drive_min"]))} drive</span>'
                f'<a class="ip-act-toggle" href="{E(_href_with(base_params, goal=alt_goal))}">Switch to {alt_lbl} →</a></div>'
            )

    conflicts_html = ''
    if plan['pin_conflicts']:
        conflicts_html = (
            '<section class="panel flag-box"><h3>Could not fit pinned home(s)</h3><ul>'
            + ''.join(f'<li>{E(msg)}</li>' for msg in plan['pin_conflicts'])
            + '</ul></section>'
        )

    map_html = (
        '<section class="panel mapwrap ip-mapwrap">'
        + _build_map_widget(origin_name, origin_code, origin_ll, plan, day_label)
        + '<p class="muted"><strong>WR</strong> = West Ryde start &amp; return · Green numbered pins = planned route · Red numbered pins = high rail/road noise risk · Grey dots = skipped/conflicting homes today. Dashed line shows stop order (straight segments, not turn-by-turn roads).</p>'
        '</section>'
    )

    tl = []
    if plan['stops']:
        origin_short = 'West Ryde' if origin_key == 'west_ryde' else 'Parramatta'
        tl.append(
            f'<div class="ip-node ip-origin"><div class="ip-num start">{E(origin_code)}</div>'
            f'<div class="ip-card"><strong>Depart {E(origin_name)} at {E(fmt_min(plan["leave_min"]))}</strong>'
            f'<small>Allow ~{plan["stops"][0]["drive_prev_min"]} min ({plan["stops"][0]["road_prev_km"]:.1f} km) to Stop #1</small></div></div>'
        )
        for s in plan['stops']:
            it = s['item']
            r = it['row']
            is_pinned = it['key'] in pinned
            new_pins_off = [k for k in pinned if k != it['key']]
            new_skips_on = sorted(set(skipped) | {it['key']})
            skip_href = _href_with(base_params, pin=new_pins_off, skip=new_skips_on)
            pin_href = _href_with(base_params, pin=new_pins_off if is_pinned else sorted(set(pinned) | {it['key']}), skip=[k for k in skipped if k != it['key']])

            if s['num'] > 1:
                buf_s = f' · {s["buffer_min"]} min spare' if s['buffer_min'] > 0 else ' · tight'
                tl.append(
                    f'<div class="ip-leg"><span>↓ Drive ~{s["drive_prev_min"]} min ({s["road_prev_km"]:.1f} km){buf_s}</span>'
                    f'<a href="{E(s["leg_url"])}" target="_blank" rel="noopener noreferrer">Directions</a></div>'
                )
            else:
                tl.append(
                    f'<div class="ip-leg"><span>↓ First drive ~{s["drive_prev_min"]} min ({s["road_prev_km"]:.1f} km) from {E(origin_short)}</span>'
                    f'<a href="{E(s["leg_url"])}" target="_blank" rel="noopener noreferrer">Directions</a></div>'
                )

            late_note = f' · arrive {s["late_min"]} min into open' if s['late_min'] > 0 else ' · on time'
            prop_href = A.propurl(it['key'], '/inspections')
            insp_cta = (
                '<a class="ip-act-toggle on" href="/inspected">Edit Inspected ✓</a>'
                if it.get('inspected')
                else f'<a class="ip-act-toggle insp-btn" href="{E(prop_href)}#inspect-log">Mark Inspected ✓</a>'
            )
            tl.append(
                f'<article class="ip-node ip-stop{" is-noise" if it["noise_lvl"] == "bad" else ""}{" is-top-ai" if (it.get("ai_rank") or 999) <= 15 else ""}">'
                f'<div class="ip-num{" bad" if it["noise_lvl"] == "bad" else ""}">{s["num"]}</div>'
                '<div class="ip-card ip-stop-grid">'
                + L.photo_thumb(A, r, cls='ai-thumb-sm')
                + '<div class="ip-stop-body">'
                f'<div class="ip-stop-head"><h3><a href="{E(prop_href)}">{E(it["street"])}, {E(it["suburb"])}</a></h3>'
                f'<span class="ip-time">{E(fmt_min(s["arrive_min"]))} – {E(fmt_min(s["depart_min"]))}</span></div>'
                f'<p class="ip-meta"><strong>{E(it["price"])}</strong> · Open {E(fmt_min(it["start_min"]))}–{E(fmt_min(it["open_end_min"]))}{E(late_note)}'
                + (f' · {E(it["type"])}' if it['type'] else '') + '</p>'
                f'<div class="ip-badges">{_rank_badges(it)}</div>'
                + (f'<p class="ip-noise-line">{E(it["noise_caution"])}</p>' if it['noise_lvl'] == 'bad' and it['noise_caution'] else '')
                + f'<p class="ip-q-line">{E(it["pocket_q"])}</p>'
                + '<div class="ip-actions">'
                f'{insp_cta}'
                f'<a href="{E(prop_href)}#inspect-prep">Full prep &amp; questions</a>'
                f'<a href="{E(s["leg_url"])}" target="_blank" rel="noopener noreferrer">Google Maps leg</a>'
                f'<a class="ip-act-toggle{" on" if is_pinned else ""}" href="{E(pin_href)}">{"Pinned ✓ (unpin)" if is_pinned else "Keep pinned"}</a>'
                f'<a class="ip-act-toggle skip" href="{E(skip_href)}">Skip this home</a>'
                '</div></div></div></article>'
            )

        tl.append(
            f'<div class="ip-leg"><span>↓ Return drive ~{plan["return_drive_min"]} min ({plan["return_km"]:.1f} km) back to {E(origin_short)}</span>'
            f'<a href="{E(plan["return_leg_url"])}" target="_blank" rel="noopener noreferrer">Directions</a></div>'
        )
        tl.append(
            f'<div class="ip-node ip-origin"><div class="ip-num start">{E(origin_code)}</div>'
            f'<div class="ip-card"><strong>Back at {E(origin_name)} by {E(fmt_min(plan["return_min"]))}</strong>'
            f'<small>Total round-trip ~{E(fmt_dur(plan["total_drive_min"]))} driving ({plan["total_km"]:.1f} km)</small></div></div>'
        )

    if empty_now_shown and not plan['stops']:
        itinerary_html = ''
    else:
        itinerary_html = (
            '<section class="panel ip-itinerary">'
            f'<h2>Step-by-step route for {E(day_label)}</h2>'
            + ('<div class="ip-timeline">' + ''.join(tl) + '</div>' if tl else '<p class="muted">No stops scheduled.</p>')
            + '</section>'
        )

    skipped_html = ''
    if plan['skipped_items']:
        rows_html = []
        for z in plan['skipped_items']:
            it = z['item']
            r = it['row']
            is_skipped = it['key'] in skipped
            prop_href = A.propurl(it['key'], '/inspections')
            pin_href = _href_with(base_params, pin=sorted(set(pinned) | {it['key']}), skip=[k for k in skipped if k != it['key']])
            unskip_href = _href_with(base_params, skip=[k for k in skipped if k != it['key']])
            action = (
                f'<a class="ip-act-toggle" href="{E(unskip_href)}">Add back to solver</a>'
                if is_skipped
                else f'<a class="ip-act-toggle" href="{E(pin_href)}">Force into route (Pin)</a>'
            )
            rows_html.append(
                '<article class="ip-skip-row">'
                + L.photo_thumb(A, r, cls='ai-thumb-sm')
                + '<div class="ip-stop-body">'
                f'<div class="ip-stop-head"><h4><a href="{E(prop_href)}">{E(it["street"])}, {E(it["suburb"])}</a></h4>'
                f'<span class="ip-time muted">{E(fmt_min(it["start_min"]))}</span></div>'
                f'<p class="ip-meta"><strong>{E(it["price"])}</strong> · {E(it["group"])}</p>'
                f'<p class="ip-reason">{E(z["reason"])}</p>'
                f'<div class="ip-badges">{_rank_badges(it)} {action}</div>'
                '</div></article>'
            )
        skipped_html = (
            f'<section class="panel ip-skipped"><h2>Other inspections on {E(day_label)} ({len(plan["skipped_items"])})</h2>'
            '<p class="muted">Not included in the optimal loop above. Click <strong>Force into route (Pin)</strong> to swap any home in and automatically re-optimise around it.</p>'
            '<div class="ip-skip-list">' + ''.join(rows_html) + '</div></section>'
        )

    body = (
        '<div class="heading"><div><h1>Inspection planner</h1>'
        f'<p class="muted"><strong>AI rating first</strong> — locks onto the highest AI-ranked homes from <strong>{E(origin_name)}</strong>, '
        'then packs nearby opens around them for maximum coverage.</p></div>'
        '<a class="button secondary" href="/inspected">Inspected log &amp; scorecard →</a></div>'
        + soon_bar + live_bar + day_pills + controls + conflicts_html + summary + compare_bar + map_html + itinerary_html + skipped_html
    )
    return A.page('Inspection planner', body)
