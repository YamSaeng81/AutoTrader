"""Install and start this finite read-only evidence job once in its own server directory."""
import base64
import hashlib
import json
import pathlib
import subprocess

ROOT = pathlib.Path(__file__).parent
source = (ROOT/'observe.py').read_bytes()
digest = hashlib.sha256(source).hexdigest()
payload = base64.b64encode(source).decode()
remote = '''import base64,hashlib,json,os,pathlib,subprocess,sys,time
os.umask(0o077)
r=pathlib.Path.home()/'work-batches/dec-observe-20261130-r1'
if r.exists():raise SystemExit('JOB_DIRECTORY_EXISTS_NO_RETRY')
b=base64.b64decode(%r)
if hashlib.sha256(b).hexdigest()!=%r:raise SystemExit('SOURCE_HASH_REJECTED')
r.mkdir(mode=0o700)
(r/'observe.py').write_bytes(b)
(r/'source.sha256').write_text(%r+'\\n')
with (r/'collector.log').open('xb') as log:
 p=subprocess.Popen([sys.executable,'-I','-B','-u',str(r/'observe.py')],stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True,cwd=str(r))
(r/'launch.json').write_text(json.dumps({'pid':p.pid,'source_sha256':%r,'read_only':True}))
time.sleep(2)
alive=p.poll() is None
state=json.loads((r/'state.json').read_text()) if (r/'state.json').exists() else None
initial=json.loads((r/'initial.json').read_text()) if (r/'initial.json').exists() else None
print(json.dumps({'pid':p.pid,'alive':alive,'state':state,'initial':initial,'source_sha256':%r,'job':'dec-observe-20261130-r1'}))
if not alive or not state or not initial:raise SystemExit(3)
''' % (payload,digest,digest,digest,digest)
b=base64.b64encode(remote.encode()).decode()
p=subprocess.run([r'C:\Windows\System32\OpenSSH\ssh.exe','-F',r'C:\Users\SangJoon_Lee\.ssh\config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod',"printf '%s' '"+b+"' | base64 -d | python3 -I -"],capture_output=True)
(ROOT/'launch-transport.json').write_text(json.dumps({'rc':p.returncode,'stderr_bytes':len(p.stderr),'stderr_sha256':hashlib.sha256(p.stderr).hexdigest()})+'\n')
if p.stdout:(ROOT/'launch-result.json').write_bytes(p.stdout)
if p.returncode or p.stderr:raise SystemExit('LAUNCH_NOT_CONFIRMED_NO_RETRY')
print(p.stdout.decode())
