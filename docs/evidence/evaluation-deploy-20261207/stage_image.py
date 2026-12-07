"""Stage the validated backend image, without activation or lease/session control."""
import datetime, hashlib, io, json, pathlib, shlex, subprocess, sys, tarfile
R=pathlib.Path(__file__).resolve().parent
E=R.parent
PIN='9c056d605e6cb01f46581ea514c28e155880dbb9'
JOB='eval-ledger-stage-20261207-r1'
SSH=['C:/Windows/System32/OpenSSH/ssh.exe','-F','C:/Users/SangJoon_Lee/.ssh/config',
     '-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10',
     '-o','ConnectionAttempts=1','-T','cat-prod']
def call(code,payload=None,timeout=90):
    p=subprocess.run(SSH+['python3 -c '+shlex.quote(code)],input=payload,capture_output=True,timeout=timeout)
    if p.returncode or p.stderr:
        (R/'stage-transport-error.json').write_text(json.dumps(dict(rc=p.returncode,stderr_bytes=len(p.stderr)))+'\n')
        raise RuntimeError('STAGE_TRANSPORT_UNCONFIRMED_NO_RETRY')
    return p.stdout
def main():
    if sys.argv[1:]==['status']:
        code="""import json,pathlib
r=pathlib.Path.home()/'work-batches'/JOB
v={n:json.loads((r/n).read_bytes()) if (r/n).is_file() else None for n in ('launch.json','before.json','build-exit.json','final.json','error.json')}
print(json.dumps(v))
""".replace('JOB',repr(JOB))
        raw=call(code);stamp=datetime.datetime.now(datetime.timezone.utc).strftime('%H%M%S')
        (R/('stage-status-'+stamp+'.json')).write_bytes(raw)
        print(raw.decode());return
    assert sys.argv[1:]==['launch']
    assert not (R/'stage-launch.json').exists(), 'ALREADY_LAUNCHED'
    receipt=json.loads((E/'protection-alarm-final-20261207/recovery-r1/lf-jar-result.json').read_bytes())
    state=json.loads((E/'protection-alarm-final-20261207/recovery-r1/state.json').read_bytes())
    assert state['status']=='BUILD_VALIDATED_DEPLOYMENT_PREFLIGHT_PENDING'
    assert receipt['source']==state['source']==PIN and receipt['rc']==0 and receipt['JARN']==947
    diff=json.loads((E/'protection-alarm-final-20261207/recovery-r1/jar-comparison.json').read_bytes())
    assert not diff['unexpected'] and not diff['deleted']
    jar=pathlib.Path(receipt['jar']).read_bytes()
    assert hashlib.sha256(jar).hexdigest()==receipt['jar_sha256']==state['jar_sha256']
    original=E/'execguard-stage-20261203/stage_worker.py'
    worker=original.read_text(encoding='utf-8')
    committed=subprocess.check_output(['git','show','HEAD:'+original.relative_to(E.parents[1]).as_posix()],cwd=E.parents[1])
    assert worker.replace('\r\n','\n').encode()==committed.replace(b'\r\n',b'\n')
    replacements={
        'sha256:f4ab5abff9d16221c1f42e66398482b6284818009734eaa6e94d0f7e6d7dfef2':'sha256:f6ef5ba9e1c923eb35b0ff356b040d440566ab01fa70fd32d2e5f07601674194',
        '2026-12-02T07:32:11.200007691Z':'2026-12-04T05:16:51.421692006Z',
        'a8214eb10cc899345a2868c458161fb9b46add08a7e399e30b2c950d719c30d5':receipt['jar_sha256'],
        'autotrader-backend:execguard-base-43e13c76':'autotrader-backend:eval-ledger-base-bf2514f5a',
        'autotrader-backend:execguard-b2da889c-r1':'autotrader-backend:eval-ledger-9c056d60-r1',
        'b2da889cdabef3cc068e87b8db08f6eb3745f2dd':PIN}
    for old,new in replacements.items():
        assert worker.count(old)==1, old
        worker=worker.replace(old,new)
    compile(worker,'stage_worker.py','exec')
    (R/'stage_worker.py').write_text(worker,encoding='utf-8',newline='\n')
    files={'stage_worker.py':worker.encode(),'candidate.jar':jar}
    contract={n:hashlib.sha256(d).hexdigest() for n,d in files.items()}
    files['transfer-contract.json']=json.dumps(contract,sort_keys=True).encode()
    payload=io.BytesIO()
    with tarfile.open(fileobj=payload,mode='w') as t:
        for name,data in files.items():
            item=tarfile.TarInfo(name);item.mode=0o600;item.size=len(data);t.addfile(item,io.BytesIO(data))
    code="""import hashlib,io,json,os,pathlib,subprocess,sys,tarfile
os.umask(0o077);r=pathlib.Path.home()/'work-batches'/JOB;r.mkdir(mode=0o700)
with tarfile.open(fileobj=io.BytesIO(sys.stdin.buffer.read()),mode='r:') as t:
 items=t.getmembers()
 if {i.name for i in items}!={'stage_worker.py','candidate.jar','transfer-contract.json'} or len(items)!=3:raise RuntimeError('ARCHIVE_NAMES_INVALID')
 for item in items:
  if not item.isfile():raise RuntimeError('ARCHIVE_TYPE_INVALID')
  with (r/item.name).open('xb') as f:f.write(t.extractfile(item).read())
c=json.loads((r/'transfer-contract.json').read_bytes())
if any(hashlib.sha256((r/n).read_bytes()).hexdigest()!=h for n,h in c.items()):raise RuntimeError('TRANSFER_CHANGED')
with (r/'worker.log').open('xb') as log:
 p=subprocess.Popen([sys.executable,'-I','-B','-u',str(r/'stage_worker.py')],stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True,cwd=r)
v={'pid':p.pid,'job':str(r),'contract':c,'activation':False}
with (r/'launch.json').open('x') as f:json.dump(v,f)
print(json.dumps(v))
""".replace('JOB',repr(JOB))
    raw=call(code,payload.getvalue(),240)
    (R/'stage-launch.json').write_bytes(raw)
    print(raw.decode())
if __name__=='__main__':main()
