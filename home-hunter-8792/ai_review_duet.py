"""Finish an AI review when the Mac's Claude plan is at its limit (added by Claude Duet, 15 Dec 2026).
Same review as ai_review.py (same rules, schema, checks, merge and saved report). Only the place the
questions are answered changes: each question is written to ai_runs/duet/<name>.json and the answer is
read from ai_runs/duet/<name>.answer.json, written by a Claude Duet reader with no tools on the facts.
python3 ai_review_duet.py [--trigger asked]"""
import argparse,datetime as dt,fcntl,hashlib,json,sys,time
from pathlib import Path
import ai_review as R
D=R.RUNS/'duet';WAIT=4*3600;seen={}
def ask(prompt,schema,timeout=None):
 D.mkdir(parents=True,exist_ok=True)
 h=hashlib.sha256((R.RULES+prompt+json.dumps(schema)).encode()).hexdigest()[:12];seen[h]=seen.get(h,0)+1;name=f'q_{h}_{seen[h]}'
 q=D/(name+'.json');a=D/(name+'.answer.json')
 if not q.exists():R.write(q,{'system':R.RULES,'prompt':prompt,'schema':schema});(D/(name+'.txt')).write_text('SYSTEM\n'+R.RULES+'\n\nSCHEMA\n'+json.dumps(schema)+'\n\nPROMPT\n'+prompt)
 print('Waiting for',a.name,len(prompt),'chars',flush=True);t=time.time()
 while not a.exists():
  if time.time()-t>WAIT:raise RuntimeError('No answer for '+name)
  time.sleep(10)
 time.sleep(1)
 try:x=json.loads(a.read_text())
 except ValueError as e:raise RuntimeError('Answer is not JSON: '+name) from e
 print('Got',a.name,flush=True);return x,'claude-opus-5-5 (Claude Duet)'
def main():
 p=argparse.ArgumentParser();p.add_argument('--trigger',default='asked');p.add_argument('--every',action='store_true');a=p.parse_args();R.RUNS.mkdir(exist_ok=True)
 with (R.RUNS/'.lock').open('a') as lock:
  try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
  except BlockingIOError:raise SystemExit('A review is already running')
  if a.every:d=R.every_only(ask=ask);print('Verdicts for',len(d['every']),'of',d['every_count'],'homes',flush=True);return  # holds the lock
  rid=R.P.site().data()[1]['inventory_review_id']
  try:s=json.loads((R.RUNS/'status.json').read_text())
  except (OSError,ValueError):s={}
  base={'review':rid,'trigger':a.trigger,'at':R.now().isoformat(timespec='seconds'),'tries':(s.get('tries',0) if s.get('review')==rid and s.get('state')!='done' else 0)+1};R.write(R.RUNS/'status.json',{**base,'state':'running'})
  try:d=R.review(a.trigger,ask=ask)
  except Exception as e:
   R.write(R.RUNS/'status.json',{**base,'at':R.now().isoformat(timespec='seconds'),'after':(R.now()+dt.timedelta(hours=2*base['tries'])).isoformat(timespec='seconds'),'state':'failed','error':str(e)[:300] if isinstance(e,RuntimeError) else type(e).__name__});raise
  R.write(R.RUNS/'status.json',{**base,'state':'done','id':d['id'],'at':d['made_at']});print('Saved',d['id'],len(d['picks']),'picks; corrected',d['fixed'],flush=True)
if __name__=='__main__':main()
