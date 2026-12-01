import datetime,hashlib,json,pathlib,shlex,subprocess
ROOT=pathlib.Path(__file__).resolve().parent
code="""import json,pathlib,subprocess,datetime
r=pathlib.Path.home()/'work-batches/deleteguard-rollout-20261201-r1'
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat()}
for n in ['launch.json','before.json','backend-build.log.exit.json','frontend-build.log.exit.json','stage-final.json','activation-intent.json','final.json','error.json','rollback.json','rollback-hold.json']:
 p=r/n
 if p.is_file():out[n]=json.loads(p.read_text())
for n in ['backend-build.log','frontend-build.log']:
 p=r/n
 if p.is_file():out[n]={'bytes':p.stat().st_size,'tail':p.read_text(errors='replace').splitlines()[-8:]}
pid=out.get('launch.json',{}).get('pid');p=pathlib.Path('/proc/%s/cmdline'%pid)
out['worker_alive']=p.exists() and str(r).encode() in p.read_bytes()
print(json.dumps(out))
"""
SSH=[r'C:/Windows/System32/OpenSSH/ssh.exe','-F',r'C:/Users/SangJoon_Lee/.ssh/config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod']
p=subprocess.run(SSH+['python3 -c '+shlex.quote(code)],capture_output=True)
stamp=datetime.datetime.now(datetime.timezone.utc).strftime('%H%M%S%f')
(ROOT/('status-'+stamp+'.json')).write_bytes(p.stdout)
(ROOT/('status-'+stamp+'-transport.json')).write_text(json.dumps(dict(rc=p.returncode,stderr_bytes=len(p.stderr),stderr_sha256=hashlib.sha256(p.stderr).hexdigest())))
if p.returncode or p.stderr:raise SystemExit('STATUS_UNCONFIRMED')
print(p.stdout.decode())
