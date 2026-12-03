"""Pinned one-shot deployment launcher/status; actual lease grant is excluded."""
import hashlib
import json
import pathlib
import shlex
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent
REPO = ROOT.parents[2]
SSH = ['C:/Windows/System32/OpenSSH/ssh.exe', '-F', 'C:/Users/SangJoon_Lee/.ssh/config', '-o', 'BatchMode=yes',
       '-o', 'StrictHostKeyChecking=yes', '-o', 'ConnectTimeout=10', '-o', 'ConnectionAttempts=1', '-T', 'cat-prod']

def call(code, payload=None):
    p = subprocess.run(SSH + ['python3 -c ' + shlex.quote(code)], input=payload, capture_output=True, timeout=90)
    if p.returncode or p.stderr:
        raise SystemExit('TRANSPORT_UNCONFIRMED_NO_RETRY rc=%s stderr_bytes=%s' % (p.returncode, len(p.stderr)))
    return p.stdout

if sys.argv[1:] == ['launch']:
    data = (ROOT / 'activate_worker.py').read_bytes()
    if data != subprocess.check_output(['git', 'show', 'HEAD:' + (ROOT / 'activate_worker.py').relative_to(REPO).as_posix()], cwd=REPO):
        raise SystemExit('WORKER_NOT_COMMITTED')
    digest = hashlib.sha256(data).hexdigest()
    code = '''import hashlib,json,os,pathlib,subprocess,sys
os.umask(0o077)
r=pathlib.Path.home()/'work-batches'/'execguard-activate-20261203-r2'
r.mkdir(mode=0o700)
data=sys.stdin.buffer.read()
if hashlib.sha256(data).hexdigest()!=EXPECTED:raise RuntimeError('TRANSFER_MISMATCH')
with (r/'activate_worker.py').open('xb') as f:f.write(data)
with (r/'worker.log').open('xb') as log:
 p=subprocess.Popen([sys.executable,'-I','-B','-u',str(r/'activate_worker.py')],stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True,cwd=r)
with (r/'launch.json').open('x') as f:json.dump({'pid':p.pid,'worker_sha256':EXPECTED},f)
print(json.dumps({'job':str(r),'pid':p.pid,'worker_sha256':EXPECTED}))
'''.replace('EXPECTED', repr(digest))
    raw = call(code, data)
    (ROOT / 'launch.json').write_bytes(raw)
    print(raw.decode())
elif sys.argv[1:] == ['status']:
    code = '''import json,pathlib
r=pathlib.Path.home()/'work-batches'/'execguard-activate-20261203-r2'
names=['launch.json','before.json','activation-intent.json','restart-intent.json','handover-prepared.json','final.json','error.json']
v={n:json.loads((r/n).read_bytes()) if (r/n).is_file() else None for n in names}
p=pathlib.Path('/proc/%s/cmdline'%v['launch.json']['pid'])
v['alive_matching']=p.exists() and str(r/'activate_worker.py').encode() in p.read_bytes()
print(json.dumps(v))
'''
    raw = call(code)
    (ROOT / 'status.json').write_bytes(raw)
    print(raw.decode())
else:
    raise SystemExit('USE launch OR status')
