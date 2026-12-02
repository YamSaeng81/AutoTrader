"""Read the existing morning observer and take one current snapshot; never launch/control."""
import datetime,hashlib,json,pathlib,shlex,subprocess
r=pathlib.Path(__file__).resolve().parent
remote='''import json,pathlib,sys
r=pathlib.Path.home()/'work-batches/dec-morning-20261202-r1'
sys.path.insert(0,str(r));import observe
out={'job':str(r),'current':observe.snapshot()}
for name in ('launch.json','state.json','final.json','report-capture.json'):
 p=r/name
 out[name]=json.loads(p.read_text()) if p.is_file() else None
pid=out['launch.json']['pid'];p=pathlib.Path('/proc/%s/cmdline'%pid)
out['process_matches']=p.exists() and str(r).encode() in p.read_bytes()
print(json.dumps(out,default=str))
'''
ssh=[r'C:/Windows/System32/OpenSSH/ssh.exe','-F',r'C:/Users/SangJoon_Lee/.ssh/config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod']
p=subprocess.run(ssh+['python3 -c '+shlex.quote(remote)],capture_output=True)
stamp=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
out=r/('morning-'+stamp+'.json');out.write_bytes(p.stdout)
(r/('morning-'+stamp+'-transport.json')).write_text(json.dumps(dict(rc=p.returncode,stderr_bytes=len(p.stderr),stderr_sha256=hashlib.sha256(p.stderr).hexdigest())))
if p.returncode or p.stderr:raise SystemExit('READ_UNCONFIRMED')
v=json.loads(p.stdout)
print(json.dumps(v,ensure_ascii=True))
