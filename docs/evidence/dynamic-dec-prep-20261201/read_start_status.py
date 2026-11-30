"""Read existing single-start and follow-up jobs. No control requests."""
import datetime as dt, hashlib, json, pathlib, shlex, subprocess
ROOT=pathlib.Path(__file__).resolve().parent
code="""import pathlib,json,datetime,os
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'jobs':{}}
for name in ['f2-once-20261201-r2','sid203-first-followup-20261201']:
 p=pathlib.Path.home()/'work-batches'/name
 v={}
 for f in ['state.json','final.json','error.json','cron-confirmed.json','cron-switch-exit.json','first-F3-exit.json']:
  if (p/f).is_file():v[f]=json.loads((p/f).read_text())
 out['jobs'][name]=v
print(json.dumps(out,ensure_ascii=True))
"""
p=subprocess.run([r'C:/Windows/System32/OpenSSH/ssh.exe','-F',r'C:/Users/SangJoon_Lee/.ssh/config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod','python3 -c '+shlex.quote(code)],capture_output=True)
stamp=dt.datetime.now(dt.timezone.utc).strftime('%H%M%S%f')
(ROOT/('start-status-'+stamp+'.json')).write_bytes(p.stdout)
(ROOT/('start-status-'+stamp+'-transport.json')).write_bytes(json.dumps({'rc':p.returncode,'stderr_bytes':len(p.stderr),'stderr_sha256':hashlib.sha256(p.stderr).hexdigest()}).encode())
if p.returncode or p.stderr:raise SystemExit('READ_FAILED_NO_RETRY')
print(p.stdout.decode())
