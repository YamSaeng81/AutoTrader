"""Confirm the unrelated APENFT holding cannot be selected from current KRW markets."""
import base64,hashlib,json,pathlib,subprocess
r=pathlib.Path(__file__).parent
code=r'''import datetime,json,urllib.request
with urllib.request.urlopen('https://api.upbit.com/v1/market/all?isDetails=false',timeout=15) as response:
 if response.status!=200:raise SystemExit('MARKET_LIST_FAILED')
 markets=json.loads(response.read())
if not isinstance(markets,list) or not all(isinstance(x,dict) and isinstance(x.get('market'),str) for x in markets):raise SystemExit('MARKET_LIST_SHAPE')
present=any(x['market']=='KRW-APENFT' for x in markets)
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'krw_apenft_listed':present,'safe_to_keep_existing_exclusions':not present,'public_market_metadata_only':True}))
'''
if (r/'excluded-holding-market.json').exists():raise SystemExit('EXISTING_PROOF')
b=base64.b64encode(code.encode()).decode()
p=subprocess.run([r'C:\Windows\System32\OpenSSH\ssh.exe','-F',r'C:\Users\SangJoon_Lee\.ssh\config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-T','cat-prod',"printf '%s' '"+b+"' | base64 -d | python3 -I -"],capture_output=True)
(r/'excluded-holding-transport.json').write_text(json.dumps({'rc':p.returncode,'stderr_bytes':len(p.stderr),'stderr_sha256':hashlib.sha256(p.stderr).hexdigest()})+'\n')
if p.returncode or p.stderr:raise SystemExit('MARKET_READ_FAILED')
(r/'excluded-holding-market.json').write_bytes(p.stdout);print(p.stdout.decode())
