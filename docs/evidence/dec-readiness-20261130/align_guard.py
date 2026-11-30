"""Add the existing empty SID203 to the same cumulative trial, never resetting spend."""
import base64,hashlib,json,pathlib,shlex,subprocess
ROOT=pathlib.Path(__file__).resolve().parent;OUT=ROOT/'guard-alignment-r1';OUT.mkdir()
remote=r'''import datetime,hashlib,json,os,pathlib,subprocess,sys,time,urllib.request
from decimal import Decimal as D
app=pathlib.Path.home()/'crypto_trader/AutoTrader';r=pathlib.Path.home()/'work-batches/dec-guard-alignment-20261130-r1'
sys.path.insert(0,str(pathlib.Path.home()/'work-batches/live-dynamic-20261129-r1'));import monitor as m,ledger as l
def run(a,stderr=False):
 p=subprocess.run(a,cwd=app,capture_output=True)
 if p.returncode or (p.stderr and not stderr):raise RuntimeError('COMMAND_FAILED_'+a[0])
 return p.stdout
def info(n):
 x=json.loads(run(['docker','inspect',n]))[0];return dict(image=x['Image'],started=x['State']['StartedAt'],running=x['State']['Running'],restarts=x['RestartCount'])
def save(n,v):
 with (r/n).open('x') as f:json.dump(v,f,default=str);f.flush();os.fsync(f.fileno())
def getcap():
 q=urllib.request.Request('http://127.0.0.1:8080/api/v1/trading/trial-cost-cap',headers={'Authorization':'Bearer '+m.token()})
 with urllib.request.urlopen(q,timeout=10) as z:v=json.load(z,parse_float=D)
 assert v.get('success') is True
 return v['data']
b=info('autotrader-backend-1');fe=info('autotrader-frontend-1')
assert b['image']=='sha256:7b936521a30cb23e379e904f29e9b331b5b09e3372dd187a0e76233c2ce8351d' and b['running'] and b['restarts']==0
assert run(['git','rev-parse','HEAD']).decode().strip()=='44ab73de7b6458dfcb7a0e50816f31e020286074'
v=json.loads(m.sql_query(l.LEDGER_SQL),parse_float=D);s=l.summarize(v['rows'])
assert not v['real_running'] and not v['foreign_buys'] and s['unresolved']==0 and s['confirmed_total']==D('9954.18210375')
own=json.loads(m.sql_query("SELECT json_build_object('status',status,'available',available_krw,'mode',session_type,'created',created_at,'started',started_at,'orders',(SELECT count(*) FROM \"order\" WHERE session_kind='LIVE' AND session_id=203),'positions',(SELECT count(*) FROM position WHERE session_kind='LIVE' AND session_id=203)) FROM live_trading_session WHERE id=203;"),parse_float=D)
assert own['status']=='CREATED' and own['available']==D('20200') and own['mode']=='REAL' and own['started'] is None and own['orders']==own['positions']==0
assert own['created']=='2026-10-30T04:16:58.044684+00:00'
before=getcap();assert not before['configProblem'] and not before['blockingProblem'] and before['capKrw']==50000 and before['priorKrw']==D('9954.18210375')
assert [(x['kind'],x['id']) for x in before['members']]==[('LIVE',215),('DYNAMIC',94)]
dc=['docker','compose','-f','docker-compose.prod.yml'];old_cfg=json.loads(run(dc+['config','--format','json']));envp=app/'.env';original=envp.read_bytes();mode=envp.stat().st_mode&0o777
changes={'TRIAL_COST_CAP_EPOCH':'2026-10-30T04:16:58Z','TRIAL_COST_CAP_MEMBERS':'LIVE:203,LIVE:215,DYNAMIC:94'}
lines=original.decode().splitlines(keepends=True)
assert all(sum(x.startswith(k+'=') for x in lines)==1 for k in changes)
new=''.join(k+'='+changes[k]+'\n' if (k:=line.partition('=')[0]) in changes else line for line in lines)
r.mkdir(mode=0o700);save('before.json',{'backend':b,'frontend':fe,'sid203':own,'cap':before,'changes':changes,'cost':s})
with (r/'env.before').open('xb') as z:z.write(original)
os.chmod(r/'env.before',0o600)
logs=subprocess.run(['docker','logs','autotrader-backend-1'],capture_output=True);assert logs.returncode==0
with (r/'backend-before-recreate.log').open('xb') as z:z.write(logs.stdout+logs.stderr)
save('preserved-log.json',{'sha256':hashlib.sha256(logs.stdout+logs.stderr).hexdigest(),'bytes':len(logs.stdout)+len(logs.stderr),'exported':False})
try:
 tmp=app/'.env.dec-guard-uncommitted'
 with tmp.open('xb') as z:z.write(new.encode());z.flush();os.fsync(z.fileno())
 os.chmod(tmp,mode);os.replace(tmp,envp)
 cfg=json.loads(run(dc+['config','--format','json']));a=old_cfg['services']['backend']['environment'];n=cfg['services']['backend']['environment'];expected={'TRADING_TRIALCOSTCAP_EPOCH','TRADING_TRIALCOSTCAP_MEMBERS'}
 assert {k for k in a.keys()|n.keys() if a.get(k)!=n.get(k)}==expected
 assert cfg['services']['frontend']==old_cfg['services']['frontend'] and info('autotrader-frontend-1')==fe
 save('restart-intent.json',{'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'changed_keys':sorted(changes),'cap_unchanged':50000,'prior_unchanged':'9954.18210375'})
 run(dc+['up','-d','--no-deps','backend'],stderr=True)
 end=time.monotonic()+240
 while time.monotonic()<end:
  after=info('autotrader-backend-1');assert after['image']==b['image'] and after['restarts']==0
  try:
   cap=getcap()
   if cap['enabled'] and not cap['configProblem'] and not cap['blockingProblem']:break
  except Exception:pass
  time.sleep(3)
 else:raise RuntimeError('CAP_ACTIVATION_UNCONFIRMED')
 assert [(x['kind'],x['id']) for x in cap['members']]==[('LIVE',203),('LIVE',215),('DYNAMIC',94)] and all(x['memberValid'] for x in cap['members'])
 assert cap['capKrw']==50000 and cap['priorKrw']==D('9954.18210375') and cap['nonMembers']=='REJECT'
 assert cap['usage']['boundKrw']==before['usage']['boundKrw']==D('9954.18210375') and cap['usage']['rows']==0
 assert info('autotrader-frontend-1')==fe
 save('cap-after.json',cap);out={'status':'GUARD_ALIGNED_NO_SESSION_START','backend':after,'frontend_unchanged':True,'members':['LIVE:203','LIVE:215','DYNAMIC:94'],'epoch':'2026-10-30T04:16:58Z','cap':50000,'prior':'9954.18210375','bound':'9954.18210375','remaining':'40045.81789625','session_started':False,'at':datetime.datetime.now(datetime.timezone.utc).isoformat()};save('final.json',out);print(json.dumps(out))
except Exception as e:
 save('error.json',{'category':type(e).__name__,'retry':False,'automatic_trade_start':False});raise
'''
ssh=[r'C:/Windows/System32/OpenSSH/ssh.exe','-F',r'C:/Users/SangJoon_Lee/.ssh/config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod']
p=subprocess.run(ssh+['python3 -c '+shlex.quote(remote)],capture_output=True)
(OUT/'transport.json').write_text(json.dumps({'rc':p.returncode,'stderr_bytes':len(p.stderr),'stderr_sha256':hashlib.sha256(p.stderr).hexdigest()}));(OUT/'result.json').write_bytes(p.stdout)
if p.returncode or p.stderr:raise SystemExit('ALIGNMENT_UNCONFIRMED_INSPECT_BEFORE_RETRY')
print(p.stdout.decode())
