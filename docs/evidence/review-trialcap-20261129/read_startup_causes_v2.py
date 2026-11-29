"""Read only classified startup error reasons and WS subscription metadata."""
import base64,datetime,hashlib,json,pathlib,subprocess
root=pathlib.Path(__file__).parent;cfg=json.loads((root/'deploy-r1/result.json').read_text())
code=r'''import json,pathlib,re,subprocess,sys,urllib.request,datetime
c=json.loads(%r);r=pathlib.Path.home()/'work-batches/live-dynamic-20261129-r1';sys.path.insert(0,str(r));import monitor as m
p=subprocess.run(['docker','logs','--since',c['backend']['started'],'autotrader-backend-1'],capture_output=True)
if p.returncode:raise SystemExit('LOG_READ_FAILED')
lines=(p.stdout+p.stderr).decode('utf-8').splitlines();errors=[];ws_lines=[]
for line in lines:
 if ' ERROR ' in line:
  tail=line.split(' ERROR ',1)[1];parts=tail.split(' - ',1);logger=parts[0].split(']')[-1].strip()
  errors.append({'logger':logger[:180],'timeout':'timed out' in line or 'timeout' in line.lower(),'404':'404' in line,'403':'403' in line,'connection_reset':'Connection reset' in line,'exception_types':re.findall(r'\b[A-Z][A-Za-z]+(?:Exception|Error)\b',line),'tokenpost':'tokenpost' in line.lower(),'news':'news' in line.lower(),'cryptopanic':'cryptopanic' in line.lower(),'blast':'KRW-BLAST' in line,'markets':sorted(set(re.findall('KRW-[A-Z0-9]+',line))),'candle_endpoint':'/v1/candles/' in line})
 if 'UpbitWebSocketClient' in line or 'WsSubscriptionManager' in line:
  ws_lines.append({'empty_subscription':('구독 코인 없음' in line or '구독 코인 없' in line),'reconnect':'재연결' in line,'disconnected':'종료' in line or '끊' in line,'failed':' ERROR ' in line,'time':line[:23]})
req=urllib.request.Request('http://127.0.0.1:8080/api/v1/settings/websocket/status',headers={'Authorization':'Bearer '+m.token()})
with urllib.request.urlopen(req,timeout=10) as response:v=json.loads(response.read())
if v.get('success') is not True:raise SystemExit('STATUS_API_FAILED')
w=v['data'];print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'errors':errors,'ws_events':ws_lines[-15:],'ws':{k:w.get(k) for k in ('available','connected','subscribedCoins','reconnectCount','lastPongSecondsAgo')},'raw_log_exported':False}))
'''
b=base64.b64encode((code%json.dumps(cfg)).encode()).decode();name='startup-causes-'+datetime.datetime.now(datetime.timezone.utc).strftime('%H%M%S%f')
p=subprocess.run([r'C:\Windows\System32\OpenSSH\ssh.exe','-F',r'C:\Users\SangJoon_Lee\.ssh\config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod',"printf '%s' '"+b+"' | base64 -d | python3 -I -"],capture_output=True)
(root/(name+'-transport.json')).write_text(json.dumps({'rc':p.returncode,'stderr_bytes':len(p.stderr),'stderr_sha256':hashlib.sha256(p.stderr).hexdigest()})+'\n')
if p.returncode or p.stderr:raise SystemExit('CAUSE_READ_FAILED')
(root/(name+'.json')).write_bytes(p.stdout);print(p.stdout.decode())
