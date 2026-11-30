"""One F1-only day-of check; never invokes F2 or changes trading settings."""
import datetime as dt,hashlib,json,os,pathlib,subprocess,time,signal
KST=dt.timezone(dt.timedelta(hours=9));ROOT=pathlib.Path(__file__).resolve().parent
PACKAGE=pathlib.Path.home()/'work-batches/f1-203-44ab-recordsafe-20261130-lf1'
EXPECTED={'F-variables-44ab.sh':'c30df7ab7a4b67d193cd6b9da12f2c164c80ca1e317f595746cd9841663a872b','F1-44ab.sh':'6c71e2a77591f1740f18389683f9599d0a141c7bdd581dc75e95f275d82f129c'}

def clock_state(now):
 if now.date()!=dt.date(2026,12,1):return 'WRONG_DATE'
 minute=now.hour*60+now.minute
 if minute<8*60+20:return 'TOO_EARLY_TO_ARM'
 if minute<8*60+30:return 'WAIT_F1_WINDOW'
 if minute<=8*60+45:return 'RUN_F1'
 return 'F1_WINDOW_EXPIRED'

def save(n,v):
 p=ROOT/n
 with p.open('x') as f:json.dump(v,f);f.flush();os.fsync(f.fileno())

def main():
 os.umask(0o077)
 with (ROOT/'once').open('x') as f:f.write(str(os.getpid()))
 while True:
  now=dt.datetime.now(KST);state=clock_state(now)
  if state=='WAIT_F1_WINDOW':
   tmp=ROOT/'state.tmp';tmp.write_text(json.dumps({'phase':state,'at':now.isoformat(),'F2_enabled':False}));os.replace(tmp,ROOT/'state.json');time.sleep(2);continue
  if state!='RUN_F1':save('final.json',{'status':state,'F1_executed':False,'F2_executed':False});return
  break
 for n,h in EXPECTED.items():
  b=(PACKAGE/n).read_bytes()
  if hashlib.sha256(b).hexdigest()!=h or b'\r' in b:raise RuntimeError('F1_SOURCE_CHANGED')
 markers=pathlib.Path.home()/'start-sid203-44ab'
 if any((markers/n).exists() for n in ['ok-F1','start-sent','f1-failed-2026-12-01']):raise RuntimeError('EXISTING_DAY_EXECUTION_MARKER')
 save('started.json',{'at':dt.datetime.now(KST).isoformat(),'F1':True,'F2':False})
 script='set -e\ncd "$HOME/crypto_trader/AutoTrader"\nsource "$1/F-variables-44ab.sh"\nsource "$1/F1-44ab.sh"\n'
 with (ROOT/'F1.stdout').open('xb') as out,(ROOT/'F1.stderr').open('xb') as err:
  p=subprocess.Popen(['bash','-c',script,'bash',str(PACKAGE)],stdout=out,stderr=err,start_new_session=True)
  try:p.wait(timeout=480)
  except subprocess.TimeoutExpired:
   os.killpg(p.pid,signal.SIGTERM);p.wait(timeout=15);raise RuntimeError('F1_TIMEOUT_NO_RETRY')
 result={'status':'F1_MACHINE_PASSED_NEEDS_OPERATOR' if p.returncode==0 else 'F1_FAILED','rc':p.returncode,'at':dt.datetime.now(KST).isoformat(),'ok_marker':(markers/'ok-F1').is_file(),'failed_marker':(markers/'f1-failed-2026-12-01').exists(),'stderr_bytes':(ROOT/'F1.stderr').stat().st_size,'stdout_sha256':hashlib.sha256((ROOT/'F1.stdout').read_bytes()).hexdigest(),'F2_executed':False,'session_start_requested':False,'phone_receipt_unconfirmed':True}
 if p.returncode==0 and (not result['ok_marker'] or result['failed_marker']):result['status']='F1_RECORD_INCONSISTENT'
 if p.returncode==0 and result['stderr_bytes']:result['status']='F1_STDERR_REQUIRES_REVIEW'
 save('final.json',result)

if __name__=='__main__':
 try:main()
 except Exception as e:
  save('error.json',{'category':type(e).__name__,'reason':str(e) if str(e).isupper() else 'WITHHELD','F2_executed':False,'automatic_retry':False});raise SystemExit(1)
