"""Morning/result read only. Does not launch or resume any job."""
import datetime,hashlib,json,pathlib,shlex,subprocess
ROOT=pathlib.Path(__file__).resolve().parent
code="""import pathlib,json,datetime,sys
d=pathlib.Path.home()/'work-batches/deleteguard-rollout-20261201-r1';r=pathlib.Path.home()/'work-batches/dec-observe-20261201-r1'
def load(p):return json.loads(p.read_text()) if p.is_file() else None
state=load(r/'state.json');launch=load(r/'launch.json');pid=launch.get('pid') if launch else None;p=pathlib.Path('/proc/%s/cmdline'%pid)
out=dict(at=datetime.datetime.now(datetime.timezone.utc).isoformat(),deploy=load(d/'final.json'),deploy_error=load(d/'error.json'),state=state,final=load(r/'final.json'),error=load(r/'error.json'),report=load(r/'report-capture.json'),report_error=load(r/'report-error.json'),process_alive=p.exists() and str(r).encode() in p.read_bytes())
if state and state.get('samples'):out['last_sample']=load(r/('sample-%04d.json'%state['samples']));out['last_sample_error']=load(r/('sample-%04d-error.json'%state['samples']))
sys.path.insert(0,str(d));import worker as w
out['current_db']=w.state();out['current_cap']=w.get('trading/trial-cost-cap');out['backend']=w.info('autotrader-backend-1');out['frontend']=w.info('autotrader-frontend-1')
print(json.dumps(out))
"""
ssh=[r'C:/Windows/System32/OpenSSH/ssh.exe','-F',r'C:/Users/SangJoon_Lee/.ssh/config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod']
p=subprocess.run(ssh+['python3 -c '+shlex.quote(code)],capture_output=True)
stamp=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%d-%H%M%S%f')
(ROOT/('night-'+stamp+'.json')).write_bytes(p.stdout)
(ROOT/('night-'+stamp+'-transport.json')).write_text(json.dumps(dict(rc=p.returncode,stderr_bytes=len(p.stderr),stderr_sha256=hashlib.sha256(p.stderr).hexdigest())))
if p.returncode or p.stderr:raise SystemExit('NIGHT_READ_UNCONFIRMED')
print(p.stdout.decode())
