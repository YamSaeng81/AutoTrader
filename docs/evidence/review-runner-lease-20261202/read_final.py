"""Read current supervised deployment/observer and staged monitor; never launch or control."""
import pathlib,subprocess,shlex,json,hashlib,datetime
ROOT=pathlib.Path(__file__).resolve().parent
remote='''import pathlib,sys,json,hashlib
r=pathlib.Path.home()/'work-batches/dec-supervised-observe-20261202-r1';sys.path.insert(0,str(r));import observe
v={'current':observe.snapshot(),'lease':observe.w.get('trading/supervision-lease')}
for n in ['launch.json','state.json','final.json','error.json','report-capture.json']:
 p=r/n;v[n]=json.loads(p.read_text()) if p.is_file() else None
pid=v['launch.json']['pid'];p=pathlib.Path('/proc/%s/cmdline'%pid);v['process_matches']=p.exists() and str(r).encode() in p.read_bytes()
s=pathlib.Path.home()/'work-batches/pair94-cont-20261202-r1'
v['monitor_staging']=json.loads((s/'staging.json').read_text())
v['monitor_run_once_exists']=(s/'run-once').exists();v['monitor_pid_exists']=(s/'pid.txt').exists()
print(json.dumps(v))
'''
ssh=['C:/Windows/System32/OpenSSH/ssh.exe','-F','C:/Users/SangJoon_Lee/.ssh/config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod']
p=subprocess.run(ssh+['python3 -c '+shlex.quote(remote)],capture_output=True)
stamp=datetime.datetime.now(datetime.timezone.utc).strftime('%H%M%S%fZ')
(ROOT/('final-read-'+stamp+'.json')).write_bytes(p.stdout)
(ROOT/('final-read-'+stamp+'-transport.json')).write_text(json.dumps({'rc':p.returncode,'stderr_bytes':len(p.stderr),'stderr_sha256':hashlib.sha256(p.stderr).hexdigest()}))
if p.returncode or p.stderr:raise SystemExit('FINAL_READ_UNCONFIRMED')
print(p.stdout.decode())
