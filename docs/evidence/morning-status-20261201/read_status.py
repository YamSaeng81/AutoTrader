"""Recover existing overnight evidence and one current read-only snapshot."""
import base64,datetime,hashlib,json,pathlib,subprocess
ROOT=pathlib.Path(__file__).resolve().parent
remote=r'''import pathlib,json,hashlib,base64,datetime,importlib.util
r=pathlib.Path.home()/'work-batches/dec-observe-20261130-r1';out={}
for n in ['launch.json','state.json','initial.json','morning.json','final.json','error.json','report-20261130-2200.json']:
 p=r/n
 if p.is_file():out[n]=json.loads(p.read_text())
samples=sorted(r.glob('sample-*.json'))
if samples:out['latest_sample']=json.loads(samples[-1].read_text())
pid=out.get('launch.json',{}).get('pid');p=pathlib.Path('/proc')/str(pid)/'cmdline'
alive=p.is_file() and str(r/'observe.py').encode() in p.read_bytes()
digest=hashlib.sha256((r/'observe.py').read_bytes()).hexdigest()
assert digest=='2891822a028177e1f8cf56adfb2625a4f88ca90f62f486f4998292366735a29c'
spec=importlib.util.spec_from_file_location('overnight_observe',r/'observe.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
try:current={'snapshot':m.snapshot(),'error':None}
except Exception as e:current={'snapshot':None,'error':{'category':type(e).__name__,'reason':str(e) if str(e).isupper() else 'WITHHELD'}}
raw={};report=r/'report-20261130-2200'
for n in ['20261130-2200.txt','20261130-2200.txt.msg','20261130-2200.txt.raw','last_send']:
 p=report/n
 if p.is_file():
  b=p.read_bytes();raw[n]={'data':base64.b64encode(b).decode(),'sha256':hashlib.sha256(b).hexdigest()}
staged=pathlib.Path.home()/'work-batches/f1-203-44ab-recordsafe-20261130-lf1'
pins={n:hashlib.sha256((staged/n).read_bytes()).hexdigest() for n in ['F-variables-44ab.sh','F1-44ab.sh','F2-unchanged.sh','pins.json']}
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'overnight':out,'process_alive':alive,'source_sha256':digest,'sample_files':len(samples),'current':current,'raw_reports':raw,'staged_hashes':pins,'mutations':0}))
'''
b=base64.b64encode(remote.encode()).decode()
p=subprocess.run([r'C:/Windows/System32/OpenSSH/ssh.exe','-F',r'C:/Users/SangJoon_Lee/.ssh/config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod',"printf '%s' '"+b+"' | base64 -d | python3 -I -"],capture_output=True)
(ROOT/'transport.json').write_bytes((json.dumps({'rc':p.returncode,'stderr_bytes':len(p.stderr),'stderr_sha256':hashlib.sha256(p.stderr).hexdigest()})+'\n').encode())
if p.returncode or p.stderr:raise SystemExit('READ_UNCONFIRMED')
v=json.loads(p.stdout);raw=v.pop('raw_reports');dest=ROOT/'n03-1130-2200';dest.mkdir();manifest={}
for n,x in raw.items():
 b=base64.b64decode(x['data']);assert hashlib.sha256(b).hexdigest()==x['sha256'];(dest/n).write_bytes(b);manifest[n]=x['sha256']
(dest/'server-hashes.json').write_bytes((json.dumps(manifest,indent=2)+'\n').encode())
(ROOT/'status.json').write_bytes((json.dumps(v,indent=2)+'\n').encode());print(json.dumps(v))
