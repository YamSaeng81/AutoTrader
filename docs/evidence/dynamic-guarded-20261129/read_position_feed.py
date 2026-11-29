"""DYNAMIC WS contract is OPEN holdings only, not the scanning watchlist."""
import base64,datetime,hashlib,json,pathlib,subprocess
ROOT=pathlib.Path(__file__).parent
remote=r'''import datetime,json,pathlib,sys,urllib.request
r=pathlib.Path.home()/'work-batches/live-dynamic-20261129-r2';sys.path.insert(0,str(r));import monitor as m
coins=json.loads(m.sql_query("SELECT coalesce(json_agg(coin_pair),'[]'::json) FROM position WHERE session_kind='DYNAMIC' AND session_id=94 AND status='OPEN';"))
s=m.read('DYNAMIC')['target']
req=urllib.request.Request('http://127.0.0.1:8080/api/v1/settings/websocket/status',headers={'Authorization':'Bearer '+m.token()})
with urllib.request.urlopen(req,timeout=10) as response:w=json.loads(response.read())
if w.get('success') is not True:raise SystemExit('WS_STATUS_FAILED')
w=w['data'];sub=set(w.get('subscribedCoins',[]))
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'status':s['status'],'buys':sum(o['side']=='BUY' for o in s['orders']),'open_positions':s['open_positions'],'active_orders':s['active_orders'],'last_decisions':s.get('decisions'),'ws_subscription_policy':'OPEN_HOLDINGS_ONLY','required_open_markets':coins,'connected':w.get('connected'),'all_open_markets_subscribed':set(coins)<=sub,'no_holdings_idle_expected':not coins,'raw_payload_exported':False},default=str))
'''
b=base64.b64encode(remote.encode()).decode();name='position-feed-'+datetime.datetime.now(datetime.timezone.utc).strftime('%H%M%S%f')
p=subprocess.run([r'C:\Windows\System32\OpenSSH\ssh.exe','-F',r'C:\Users\SangJoon_Lee\.ssh\config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod',"printf '%s' '"+b+"' | base64 -d | python3 -I -"],capture_output=True)
(ROOT/(name+'-transport.json')).write_text(json.dumps({'rc':p.returncode,'stderr_bytes':len(p.stderr),'stderr_sha256':hashlib.sha256(p.stderr).hexdigest()})+'\n')
if p.returncode or p.stderr:raise SystemExit('POSITION_FEED_READ_FAILED')
(ROOT/(name+'.json')).write_bytes(p.stdout);print(p.stdout.decode())
