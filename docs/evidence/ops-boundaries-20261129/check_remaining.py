"""Four distinct deliberately invalid CREATE requests; no start or exchange calls."""
import base64
import hashlib
import json
import pathlib
import shlex
import subprocess

ROOT=pathlib.Path(__file__).parent
OUT=ROOT/'remaining-result.json'
if OUT.exists():raise SystemExit('EXISTING_RESULT_NO_RETRY')
remote=r'''import datetime,json,pathlib,subprocess,urllib.request,urllib.error
app=pathlib.Path.home()/'crypto_trader/AutoTrader'
r=pathlib.Path.home()/'work-batches/ops-boundaries-remaining-20261129'
if r.exists():raise SystemExit('EXISTING_SERVER_PATH')
if datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).date().isoformat()!='2026-11-29':raise SystemExit('DATE_MISMATCH')
def run(args,data=None):
 p=subprocess.run(args,cwd=app,input=data,capture_output=True)
 if p.returncode or p.stderr:raise SystemExit('READ_FAILED')
 return p.stdout
if run(['git','rev-parse','HEAD']).decode().strip()!='1b719645ef907cb1aa45ffa01438fcfda7566758':raise SystemExit('HEAD_MISMATCH')
if run(['docker','inspect','--format','{{.Image}}','autotrader-backend-1']).decode().strip()!='sha256:66c4eba80eebdce70746661dd8ac95054d3b0c9c6fbf5b11a96b2f1753315a89':raise SystemExit('IMAGE_MISMATCH')
q="""BEGIN READ ONLY;SET LOCAL statement_timeout='15s';SET LOCAL lock_timeout='2s';SELECT json_build_object('max_session_id',(SELECT max(id) FROM live_trading_session),'real_live_running',(SELECT count(*) FROM live_trading_session WHERE session_type='REAL' AND status IN('RUNNING','PAUSED')),'real_dynamic_running',(SELECT count(*) FROM dynamic_session WHERE trading_mode='REAL' AND status IN('RUNNING','PAUSED')),'real_live_order_count',(SELECT count(*) FROM "order" o JOIN live_trading_session s ON o.session_kind='LIVE' AND o.session_id=s.id WHERE s.session_type='REAL'));ROLLBACK;"""
def state():return json.loads(run(['docker','compose','-f','docker-compose.prod.yml','exec','-T','-e','PGOPTIONS=-c default_transaction_read_only=on -c statement_timeout=15000 -c lock_timeout=2000','db','psql','-X','-qAt','-v','ON_ERROR_STOP=1','-U','trader','-d','crypto_auto_trader'],q.encode()))
before=state()
if before['real_live_running'] or before['real_dynamic_running']:raise SystemExit('ACTIVE_REAL_NO_TEST')
token=[x.split('=',1)[1].strip() for x in (app/'.env').read_text().splitlines() if x.startswith('API_AUTH_TOKEN=')]
if len(token)!=1:raise SystemExit('AUTH_NOT_CONFIGURED')
r.mkdir(mode=0o700)
base={'strategyType':'COMPOSITE_MOMENTUM_ICHIMOKU_V2','coinPair':'KRW-BTC','timeframe':'H1','initialCapital':10000,'investRatio':0.55,'maxInvestment':5500,'stopLossPct':5,'maxHoldHours':0,'strategyParams':{'maxEntries':1},'allowExperimentalLive':False}
cases=[('order_below_minimum',{'maxInvestment':4999}),('max_entries_two',{'strategyParams':{'maxEntries':2}}),('max_entries_string',{'strategyParams':{'maxEntries':'1'}})]
results=[]
for name,change in cases:
 body=dict(base,**change)
 with (r/('sent-'+name)).open('x') as f:f.write(datetime.datetime.now(datetime.timezone.utc).isoformat())
 req=urllib.request.Request('http://127.0.0.1:8080/api/v1/trading/sessions',data=json.dumps(body).encode(),headers={'Authorization':'Bearer '+token[0],'Content-Type':'application/json'},method='POST')
 try:
  with urllib.request.urlopen(req,timeout=20) as response:code=response.status;data=json.loads(response.read())
 except urllib.error.HTTPError as e:
  code=e.code;data=json.loads(e.read())
 passed=code==400 and data.get('success') is False and (data.get('error') or {}).get('code') in ('VALIDATION_ERROR','BAD_REQUEST')
 results.append({'case':name,'http_status':code,'application_error_code':(data.get('error') or {}).get('code'),'pass':passed})
 (r/'results.json').write_text(json.dumps(results))
 if not passed:raise SystemExit('UNEXPECTED_RESULT_STOP_NO_START')
after=state()
result={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'cases':results,'before':before,'after':after,'session_and_real_order_counts_unchanged':before==after,'start_calls':0,'exchange_calls':0,'sensitive_payload_exported':False}
(r/'final.json').write_text(json.dumps(result))
print(json.dumps(result))
'''
p=subprocess.run([r'C:\Windows\System32\OpenSSH\ssh.exe','-F',r'C:\Users\SangJoon_Lee\.ssh\config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod','python3 -c '+shlex.quote(remote)],capture_output=True)
OUT.write_bytes(p.stdout)
(ROOT/'remaining-transport.json').write_text(json.dumps({'rc':p.returncode,'stderr_bytes':len(p.stderr),'stderr_sha256':hashlib.sha256(p.stderr).hexdigest()})+'\n')
if p.returncode or p.stderr:raise SystemExit('BOUNDARY_RESULT_UNCONFIRMED_NO_RETRY')
print(p.stdout.decode())
