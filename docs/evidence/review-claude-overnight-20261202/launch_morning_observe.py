"""Continue finite read-only observations and capture generated 10:00 report/09:30 ledger."""
import ast,base64,hashlib,json,pathlib,shlex,subprocess
ROOT=pathlib.Path(__file__).resolve().parent
s=(ROOT.parent/'deleteguard-deploy-20261201/observe.py').read_text(encoding='utf-8')
s=s.replace('END=dt.datetime(2026,12,1,23,0','END=dt.datetime(2026,12,2,1,30')
s=s.replace('REPORT=dt.datetime(2026,12,1,13,14','REPORT=dt.datetime(2026,12,2,1,14')
s=s.replace("tag='20261201-2200'","tag='20261202-1000'")
needle="    save('report-capture.json',dict(at=w.now(),files=files,status='CAPTURED_REQUIRES_REVIEW',regenerated=False,resent=False))"
insert="""    ledger=pathlib.Path.home()/'sid203-ledger/20261202.txt'
    if not ledger.is_file() or ledger.is_symlink():raise RuntimeError('LEDGER_NOT_AVAILABLE')
    b=ledger.read_bytes()
    if not b:raise RuntimeError('LEDGER_EMPTY')
    (out/'sid203-ledger-20261202.txt').write_bytes(b);files['sid203-ledger-20261202.txt']=dict(bytes=len(b),sha256=hashlib.sha256(b).hexdigest())
"""
if s.count(needle)!=1:raise SystemExit('SOURCE_SHAPE_CHANGED')
s=s.replace(needle,insert+needle);ast.parse(s)
(ROOT/'morning-observe.py').write_text(s,encoding='utf-8',newline='\n')
source=s.encode();digest=hashlib.sha256(source).hexdigest()
remote="""import base64,hashlib,json,os,pathlib,subprocess,sys,time
c=json.load(sys.stdin);r=pathlib.Path.home()/'work-batches/dec-morning-20261202-r1';os.umask(0o077)
if r.exists():raise SystemExit('MORNING_JOB_EXISTS')
old=pathlib.Path.home()/'work-batches/dec-observe-20261201-r1'
f=json.loads((old/'final.json').read_text());pid=json.loads((old/'launch.json').read_text())['pid'];p=pathlib.Path('/proc/%s/cmdline'%pid)
if f.get('status')!='OBSERVATIONS_FINISHED_REQUIRES_REVIEW' or (p.exists() and str(old).encode() in p.read_bytes()):raise SystemExit('PREVIOUS_JOB_NOT_FINISHED')
b=base64.b64decode(c['source'])
if hashlib.sha256(b).hexdigest()!=c['sha256']:raise SystemExit('SOURCE_CHANGED')
r.mkdir(mode=0o700);(r/'observe.py').write_bytes(b);(r/'source.sha256').write_text(c['sha256']+'\\n')
with (r/'collector.log').open('xb') as log:p=subprocess.Popen([sys.executable,'-I','-B','-u',str(r/'observe.py')],stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True,cwd=r)
(r/'launch.json').write_text(json.dumps(dict(pid=p.pid,sha256=c['sha256'])))
time.sleep(2)
out=dict(pid=p.pid,alive=p.poll() is None,state=json.loads((r/'state.json').read_text()) if (r/'state.json').is_file() else None,initial=json.loads((r/'sample-0001.json').read_text()) if (r/'sample-0001.json').is_file() else None,job=str(r))
print(json.dumps(out))
if not out['alive'] or not out['state'] or not out['initial']:raise SystemExit('MORNING_NOT_CONFIRMED')
"""
ssh=[r'C:/Windows/System32/OpenSSH/ssh.exe','-F',r'C:/Users/SangJoon_Lee/.ssh/config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod']
p=subprocess.run(ssh+['python3 -c '+shlex.quote(remote)],input=json.dumps(dict(source=base64.b64encode(source).decode(),sha256=digest)).encode(),capture_output=True)
(ROOT/'morning-launch.json').write_bytes(p.stdout)
(ROOT/'morning-launch-transport.json').write_text(json.dumps(dict(rc=p.returncode,stderr_bytes=len(p.stderr),stderr_sha256=hashlib.sha256(p.stderr).hexdigest())))
if p.returncode or p.stderr:raise SystemExit('MORNING_LAUNCH_UNCONFIRMED')
print(p.stdout.decode())
