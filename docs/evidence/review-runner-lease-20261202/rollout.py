"""Launch only the locally validated artifact once, or read the existing rollout."""
import ast,base64,hashlib,json,pathlib,shlex,subprocess,sys,datetime
ROOT=pathlib.Path(__file__).resolve().parent
JOB='supervised-rollout-20261202-r1'
SSH=['C:/Windows/System32/OpenSSH/ssh.exe','-F','C:/Users/SangJoon_Lee/.ssh/config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod']
def call(code,payload=None,label='read'):
    p=subprocess.run(SSH+['python3 -c '+shlex.quote(code)],input=payload,capture_output=True)
    stamp=datetime.datetime.now(datetime.timezone.utc).strftime('%H%M%S%fZ')
    (ROOT/(label+'-'+stamp+'.json')).write_bytes(p.stdout)
    (ROOT/(label+'-'+stamp+'-transport.json')).write_text(json.dumps({'rc':p.returncode,'stderr_bytes':len(p.stderr),'stderr_sha256':hashlib.sha256(p.stderr).hexdigest()}))
    if p.returncode or p.stderr:raise SystemExit('REMOTE_UNCONFIRMED_NO_RETRY')
    return p.stdout
if sys.argv[1]=='launch':
    repo=ROOT.parents[2]
    for name in ['rollout.py','rollout_worker.py','validated-artifact.json']:
        rel=(ROOT/name).relative_to(repo).as_posix()
        blob=subprocess.check_output(['git','show','HEAD:'+rel],cwd=repo)
        if blob!=(ROOT/name).read_bytes():raise SystemExit('EXECUTION_SOURCE_NOT_COMMITTED')
    validation=json.loads((ROOT/'validation-result.json').read_bytes())
    if validation['status']!='VALIDATED_NOT_DEPLOYED' or validation['tests']['failed'] or validation['tests']['errors']:raise SystemExit('NOT_VALIDATED')
    contract=(ROOT/'validated-artifact.json').read_bytes();c=json.loads(contract)
    jar=pathlib.Path(validation['jar']['jar']).read_bytes()
    if hashlib.sha256(jar).hexdigest()!=c['jar_sha256']:raise SystemExit('JAR_CHANGED')
    worker=(ROOT/'rollout_worker.py').read_bytes();ast.parse(worker)
    raw=call('''import pathlib,sys,os,json
os.umask(0o077);r=pathlib.Path.home()/'work-batches/supervised-rollout-20261202-r1'
r.mkdir(mode=0o700)
with (r/'candidate.jar').open('xb') as f:
 while True:
  b=sys.stdin.buffer.read(1024*1024)
  if not b:break
  f.write(b)
print(json.dumps(dict(uploaded=True,bytes=(r/'candidate.jar').stat().st_size)))
''',jar,'rollout-upload')
    raw=call('''import base64,hashlib,json,os,pathlib,subprocess,sys,time
c=json.load(sys.stdin);r=pathlib.Path.home()/'work-batches/supervised-rollout-20261202-r1';os.umask(0o077)
b=base64.b64decode(c['worker']);contract=base64.b64decode(c['contract'])
if hashlib.sha256(b).hexdigest()!=c['worker_sha256']:raise SystemExit('WORKER_CHANGED')
if hashlib.sha256((r/'candidate.jar').read_bytes()).hexdigest()!=json.loads(contract)['jar_sha256']:raise SystemExit('JAR_CHANGED')
with (r/'rollout_worker.py').open('xb') as f:f.write(b)
with (r/'validated-artifact.json').open('xb') as f:f.write(contract)
(r/'worker.sha256').write_text(c['worker_sha256']+'\\n')
with (r/'worker.log').open('xb') as log:p=subprocess.Popen([sys.executable,'-I','-B','-u',str(r/'rollout_worker.py')],stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True,cwd=r)
(r/'launch.json').write_text(json.dumps(dict(pid=p.pid,sha256=c['worker_sha256'])))
time.sleep(2)
print(json.dumps(dict(job=str(r),pid=p.pid,alive=p.poll() is None,worker_sha256=c['worker_sha256'],error=json.loads((r/'error.json').read_text()) if (r/'error.json').is_file() else None)))
''',json.dumps({'worker':base64.b64encode(worker).decode(),'worker_sha256':hashlib.sha256(worker).hexdigest(),'contract':base64.b64encode(contract).decode()}).encode(),'rollout-launch')
    print(raw.decode())
elif sys.argv[1]=='status':
    raw=call('''import hashlib,json,pathlib
r=pathlib.Path.home()/'work-batches/supervised-rollout-20261202-r1'
names=['launch.json','before.json','backend-build.log.exit.json','frontend-build.log.exit.json','stage-final.json','activation-intent.json','final.json','error.json','rollback.json','rollback-hold.json']
v={n:json.loads((r/n).read_text()) if (r/n).is_file() else None for n in names}
v['log_metadata']={n:dict(bytes=(r/n).stat().st_size,sha256=hashlib.sha256((r/n).read_bytes()).hexdigest()) for n in ['backend-build.log','frontend-build.log','worker.log'] if (r/n).is_file()}
if v['launch.json']:
 p=pathlib.Path('/proc/%s/cmdline'%v['launch.json']['pid']);v['process_matches']=p.exists() and str(r).encode() in p.read_bytes()
print(json.dumps(v))
''',label='rollout-status');print(raw.decode())
else:raise SystemExit('UNKNOWN_MODE')
