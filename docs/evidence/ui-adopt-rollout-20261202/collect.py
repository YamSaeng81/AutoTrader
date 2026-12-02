"""Collect public maintenance/observer records; never export environment, credentials, or backend raw logs."""
import datetime,hashlib,json,pathlib,sys,base64
ROOT=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT));import control
remote='''import pathlib,json,base64,hashlib
h=pathlib.Path.home()/'work-batches';items={}
allow={'ui-adopt-rollout-20261202-r1':['ui_worker.py','contract.json','source.sha256','launch.json','before.json','build-exit.json','frontend-build.log','stage-final.json','activation-intent.json','final.json','error.json','rollback.json','rollback-hold.json','acceptance.json'],
 'dec-ui-adopt-observe-20261202-r1':['observe.py','source.sha256','launch.json','sample-0001.json','state.json','final.json','error.json','predecessor-stop.json','report-capture.json','report-error.json'],
 'pair94-cont-20261202-r2':['cont_runner.py','cont_monitor.py','pair_monitor.py','pair_ledger.py','safe_api.py','lease_api.py','lease_keeper.py','dyn_gate_check.py','gate-dynamic.sql','policy-manifest.json','run-config.json','adopt-registration.json','adopt-evidence/current.json','staging.json','staging-failed.json']}
for folder,names in allow.items():
 for name in names:
  p=h/folder/name
  if p.is_file():
   if p.is_symlink():raise SystemExit('SYMLINK_REJECTED')
   b=p.read_bytes();items[folder+'/'+name]={'sha256':hashlib.sha256(b).hexdigest(),'data':base64.b64encode(b).decode()}
print(json.dumps(items))
'''
if __name__=='__main__':
    raw=control.call(remote,label='capture');items=json.loads(raw)
    out=ROOT/('capture-'+datetime.datetime.now(datetime.timezone.utc).strftime('%H%M%S%fZ'));out.mkdir()
    for name,v in items.items():
        p=pathlib.PurePosixPath(name)
        if p.is_absolute() or '..' in p.parts:raise SystemExit('PATH_REJECTED')
        b=base64.b64decode(v['data'])
        if hashlib.sha256(b).hexdigest()!=v['sha256']:raise SystemExit('HASH_MISMATCH')
        target=out/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(b)
    (out/'hashes.json').write_text(json.dumps({n:v['sha256'] for n,v in items.items()},indent=2)+'\n')
    print('Collected and verified',len(items),'files in',out)
