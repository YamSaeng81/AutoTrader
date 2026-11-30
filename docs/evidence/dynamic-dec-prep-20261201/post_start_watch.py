"""After confirmed F2: exact reviewed cron status switch; first read-only F3 when ready."""
import datetime as dt,hashlib,json,os,pathlib,subprocess,time,signal,sys
ROOT=pathlib.Path(__file__).resolve().parent;APP=pathlib.Path.home()/'crypto_trader/AutoTrader';M=pathlib.Path.home()/'start-sid203-44ab'
P=pathlib.Path.home()/'work-batches/f1-203-44ab-recordsafe-20261130-lf1';PARENT=pathlib.Path.home()/'work-batches/f2-once-20261201-r2'
START_END=dt.datetime(2026,12,1,0,0,tzinfo=dt.timezone.utc).timestamp()
F3_LATEST=dt.datetime(2026,12,1,0,15,tzinfo=dt.timezone.utc).timestamp()
HASH={'F2-1-original.sh':'d158e8361761616acd991e5c3dafa1d145a0b060a28bf36644d4ffeedf9e1607','F3-first-original.sh':'bb86fb397da00523f564a8f02a1960c98bb1ac03887629fe74372990929fa2bb'}

def save(n,v):
 with (ROOT/n).open('x') as f:json.dump(v,f,default=str);f.flush();os.fsync(f.fileno())
def phase(p):
 if p is None:return 'WAIT_F2'
 return 'ADMITTED' if p.get('status')=='SID203_STARTED_NEEDS_FIRST_JUDGMENT' and p.get('rc')==0 and p.get('db',{}).get('status')=='RUNNING' and p.get('start_sent_marker') is True and p.get('stderr_bytes')==0 else 'STOP_PARENT_NOT_CONFIRMED'
def run_block(name,script):
 with (ROOT/(name+'.stdout')).open('xb') as out,(ROOT/(name+'.stderr')).open('xb') as err:
  p=subprocess.Popen(['bash','-c',script,'bash',str(P),str(ROOT)],cwd=APP,stdout=out,stderr=err,start_new_session=True)
  try:p.wait(timeout=240)
  except subprocess.TimeoutExpired:os.killpg(p.pid,signal.SIGTERM);p.wait(timeout=15);raise RuntimeError('FOLLOWUP_TIMEOUT_NO_RETRY')
 save(name+'-exit.json',{'rc':p.returncode,'stderr_bytes':(ROOT/(name+'.stderr')).stat().st_size})
 return p.returncode
def main():
 os.umask(0o077)
 with (ROOT/'once').open('x') as f:f.write(str(os.getpid()))
 for n,h in HASH.items():
  b=(ROOT/n).read_bytes()
  if hashlib.sha256(b).hexdigest()!=h or b'\r' in b:raise RuntimeError('FOLLOWUP_SOURCE_MISMATCH')
 if hashlib.sha256((PARENT/'f2_once.py').read_bytes()).hexdigest()!='509fc987ec08b3b6a1b40fe9859ce056686f3b62783cb0a6b8bd28e70d615849':raise RuntimeError('PARENT_SOURCE_CHANGED')
 while time.time()<START_END:
  if (PARENT/'error.json').exists():raise RuntimeError('PARENT_ERROR_NO_CRON_CHANGE')
  parent=json.loads((PARENT/'final.json').read_text()) if (PARENT/'final.json').exists() else None;s=phase(parent)
  if s=='ADMITTED':break
  if s!='WAIT_F2':raise RuntimeError(s)
  tmp=ROOT/'state.tmp';tmp.write_text(json.dumps({'phase':s,'at':dt.datetime.now(dt.timezone.utc).isoformat()}));os.replace(tmp,ROOT/'state.json');time.sleep(5)
 else:raise RuntimeError('PARENT_RESULT_NOT_CONFIRMED_BY_0900')
 sys.path.insert(0,str(pathlib.Path.home()/'work-batches/live-dynamic-20261129-r1'));import monitor as m
 row=json.loads(m.sql_query("SELECT json_build_object('status',status,'mode',session_type) FROM live_trading_session WHERE id=203;"))
 if row!={'status':'RUNNING','mode':'REAL'}:raise RuntimeError('SID203_NOT_RUNNING_NO_CRON_CHANGE')
 if run_block('cron-switch','set -e\nsource "$2/F2-1-original.sh"\n')!=0 or (ROOT/'cron-switch.stderr').stat().st_size:raise RuntimeError('CRON_SWITCH_NOT_CONFIRMED')
 save('cron-confirmed.json',{'at':dt.datetime.now(dt.timezone.utc).isoformat(),'scope':'SID_OK_STATUS CREATED to RUNNING only','fixed_sha':HASH['F2-1-original.sh']})
 readiness_sql="SELECT json_build_object('status',(SELECT status FROM live_trading_session WHERE id=203),'decisions',(SELECT count(*) FROM strategy_log WHERE session_type='LIVE' AND session_id=203 AND created_at>=greatest((SELECT started_at FROM live_trading_session WHERE id=203),TIMESTAMPTZ '2026-12-01T00:00:00Z')),'active',(SELECT count(*) FROM \"order\" WHERE session_kind='LIVE' AND session_id=203 AND state IN('PENDING','INTENT_READY','SUBMITTING','UNKNOWN','SUBMITTED','PARTIAL_FILLED')),'pending',(SELECT count(*) FROM \"order\" WHERE session_kind='LIVE' AND session_id=203 AND fill_accounting_pending));"
 while time.time()<F3_LATEST:
  if time.time()>=START_END:
   v=json.loads(m.sql_query(readiness_sql))
   if v['status']!='RUNNING' or v['decisions']>0 and v['active']==v['pending']==0:break
  tmp=ROOT/'state.tmp';tmp.write_text(json.dumps({'phase':'WAIT_FIRST_DAY_DECISION','at':dt.datetime.now(dt.timezone.utc).isoformat()}));os.replace(tmp,ROOT/'state.json');time.sleep(5)
 rc=run_block('first-F3','set -e\nsource "$1/F-variables-44ab.sh"\nsource "$2/F3-first-original.sh"\n')
 text=(ROOT/'first-F3.stdout').read_text(errors='replace');lines=[x for x in text.splitlines() if '판정:' in x]
 okay=rc==0 and (ROOT/'first-F3.stderr').stat().st_size==0 and any(x.startswith('✅ 판정:') for x in lines) and any(x.startswith('✅ 입력 판정:') for x in lines) and not any(x.startswith(('🔴 판정:','❔ 판정:','🔴 입력 판정:','❔ 입력 판정:')) for x in lines)
 save('final.json',{'status':'FIRST_F3_RECORDED' if okay else 'FIRST_F3_NEEDS_REVIEW','at':dt.datetime.now(dt.timezone.utc).isoformat(),'rc':rc,'judgments':lines,'session_start_requests':0,'dynamic_start_requests':0,'trading_stop_requests':0,'automatic_retry':False})
if __name__=='__main__':
 try:main()
 except Exception as e:save('error.json',{'category':type(e).__name__,'reason':str(e) if str(e).isupper() else 'WITHHELD','automatic_retry':False});raise SystemExit(1)
