"""Pinned backend activation, preserving trial budget/env and frontend image."""
import base64,hashlib,json,pathlib,shlex,subprocess
ROOT=pathlib.Path(__file__).resolve().parent
OUT=ROOT/'activation-r1';OUT.mkdir()
stage=json.loads((ROOT/'server-stage-r1/result.json').read_text())
assert stage['status']=='IMAGE_STAGED_NOT_DEPLOYED'
remote=r'''import datetime,hashlib,json,os,pathlib,subprocess,sys,time,urllib.request
from decimal import Decimal as D
c=json.load(sys.stdin);app=pathlib.Path.home()/'crypto_trader/AutoTrader';r=pathlib.Path.home()/'work-batches/readapi-deploy-20261130-r1'
sys.path.insert(0,str(pathlib.Path.home()/'work-batches/live-dynamic-20261129-r1'));import monitor as m,ledger as l
OLD='7afb5df5ef29e3ace6dcff57173422bacab25436';NEW='44ab73de'
def run(a,stderr=False):
 p=subprocess.run(a,cwd=app,capture_output=True)
 if p.returncode or (p.stderr and not stderr):raise RuntimeError('COMMAND_FAILED_'+a[0])
 return p.stdout
def info(n):
 x=json.loads(run(['docker','inspect',n]))[0];return dict(image=x['Image'],started=x['State']['StartedAt'],running=x['State']['Running'],restarts=x['RestartCount'])
def save(n,v):
 with (r/n).open('x') as f:json.dump(v,f,default=str);f.flush();os.fsync(f.fileno())
def get(p):
 req=urllib.request.Request('http://127.0.0.1:8080/api/v1/'+p,headers={'Authorization':'Bearer '+m.token()})
 with urllib.request.urlopen(req,timeout=10) as z:v=json.load(z)
 if v.get('success') is not True:raise RuntimeError('API_FAILED')
 return v['data']
b=info('autotrader-backend-1');fe=info('autotrader-frontend-1')
if b['image']!=c['base'] or not b['running'] or b['restarts']:raise SystemExit('OLD_RUNTIME_CHANGED')
if run(['git','rev-parse','HEAD']).decode().strip()!=OLD or run(['git','status','--porcelain','--untracked-files=no']).strip():raise SystemExit('SOURCE_CHANGED')
v=json.loads(m.sql_query(l.LEDGER_SQL),parse_float=D);s=l.summarize(v['rows'])
if v['real_running'] or v['foreign_buys'] or s['unresolved'] or s['confirmed_total']!=D('9954.18210375'):raise SystemExit('TRIAL_STATE_CHANGED')
db=json.loads(m.sql_query("SELECT json_build_object('positions',(SELECT count(*) FROM position WHERE session_kind IN('LIVE','DYNAMIC') AND status IN('OPEN','CLOSING')),'active',(SELECT count(*) FROM \"order\" WHERE session_kind IN('LIVE','DYNAMIC') AND state IN('PENDING','INTENT_READY','SUBMITTING','UNKNOWN','SUBMITTED','PARTIAL_FILLED')),'cleanup',(SELECT count(*) FROM position_cleanup WHERE done_at IS NULL),'v96',(SELECT count(*) FROM flyway_schema_history WHERE version='96' AND success AND checksum=-424836241));"))
if db!={'positions':0,'active':0,'cleanup':0,'v96':1}:raise SystemExit('EXPOSURE_OR_SCHEMA_CHANGED')
env=(app/'.env').read_bytes();dc=['docker','compose','-f','docker-compose.prod.yml'];cfg=json.loads(run(dc+['config','--format','json']))
guard={k:v for k,v in cfg['services']['backend']['environment'].items() if k.startswith('TRADING_TRIALCOSTCAP_')}
if len(guard)!=7 or guard.get('TRADING_TRIALCOSTCAP_CAPKRW')!='50000' or guard.get('TRADING_TRIALCOSTCAP_NONMEMBERS')!='REJECT':raise SystemExit('GUARD_CONFIG_CHANGED')
run(['git','fetch','--quiet','origin','refs/heads/candidate/fe-readapi-12af16c0:refs/remotes/origin/candidate/fe-readapi-12af16c0'])
sha=run(['git','rev-parse','refs/remotes/origin/candidate/fe-readapi-12af16c0']).decode().strip()
if not sha.startswith(NEW):raise SystemExit('CANDIDATE_REF_CHANGED')
if run(['git','diff','7afb5df5',sha,'--','docker-compose.prod.yml','core-engine/src/main','exchange-adapter/src/main','strategy-lib/src/main','web-api/src/main/resources']).strip():raise SystemExit('UNEXPECTED_RUNTIME_CONFIG_DIFF')
r.mkdir(mode=0o700);save('before.json',dict(backend=b,frontend=fe,old=OLD,new=sha,guard=guard,cost=s,db=db))
try:
 run(['git','switch','--detach',sha],stderr=True)
 if (app/'.env').read_bytes()!=env or json.loads(run(dc+['config','--format','json']))!=cfg:raise RuntimeError('COMPOSE_OR_ENV_CHANGED')
 if run(['docker','image','inspect','--format','{{.Id}}',c['tag']]).decode().strip()!=c['image']:raise RuntimeError('STAGED_IMAGE_CHANGED')
 run(['docker','tag',c['image'],'autotrader-backend:latest'])
 save('restart-intent.json',{'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'image':c['image']})
 run(dc+['up','-d','--no-deps','backend'],stderr=True)
 end=time.monotonic()+240
 while time.monotonic()<end:
  a=info('autotrader-backend-1')
  if a['image']!=c['image'] or a['restarts']:raise RuntimeError('NEW_RUNTIME_CHANGED')
  try:
   h=get('trading/health/exchange')
   if h.get('status')=='UP':break
  except Exception:pass
  time.sleep(3)
 else:raise RuntimeError('HEALTH_TIMEOUT')
 cap=get('trading/trial-cost-cap');save('cap.json',cap)
 if info('autotrader-frontend-1')!=fe or (app/'.env').read_bytes()!=env:raise RuntimeError('UNRELATED_RUNTIME_CHANGED')
 out=dict(status='BACKEND_ACTIVATED_API_RESPONDS',source=sha,product='12af16c0',backend=a,frontend_unchanged=True,env_unchanged=True,health=h.get('status'),at=datetime.datetime.now(datetime.timezone.utc).isoformat(),sessions_started=0)
 save('final.json',out);print(json.dumps(out))
except Exception as e:
 save('error.json',dict(category=type(e).__name__,reason=str(e) if str(e).isupper() else 'WITHHELD',retry=False));raise
'''
SSH=[r'C:/Windows/System32/OpenSSH/ssh.exe','-F',r'C:/Users/SangJoon_Lee/.ssh/config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod']
p=subprocess.run(SSH+['python3 -c '+shlex.quote(remote)],input=json.dumps(stage).encode(),capture_output=True)
(OUT/'transport.json').write_text(json.dumps(dict(rc=p.returncode,stderr_bytes=len(p.stderr),stderr_sha256=hashlib.sha256(p.stderr).hexdigest())))
(OUT/'result.json').write_bytes(p.stdout)
if p.returncode or p.stderr:raise SystemExit('ACTIVATION_UNCONFIRMED_INSPECT_BEFORE_RETRY')
print(p.stdout.decode())
