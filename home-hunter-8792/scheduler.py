"""Allowlisted launchd calendar editor, backed up and verified before reporting success."""
import datetime, hashlib, json, os, plistlib, re, subprocess, tempfile, threading
from pathlib import Path
ROOT=Path(os.environ.get('HOME_HUNTER_ROOT') or next((p for p in (Path(__file__).resolve().parent.parent,) if (p/'data').is_dir()),Path.home()/'Projects/NSW_First_Home_Hunter'))
HOME=Path.home(); AGENTS=HOME/'Library/LaunchAgents';DOMAIN=f'gui/{os.getuid()}'
JOBS={
 'search':('com.example.nsw-home-search-twice-weekly','Main property search',['/opt/homebrew/bin/python3',str(ROOT/'twice_weekly_search.py')]),
 'weekly':('com.example.nsw-first-home-hunter','Saved-list / wider refresh',['/opt/homebrew/bin/python3',str(ROOT/'scheduled_refresh.py')]),
 'alerts':('com.example.nsw-home-alerts-daily','Daily email alert intake',['/bin/zsh',str(ROOT/'daily_alert_intake.sh')])
}
DAYS={1:'Monday',2:'Tuesday',3:'Wednesday',4:'Thursday',5:'Friday',6:'Saturday',0:'Sunday'}
LOCK=threading.Lock()
def path(job):return AGENTS/(JOBS[job][0]+'.plist')
def run(args,check=True):
 p=subprocess.run(['/bin/launchctl',*args],capture_output=True,text=True,timeout=15)
 if check and p.returncode:raise RuntimeError('launchctl '+args[0]+' failed: '+p.stderr.strip()[:250])
 return p
def read(job):
 p=path(job);raw=p.read_bytes();d=plistlib.loads(raw);label,name,args=JOBS[job]
 if d.get('Label')!=label or d.get('ProgramArguments')!=args or d.get('RunAtLoad',False) or d.get('KeepAlive',False) or d.get('WorkingDirectory')!=str(ROOT):raise ValueError('Existing job differs from allowlisted configuration; inspect manually.')
 return raw,d
def info(job):
 raw,d=read(job);label,name,_=JOBS[job]
 p=run(['print',DOMAIN+'/'+label],False)
 st=re.search(r'^\s*state = (.+)$',p.stdout,re.M);ex=re.search(r'^\s*last exit code = (.+)$',p.stdout,re.M);runs=re.search(r'^\s*runs = (.+)$',p.stdout,re.M)
 return dict(job=job,name=name,label=label,loaded=p.returncode==0,state=st[1] if st else 'Not loaded',exit=ex[1] if ex else 'Not available',runs=runs[1] if runs else 'Not available',schedule=d.get('StartCalendarInterval'),digest=hashlib.sha256(raw).hexdigest(),stdout=d.get('StandardOutPath'),stderr=d.get('StandardErrorPath'))
def actual_calendar(job):
 p=run(['print',DOMAIN+'/'+JOBS[job][0]])
 descriptors=re.findall(r'descriptor = \{([^}]+)\}',p.stdout)
 calendars=[]
 for item in descriptors:
  d={k:int(v) for k,v in re.findall(r'"(Weekday|Hour|Minute)"\s*=>\s*(\d+)',item)}
  if 'Hour' in d and 'Minute' in d:calendars.append(d)
 if not calendars:raise RuntimeError('No loaded calendar triggers could be verified.')
 return normal_calendar(calendars)
def normal_calendar(schedule):
 ss=schedule if isinstance(schedule,list) else [schedule]
 if not ss or any(not isinstance(x,dict) or not set(x)<= {'Weekday','Hour','Minute'} or 'Hour' not in x or 'Minute' not in x for x in ss):raise ValueError('Complex schedule requires manual configuration.')
 times={(x['Hour'],x['Minute']) for x in ss}
 if len(times)!=1:raise ValueError('Different times per day require manual configuration.')
 h,m=next(iter(times));days=set()
 for x in ss:days.update(DAYS if 'Weekday' not in x else [0 if x['Weekday']==7 else x['Weekday']])
 if not days<=set(DAYS) or not 0<=h<=23 or not 0<=m<=59:raise ValueError('Invalid stored calendar')
 return h,m,days
def build(time_text,days):
 if not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d',time_text):raise ValueError('Choose a valid 24-hour time.')
 h,m=map(int,time_text.split(':'))
 try:days={int(x) for x in days}
 except ValueError:raise ValueError('Invalid weekday')
 if not days or not days<=set(DAYS):raise ValueError('Choose at least one weekday.')
 if len(days)==7:return {'Hour':h,'Minute':m}
 out=[{'Weekday':x,'Hour':h,'Minute':m} for x in (1,2,3,4,5,6,0) if x in days]
 return out[0] if len(out)==1 else out
