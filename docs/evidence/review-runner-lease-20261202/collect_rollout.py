"""Collect only allowlisted public rollout/observer/monitor evidence. No env, token, jars or raw application logs."""
import datetime,hashlib,io,json,pathlib,shlex,subprocess,zipfile
ROOT=pathlib.Path(__file__).resolve().parent
remote='''import io,json,pathlib,hashlib,sys,zipfile
base=pathlib.Path.home()/'work-batches';buf=io.BytesIO();manifest={}
roll=['launch.json','worker.sha256','before.json','backend-build.log.exit.json','frontend-build.log.exit.json','stage-final.json','activation-intent.json','final.json','error.json','rollback.json','rollback-hold.json','acceptance.json','startup-error-review.json','validated-artifact.json','rollout_worker.py']
sources=['cont_runner.py','cont_monitor.py','pair_monitor.py','pair_ledger.py','safe_api.py','lease_api.py','lease_keeper.py','dyn_gate_check.py','gate-dynamic.sql','policy-manifest.json','run-config.json','staging.json','staging-diagnostic.json']
with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as z:
 for job,prefix,names in [('supervised-rollout-20261202-r1','rollout',roll),('pair94-cont-20261202-r1','monitor',sources)]:
  for name in names:
   p=base/job/name
   if p.is_file() and not p.is_symlink():
    b=p.read_bytes();n=prefix+'/'+name;manifest[n]=hashlib.sha256(b).hexdigest();z.writestr(n,b)
 for job in ['dec-day-20261202-r1','dec-supervised-observe-20261202-r1']:
  for p in sorted((base/job).glob('*')):
   if p.is_file() and not p.is_symlink() and (p.suffix=='.json' or p.name in ['observe.py','source.sha256']):
    b=p.read_bytes();n=job+'/'+p.name;manifest[n]=hashlib.sha256(b).hexdigest();z.writestr(n,b)
 z.writestr('SERVER_SHA256SUMS.json',json.dumps(manifest,indent=1))
sys.stdout.buffer.write(buf.getvalue())
'''
ssh=['C:/Windows/System32/OpenSSH/ssh.exe','-F','C:/Users/SangJoon_Lee/.ssh/config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod']
p=subprocess.run(ssh+['python3 -c '+shlex.quote(remote)],capture_output=True)
out=ROOT/('capture-'+datetime.datetime.now(datetime.timezone.utc).strftime('%H%M%S%fZ'));out.mkdir()
(out/'transport.json').write_text(json.dumps({'rc':p.returncode,'stderr_bytes':len(p.stderr),'stderr_sha256':hashlib.sha256(p.stderr).hexdigest()}))
if p.returncode or p.stderr:raise SystemExit('COLLECTION_UNCONFIRMED')
(out/'server.zip').write_bytes(p.stdout)
with zipfile.ZipFile(io.BytesIO(p.stdout)) as z:
    manifest=json.loads(z.read('SERVER_SHA256SUMS.json'))
    assert set(z.namelist())==set(manifest)|{'SERVER_SHA256SUMS.json'}
    for name,h in manifest.items():
        path=pathlib.PurePosixPath(name)
        assert not path.is_absolute() and '..' not in path.parts
        assert hashlib.sha256(z.read(name)).hexdigest()==h
    assert z.read('rollout/rollout_worker.py')==(ROOT/'rollout_worker.py').read_bytes()
    for name in ['cont_runner.py','cont_monitor.py','pair_monitor.py','pair_ledger.py','safe_api.py','lease_api.py','lease_keeper.py','dyn_gate_check.py','gate-dynamic.sql','policy-manifest.json']:
        assert z.read('monitor/'+name)==(ROOT/'monitor-r2'/name).read_bytes()
    z.extractall(out/'files')
(out/'verified.json').write_text(json.dumps({'files':len(manifest),'mismatches':0,'worker_and_monitor_match_local':True,'private_material_excluded':True}))
print(json.dumps({'path':str(out),'files':len(manifest),'mismatches':0}))
