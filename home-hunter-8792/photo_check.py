"""AI check of listing photos for the short list (owner 17 Dec 2026: "Add it with the fix").

Reads the photos that twice_weekly/listing_photos.py saved (data/listing_photos/homes/<slug>/photos) with the
home's advert facts (type, rooms, build year, the description the search copied) and asks the Claude app on this Mac
(no tools, no settings, no saved session) to look for visible mould or damp, cracks, structural signs, water damage,
how old the home looks against the claimed year, and rooms that differ from the advert. Saved per home in
check.json beside the photos; panel(A, r) shows it on the home's page.

Advice only: nothing here changes a rank, a verdict, an offer or his limits. Photos are the agent's edited marketing
photos, so the check finds only what is visible; a building and pest inspection is still needed.

python3 photo_check.py --pending        check homes whose photos have no check yet (the photo step starts this)
python3 photo_check.py --key "<key>"    check one home again"""
import argparse, base64, datetime as dt, fcntl, json, os, shutil, subprocess, sys
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STORE = ROOT / 'data' / 'listing_photos'
INDEX = STORE / 'index.json'
DESC = ROOT / 'data' / 'listing_descriptions'
VERSION = 1
MAX_PHOTOS = 30
E = lambda x: escape(str(x if x is not None else ''), quote=True)
KINDS = ['mould or damp', 'cracks', 'structural sign', 'water damage', 'age look', 'room differs from advert', 'other']
RULES = '''You check listing photos for a first-home buyer family in western Sydney before they spend money on inspections.
You see the agent's marketing photos of one home and the advert facts. Look for what the photos really show:
- visible mould, damp stains, peeling paint from moisture, water damage on ceilings, walls, floors or cabinets
- cracks in walls, ceilings, brickwork, tiles or paths; sagging roof lines, leaning fences or retaining walls, doors or windows out of square
- how old the home looks (kitchen, bathroom, fittings, finishes, exterior style) against the build year the facts give
- rooms or features that differ from the advert (fewer bedrooms shown, a study that is really a nook or landing, a garage that is a carport, "renovated" rooms that look original)
Rules:
- Report only what you can see in a photo, with the photo number. If a photo is too small, dark or edited to tell, say so instead of guessing.
- Marketing photos are edited (sky swaps, added light, staging) and the agent chooses what to show. Missing rooms are a limit, not a fault.
- how_sure is "clear" only when the photo plainly shows it, otherwise "possible".
- Never say the home is safe, sound, cleared or free of defects. A building and pest inspection is still needed whatever you see.
- Do not judge the area or its residents. Do not talk about price.
- Write for a busy person on a phone: short full sentences, simple words, no dashes used as punctuation, no semicolons.'''


def obj(**k):
    return {'type': 'object', 'properties': k, 'required': list(k), 'additionalProperties': False}


T = {'type': 'string'}
SCHEMA = obj(summary=T,
             flags={'type': 'array', 'items': obj(kind={'type': 'string', 'enum': KINDS}, photo={'type': 'integer'}, what=T,
                                                  how_sure={'type': 'string', 'enum': ['clear', 'possible']})},
             age_look=T, rooms_vs_advert=T, not_shown=T)


def index():
    try:
        return json.loads(INDEX.read_text())
    except (OSError, ValueError):
        return {}


def description(listing_id, address):
    """The advert text the search copied for this listing (data/listing_descriptions), first 3,000 characters."""
    try:
        for line in (DESC / 'index.jsonl').read_text().splitlines():
            x = json.loads(line)
            if str(x.get('latest_listing_id')) == str(listing_id) or x.get('address', '').casefold() == address.casefold():
                return (DESC / x['file']).read_text(errors='replace')[:3000]
    except (OSError, ValueError, KeyError):
        pass
    return ''


def facts(rec, row):
    f = dict(address=rec['address'], photos_seen=rec.get('saved'), photos_in_listing=rec.get('listed'),
             gallery=rec.get('route'))
    if row:
        b = list(row.get('b') or []) + [None] * 3
        f.update(type=row.get('t'), bedrooms=b[0], bathrooms=b[1], parking=b[2],
                 build_year=row.get('yr') or 'not known', build_year_note='a year from the program, may be reported or estimated')
    f['advert_text'] = description(rec.get('listing_id'), rec['address']) or 'not copied'
    return f


def ask(content, timeout=900):
    """One question with photos, no tools. Returns (answer dict, model).
    Claude Opus first, as before. When Claude is at its limit or fails, ../ai_route.py asks the model with quota
    that Master Agent Control picks and that can read photos (Codex) (owner, 20 Dec 2026)."""
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent)); import ai_route as AR
    STORE.mkdir(parents=True, exist_ok=True)
    return AR.ask(content[0].get('text', '') if content else '', SCHEMA, RULES, content=content, timeout=timeout,
                  work='review', difficulty=3, label='home search photo check', cwd=STORE / '.empty')


