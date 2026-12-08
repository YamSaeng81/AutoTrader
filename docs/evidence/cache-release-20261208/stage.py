"""Build-only server image from the verified LF jar; running containers stay pinned."""
import datetime,hashlib,io,json,pathlib,shlex,subprocess,sys,tarfile
R=pathlib.Path(__file__).resolve().parent;E=R.parent;repo=R.parents[2]
JOB='cache-isolation-stage-20261208-r1'
SSH=['C:/Windows/System32/OpenSSH/ssh.exe','-F','C:/Users/SangJoon_Lee/.ssh/config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod']
def call(code,payload=None,timeout=180):
    p=subprocess.run(SSH+['python3 -c '+shlex.quote(code)],input=payload,capture_output=True,timeout=timeout)
    stamp=datetime.datetime.now(datetime.timezone.utc).strftime('%H%M%S%f')
    (R/('stage-'+stamp+'.json')).write_bytes(p.stdout)
    (R/('stage-'+stamp+'-transport.json')).write_text(json.dumps(dict(rc=p.returncode,stderr_bytes=len(p.stderr),stderr_sha256=hashlib.sha256(p.stderr).hexdigest())))
    if p.returncode or p.stderr:raise RuntimeError('STAGE_UNCONFIRMED_NO_RETRY')
    return p.stdout
def main():
    if sys.argv[1:]==['status']:
        raw=call("import pathlib,json;r=pathlib.Path.home()/'work-batches'/"+repr(JOB)+";print(json.dumps({n:json.loads((r/n).read_bytes()) if (r/n).is_file() else None for n in ['launch.json','before.json','build-exit.json','final.json','error.json']}))")
        (R/'stage-status.json').write_bytes(raw);print(raw.decode());return
    assert sys.argv[1:]==['launch'] and not (R/'stage-launch.json').exists()
    result=json.loads((E/'cache-isolation-fix-20261208/validation-result.json').read_text())
    assert result['status']=='COMPOSITE_VALIDATION_COMPLETE_NOT_DEPLOYED' and result['effective_counts']['failures']==result['effective_counts']['errors']==0
    v=json.loads((E/'cache-isolation-fix-20261208/fixture-state.json').read_text());jar=pathlib.Path(v['jar']).read_bytes()
    assert hashlib.sha256(jar).hexdigest()==v['jar_sha256']==result['jar']['jar_sha256']
    path=E/'evaluation-deploy-20261207/stage_worker.py';raw=subprocess.check_output(['git','show','HEAD:'+path.relative_to(repo).as_posix()],cwd=repo)
    worker=raw.decode();replacements={
      'sha256:f6ef5ba9e1c923eb35b0ff356b040d440566ab01fa70fd32d2e5f07601674194':'sha256:60c5da7d71441998150d943d1db89b3806bdf9593fd7000292d1487c9ec24c52',
      '2026-12-04T05:16:51.421692006Z':'2026-12-07T06:34:07.824558018Z',
      'b12eb42d6adc8ea78f4dbd9c242e8f891b9a1d2167e1511d1c752318b6962107':v['jar_sha256'],
      'autotrader-backend:eval-ledger-base-bf2514f5a':'autotrader-backend:cache-base-581994e6',
      'autotrader-backend:eval-ledger-9c056d60-r1':'autotrader-backend:cache-isolation-d7e582c9-r1',
      '9c056d605e6cb01f46581ea514c28e155880dbb9':v['source']}
    for old,new in replacements.items():assert worker.count(old)==1;worker=worker.replace(old,new)
    compile(worker,'stage_worker.py','exec');(R/'stage_worker.py').write_text(worker,encoding='utf-8',newline='\n')
    files={'stage_worker.py':worker.encode(),'candidate.jar':jar}
    hashes={n:hashlib.sha256(b).hexdigest() for n,b in files.items()};files['transfer-contract.json']=json.dumps(hashes,sort_keys=True).encode()
    payload=io.BytesIO()
    with tarfile.open(fileobj=payload,mode='w') as t:
        for name,data in files.items():
            item=tarfile.TarInfo(name);item.mode=0o600;item.size=len(data);t.addfile(item,io.BytesIO(data))
    code='''import hashlib,io,json,os,pathlib,subprocess,sys,tarfile
os.umask(0o077);r=pathlib.Path.home()/'work-batches'/JOB;r.mkdir(mode=0o700)
with tarfile.open(fileobj=io.BytesIO(sys.stdin.buffer.read()),mode='r:') as t:
 items=t.getmembers()
 if len(items)!=3 or {i.name for i in items}!={'stage_worker.py','candidate.jar','transfer-contract.json'} or any(not i.isfile() for i in items):raise RuntimeError('TRANSFER_SCOPE_CHANGED')
 for item in items:
  with (r/item.name).open('xb') as f:f.write(t.extractfile(item).read())
c=json.loads((r/'transfer-contract.json').read_bytes())
if set(c)!={'stage_worker.py','candidate.jar'} or any(hashlib.sha256((r/n).read_bytes()).hexdigest()!=h for n,h in c.items()):raise RuntimeError('TRANSFER_HASH_CHANGED')
with (r/'worker.log').open('xb') as log:p=subprocess.Popen([sys.executable,'-I','-B','-u',str(r/'stage_worker.py')],stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True,cwd=r)
v={'pid':p.pid,'job':str(r),'contract':c,'activation':False}
with (r/'launch.json').open('x') as f:json.dump(v,f)
print(json.dumps(v))
'''.replace('JOB',repr(JOB))
    raw=call(code,payload.getvalue(),240);(R/'stage-launch.json').write_bytes(raw);print(raw.decode())
if __name__=='__main__':main()
