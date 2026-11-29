"""Selected own-session watchlist/feed and fixed scan profile; no raw prices/account payloads."""
import base64,datetime,hashlib,json,pathlib,subprocess
ROOT=pathlib.Path(__file__).parent
remote=r'''import datetime,json,pathlib,re,subprocess,sys,urllib.request
r=pathlib.Path.home()/'work-batches/live-dynamic-20261129-r2';sys.path.insert(0,str(r));import monitor as m
row=json.loads(m.sql_query("SELECT json_build_object('status',status,'mode',trading_mode,'scan_state',scan_state,'watchlist_json',watchlist_json,'watchlist_refreshed_at',watchlist_refreshed_at,'current_coin',current_coin_pair) FROM dynamic_session WHERE id=94;"))
coins=sorted(set(re.findall('KRW-[A-Z0-9]+',str(row.pop('watchlist_json')))))
req=urllib.request.Request('http://127.0.0.1:8080/api/v1/settings/websocket/status',headers={'Authorization':'Bearer '+m.token()})
with urllib.request.urlopen(req,timeout=10) as response:w=json.loads(response.read())
if w.get('success') is not True:raise SystemExit('WS_STATUS_FAILED')
w=w['data'];sub=set(w.get('subscribedCoins',[]));ticks=w.get('lastTickers',{})
pf=json.loads((r/'01-DYNAMIC-94/preflight.json').read_text())
selected={coin:{'subscribed':coin in sub,'has_ticker':isinstance(ticks.get(coin),dict),'reported_age':ticks.get(coin,{}).get('receivedSecondsAgo'),'price_positive':ticks.get(coin,{}).get('tradePrice',0)>0} for coin in coins}
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'session':row,'watchlist_markets':coins,'ws_available':w.get('available'),'ws_connected':w.get('connected'),'watchlist_feed':selected,'scan_profile':pf.get('quality_profile'),'selected_universe_env':pf.get('selected_universe_env'),'universe_effective_binding_confirmed':pf.get('universe_effective_binding_confirmed'),'raw_payload_exported':False}))
'''
b=base64.b64encode(remote.encode()).decode();name='feed-'+datetime.datetime.now(datetime.timezone.utc).strftime('%H%M%S%f')
p=subprocess.run([r'C:\Windows\System32\OpenSSH\ssh.exe','-F',r'C:\Users\SangJoon_Lee\.ssh\config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod',"printf '%s' '"+b+"' | base64 -d | python3 -I -"],capture_output=True)
(ROOT/(name+'-transport.json')).write_text(json.dumps({'rc':p.returncode,'stderr_bytes':len(p.stderr),'stderr_sha256':hashlib.sha256(p.stderr).hexdigest()})+'\n')
if p.returncode or p.stderr:raise SystemExit('FEED_READ_FAILED')
(ROOT/(name+'.json')).write_bytes(p.stdout);print(p.stdout.decode())
