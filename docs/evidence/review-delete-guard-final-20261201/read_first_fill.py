"""Read own DYNAMIC94 actual fill, paired ledger and open-market WS subscription."""
import pathlib,subprocess,shlex,json,hashlib
ROOT=pathlib.Path(__file__).resolve().parent
code="""import sys,pathlib,json,datetime,urllib.request
r=pathlib.Path.home()/'work-batches/pair94-20261201-r1';sys.path.insert(0,str(r));import pair_monitor as m
s=m.read(datetime.datetime.now(datetime.timezone.utc).isoformat());t=s['target'];coins={x['coin'] for x in t['positions'] if x['status']=='OPEN'}
q=urllib.request.Request('http://127.0.0.1:8080/api/v1/settings/websocket/status',headers={'Authorization':'Bearer '+m.token()})
with urllib.request.urlopen(q,timeout=10) as z:w=json.load(z)
if w.get('success') is not True:raise RuntimeError('WS_STATUS_FAILED')
w=w['data'];chance={}
for coin in coins:
 c=m.api('GET','/api/v1/settings/upbit/order-chance?market='+coin);chance[coin]={'currency':c['ask_account']['currency'],'balance':c['ask_account']['balance'],'locked':c['ask_account']['locked'],'krw_balance':c['bid_account']['balance'],'krw_locked':c['bid_account']['locked']}
v={'at':m.utc(),'dyn94':t,'live203':{'status':s['live203']['status'],'orders':len(s['live203']['orders']),'positions':s['live203']['open_positions']},'ws':{'connected':w.get('connected'),'required_markets':sorted(coins),'subscribed_required':sorted(coins.intersection(set(w.get('subscribedCoins',[])))),'all_open_markets_subscribed':coins<=set(w.get('subscribedCoins',[]))},'broker_selected':chance,'cap':m.read_cap(),'writes':0}
print(json.dumps(v,default=str))
"""
ssh=[r'C:/Windows/System32/OpenSSH/ssh.exe','-F',r'C:/Users/SangJoon_Lee/.ssh/config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod']
p=subprocess.run(ssh+['python3 -c '+shlex.quote(code)],capture_output=True)
(ROOT/'first-fill-read.json').write_bytes(p.stdout)
(ROOT/'first-fill-transport.json').write_bytes(json.dumps({'rc':p.returncode,'stderr_bytes':len(p.stderr),'stderr_sha256':hashlib.sha256(p.stderr).hexdigest()}).encode())
if p.returncode or p.stderr:raise SystemExit('FIRST_FILL_NOT_CONFIRMED')
v=json.loads(p.stdout);t=v['dyn94'];print(json.dumps({'at':v['at'],'status':t['status'],'orders':t['orders'],'positions':t['positions'],'active_orders':t['active_orders'],'pending':t['fill_pending'],'sell_unapplied':t['sell_unapplied'],'cleanup_pending':t['cleanup_pending'],'ws':v['ws'],'broker_selected':v['broker_selected']},ensure_ascii=True))
