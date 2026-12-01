"""Read-only production preflight using reviewed modules loaded in memory."""
import pathlib,subprocess,json,shlex,hashlib
ROOT=pathlib.Path(__file__).resolve().parent
R=ROOT/'execution'
files={n:(R/n).read_text(encoding='utf8') for n in ['pair_ledger.py','safe_api.py','pair_monitor.py','pair_runner.py']}
code="""import sys,json,types,pathlib,datetime
p=json.load(sys.stdin)
for name in ['pair_ledger.py','safe_api.py','pair_monitor.py','pair_runner.py']:
 mod=types.ModuleType(name[:-3]);mod.__file__=str(pathlib.Path.home()/'work-batches/pair94-review-in-memory'/name);sys.modules[name[:-3]]=mod;exec(compile(p[name],mod.__file__,'exec'),mod.__dict__)
import pair_monitor as m,pair_runner as rn,pair_ledger as pl
m.check_pins();s=m.read(datetime.datetime.now(datetime.timezone.utc).isoformat());ok,h=rn.history();pr,u=pl.check_cap_view(m.read_cap());c=m.api('GET','/api/v1/settings/upbit/order-chance?market=KRW-BTC')
assert ok and s['live203']['status']=='RUNNING' and m.quiescent(s) and s['target']['status']=='STOPPED' and s['target']['contract_ok'] is True
assert not any(s[k] for k in ['foreign_active','foreign_open_positions','foreign_cleanup','foreign_buys'])
assert pr is None and u['remaining']>=pl.D('25563.75')
v={'at':m.utc(),'pins':'MATCH','history':h,'target':{'status':s['target']['status'],'contract_ok':s['target']['contract_ok'],'orders':len(s['target']['orders']),'open_positions':s['target']['open_positions']},'live203':{'status':s['live203']['status'],'orders':len(s['live203']['orders']),'available':s['live203']['available_krw']},'foreign':{k:s[k] for k in ['foreign_active','foreign_open_positions','foreign_cleanup','foreign_buys']},'cap':u,'krw':c['bid_account'],'fee':c['bid_fee'],'market':c['market'],'writes':0}
print(json.dumps(v,default=str))
"""
ssh=[r'C:/Windows/System32/OpenSSH/ssh.exe','-F',r'C:/Users/SangJoon_Lee/.ssh/config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod']
p=subprocess.run(ssh+['python3 -c '+shlex.quote(code)],input=json.dumps(files).encode(),capture_output=True)
(ROOT/'prestart-read.json').write_bytes(p.stdout)
(ROOT/'prestart-transport.json').write_bytes(json.dumps({'rc':p.returncode,'stderr_bytes':len(p.stderr),'stderr_sha256':hashlib.sha256(p.stderr).hexdigest()}).encode())
if p.returncode or p.stderr:raise SystemExit('PRESTART_NOT_CONFIRMED_NO_START')
print(p.stdout.decode())
