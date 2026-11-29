"""Read new-runtime readiness, selected price health and zero-exposure state; no trading writes."""
import base64,datetime,hashlib,json,pathlib,subprocess
ROOT=pathlib.Path(__file__).resolve().parent
cfg=json.loads((ROOT/'deploy-r1/result.json').read_text())
if cfg.get('status')!='BACKEND_STARTED_GUARD_ACTIVE':raise SystemExit('DEPLOY_NOT_CONFIRMED')
remote=r'''import datetime,json,pathlib,re,subprocess,sys,urllib.request
c=json.loads(%r);pred=pathlib.Path.home()/'work-batches/live-dynamic-20261129-r1';sys.path.insert(0,str(pred));import monitor as m
raw=subprocess.run(['docker','inspect','autotrader-backend-1'],capture_output=True)
if raw.returncode or raw.stderr:raise SystemExit('INSPECT_FAILED')
x=json.loads(raw.stdout)[0]
if x['Image']!=c['backend']['image'] or x['State']['StartedAt']!=c['backend']['started'] or not x['State']['Running'] or x['RestartCount']!=0:raise SystemExit('RUNTIME_CHANGED')
now=datetime.datetime.now(datetime.timezone.utc);stamp=c['backend']['started'];base,frac=stamp.rstrip('Z').split('.',1);started=datetime.datetime.fromisoformat(base+'.'+frac[:6]+'+00:00')
def get(path):
 req=urllib.request.Request('http://127.0.0.1:8080'+path,headers={'Authorization':'Bearer '+m.token()})
 with urllib.request.urlopen(req,timeout=10) as r:v=json.loads(r.read())
 if v.get('success') is not True:raise RuntimeError('API_FAILED')
 return v['data']
health=get('/api/v1/trading/health/exchange');ws=get('/api/v1/settings/websocket/status')
sql="""SELECT json_build_object('sid203_ok',(SELECT status='CREATED' AND available_krw=20200 AND started_at IS NULL FROM live_trading_session WHERE id=203),'real_running',(SELECT count(*) FROM live_trading_session WHERE session_type='REAL' AND status IN('RUNNING','PAUSED'))+(SELECT count(*) FROM dynamic_session WHERE trading_mode='REAL' AND status IN('RUNNING','PAUSED')),'active_orders',(SELECT count(*) FROM \"order\" WHERE session_kind IN('LIVE','DYNAMIC') AND state IN('PENDING','INTENT_READY','SUBMITTING','UNKNOWN','SUBMITTED','PARTIAL_FILLED')),'positions',(SELECT count(*) FROM position WHERE session_kind IN('LIVE','DYNAMIC') AND status IN('OPEN','CLOSING')),'cleanup',(SELECT count(*) FROM position_cleanup WHERE done_at IS NULL),'paper_total',(SELECT count(*) FROM paper_trading.virtual_balance WHERE id BETWEEN 522 AND 587),'paper_running',(SELECT count(*) FROM paper_trading.virtual_balance WHERE id BETWEEN 522 AND 587 AND status='RUNNING'),'paper_stopped',(SELECT count(*) FROM paper_trading.virtual_balance WHERE id BETWEEN 522 AND 587 AND status='STOPPED'));"""
db=json.loads(m.sql_query(sql))
logs=subprocess.run(['docker','logs','--since',c['backend']['started'],'autotrader-backend-1'],capture_output=True)
if logs.returncode:raise SystemExit('LOG_READ_FAILED')
lines=(logs.stdout+logs.stderr).decode('utf-8').splitlines()
counts={'error':sum(' ERROR ' in z for z in lines),'db_acquire_timeout':sum('Connection is not available' in z or 'Connection acquisition timed out' in z for z in lines),'invalid_trial_config':sum('TrialCostCap' in z and ' ERROR ' in z for z in lines),'connection_reset':sum('Connection reset' in z for z in lines),'rest_ticker_failure':sum('REST ticker' in z and ' ERROR ' in z for z in lines)}
def known_error(line):
 markets=set(re.findall('KRW-[A-Z0-9]+',line))
 return '404' in line and '/v1/candles/' in line and bool(markets) and markets<={'KRW-BLAST','KRW-BONK','KRW-STORJ'}
counts['classified_legacy_candle_404']=sum(' ERROR ' in line and known_error(line) for line in lines)
counts['unclassified_error']=counts['error']-counts['classified_legacy_candle_404']
def accept_ready(age,health,ws,db,counts):
 expected={'sid203_ok':True,'real_running':0,'active_orders':0,'positions':0,'cleanup':0,'paper_total':66,'paper_running':63,'paper_stopped':3}
 ws_ok=ws.get('available') is True and (ws.get('connected') is True or (ws.get('subscribedCoins')==[] and db.get('real_running')==0))
 return age>=300 and health.get('status')=='UP' and ws_ok and db==expected and counts['db_acquire_timeout']==0 and counts['invalid_trial_config']==0 and counts['unclassified_error']==0
ready=accept_ready((now-started).total_seconds(),health,ws,db,counts)
print(json.dumps({'at':now.isoformat(),'elapsed_seconds':(now-started).total_seconds(),'python_version':sys.version.split()[0],'ready':ready,'health_status':health.get('status'),'ws_connected':ws.get('connected'),'ws_pong_age':ws.get('lastPongSecondsAgo'),'db':db,'log_counts_since_start':counts,'live_stream_continuously_watched':False,'raw_payload_exported':False}))
'''
code=remote%json.dumps(cfg)
code=code.replace("raw=subprocess.run","step='inspect'\nraw=subprocess.run").replace("health=get(","step='api_health'\nhealth=get(").replace("db=json.loads","step='db'\ndb=json.loads").replace("logs=subprocess.run","step='logs'\nlogs=subprocess.run")
code="import json\nstep='initial'\ntry:\n"+'\n'.join(' '+line for line in code.splitlines())+"\nexcept Exception as exc:\n print(json.dumps({'status':'READ_ERROR','step':step,'category':type(exc).__name__,'key':str(exc).strip(\"'\") if type(exc).__name__=='KeyError' and len(str(exc))<50 else None,'http_status':getattr(exc,'code',None)}))\n raise SystemExit(1)\n"
b=base64.b64encode(code.encode()).decode();name='ready-'+datetime.datetime.now(datetime.timezone.utc).strftime('%H%M%S%f')
p=subprocess.run([r'C:\Windows\System32\OpenSSH\ssh.exe','-F',r'C:\Users\SangJoon_Lee\.ssh\config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod',"printf '%s' '"+b+"' | base64 -d | python3 -I -"],capture_output=True)
(ROOT/(name+'-transport.json')).write_text(json.dumps({'rc':p.returncode,'stderr_bytes':len(p.stderr),'stderr_sha256':hashlib.sha256(p.stderr).hexdigest()})+'\n')
(ROOT/(name+'.json')).write_bytes(p.stdout)
if p.returncode or p.stderr:raise SystemExit('READ_FAILED_NO_RETRY')
print(p.stdout.decode())
