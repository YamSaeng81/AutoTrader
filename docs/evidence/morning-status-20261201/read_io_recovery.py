"""Classify post-22:00 ERRORs with installed P_IO and read current KRW/BTC only."""
import base64,hashlib,json,pathlib,subprocess
ROOT=pathlib.Path(__file__).resolve().parent
remote=r'''import pathlib,json,subprocess,re,datetime,sys
sys.path.insert(0,str(pathlib.Path.home()/'work-batches/live-dynamic-20261129-r1'));import monitor as m
s=(pathlib.Path.home()/'ops-scripts/daily_check.sh').read_text();pat=re.search(r"^\s+P_IO='([^']+)'",s,re.M).group(1)
p=subprocess.run(['docker','logs','--since','2026-11-30T13:00:00Z','autotrader-backend-1'],capture_output=True);assert p.returncode==0
lines=[x for x in (p.stdout+p.stderr).decode(errors='replace').splitlines() if ' ERROR ' in x]
g=subprocess.run(['grep','-cE',pat],input=('\n'.join(lines)+'\n').encode(),capture_output=True);assert g.returncode in (0,1) and not g.stderr
at=datetime.datetime.now(datetime.timezone.utc).isoformat();chance=m.api('GET','/api/v1/settings/upbit/order-chance?market=KRW-BTC');assert chance['market']['id']=='KRW-BTC' and chance['bid_account']['currency']=='KRW' and chance['ask_account']['currency']=='BTC'
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'errors':len(lines),'matches_installed_external_io_rule':int(g.stdout),'unclassified_by_this_rule':len(lines)-int(g.stdout),'error_causes_confirmed':False,'account_read_server_interval':[at,datetime.datetime.now(datetime.timezone.utc).isoformat()],'current_account_read_succeeded':True,'krw':{k:str(chance['bid_account'][k]) for k in ['balance','locked']},'btc':{k:str(chance['ask_account'][k]) for k in ['balance','locked']},'phone_delivery_verified':False,'orders_created':0}
print(json.dumps(out))
'''
b=base64.b64encode(remote.encode()).decode();p=subprocess.run([r'C:/Windows/System32/OpenSSH/ssh.exe','-F',r'C:/Users/SangJoon_Lee/.ssh/config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod',"printf '%s' '"+b+"' | base64 -d | python3 -I -"],capture_output=True)
(ROOT/'io-recovery-transport.json').write_bytes((json.dumps({'rc':p.returncode,'stderr_bytes':len(p.stderr),'stderr_sha256':hashlib.sha256(p.stderr).hexdigest()})+'\n').encode());(ROOT/'io-recovery.json').write_bytes(p.stdout)
if p.returncode or p.stderr:raise SystemExit('IO_ACCOUNT_READ_UNCONFIRMED')
print(p.stdout.decode())
