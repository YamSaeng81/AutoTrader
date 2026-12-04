"""Install once a finite read-only observer; never modifies the trading application."""
import ast,base64,hashlib,json,pathlib,subprocess,sys
R=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(R.parent/'ui-adopt-rollout-20261202'))
import control
control.ROOT=R
JOB='dec-weekend-observe-20261204-r1'
REMOTE=r'''import base64,datetime,hashlib,json,os,pathlib,subprocess,sys,time
c=json.load(sys.stdin);os.umask(0o077);h=pathlib.Path.home()/'work-batches';old=h/'dec-day-observe-20261204-r1'
if hashlib.sha256((old/'day_observer.py').read_bytes()).hexdigest()!=c['base_sha256']:raise SystemExit('BASE_OBSERVER_SOURCE_CHANGED')
launch=json.loads((old/'launch.json').read_bytes());pid=launch['pid']
if type(pid)is not int:raise SystemExit('PREVIOUS_PID_UNCONFIRMED')
cmd=(pathlib.Path('/proc')/str(pid)/'cmdline').read_bytes()
if str(old/'day_observer.py').encode() not in cmd:raise SystemExit('PREVIOUS_READER_NOT_RUNNING')
app=pathlib.Path.home()/'crypto_trader/AutoTrader'
if subprocess.check_output(['git','rev-parse','HEAD'],cwd=app).decode().strip()!=c['source_head']:raise SystemExit('SOURCE_CHANGED')
if time.time()>=c['start_utc_epoch']:raise SystemExit('LAUNCH_TOO_LATE')
r=h/c['job'];r.mkdir(mode=0o700);b=base64.b64decode(c['worker'])
if hashlib.sha256(b).hexdigest()!=c['worker_sha256']:raise SystemExit('WORKER_CHANGED')
with (r/'weekend_observer.py').open('xb') as f:f.write(b)
with (r/'source.sha256').open('x') as f:f.write(c['worker_sha256']+'\n')
with (r/'collector.log').open('xb') as log:p=subprocess.Popen([sys.executable,'-I','-B','-u',str(r/'weekend_observer.py')],stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True,cwd=r)
v={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'job':str(r),'pid':p.pid,'sha256':c['worker_sha256'],'read_only':True,'reboot_resume':False}
with (r/'launch.json').open('x') as f:json.dump(v,f)
time.sleep(3)
state=json.loads((r/'state.json').read_bytes()) if (r/'state.json').is_file() else None
error=json.loads((r/'error.json').read_bytes()) if (r/'error.json').is_file() else None
print(json.dumps(dict(v,alive=p.poll() is None,state=state,error=error)))
if p.poll() is not None or not state or error:raise SystemExit('WEEKEND_READER_LAUNCH_UNCONFIRMED')
'''

if __name__=='__main__':
    if sys.argv[1:]!=['launch']:raise SystemExit('EXPECTED_LAUNCH_ARGUMENT_NO_RETRY')
    worker=(R/'weekend_observer.py').read_bytes();ast.parse(worker)
    repo=R.parents[2]
    for p in [R/'weekend_observer.py',R/'launch_observer.py']:
        if subprocess.check_output(['git','show','HEAD:'+p.relative_to(repo).as_posix()],cwd=repo)!=p.read_bytes():
            raise SystemExit('SOURCE_NOT_COMMITTED')
    payload={'job':JOB,'worker':base64.b64encode(worker).decode(),'worker_sha256':hashlib.sha256(worker).hexdigest(),
             'base_sha256':'ee40cc4bca8355c9d93bd9e8dac1ff612aa3bdc69ea286ff6071e1f27acee7e2',
             'source_head':'bf2514f5a6cf79196c5ad65de667baf5ebd27497'}
    # Pin the timestamp from the worker, rather than trust a typed duplicate.
    import runpy
    payload['start_utc_epoch']=runpy.run_path(str(R/'weekend_observer.py'),run_name='launch_import')['START']
    raw=control.call(REMOTE,json.dumps(payload).encode(),label='weekend-launch')
    (R/'launch-result.json').write_bytes(raw)
    print(raw.decode())
