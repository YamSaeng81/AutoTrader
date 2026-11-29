"""One backend-only activation after image validation and reconciled LIVE shutdown."""
import base64,hashlib,json,pathlib,shlex,subprocess
ROOT=pathlib.Path(__file__).resolve().parent
stage=json.loads((ROOT/'server-stage-r1/result.json').read_text())
if stage.get('status')!='IMAGE_STAGED_NOT_DEPLOYED':raise SystemExit('STAGE_NOT_ACCEPTED')
OUT=ROOT/'deploy-r1';OUT.mkdir()
remote=r'''import datetime,hashlib,json,os,pathlib,stat,subprocess,sys,time,urllib.request
from decimal import Decimal as D
c=json.load(sys.stdin);app=pathlib.Path.home()/'crypto_trader/AutoTrader';pred=pathlib.Path.home()/'work-batches/live-dynamic-20261129-r1'
sys.path.insert(0,str(pred));import monitor as m,ledger as l
OLD='1b719645ef907cb1aa45ffa01438fcfda7566758';NEW='7afb5df5ef29e3ace6dcff57173422bacab25436'
OLD_IMAGE='sha256:66c4eba80eebdce70746661dd8ac95054d3b0c9c6fbf5b11a96b2f1753315a89'
root=pathlib.Path.home()/'work-batches/trialcap-deploy-20261129-r1'
def read(p):return json.loads(p.read_text()) if p.exists() else None
def alive(pid):
 try:return b'python' in (pathlib.Path('/proc')/str(pid)/'cmdline').read_bytes()
 except FileNotFoundError:return False
def run(args,cwd=app,allow_stderr=False):
 p=subprocess.run(args,cwd=cwd,capture_output=True)
 if p.returncode or (p.stderr and not allow_stderr):raise RuntimeError('COMMAND_FAILED_'+args[0])
 return p.stdout
def record(n,v):
 with (root/n).open('x') as f:json.dump(v,f,default=str);f.flush();os.fsync(f.fileno())
def info(name):
 x=json.loads(run(['docker','inspect',name]))[0]
 return {'image':x['Image'],'started':x['State']['StartedAt'],'running':x['State']['Running'],'restarts':x['RestartCount']}
f=read(pred/'final.json');phase=read(pred/'phase.json') or {}
if not f or f.get('status')!='COMPLETE' or (pred/'error.json').exists():raise SystemExit('LIVE_NOT_COMPLETE_NO_CHANGE')
cases=f.get('cases')
if len(cases)!=1 or cases[0].get('sid')!=215 or cases[0].get('gate')!='PASS' or not all(cases[0].get('checks',{}).values()):raise SystemExit('LIVE_RECONCILIATION_NOT_PASSED')
for pid in [int((pred/'pid.txt').read_text()),phase.get('observer_pid',0),phase.get('watchdog_pid',0)]:
 if alive(pid):raise SystemExit('PREDECESSOR_PROCESS_STILL_ALIVE')
lv=json.loads(m.sql_query(l.LEDGER_SQL),parse_float=D);s=l.summarize(lv['rows'])
if lv['real_running'] or lv['foreign_buys'] or s['unresolved'] or s['confirmed_total']!=D(f['confirmed_total']):raise SystemExit('COST_HANDOFF_NOT_CLEAN')
target=m.read('LIVE')['target']
if target['status']!='STOPPED' or not m.settled(target):raise SystemExit('LIVE_HAS_RESIDUAL')
if any(x['kind']!='LIVE' or x['sid']!=215 for x in lv['rows']):raise SystemExit('UNREGISTERED_COST_REQUIRES_REVIEW')
before=info('autotrader-backend-1');fe=info('autotrader-frontend-1')
if before!={'image':OLD_IMAGE,'started':'2026-11-28T03:10:38.948790758Z','running':True,'restarts':0}:raise SystemExit('OLD_RUNTIME_MISMATCH')
if run(['git','rev-parse','HEAD']).decode().strip()!=OLD or run(['git','status','--porcelain','--untracked-files=no']).strip():raise SystemExit('OLD_GIT_NOT_CLEAN')
if run(['docker','image','inspect','--format','{{.Id}}','autotrader-backend:latest']).decode().strip()!=OLD_IMAGE:raise SystemExit('OLD_LATEST_TAG_MISMATCH')
if run(['docker','image','inspect','--format','{{.Id}}',c['tag']]).decode().strip()!=c['image']:raise SystemExit('STAGED_IMAGE_MISMATCH')
dc=['docker','compose','-f','docker-compose.prod.yml']
old_cfg=json.loads(run(dc+['config','--format','json']))
if old_cfg.get('name')!='autotrader':raise SystemExit('PROJECT_NAME_MISMATCH')
root.mkdir(mode=0o700)
try:
 record('before.json',{'backend':before,'frontend':fe,'old_sha':OLD,'new_sha':NEW,'image':c['image'],'confirmed_cost':s['confirmed_total'],'live_final_sha256':hashlib.sha256((pred/'final.json').read_bytes()).hexdigest()})
 env_path=app/'.env';env_before=env_path.read_bytes();mode=stat.S_IMODE(env_path.stat().st_mode)
 with (root/'env.before').open('xb') as out:out.write(env_before);out.flush();os.fsync(out.fileno())
 os.chmod(root/'env.before',0o600)
 keys={'TRIAL_COST_CAP_TRIAL_ID':'live-dynamic-20261129','TRIAL_COST_CAP_CAP_KRW':'50000','TRIAL_COST_CAP_PRIOR_KRW':'9954.18210375','TRIAL_COST_CAP_EPOCH':'2026-11-28T00:00:00+09:00','TRIAL_COST_CAP_FEE_RATE':'0.0025','TRIAL_COST_CAP_MEMBERS':'LIVE:215,DYNAMIC:94','TRIAL_COST_CAP_NON_MEMBERS':'REJECT'}
 lines=env_before.decode('utf-8').splitlines(keepends=True)
 for k in keys:
  if sum(x.startswith(k+'=') for x in lines)>1:raise RuntimeError('DUPLICATE_ENV_KEY')
 text=''.join(x for x in lines if not any(x.startswith(k+'=') for k in keys))
 if text and not text.endswith('\n'):text+='\n'
 text+=''.join(k+'='+v+'\n' for k,v in keys.items())
 run(['git','fetch','--quiet','origin','refs/heads/candidate/trial-cost-cap-1b719645:refs/remotes/origin/candidate/trial-cost-cap-1b719645'])
 if run(['git','rev-parse','refs/remotes/origin/candidate/trial-cost-cap-1b719645']).decode().strip()!=NEW:raise RuntimeError('REMOTE_CANDIDATE_CHANGED')
 changed=run(['git','diff','--name-only',OLD,NEW]).decode().splitlines()
 expected=['docker-compose.prod.yml','web-api/src/main/java/com/cryptoautotrader/api/service/CapitalReservationService.java','web-api/src/main/java/com/cryptoautotrader/api/service/TrialCostCap.java','web-api/src/main/java/com/cryptoautotrader/api/service/TrialCostLedger.java','web-api/src/test/java/com/cryptoautotrader/api/service/TrialCostCapPgTest.java','web-api/src/test/java/com/cryptoautotrader/api/service/TrialCostLedgerTest.java']
 if changed!=expected:raise RuntimeError('SOURCE_DIFF_CHANGED')
 record('switch-intent.json',{'sha':NEW})
 run(['git','switch','--detach',NEW],allow_stderr=True)
 tmp=app/'.env.trialcap-uncommitted'
 with tmp.open('xb') as out:out.write(text.encode());out.flush();os.fsync(out.fileno())
 os.chmod(tmp,mode);os.replace(tmp,env_path)
 record('env-hashes.json',{'before':hashlib.sha256(env_before).hexdigest(),'after':hashlib.sha256(env_path.read_bytes()).hexdigest(),'changed_keys':sorted(keys)})
 new_cfg=json.loads(run(dc+['config','--format','json']))
 old_env=old_cfg['services']['backend']['environment'];new_env=new_cfg['services']['backend']['environment']
 mapped={'TRADING_TRIALCOSTCAP_'+k.removeprefix('TRIAL_COST_CAP_').replace('_',''):v for k,v in keys.items()}
 if any(new_env.get(k)!=v for k,v in mapped.items()):raise RuntimeError('COMPOSE_GUARD_ENV_MISMATCH')
 if {k:v for k,v in new_env.items() if k not in mapped}!={k:v for k,v in old_env.items() if k not in mapped}:raise RuntimeError('UNRELATED_BACKEND_ENV_CHANGED')
 if new_cfg['services']['frontend']!=old_cfg['services']['frontend']:raise RuntimeError('FRONTEND_COMPOSE_CHANGED')
 if info('autotrader-backend-1')!=before or info('autotrader-frontend-1')!=fe:raise RuntimeError('SERVICE_CHANGED_BEFORE_RESTART')
 run(['docker','tag',c['image'],'autotrader-backend:latest'])
 record('restart-intent.json',{'image':c['image'],'at':datetime.datetime.now(datetime.timezone.utc).isoformat()})
 p=subprocess.run(dc+['up','-d','--no-deps','backend'],cwd=app,capture_output=True)
 (root/'up.stdout').write_bytes(p.stdout);(root/'up.stderr').write_bytes(p.stderr);record('up-exit.json',{'rc':p.returncode})
 if p.returncode:raise RuntimeError('RECREATE_FAILED')
 end=time.monotonic()+240;health=None
 while time.monotonic()<end:
  after=info('autotrader-backend-1')
  if after['image']!=c['image'] or after['restarts']!=0:raise RuntimeError('NEW_CONTAINER_MISMATCH')
  try:
   req=urllib.request.Request('http://127.0.0.1:8080/api/v1/trading/health/exchange',headers={'Authorization':'Bearer '+m.token()})
   with urllib.request.urlopen(req,timeout=5) as response:health=json.loads(response.read())
   if health.get('success') is True and health.get('data',{}).get('status')=='UP':break
  except Exception:pass
  time.sleep(3)
 else:raise RuntimeError('HEALTH_NOT_CONFIRMED')
 raw=json.loads(run(['docker','inspect','autotrader-backend-1']))[0]
 effective=dict(x.split('=',1) for x in raw['Config']['Env'])
 if any(effective.get(k)!=v for k,v in mapped.items()):raise RuntimeError('EFFECTIVE_GUARD_ENV_MISMATCH')
 logs=subprocess.run(['docker','logs','--since',after['started'],'autotrader-backend-1'],capture_output=True)
 if logs.returncode:raise RuntimeError('STARTUP_LOG_READ_FAILED')
 log=(logs.stdout+logs.stderr).decode('utf-8')
 active='\uc2dc\ud5d8 \ub204\uc801 \ub9e4\uc218 \uc6d0\uac00 \ud55c\ub3c4: trial=live-dynamic-20261129 cap=50000 prior=9954.18210375'
 if active not in log or 'nonMembers=REJECT' not in log:raise RuntimeError('GUARD_NOT_ACTIVE')
 db=json.loads(m.sql_query("SELECT json_build_object('v96',(SELECT count(*) FROM flyway_schema_history WHERE version='96' AND success AND checksum=-424836241),'higher',(SELECT count(*) FROM flyway_schema_history WHERE version::integer>96),'running',(SELECT count(*) FROM live_trading_session WHERE session_type='REAL' AND status IN('RUNNING','PAUSED'))+(SELECT count(*) FROM dynamic_session WHERE trading_mode='REAL' AND status IN('RUNNING','PAUSED')));"))
 if db!={'v96':1,'higher':0,'running':0}:raise RuntimeError('SCHEMA_OR_REAL_STATE_MISMATCH')
 if info('autotrader-frontend-1')!=fe:raise RuntimeError('FRONTEND_CHANGED')
 result={'status':'BACKEND_STARTED_GUARD_ACTIVE','product':NEW,'backend':after,'frontend_unchanged':True,'v96':True,'guard_settings':mapped,'health_status':'UP','sessions_started':0,'direct_database_writes':0,'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'followup_observation_required':True}
 record('deploy-final.json',result);print(json.dumps(result))
except Exception as e:
 record('deploy-error.json',{'category':type(e).__name__,'reason':str(e) if str(e).isupper() else 'WITHHELD','automatic_retry':False,'verify_remote_state_before_further_action':True})
 print(json.dumps({'status':'DEPLOY_NOT_CONFIRMED','category':type(e).__name__}));raise SystemExit(1)
'''
SSH=[r'C:\Windows\System32\OpenSSH\ssh.exe','-F',r'C:\Users\SangJoon_Lee\.ssh\config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod']
p=subprocess.run(SSH+['python3 -c '+shlex.quote(remote)],input=json.dumps(stage).encode(),capture_output=True)
(OUT/'transport.json').write_text(json.dumps({'rc':p.returncode,'stderr_bytes':len(p.stderr),'stderr_sha256':hashlib.sha256(p.stderr).hexdigest()})+'\n')
(OUT/'result.json').write_bytes(p.stdout)
if p.returncode or p.stderr:raise SystemExit('DEPLOY_UNCONFIRMED_NO_RETRY')
print(p.stdout.decode())