def check(rec, row):
    home = ROOT / rec['dir']
    photos = sorted((home / 'photos').glob('photo_*.jpg'))[:MAX_PHOTOS]
    if not photos:
        raise RuntimeError('NO_PHOTOS')
    F = facts(rec, row)
    content = [{'type': 'text', 'text': 'ADVERT FACTS (JSON)\n' + json.dumps(F, indent=1, ensure_ascii=False)}]
    for i, f in enumerate(photos, 1):
        content.append({'type': 'text', 'text': f'Photo {i}'})
        content.append({'type': 'image', 'source': {'type': 'base64', 'media_type': 'image/jpeg', 'data': base64.b64encode(f.read_bytes()).decode()}})
    listed = max(rec.get('listed') or 0, len(photos)) or None   # the floor plan can make saved one more than the photo count
    part = bool(listed and len(photos) < listed)
    content.append({'type': 'text', 'text': ('Only part of the gallery was available: ' + f'{len(photos)} of {listed} photos. ' if part else '')
                    + 'Check these photos for the family.'})
    a, m = ask(content)
    t = dt.datetime.now().astimezone()
    d = dict(version=VERSION, key=rec['key'], address=rec['address'], listing_id=rec.get('listing_id'), url=rec.get('url'),
             made_at=t.isoformat(timespec='seconds'), model=m, photos_seen=len(photos), photos_in_listing=listed,
             partial=part, gallery=rec.get('route'), photos_captured_at=rec.get('captured_at'), check=a,
             use='advice only; not used by ranking, verdicts or offers')
    tmp = home / 'check.tmp'; tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False)); os.replace(tmp, home / 'check.json')
    return d


def saved(rec):
    try:
        return json.loads((ROOT / rec['dir'] / 'check.json').read_text())
    except (OSError, ValueError, KeyError):
        return None


def pending(ix):
    out = []
    for k, rec in ix.items():
        if rec.get('status') != 'SAVED' or not rec.get('dir'):
            continue
        c = saved(rec)
        if not c or c.get('listing_id') != rec.get('listing_id') or c.get('photos_captured_at') != rec.get('captured_at') or c.get('version') != VERSION:
            out.append(rec)
    return out


def rows_by_key():
    try:
        import ai_packets as P
        return {r['_key']: r for r in P.site().data()[0]}
    except Exception as e:
        print('site data not loaded:', e, flush=True)
        return {}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--pending', action='store_true'); ap.add_argument('--key', default='')
    ap.add_argument('--trigger', default='manual'); x = ap.parse_args()
    STORE.mkdir(parents=True, exist_ok=True)
    with (STORE / '.check.lock').open('w') as lk:
        try:
            fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            print('A photo check is already running'); return 0
        ix = index()
        todo = [ix[x.key]] if x.key and x.key in ix else (pending(ix) if x.pending else [])
        print(dt.datetime.now().astimezone().isoformat(timespec='seconds'), 'photo check:', x.trigger, '|', len(todo), 'homes', flush=True)
        by = rows_by_key() if todo else {}
        for rec in todo:
            try:
                d = check(rec, by.get(rec['key']))
                print('CHECKED', rec['address'], '|', len(d['check']['flags']), 'flags |', d['model'], flush=True)
            except Exception as e:
                print('FAILED', rec.get('address'), str(e)[-200:], flush=True)
    return 0


# ---- site ----
def for_row(r):
    rec = index().get((r or {}).get('_key'))
    return (rec, saved(rec)) if rec else (None, None)


def panel(A, r):
    """On a home's own page: what the AI saw in the listing photos. Empty when the home is not on the photo short list."""
    rec, c = for_row(r)
    if not rec:
        return ''
    head = '<section class="panel" id="photos"><h2>Photo check (AI)</h2>'
    if not c:
        st = rec.get('status') or rec.get('tried_status') or ''
        msg = ('Photos saved; the AI check has not run yet.' if st == 'SAVED' else
               'Photos could not be saved for this listing (' + E(st.replace('_', ' ').lower()) + ').')
        return head + '<p class="muted">' + msg + '</p></section>'
    a = c['check']
    n, m = c['photos_seen'], max(c.get('photos_in_listing') or 0, c['photos_seen'])
    seen = f'{n} of {m}'
    part = ('<p class="flag">Only part of the gallery was seen (' + E(seen) + ' photos; this listing has no 3D tour, so REA shows '
            'about 3 at a time). Rooms not shown were not checked.</p>') if c.get('partial') else ''
    flags = ''.join('<li><strong>' + E(f['kind'].capitalize()) + '</strong> (photo ' + E(f['photo']) + ', ' + E(f['how_sure']) + '): ' + E(f['what']) + '</li>'
                    for f in a.get('flags') or [])
    when = c['made_at'][:10]
    return (head + '<p class="muted">AI looked at ' + E(seen) + ' listing photos · photos saved ' + E(str(c.get('photos_captured_at') or '')[:10])
            + ' · checked ' + E(when) + '</p>' + part + '<p>' + E(a['summary']) + '</p>'
            + ('<ul>' + flags + '</ul>' if flags else '<p class="muted">No visible problems flagged in these photos.</p>')
            + '<dl class="aiwhy"><dt>Age look</dt><dd>' + E(a['age_look']) + '</dd><dt>Rooms vs advert</dt><dd>' + E(a['rooms_vs_advert'])
            + '</dd><dt>Not shown</dt><dd>' + E(a['not_shown']) + '</dd></dl>'
            + '<p class="muted">Advice only. These are the agent\'s edited photos, so only what is visible can be judged. '
              'A building and pest inspection is still needed. This check does not change any rank or offer.</p></section>')


if __name__ == '__main__':
    sys.exit(main())
