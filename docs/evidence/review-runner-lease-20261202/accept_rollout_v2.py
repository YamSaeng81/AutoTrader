"""Authenticated read-only admission. Never grants a lease or starts a session."""
import base64,hashlib,json,pathlib,shlex,subprocess,datetime
ROOT=pathlib.Path(__file__).resolve().parent
SSH=['C:/Windows/System32/OpenSSH/ssh.exe','-F','C:/Users/SangJoon_Lee/.ssh/config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod']
remote='''import hashlib,json,pathlib,re,subprocess,sys,urllib.request
r=pathlib.Path.home()/'work-batches/supervised-rollout-20261202-r1';sys.path.insert(0,str(r));import rollout_worker as w
f=json.loads((r/'final.json').read_bytes())
if f['status']!='DEPLOYED_API_ACCEPTED':raise SystemExit('DEPLOYMENT_NOT_COMPLETE')
if w.info('autotrader-backend-1')!=f['backend'] or w.info('autotrader-frontend-1')!=f['frontend']:raise SystemExit('RUNTIME_CHANGED')
w.safe();w.single_backend();
if w.get('trading/health/exchange').get('status')!='UP':raise SystemExit('EXCHANGE_HEALTH_NOT_UP')
lease=w.get('trading/supervision-lease');w.lease_check(lease)
x=json.loads(w.run(['docker','inspect','autotrader-frontend-1']))[0];env=dict(x.split('=',1) for x in x['Config']['Env']);secret=env.get('AUTH_SECRET')
if not secret:raise SystemExit('FRONTEND_AUTH_MISSING')
checks=[]
for path in ['/trading/203','/trading/dynamic/94','/api/proxy/api/v1/trading/trial-cost-cap','/api/proxy/api/v1/trading/supervision-lease','/api/proxy/api/v1/trading/sessions/203/orders?page=0&size=20','/api/proxy/api/v1/dynamic-sessions/94/orders?page=0&size=20']:
 req=urllib.request.Request('http://127.0.0.1:3000'+path,headers={'Cookie':'auth_session='+secret})
 with urllib.request.urlopen(req,timeout=20) as z:b=z.read();status=z.status;url=z.geturl()
 if status!=200 or '/login' in url:raise SystemExit('AUTHENTICATED_GET_FAILED')
 c=dict(path=path,status=status,bytes=len(b))
 if '/api/proxy/' in path:
  v=json.loads(b)
  if v.get('success') is not True:raise SystemExit('PROXY_API_FAILED')
  if 'trial-cost-cap' in path:w.cap_check(v['data'])
  elif 'supervision-lease' in path:w.lease_check(v['data'])
  else:
   rows=v['data'].get('content')
   if not isinstance(rows,list) or any({'responseJson','failedReason','exchangeOrderId','intentOwner','clientOrderId'}.intersection(x) for x in rows):raise SystemExit('ORDER_PRIVATE_FIELDS_EXPOSED')
   c['rows']=len(rows)
 checks.append(c)
p=subprocess.run(['docker','logs','--since',f['backend']['started'],'autotrader-backend-1'],capture_output=True)
if p.returncode:raise SystemExit('LOG_READ_FAILED')
lines=(p.stdout+p.stderr).decode('utf-8','replace').splitlines()
active=[x for x in lines if 'SupervisionLease' in x and 'DYNAMIC:94' in x and 'pair94-cont' in x and '900' in x and lease['productBootId'] in x]
if len(active)!=1:raise SystemExit('LEASE_STARTUP_LOG_NOT_CONFIRMED')
errors=[x for x in lines if ' ERROR ' in x]
"""Bounded known pre-existing market data warning; every other startup ERROR rejects admission."""
def classify(lines):
    import re
    errors=[s for s in lines if ' ERROR ' in s]
    allowed={'KRW-BLAST','KRW-BONK','KRW-STORJ'}
    markets=[]
    for line in errors:
        logger=line.split(' ERROR ',1)[1].split(' - ',1)[0].strip()
        found=set(re.findall(r'KRW-[A-Z0-9]+',line))
        if (logger!='c.c.exchange.upbit.UpbitRestClient' or len(found)!=1 or not found<=allowed
                or '404' not in line or 'Code not found' not in line):
            raise RuntimeError('STARTUP_ERROR_REQUIRES_REVIEW')
        markets.extend(found)
    if errors and (len(errors)!=3 or set(markets)!=allowed):
        raise RuntimeError('STARTUP_ERROR_REQUIRES_REVIEW')
    return {'startup_error_count':len(errors),'accepted_market404_count':len(errors),'other_startup_error_count':0,
            'warning_markets':sorted(markets),'warning_note':'Pre-existing public market Code not found pattern; root cause remains unconfirmed'}

log_policy=classify(lines)
a=dict(status='AUTHENTICATED_READ_ADMISSION_PASSED_WITH_WARNINGS',at=w.now(),source=w.NEW,backend=f['backend'],frontend=f['frontend'],checks=checks,
       lease=lease,review_pin=w.PIN,kernel_boot_id=pathlib.Path('/proc/sys/kernel/random/boot_id').read_text().strip(),backend_instances=w.single_backend(),
       startup_log_active_line=active[0],startup_log_policy=log_policy,trading_controls=0,lease_grants=0,dynamic94_started=False)
w.save('acceptance.json',a);print(json.dumps(a))
'''
p=subprocess.run(SSH+['python3 -c '+shlex.quote(remote)],capture_output=True)
stamp=datetime.datetime.now(datetime.timezone.utc).strftime('%H%M%S%fZ')
(ROOT/('acceptance-'+stamp+'.json')).write_bytes(p.stdout)
(ROOT/('acceptance-'+stamp+'-transport.json')).write_text(json.dumps(dict(rc=p.returncode,stderr_bytes=len(p.stderr),stderr_sha256=hashlib.sha256(p.stderr).hexdigest())))
if p.returncode or p.stderr:raise SystemExit('ADMISSION_UNCONFIRMED_NO_RETRY')
print(p.stdout.decode())
