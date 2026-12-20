"""Program rank (18 Dec 2026, was "Your rank"): one order 1..N for every home still for sale, from the program's own points.

It uses the score the framework already stores for every home (monitor_home_decisions, whatever group it is in)
plus the age points from sold.py, so auction, open-guide, Verify first and Hold homes get a place too.
Homes inside your hard limits (the same test as the AI's every-home list) come first; homes outside them follow.
Inside the limits, homes the program put in Older dwelling (known built before 1996, your preference is 1996 or later)
or Works or land (knock-down, renovation or land) are placed after the others, because the stored score does not
count those problems. Homes on hold (your own warning, for example flood or drainage at 20/46 Stewart St Ermington) come after
every other home inside your limits, so they are kept and shown but are not in the actionable order (review finding, 16 Dec 2026).
The program's groups stay as warnings. Display only: the database is not changed."""
LATER=('Older dwelling','Works or land');HOLD='Hold'
def band(r):return 2 if r['g']==HOLD else 1 if r['g'] in LATER else 0
N={'inside':0,'held':0}
def apply(rr,inside):
 ins={r['_key'] for r in inside}
 act=[r for r in rr if r['g']!='Under offer' and r.get('active',True)]
 for r in rr:r['prank']=None;r['_inside']=r['_key'] in ins
 for i,r in enumerate(sorted(act,key=lambda r:(r['_key'] not in ins,band(r),-(r.get('_score') or 0),r['hi'] or r['lo'] or 1e9,r['a'])),1):r['prank']=i
 N['inside']=len([r for r in act if r['_key'] in ins]);N['held']=len([r for r in act if r['_key'] in ins and r['g']==HOLD]);return N['inside']
def word(r):
 if not r.get('prank'):return 'Not ranked (under offer)' if r['g']=='Under offer' else 'Not ranked'
 if r['_inside'] and r['g']==HOLD:return f"Program rank {r['prank']} of {N['inside']} (on hold, placed after the homes you can act on)"
 return f"Program rank {r['prank']} of {N['inside']}" if r['_inside'] else f"Program rank {r['prank']} (outside your limits)"
def short(r):return f"#{r['prank']}" if r.get('prank') else ''
