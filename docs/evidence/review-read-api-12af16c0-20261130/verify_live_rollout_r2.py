"""Authenticated read-only frontend/backend acceptance; never export auth material."""
import base64,datetime,hashlib,json,pathlib,subprocess
ROOT=pathlib.Path(__file__).resolve().parent
remote=r'''import datetime,hashlib,json,pathlib,subprocess,sys,urllib.request
from decimal import Decimal as D
app=pathlib.Path.home()/'crypto_trader/AutoTrader';r=pathlib.Path.home()/'work-batches/readapi-frontend-20261130-r2';f=json.loads((r/'final.json').read_text());b=json.loads((pathlib.Path.home()/'work-batches/readapi-deploy-20261130-r1/final.json').read_text())
sys.path.insert(0,str(pathlib.Path.home()/'work-batches/live-dynamic-20261129-r1'));import monitor as m,ledger as l
def run(a):
 p=subprocess.run(a,cwd=app,capture_output=True)
 if p.returncode:raise RuntimeError('COMMAND_FAILED')
 return p.stdout
def inspect(n):return json.loads(run(['docker','inspect',n]))[0]
be=inspect('autotrader-backend-1');fe=inspect('autotrader-frontend-1')
assert be['Image']==b['backend']['image'] and fe['Image']==f['frontend']['image']
assert be['State']['Running'] and fe['State']['Running'] and be['RestartCount']==fe['RestartCount']==0
e=dict(x.split('=',1) for x in fe['Config']['Env']);secret=e.get('AUTH_SECRET');assert secret
checks=[]
for p in ['/trading/215','/trading/dynamic/94','/api/proxy/api/v1/trading/trial-cost-cap','/api/proxy/api/v1/trading/sessions/215/orders?page=0&size=20','/api/proxy/api/v1/dynamic-sessions/94/orders?page=0&size=20']:
 q=urllib.request.Request('http://127.0.0.1:3000'+p,headers={'Cookie':'auth_session='+secret})
 with urllib.request.urlopen(q,timeout=20) as z:payload=z.read();status=z.status;url=z.geturl();ct=z.headers.get('Content-Type','')
 assert status==200 and '/login' not in url
 row={'path':p,'status':status,'bytes':len(payload),'content_type':ct,'auth_redirect':False}
 if '/api/proxy/' in p:
  v=json.loads(payload);assert v.get('success') is True;d=v['data'];row['keys']=sorted(d)
  if 'trial-cost-cap' in p:
   assert d['enabled'] is True and D(str(d['capKrw']))==D('50000') and D(str(d['priorKrw']))==D('9954.18210375') and d['nonMembers']=='REJECT'
   assert not d.get('configProblem') and not d.get('blockingProblem')
   row['cap']=str(d['capKrw']);row['prior']=str(d['priorKrw']);row['numeric_type']=type(d['capKrw']).__name__;row['members']=[{k:x[k] for k in ['sessionKind','sessionId'] if k in x} for x in d['members']]
 checks.append(row)
v=json.loads(m.sql_query(l.LEDGER_SQL),parse_float=D);s=l.summarize(v['rows'])
assert not v['real_running'] and not v['foreign_buys'] and not s['unresolved'] and s['confirmed_total']==D('9954.18210375')
p=subprocess.run(['docker','logs','--since',b['backend']['started'],'autotrader-backend-1'],capture_output=True);assert p.returncode==0
lines=(p.stdout+p.stderr).decode(errors='replace').splitlines();errs=[x for x in lines if ' ERROR ' in x]
known=[x for x in errs if 'KRW-BLAST' in x or 'Code not found' in x or '404' in x]
logs={'error_lines':len(errs),'delisted_or_404_lines':len(known),'other_error_lines':len(errs)-len(known),'db_acquire_timeout':sum('Connection is not available' in x or 'Connection acquisition timed out' in x for x in lines)}
assert logs['db_acquire_timeout']==0
out={'status':'AUTHENTICATED_GET_ACCEPTANCE_PASSED','at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'checks':checks,'ledger':s,'real_running':v['real_running'],'logs':logs,'backend_image':be['Image'],'frontend_image':fe['Image'],'restarts':[be['RestartCount'],fe['RestartCount']],'visual_browser_verified':False,'writes':0}
with (r/'acceptance.json').open('x') as z:json.dump(out,z,default=str)
print(json.dumps(out,default=str))
'''
b=base64.b64encode(remote.encode()).decode()
p=subprocess.run([r'C:/Windows/System32/OpenSSH/ssh.exe','-F',r'C:/Users/SangJoon_Lee/.ssh/config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod',"printf '%s' '"+b+"' | base64 -d | python3 -I -"],capture_output=True)
(ROOT/'acceptance-r2-transport.json').write_text(json.dumps({'rc':p.returncode,'stderr_bytes':len(p.stderr),'stderr_sha256':hashlib.sha256(p.stderr).hexdigest()}))
(ROOT/'acceptance-r2.json').write_bytes(p.stdout)
if p.returncode or p.stderr:raise SystemExit('ACCEPTANCE_UNCONFIRMED')
print(p.stdout.decode())
