"""The short list for listing photos (owner 17 Dec 2026: "Add it with the fix"): his My homes first, then the AI's top
picks in AI order, up to 20 homes, only homes still for sale with an REA listing address. Read only.

python3 photo_shortlist.py   prints the list as JSON (twice_weekly/listing_photos.py reads it)."""
import json, sys
import ai_packets as P, ai_rank as AR, mine
CAP = 20


def shortlist(A=None, cap=CAP):
    A = A or P.site()
    out, seen = [], set()

    def add(r, why):
        if not r or r['_key'] in seen or not r.get('active') or r.get('g') == 'Under offer':
            return
        url = str(r.get('url') or '')
        if not url.startswith('https://www.realestate.com.au/'):
            return
        seen.add(r['_key'])
        out.append(dict(key=r['_key'], address=r['a'], url=url, why=why))

    for r in mine.homes(A):
        add(r, 'My homes')
    for i, p, r, st in AR.picks(A):
        if st != 'gone':
            add(r, f'AI pick {i}')
    return out[:cap]


if __name__ == '__main__':
    json.dump(shortlist(), sys.stdout, ensure_ascii=False, indent=1)
