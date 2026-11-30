"""Finite server READ-ONLY observations through Dec 1 08:00 KST. No trading controls."""
import datetime as dt, hashlib, json, os, pathlib, subprocess, sys, time, urllib.request
ROOT=pathlib.Path(__file__).resolve().parent
UTC=dt.timezone.utc
END=dt.datetime(2026,11,30,23,0,tzinfo=UTC).timestamp()
REPORT=dt.datetime(2026,11,30,13,14,tzinfo=UTC).timestamp()
MORNING=dt.datetime(2026,11,30,22,55,tzinfo=UTC).timestamp()
BACKEND='sha256:7b936521a30cb23e379e904f29e9b331b5b09e3372dd187a0e76233c2ce8351d'
FRONTEND='sha256:710131b51c4f5200d53208d50c76b2b19c01d22c7338e9610f402938ae177752'
APP=pathlib.Path.home()/'crypto_trader/AutoTrader'

def save(name,value):
 p=ROOT/name;tmp=ROOT/(name+'.uncommitted')
 if p.exists() or tmp.exists():raise RuntimeError('RECORD_ALREADY_EXISTS')
 with tmp.open('x',encoding='utf8') as f:json.dump(value,f,default=str);f.flush();os.fsync(f.fileno())
 os.rename(tmp,p)

def run(args):
 p=subprocess.run(args,cwd=APP,capture_output=True,timeout=40)
 if p.returncode or p.stderr:raise RuntimeError('READ_COMMAND_FAILED')
 return p.stdout

def inspect(name,image):
 x=json.loads(run(['docker','inspect',name]))[0]
 if x['Image']!=image or not x['State']['Running'] or x['RestartCount']!=0:raise RuntimeError('RUNTIME_PIN_FAILED')
 return {'image':image,'started':x['State']['StartedAt'],'restarts':x['RestartCount']}

def get(path,token):
 if path not in ['/api/v1/trading/trial-cost-cap','/api/v1/trading/health/exchange']:raise RuntimeError('PATH_FORBIDDEN')
 q=urllib.request.Request('http://127.0.0.1:8080'+path,headers={'Authorization':'Bearer '+token})
 with urllib.request.urlopen(q,timeout=15) as r:v=json.load(r)
 if v.get('success') is not True:raise RuntimeError('API_FAILED')
 return v['data']

def snapshot():
 import decimal
 from decimal import Decimal as D
 sys.path.insert(0,str(pathlib.Path.home()/'work-batches/live-dynamic-20261129-r1'))
 import monitor as m
 pre=dt.datetime.now(UTC).isoformat();be=inspect('autotrader-backend-1',BACKEND);fe=inspect('autotrader-frontend-1',FRONTEND)
 cap=get('/api/v1/trading/trial-cost-cap',m.token());h=get('/api/v1/trading/health/exchange',m.token())
 if cap.get('enabled') is not True or cap.get('configProblem') or cap.get('blockingProblem') or D(str(cap['capKrw']))!=D(50000) or D(str(cap['priorKrw']))!=D('9954.18210375') or cap.get('nonMembers')!='REJECT':raise RuntimeError('GUARD_CHANGED_OR_INVALID')
 members=[(x.get('kind'),x.get('id')) for x in cap['members']]
 if members!=[('LIVE',203),('LIVE',215),('DYNAMIC',94)] or not all(x.get('memberValid') is True for x in cap['members']):raise RuntimeError('MEMBERS_INVALID')
 sql="SELECT json_build_object('sid203_status',(SELECT status FROM live_trading_session WHERE id=203),'sid203_orders',(SELECT count(*) FROM \"order\" WHERE session_kind='LIVE' AND session_id=203),'running',(SELECT count(*) FROM live_trading_session WHERE session_type='REAL' AND status IN('RUNNING','PAUSED'))+(SELECT count(*) FROM dynamic_session WHERE trading_mode='REAL' AND status IN('RUNNING','PAUSED')),'active',(SELECT count(*) FROM \"order\" WHERE session_kind IN('LIVE','DYNAMIC') AND state IN('PENDING','INTENT_READY','SUBMITTING','UNKNOWN','SUBMITTED','PARTIAL_FILLED')),'positions',(SELECT count(*) FROM position WHERE session_kind IN('LIVE','DYNAMIC') AND status IN('OPEN','CLOSING')),'cleanup',(SELECT count(*) FROM position_cleanup WHERE done_at IS NULL));"
 db=json.loads(m.sql_query(sql));expected={'sid203_status':'CREATED','sid203_orders':0,'running':0,'active':0,'positions':0,'cleanup':0}
 if db!=expected:raise RuntimeError('UNEXPECTED_REAL_ACTIVITY')
 usage=cap['usage']
 if D(str(usage['boundKrw']))!=D('9954.18210375') or usage['unconfirmedRows']!=0:raise RuntimeError('SPEND_CHANGED')
 return {'interval_server_utc':[pre,dt.datetime.now(UTC).isoformat()],'backend':be,'frontend':fe,'health':{k:h.get(k) for k in ['status','latencyMs','lastCheckedAt']},'cap_usage':usage,'members':members,'db':db,'health_up':h.get('status')=='UP','observation_only':True}

