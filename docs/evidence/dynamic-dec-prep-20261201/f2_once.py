"""Execute the unchanged SID203 F2 once in its approved window, after actual F1/user receipt."""
import datetime as dt,hashlib,json,os,pathlib,subprocess,time,signal,sys,urllib.request
KST=dt.timezone(dt.timedelta(hours=9));ROOT=pathlib.Path(__file__).resolve().parent
P=pathlib.Path.home()/'work-batches/f1-203-44ab-recordsafe-20261130-lf1';M=pathlib.Path.home()/'start-sid203-44ab'
APP=pathlib.Path.home()/'crypto_trader/AutoTrader'
HASH={'F-variables-44ab.sh':'c30df7ab7a4b67d193cd6b9da12f2c164c80ca1e317f595746cd9841663a872b','F2-unchanged.sh':'6df86890ce9b438b90e578619c3d69c4dac9d1cea97e57d79d46a7c3a23b2ad2'}

def phase(now):
 if now.date()!=dt.date(2026,12,1):return 'WRONG_DATE'
 minute=now.hour*60+now.minute
 if minute<8*60+30:return 'TOO_EARLY_TO_ARM'
 if minute<8*60+50:return 'WAIT_START_WINDOW'
 if minute<=8*60+55:return 'START_WINDOW'
 return 'START_WINDOW_EXPIRED'

def save(n,v):
 with (ROOT/n).open('x') as f:json.dump(v,f,default=str);f.flush();os.fsync(f.fileno())

def main():
 os.umask(0o077)
 with (ROOT/'once').open('x') as f:f.write(str(os.getpid()))
 while True:
  now=dt.datetime.now(KST);state=phase(now)
  if state=='WAIT_START_WINDOW':
   tmp=ROOT/'state.tmp';tmp.write_text(json.dumps({'phase':state,'at':now.isoformat(),'target':'LIVE203','dynamic_start_enabled':False}));os.replace(tmp,ROOT/'state.json');time.sleep(2);continue
  if state!='START_WINDOW':raise RuntimeError(state)
  break
 for n,h in HASH.items():
  b=(P/n).read_bytes()
  if hashlib.sha256(b).hexdigest()!=h or b'\r' in b:raise RuntimeError('SOURCE_MISMATCH')
 prior=json.loads((pathlib.Path.home()/'work-batches/f1-once-20261201/final.json').read_text())
 if prior.get('status')!='F1_MACHINE_PASSED_NEEDS_OPERATOR' or prior.get('rc')!=0 or prior.get('stderr_bytes')!=0:raise RuntimeError('F1_NOT_PASSED')
 decision=json.loads((M/'day-operator-decision.json').read_text())
 if decision.get('user_phone_received') is not True or decision.get('user_can_respond') is not True or decision.get('target')!='LIVE203' or decision.get('freshness_alert_disposition')!='KNOWN_BLAST_ONLY':raise RuntimeError('OPERATOR_CONFIRMATION_MISSING')
 sys.path.insert(0,str(pathlib.Path.home()/'work-batches/live-dynamic-20261129-r1'));import monitor as m
 head=subprocess.check_output(['git','rev-parse','HEAD'],cwd=APP).decode().strip()
 raw=json.loads(subprocess.check_output(['docker','inspect','autotrader-backend-1']))[0]
 if head!='44ab73de7b6458dfcb7a0e50816f31e020286074' or raw['Image']!='sha256:7b936521a30cb23e379e904f29e9b331b5b09e3372dd187a0e76233c2ce8351d' or raw['State']['StartedAt']!='2026-11-30T07:36:42.351407794Z' or raw['RestartCount']!=0 or not raw['State']['Running']:raise RuntimeError('RUNTIME_CHANGED')
 q=urllib.request.Request('http://127.0.0.1:8080/api/v1/trading/trial-cost-cap',headers={'Authorization':'Bearer '+m.token()})
 with urllib.request.urlopen(q,timeout=10) as z:cap=json.load(z)
 from decimal import Decimal as D
 c=cap['data'];u=c['usage']
 if cap.get('success') is not True or c.get('enabled') is not True or c.get('configProblem') or c.get('blockingProblem') or c.get('nonMembers')!='REJECT' or D(str(c['capKrw']))!=D('50000') or D(str(c['priorKrw']))!=D('9954.18210375') or D(str(u['remainingBoundKrw']))<D('20050') or u['unconfirmedRows']!=0:raise RuntimeError('COST_GUARD_NOT_READY')
 if [(x['kind'],x['id']) for x in c['members']]!=[('LIVE',203),('LIVE',215),('DYNAMIC',94)] or not all(x['memberValid'] is True for x in c['members']):raise RuntimeError('MEMBERS_CHANGED')
 q=urllib.request.Request('http://127.0.0.1:8080/api/v1/trading/health/exchange',headers={'Authorization':'Bearer '+m.token()})
 with urllib.request.urlopen(q,timeout=10) as z:health=json.load(z)
 if health.get('success') is not True or health.get('data',{}).get('status')!='UP':raise RuntimeError('EXCHANGE_NOT_UP')
 save('admission.json',{'at':dt.datetime.now(KST).isoformat(),'source':head,'remaining':u['remainingBoundKrw'],'phone_user_confirmed':True,'post_scope':'LIVE203/start once'})
 script='set -e\ncd "$HOME/crypto_trader/AutoTrader"\nsource "$1/F-variables-44ab.sh"\nsource "$1/F2-unchanged.sh"\n'
 with (ROOT/'F2.stdout').open('xb') as out,(ROOT/'F2.stderr').open('xb') as err:
  p=subprocess.Popen(['bash','-c',script,'bash',str(P)],stdout=out,stderr=err,start_new_session=True)
  try:p.wait(timeout=90)
  except subprocess.TimeoutExpired:os.killpg(p.pid,signal.SIGTERM);p.wait(timeout=15);raise RuntimeError('START_RESPONSE_TIMEOUT_NO_RETRY')
 sql="SELECT json_build_object('id',id,'mode',session_type,'status',status,'available',available_krw,'started',started_at,'orders',(SELECT count(*) FROM \"order\" WHERE session_kind='LIVE' AND session_id=203),'positions',(SELECT count(*) FROM position WHERE session_kind='LIVE' AND session_id=203 AND status IN('OPEN','CLOSING'))) FROM live_trading_session WHERE id=203;"
 row=json.loads(m.sql_query(sql));response=json.loads((M/'start.json').read_text()) if (M/'start.json').is_file() else None
 okay=p.returncode==0 and (ROOT/'F2.stderr').stat().st_size==0 and isinstance(response,dict) and response.get('success') is True and row['id']==203 and row['mode']=='REAL' and row['status']=='RUNNING' and bool(row['started'])
 save('final.json',{'status':'SID203_STARTED_NEEDS_FIRST_JUDGMENT' if okay else 'START_UNCONFIRMED_NO_RETRY','rc':p.returncode,'at':dt.datetime.now(KST).isoformat(),'db':row,'start_sent_marker':(M/'start-sent').exists(),'stderr_bytes':(ROOT/'F2.stderr').stat().st_size,'dynamic_started':False,'automatic_retry':False})

if __name__=='__main__':
 try:main()
 except Exception as e:save('error.json',{'category':type(e).__name__,'reason':str(e) if str(e).isupper() else 'WITHHELD','automatic_retry':False});raise SystemExit(1)
