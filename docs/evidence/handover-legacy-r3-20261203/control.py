"""Transfer the reviewed r8 package and launch the pin-only finisher once."""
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
SSH = ['C:/Windows/System32/OpenSSH/ssh.exe','-F','C:/Users/SangJoon_Lee/.ssh/config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod']

def call(code, data=None):
    p = subprocess.run(SSH + ['python3 -c ' + shlex.quote(code)], input=data, capture_output=True, timeout=90)
    if p.returncode or p.stderr:
        raise SystemExit('REMOTE_UNCONFIRMED_NO_RETRY rc=%s stderr_bytes=%s' % (p.returncode,len(p.stderr)))
    return p.stdout

if sys.argv[1:] == ['launch']:
    tests = json.loads((ROOT/'pass1/tests.json').read_bytes())
    assert sum(x['count'] for x in tests) == 117 and all(x['exit']==0 for x in tests)
    src=ROOT/'monitor-r8a';raw=(src/'policy-manifest.json').read_bytes()
    assert hashlib.sha256(raw).hexdigest()=='2aa3670ecace8ec22a190ea9edd4eab7c38dbc402c7fb1b1182d27f03f7b550e'
    files={'monitor-r8a/policy-manifest.json':raw}
    for name,digest in json.loads(raw)['sources'].items():
        data=(src/name).read_bytes();assert hashlib.sha256(data).hexdigest()==digest
        files['monitor-r8a/'+name]=data
    for name in ['finish_worker.py','approve_and_run.py']:
        data=(ROOT/name).read_bytes()
        assert data==subprocess.check_output(['git','show','HEAD:'+(ROOT/name).relative_to(REPO).as_posix()],cwd=REPO)
        files[name]=data
    files['transfer-contract.json']=json.dumps({n:hashlib.sha256(d).hexdigest() for n,d in files.items()}).encode()
    stream=io.BytesIO()
    with tarfile.open(fileobj=stream,mode='w') as t:
        for name,data in files.items():
            item=tarfile.TarInfo(name);item.mode=0o600;item.size=len(data);t.addfile(item,io.BytesIO(data))
    remote='''import hashlib,io,json,os,pathlib,subprocess,sys,tarfile
os.umask(0o077);r=pathlib.Path.home()/'work-batches/execguard-compat-20261203-r1';r.mkdir(mode=0o700)
with tarfile.open(fileobj=io.BytesIO(sys.stdin.buffer.read()),mode='r:') as t:
 for item in t.getmembers():
  p=pathlib.PurePosixPath(item.name)
  if p.is_absolute() or '..' in p.parts or not item.isfile():raise RuntimeError('UNSAFE_ARCHIVE')
  dest=r.joinpath(*p.parts);dest.parent.mkdir(parents=True,exist_ok=True)
  with dest.open('xb') as f:f.write(t.extractfile(item).read())
c=json.loads((r/'transfer-contract.json').read_bytes())
if any(hashlib.sha256((r/n).read_bytes()).hexdigest()!=h for n,h in c.items()):raise RuntimeError('TRANSFER_CHANGED')
with (r/'worker.log').open('xb') as log:p=subprocess.Popen([sys.executable,'-I','-B','-u',str(r/'finish_worker.py')],stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True,cwd=r)
with (r/'launch.json').open('x') as f:json.dump({'pid':p.pid,'files_verified':len(c),'worker_sha256':c['finish_worker.py']},f)
print(json.dumps({'job':str(r),'pid':p.pid,'files_verified':len(c)}))
'''
    data=call(remote,stream.getvalue());(ROOT/'launch.json').write_bytes(data);print(data.decode())
elif sys.argv[1:] == ['status']:
    remote='''import json,pathlib
r=pathlib.Path.home()/'work-batches/execguard-compat-20261203-r1'
names=['launch.json','legacy-precheck.json','before.json','restart-intent.json','handover-prepared.json','handover-preview.json','final.json','error.json']
v={n:json.loads((r/n).read_bytes()) if (r/n).is_file() else None for n in names}
p=pathlib.Path('/proc/%s/cmdline'%v['launch.json']['pid']);v['alive_matching']=p.exists() and str(r/'finish_worker.py').encode() in p.read_bytes()
print(json.dumps(v))
'''
    data=call(remote);(ROOT/'status.json').write_bytes(data);print(data.decode())
else:
    raise SystemExit('USE launch OR status')
