"""One-shot private artifact transfer and build-only launch; no activation or trading."""
import hashlib
import io
import json
import pathlib
import shlex
import subprocess
import sys
import tarfile

ROOT = pathlib.Path(__file__).resolve().parent
REPO = ROOT.parents[2]
JOB = 'execguard-stage-20261203-r1'
JAR = pathlib.Path('D:/tmp/execguard-final-lf-b2da889c/web-api/build/libs/web-api-0.1.0.jar')
SSH = ['C:/Windows/System32/OpenSSH/ssh.exe', '-F', 'C:/Users/SangJoon_Lee/.ssh/config', '-o', 'BatchMode=yes',
       '-o', 'StrictHostKeyChecking=yes', '-o', 'ConnectTimeout=10', '-o', 'ConnectionAttempts=1', '-T', 'cat-prod']

def call(code, payload=None, timeout=120):
    p = subprocess.run(SSH + ['python3 -c ' + shlex.quote(code)], input=payload, capture_output=True, timeout=timeout)
    if p.returncode or p.stderr:
        raise SystemExit('TRANSPORT_UNCONFIRMED_NO_AUTOMATIC_RETRY rc=%s stderr_bytes=%s' % (p.returncode, len(p.stderr)))
    return p.stdout

if sys.argv[1:] == ['launch']:
    worker = (ROOT / 'stage_worker.py').read_bytes()
    committed = subprocess.check_output(['git', 'show', 'HEAD:' + (ROOT / 'stage_worker.py').relative_to(REPO).as_posix()], cwd=REPO)
    if worker != committed:
        raise SystemExit('WORKER_NOT_COMMITTED')
    jar = JAR.read_bytes()
    if hashlib.sha256(jar).hexdigest() != 'a8214eb10cc899345a2868c458161fb9b46add08a7e399e30b2c950d719c30d5':
        raise SystemExit('LOCAL_JAR_CHANGED')
    mroot = ROOT.parent / 'handover-r7-20261203/monitor-r7'
    raw = (mroot / 'policy-manifest.json').read_bytes()
    if hashlib.sha256(raw).hexdigest() != '2b3d34d1d8af3a40f3a538b37f85618c2b1bd953b9241bf90c07a1d10dad21a1':
        raise SystemExit('MANIFEST_CHANGED')
    files = {'stage_worker.py': worker, 'candidate.jar': jar, 'monitor-r7/policy-manifest.json': raw}
    for name, digest in json.loads(raw)['sources'].items():
        data = (mroot / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise SystemExit('MONITOR_SOURCE_CHANGED')
        files['monitor-r7/' + name] = data
    contract = {'files': {n: hashlib.sha256(v).hexdigest() for n, v in files.items()}}
    files['transfer-contract.json'] = json.dumps(contract, sort_keys=True).encode()
    payload = io.BytesIO()
    with tarfile.open(fileobj=payload, mode='w') as t:
        for name, data in files.items():
            item = tarfile.TarInfo(name)
            item.size, item.mode = len(data), 0o600
            t.addfile(item, io.BytesIO(data))
    remote = '''import hashlib,io,json,os,pathlib,subprocess,sys,tarfile
os.umask(0o077)
r=pathlib.Path.home()/'work-batches'/'execguard-stage-20261203-r1'
r.mkdir(mode=0o700)
with tarfile.open(fileobj=io.BytesIO(sys.stdin.buffer.read()),mode='r:') as t:
 for item in t.getmembers():
  p=pathlib.PurePosixPath(item.name)
  if p.is_absolute() or '..' in p.parts or not item.isfile(): raise RuntimeError('UNSAFE_ARCHIVE')
  dest=r.joinpath(*p.parts);dest.parent.mkdir(parents=True,exist_ok=True)
  with dest.open('xb') as f:f.write(t.extractfile(item).read())
c=json.loads((r/'transfer-contract.json').read_bytes())
if any(hashlib.sha256((r/n).read_bytes()).hexdigest()!=h for n,h in c['files'].items()):raise RuntimeError('TRANSFER_MISMATCH')
with (r/'worker.log').open('xb') as log:
 p=subprocess.Popen([sys.executable,'-I','-B','-u',str(r/'stage_worker.py')],stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True,cwd=r)
with (r/'launch.json').open('x') as f:json.dump({'pid':p.pid,'files_verified':len(c['files']),'worker_sha256':c['files']['stage_worker.py']},f)
print(json.dumps({'job':str(r),'pid':p.pid,'files_verified':len(c['files']),'activation':False}))
'''
    data = call(remote, payload.getvalue(), timeout=240)
    (ROOT / 'launch.json').write_bytes(data)
    print(data.decode())
elif sys.argv[1:] == ['status']:
    remote = '''import json,pathlib
r=pathlib.Path.home()/'work-batches'/'execguard-stage-20261203-r1'
v={n:json.loads((r/n).read_bytes()) if (r/n).is_file() else None for n in ['launch.json','before.json','build-exit.json','final.json','error.json']}
p=pathlib.Path('/proc/%s/cmdline'%v['launch.json']['pid'])
v['alive_matching']=p.exists() and str(r/'stage_worker.py').encode() in p.read_bytes()
print(json.dumps(v))
'''
    data = call(remote)
    (ROOT / 'status.json').write_bytes(data)
    print(data.decode())
else:
    raise SystemExit('USE launch OR status')
