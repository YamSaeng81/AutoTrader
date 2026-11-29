"""Current connectivity projections only; no reconnect, orders or raw payload exports."""
import base64
import hashlib
import json
import pathlib
import subprocess

ROOT=pathlib.Path(__file__).parent
out=ROOT/'result.json'
if out.exists():raise SystemExit('EXISTING_RESULT_NO_RETRY')
remote=r'''import datetime,decimal,json,pathlib,time,urllib.request
app=pathlib.Path.home()/'crypto_trader/AutoTrader'
values=[x.split('=',1)[1].strip() for x in (app/'.env').read_text().splitlines() if x.startswith('API_AUTH_TOKEN=')]
if len(values)!=1:raise SystemExit('AUTH_NOT_CONFIGURED')
def get(path):
 req=urllib.request.Request('http://127.0.0.1:8080'+path,headers={'Authorization':'Bearer '+values[0]})
 with urllib.request.urlopen(req,timeout=25) as response:
  if response.status!=200:raise SystemExit('HTTP_FAILED')
  data=json.loads(response.read())
 if data.get('success') is not True or 'error' in data:raise SystemExit('APPLICATION_FAILED')
 return data['data']
before=datetime.datetime.now(datetime.timezone.utc).isoformat()
w=get('/api/v1/settings/websocket/status')
h=get('/api/v1/trading/health/exchange')
t=get('/api/v1/settings/upbit/ticker?markets=KRW-BTC,KRW-ETH')
selected={}
for market in ('KRW-BTC','KRW-ETH'):
 tick=w.get('lastTickers',{}).get(market,{})
 selected[market]={'subscribed':market in w.get('subscribedCoins',[]),'reported_received_seconds_ago':tick.get('receivedSecondsAgo'),'price_positive':decimal.Decimal(str(tick.get('tradePrice',0)))>0}
rest=[]
if not isinstance(t,list):raise SystemExit('TICKER_LIST_MISSING')
for row in t:
 if row.get('market') not in ('KRW-BTC','KRW-ETH'):raise SystemExit('UNEXPECTED_MARKET')
 rest.append({'market':row['market'],'price_positive':decimal.Decimal(str(row.get('trade_price',0)))>0,'trade_timestamp':row.get('trade_timestamp')})
print(json.dumps({'observed_before_utc':before,'observed_after_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'websocket':{'available':w.get('available'),'connected':w.get('connected'),'reported_pong_seconds_ago':w.get('lastPongSecondsAgo'),'reconnect_count':w.get('reconnectCount'),'targets':selected},'exchange_health_status':h.get('status'),'exchange_health_latency_ms':h.get('latencyMs'),'rest_tickers':rest,'recovery_duration_from_overnight_error':'unconfirmed','reconnect_or_restart_performed':False,'raw_payload_exported':False}))
'''
b=base64.b64encode(remote.encode()).decode()
p=subprocess.run([r'C:\Windows\System32\OpenSSH\ssh.exe','-F',r'C:\Users\SangJoon_Lee\.ssh\config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod',"printf '%s' '"+b+"' | base64 -d | python3 -"],capture_output=True)
out.write_bytes(p.stdout)
(ROOT/'transport.json').write_text(json.dumps({'rc':p.returncode,'stderr_bytes':len(p.stderr),'stderr_sha256':hashlib.sha256(p.stderr).hexdigest()})+'\n')
if p.returncode or p.stderr:raise SystemExit('RECOVERY_READ_UNCONFIRMED')
print(p.stdout.decode())
