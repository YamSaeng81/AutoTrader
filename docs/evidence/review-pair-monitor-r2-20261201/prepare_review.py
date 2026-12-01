import pathlib,hashlib,json,shutil,subprocess,shlex
ROOT=pathlib.Path(__file__).resolve().parent
S=ROOT.parent/'dynamic-pair-monitor-r2-20261201'
checks=[]
for line in (S/'SHA256SUMS').read_text().splitlines():
 if line.strip():
  h,n=line.split(None,1);n=n.strip().lstrip('*');checks.append({'file':n,'match':hashlib.sha256((S/n).read_bytes()).hexdigest()==h})
assert all(x['match'] for x in checks)
names=['pair_monitor.py','pair_runner.py','pair_ledger.py','safe_api.py','launch_pair.py','gate-dynamic.sql','dyn_gate_check.py']
R=ROOT/'execution';R.mkdir()
for n in names:shutil.copyfile(S/n,R/n)
cfg=json.loads((S/'run-config.template.json').read_text())
cfg['not_after_epoch']=1796133600
(R/'run-config.json').write_bytes((json.dumps(cfg,indent=2)+'\n').encode())
v={'checksums':checks,'sources':{n:hashlib.sha256((R/n).read_bytes()).hexdigest() for n in names},'config':cfg}
(ROOT/'review-source.json').write_bytes((json.dumps(v,indent=2)+'\n').encode())
code="""import sys,pathlib,json,datetime,subprocess
h=pathlib.Path.home();sys.path.insert(0,str(h/'work-batches/live-dynamic-20261129-r1'));import monitor as m
p=h/'work-batches/live-dynamic-20261129-r2'
def load(p):return json.loads(p.read_text()) if p.is_file() else None
v={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'predecessor_final':load(p/'final.json'),'predecessor_phase':load(p/'phase.json'),'predecessor_pid':(p/'pid.txt').read_text() if (p/'pid.txt').exists() else None,'old_owner':load(h/'work-batches/cost-ledger-20261129/OWNER'),'old_blocks':[x.name for x in (h/'work-batches/cost-ledger-20261129').glob('BLOCKED-*')],'pair_blocks':[x.name for x in (h/'work-batches/pair94-20261201-blocks').glob('*')]}
print(json.dumps(v))
"""
ssh=[r'C:/Windows/System32/OpenSSH/ssh.exe','-F',r'C:/Users/SangJoon_Lee/.ssh/config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod']
p=subprocess.run(ssh+['python3 -c '+shlex.quote(code)],capture_output=True)
(ROOT/'predecessor-read.json').write_bytes(p.stdout)
(ROOT/'predecessor-transport.json').write_bytes(json.dumps({'rc':p.returncode,'stderr_bytes':len(p.stderr),'stderr_sha256':hashlib.sha256(p.stderr).hexdigest()}).encode())
assert p.returncode==0 and not p.stderr
print(p.stdout.decode())
