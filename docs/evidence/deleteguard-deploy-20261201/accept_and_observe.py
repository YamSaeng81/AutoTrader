import ast,base64,hashlib,json,pathlib,shlex,subprocess
ROOT=pathlib.Path(__file__).resolve().parent
source=(ROOT/'observe.py').read_bytes();ast.parse(source)
remote="""import base64,hashlib,json,os,pathlib,subprocess,sys,time,urllib.request
from decimal import Decimal as D
r=pathlib.Path.home()/'work-batches/deleteguard-rollout-20261201-r1';c=json.load(sys.stdin);sys.path.insert(0,str(r));import worker as w
f=json.loads((r/'final.json').read_text())
if f.get('status')!='DEPLOYED_API_ACCEPTED':raise SystemExit('DEPLOY_NOT_COMPLETE')
be=w.info('autotrader-backend-1');fe=w.info('autotrader-frontend-1')
if be!=f['backend'] or fe!=f['frontend']:raise SystemExit('RUNTIME_CHANGED')
x=json.loads(w.run(['docker','inspect','autotrader-frontend-1']))[0];env=dict(v.split('=',1) for v in x['Config']['Env']);secret=env.get('AUTH_SECRET')
if not secret:raise SystemExit('FRONTEND_AUTH_MISSING')
checks=[]
for path in ['/trading/203','/trading/dynamic/94','/api/proxy/api/v1/trading/trial-cost-cap','/api/proxy/api/v1/trading/sessions/203/orders?page=0&size=20','/api/proxy/api/v1/dynamic-sessions/94/orders?page=0&size=20']:
 q=urllib.request.Request('http://127.0.0.1:3000'+path,headers={'Cookie':'auth_session='+secret})
 with urllib.request.urlopen(q,timeout=20) as z:payload=z.read();status=z.status;url=z.geturl()
 if status!=200 or '/login' in url:raise RuntimeError('AUTHENTICATED_GET_FAILED')
 v=dict(path=path,status=status,bytes=len(payload))
 if '/api/proxy/' in path:
  data=json.loads(payload)
  if data.get('success') is not True:raise RuntimeError('PROXY_API_FAILED')
  if 'trial-cost-cap' in path:w.cap_check(data['data'])
  else:
   rows=data['data'].get('content')
   if not isinstance(rows,list):raise RuntimeError('ORDER_ROWS_INVALID')
   if any({'responseJson','failedReason','exchangeOrderId','intentOwner','clientOrderId'}.intersection(x) for x in rows):raise RuntimeError('PRIVATE_FIELDS_EXPOSED')
   v['rows']=len(rows)
 checks.append(v)
p=subprocess.run(['docker','logs','--since',be['started'],'autotrader-backend-1'],capture_output=True)
if p.returncode:raise RuntimeError('LOG_READ_FAILED')
lines=(p.stdout+p.stderr).decode(errors='replace').splitlines()
errors=[x for x in lines if ' ERROR ' in x]
known=[x for x in errors if 'KRW-BLAST' in x or 'Code not found' in x or '404' in x]
logs=dict(error_lines=len(errors),delisted_or_404=len(known),other_error_lines=len(errors)-len(known),db_acquire_timeout=sum('Connection is not available' in x or 'Connection acquisition timed out' in x for x in lines))
if logs['db_acquire_timeout'] or logs['other_error_lines']:raise RuntimeError('STARTUP_LOG_REQUIRES_REVIEW')
accept=dict(status='AUTHENTICATED_GET_ACCEPTED',at=w.now(),checks=checks,logs=logs,backend=be,frontend=fe,trading_controls=0)
w.save('acceptance.json',accept)
obs=pathlib.Path.home()/'work-batches/dec-observe-20261201-r1';os.umask(0o077)
obs.mkdir(mode=0o700)
b=base64.b64decode(c['source'])
if hashlib.sha256(b).hexdigest()!=c['sha256']:raise SystemExit('OBSERVER_CHANGED')
(obs/'observe.py').write_bytes(b);(obs/'source.sha256').write_text(c['sha256']+'\\n')
with (obs/'collector.log').open('xb') as log:p=subprocess.Popen([sys.executable,'-I','-B','-u',str(obs/'observe.py')],stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True,cwd=obs)
(obs/'launch.json').write_text(json.dumps(dict(pid=p.pid,sha256=c['sha256'])))
time.sleep(2)
state=json.loads((obs/'state.json').read_text()) if (obs/'state.json').exists() else None
initial=json.loads((obs/'sample-0001.json').read_text()) if (obs/'sample-0001.json').exists() else None
out=dict(acceptance=accept,observer=dict(pid=p.pid,alive=p.poll() is None,state=state,initial=initial,source_sha256=c['sha256'],job=str(obs)))
print(json.dumps(out))
if not out['observer']['alive'] or not state or not initial:raise SystemExit('OBSERVER_NOT_CONFIRMED')
"""
SSH=[r'C:/Windows/System32/OpenSSH/ssh.exe','-F',r'C:/Users/SangJoon_Lee/.ssh/config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod']
p=subprocess.run(SSH+['python3 -c '+shlex.quote(remote)],input=json.dumps(dict(source=base64.b64encode(source).decode(),sha256=hashlib.sha256(source).hexdigest())).encode(),capture_output=True)
(ROOT/'acceptance-transport.json').write_text(json.dumps(dict(rc=p.returncode,stderr_bytes=len(p.stderr),stderr_sha256=hashlib.sha256(p.stderr).hexdigest())))
(ROOT/'acceptance-result.json').write_bytes(p.stdout)
if p.returncode or p.stderr:raise SystemExit('ACCEPTANCE_NOT_CONFIRMED_INSPECT_FIRST')
print(p.stdout.decode())
