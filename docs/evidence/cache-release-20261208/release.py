"""Transfer a fixed maintenance worker, read receipts, or launch the accepted monitored restart once."""
import base64,hashlib,json,pathlib,runpy,subprocess,sys
R=pathlib.Path(__file__).resolve().parent;repo=R.parents[2]
c=runpy.run_path(str(R.parent/'ui-adopt-rollout-20261202/control.py'),run_name='cache_release_transport');c['call'].__globals__['ROOT']=R
JOB='cache-isolation-activate95-20261208-r1'
if sys.argv[1:]==['launch']:
    validation=json.loads((R.parent/'cache-isolation-fix-20261208/clean-full-state.json').read_bytes())
    if validation.get('status')!='CLEAN_FULL_PASSED_JAR_UNCHANGED':raise SystemExit('CLEAN_FULL_NOT_ACCEPTED')
    if (R/'activation-launch.json').exists():raise SystemExit('ALREADY_LAUNCHED')
    files={}
    source=['cont_runner.py','cont_monitor.py','pair_monitor.py','pair_ledger.py','safe_api.py','lease_api.py','lease_keeper.py','dyn_gate_check.py','gate-dynamic.sql','handover.py','transition.py','restart-proof.json']
    for rel in ['activate_worker.py','source-paths.json',*['monitor95-restart-r1/'+n for n in source]]:
        p=R/rel;raw=p.read_bytes()
        if raw!=subprocess.check_output(['git','show','HEAD:'+p.relative_to(repo).as_posix()],cwd=repo):raise SystemExit('EXECUTION_SOURCE_NOT_COMMITTED')
        dest=rel.replace('monitor95-restart-r1/','monitor95/');files[dest]=base64.b64encode(raw).decode()
    code='''import base64,hashlib,json,os,pathlib,subprocess,sys
p=json.load(sys.stdin);os.umask(0o077);r=pathlib.Path.home()/'work-batches'/JOB;r.mkdir(mode=0o700)
for n,b in p['files'].items():
 rel=pathlib.PurePosixPath(n)
 if rel.is_absolute() or '..' in rel.parts:raise RuntimeError('TRANSFER_PATH_REJECTED')
 raw=base64.b64decode(b)
 if hashlib.sha256(raw).hexdigest()!=p['hashes'][n]:raise RuntimeError('TRANSFER_CHANGED')
 target=r.joinpath(*rel.parts);target.parent.mkdir(exist_ok=True)
 with target.open('xb') as f:f.write(raw)
with (r/'worker.log').open('xb') as log:q=subprocess.Popen([sys.executable,'-I','-B','-u',str(r/'activate_worker.py')],stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True,cwd=r)
v={'pid':q.pid,'job':str(r),'files_verified':len(p['files']),'hashes':p['hashes']}
with (r/'launch.json').open('x') as f:json.dump(v,f)
print(json.dumps(v))
'''.replace('JOB',repr(JOB))
    hashes={n:hashlib.sha256(base64.b64decode(b)).hexdigest() for n,b in files.items()}
    raw=c['call'](code,json.dumps({'files':files,'hashes':hashes}).encode(),label='activation-launch');(R/'activation-launch.json').write_bytes(raw);print(raw.decode())
elif sys.argv[1:]==['status']:
    code="""import pathlib,json
r=pathlib.Path.home()/'work-batches'/JOB
print(json.dumps({n:json.loads((r/n).read_bytes()) if (r/n).is_file() else None for n in ['launch.json','before.json','stop-sent.json','stop-response.json','stopped-history-check.json','monitor-fixed.json','restart-intent.json','final.json','error.json']}))
""".replace('JOB',repr(JOB))
    raw=c['call'](code,label='activation-status');(R/'activation-status.json').write_bytes(raw);print(raw.decode())
elif sys.argv[1:]==['start']:
    if (R/'restart-launch.json').exists():raise SystemExit('START_ALREADY_ATTEMPTED')
    code='''import hashlib,json,pathlib,subprocess,sys
h=pathlib.Path.home()/'work-batches';r=h/JOB
v=json.loads((r/'final.json').read_bytes())
if v.get('status')!='CACHE_RELEASE_ACCEPTED_95_RESTART_READY':raise RuntimeError('RELEASE_NOT_READY')
n=pathlib.Path(v['batch']);sys.path.insert(0,str(n));import cont_runner as cr
cfg=json.loads((n/'run-config.json').read_bytes());cr.validate_run_config(cfg);cr.check_manifest(n,cfg)
if not cr.cm.pins_ok(cfg) or not cr.check_start_history(h/cfg['predecessor'],cr.PREV_BLOCK_DIR)[0]:raise RuntimeError('RESTART_PRECHECK_CHANGED')
if (n/'run-once').exists():raise RuntimeError('RESTART_ALREADY_ATTEMPTED')
with (n/'operator-approved-restart.json').open('x') as f:json.dump({'basis':'User authorized necessary deployment/restart/real-money operations under cumulative 50000 KRW cap. Same empty #95, no new capital or session, old records preserved.','source':v['source'],'at':__import__('datetime').datetime.now(__import__('datetime').timezone.utc).isoformat()},f)
with (n/'detached-runner.log').open('xb') as log:q=subprocess.Popen([sys.executable,'-I','-B','-u',str(n/'cont_runner.py')],stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True,cwd=n)
out={'pid':q.pid,'batch':str(n),'source':v['source'],'review_pin':v['review_pin'],'automatic_retry':False}
with (n/'detached-launch.json').open('x') as f:json.dump(out,f)
print(json.dumps(out))
'''.replace('JOB',repr(JOB))
    raw=c['call'](code,label='restart-launch');(R/'restart-launch.json').write_bytes(raw);print(raw.decode())
else:raise SystemExit('USE launch/status/start')