def capture(tag,ledger=False):
 src=pathlib.Path.home()/'daily-check';out=ROOT/('report-'+tag);out.mkdir();meta={}
 names=[tag+'.txt',tag+'.txt.msg',tag+'.txt.raw','last_send']
 for n in names:
  p=src/n
  if not p.is_file() or p.is_symlink():raise RuntimeError('REPORT_UNAVAILABLE')
  b=p.read_bytes()
  if not b:raise RuntimeError('REPORT_EMPTY')
  (out/n).write_bytes(b);meta[n]={'sha256':hashlib.sha256(b).hexdigest(),'bytes':len(b)}
 if ledger:
  p=pathlib.Path.home()/'sid203-ledger'/('20261130.txt')
  if not p.is_file() or p.is_symlink():raise RuntimeError('LEDGER_UNAVAILABLE')
  b=p.read_bytes();(out/'sid203-ledger-20261130.txt').write_bytes(b);meta['sid203-ledger-20261130.txt']={'sha256':hashlib.sha256(b).hexdigest(),'bytes':len(b)}
 save('report-'+tag+'.json',{'files':meta,'at':dt.datetime.now(UTC).isoformat(),'verdict':'CAPTURED_NOT_ADJUDICATED','regenerated':False,'resent':False})

def main():
 os.umask(0o077)
 if not dt.datetime(2026,11,30,7,0,tzinfo=UTC).timestamp()<time.time()<REPORT:raise RuntimeError('START_WINDOW_EXPIRED')
 with (ROOT/'run-once').open('x') as f:f.write(str(os.getpid()))
 save('initial.json',snapshot());capture('20261130-1000',ledger=True)
 count=0;last=time.monotonic();report=False;morning=False
 while time.time()<END:
  now=time.time()
  if now>=REPORT and not report:capture('20261130-2200');report=True
  if now>=MORNING and not morning:save('morning.json',snapshot());morning=True
  if time.monotonic()-last>=300:
   count+=1;save('sample-%04d.json'%count,snapshot());last=time.monotonic()
  tmp=ROOT/'state.tmp';tmp.write_text(json.dumps({'pid':os.getpid(),'at':dt.datetime.now(UTC).isoformat(),'samples':count,'report_captured':report,'morning':morning,'end_utc':dt.datetime.fromtimestamp(END,UTC).isoformat(),'read_only':True,'reboot_resume':False}));os.replace(tmp,ROOT/'state.json')
  if report and morning:break
  time.sleep(15)
 save('final.json',{'status':'OBSERVATIONS_FINISHED' if report and morning else 'OBSERVATIONS_INCOMPLETE','report':report,'morning':morning,'samples':count,'at':dt.datetime.now(UTC).isoformat(),'trading_actions':0,'report_verdict':'REQUIRES_REVIEW'})

if __name__=='__main__':
 try:main()
 except Exception as e:
  save('error.json',{'status':'OBSERVATION_STOPPED','category':type(e).__name__,'reason':str(e) if str(e).isupper() else 'WITHHELD','at':dt.datetime.now(UTC).isoformat(),'trading_actions':0,'automatic_retry':False})
  raise SystemExit(1)