def label(schedule):
 h,m,days=normal_calendar(schedule)
 return ('Every day' if len(days)==7 else ', '.join(DAYS[x] for x in (1,2,3,4,5,6,0) if x in days))+f' · {h:02}:{m:02}'
def slots(cal):
 h,m,ds=normal_calendar(cal);return {((d-1)%7)*1440+h*60+m for d in ds}
def validate_calendars(job,new,current):
 proposed={k:v['schedule'] for k,v in current.items()};proposed[job]=new
 # Main/weekly both drive Brave. Preserve the existing 135-minute separation
 # or greater. The original Monday-only guard in the runner means the wider
 # weekly job cannot safely be moved to a different calendar in this version.
 if job=='weekly' and new!=current[job]['schedule']:
  raise ValueError('Weekly saved-list job is locked to its current calendar because the existing main runner has a Monday 07:35 coordination guard. Edit the main search or alerts; changing this job requires a coordinated runner update.')
 for a in slots(proposed['search']):
  for b in slots(proposed['weekly']):
   diff=abs(a-b);diff=min(diff,7*1440-diff)
   if diff<135:raise ValueError('Main search and saved-list refresh must start at least 2h 15m apart (shared Brave browser).')
 for a in slots(proposed['alerts']):
  for k in ('search','weekly'):
   if a in slots(proposed[k]):raise ValueError('Email intake cannot start at exactly the same time as another project job.')
def atomic(p,b):
 fd,tmp=tempfile.mkstemp(prefix='.'+p.name+'.',dir=p.parent)
 try:
  with os.fdopen(fd,'wb') as f:f.write(b);f.flush();os.fsync(f.fileno())
  os.chmod(tmp,0o600);os.replace(tmp,p)
 finally:
  if os.path.exists(tmp):os.unlink(tmp)
def apply(job,time_text,days,digest,confirmed):
 if job not in JOBS or confirmed!='yes':raise ValueError('Explicit confirmation is required.')
 new=build(time_text,days)
 if os.environ.get('HOME_HUNTER_READ_ONLY')=='1':raise ValueError('This copy is read-only. Schedules cannot be changed here.')
 with LOCK:
  current={k:info(k) for k in JOBS}
  if any(v['state'] not in ('not running','Not loaded') for v in current.values()):raise ValueError('A project job is running. Schedule changes are blocked until it finishes.')
  if not current[job]['loaded']:raise ValueError('Job is not loaded; inspect it manually before editing.')
  if current[job]['digest']!=digest:raise ValueError('Schedule changed since this page loaded. Reload first.')
  validate_calendars(job,new,current)
  p=path(job);raw,d=read(job)
  if hashlib.sha256(raw).hexdigest()!=digest:raise ValueError('Configuration changed since page loaded.')
  if actual_calendar(job)!=normal_calendar(d['StartCalendarInterval']):raise ValueError('Loaded launchd calendar differs from the file; manual reconciliation required.')
  if normal_calendar(d['StartCalendarInterval'])==normal_calendar(new):return 'No changes needed; existing schedule retained.'
  backup=ROOT/'backups'/'website_schedule_changes';backup.mkdir(parents=True,exist_ok=True)
  ts=datetime.datetime.now().astimezone().strftime('%Y%m%d_%H%M%S_%f');b=backup/(p.stem+'_'+ts+'.plist');b.write_bytes(raw);os.chmod(b,0o600)
  d['StartCalendarInterval']=new;newraw=plistlib.dumps(d)
  label0=JOBS[job][0];disabled=False
  try:
   if info(job)['state']!='not running':raise ValueError('Job started while editing; retry after completion.')
   run(['bootout',DOMAIN+'/'+label0]);disabled=True
   atomic(p,newraw)
   run(['bootstrap',DOMAIN,str(p)])
   if not info(job)['loaded'] or actual_calendar(job)!=normal_calendar(new):raise RuntimeError('New schedule verification failed')
  except Exception:
   if disabled:
    run(['bootout',DOMAIN+'/'+label0],False);atomic(p,raw);run(['bootstrap',DOMAIN,str(p)])
    if not info(job)['loaded'] or actual_calendar(job)!=normal_calendar(plistlib.loads(raw)['StartCalendarInterval']):raise RuntimeError('Rollback verification failed; inspect launchd immediately.')
   raise
  log=backup/'changes.jsonl'
  with log.open('a') as f:f.write(json.dumps({'job':job,'at':datetime.datetime.now().astimezone().isoformat(),'previous':current[job]['schedule'],'new':new,'backup':str(b)})+'\n')
  os.chmod(log,0o600)
  return 'Saved and verified: '+label(new)+'. Previous configuration backed up.'
