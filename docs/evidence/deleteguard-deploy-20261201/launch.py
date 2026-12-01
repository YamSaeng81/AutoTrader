import ast,base64,hashlib,json,pathlib,shlex,subprocess
ROOT=pathlib.Path(__file__).resolve().parent
JAR=pathlib.Path('D:/tmp/deleteguard-final-lf-20261201/web-api/build/libs/web-api-0.1.0.jar')
worker=(ROOT/'worker.py').read_bytes();ast.parse(worker)
jar=JAR.read_bytes()
if hashlib.sha256(jar).hexdigest()!='b43770def07bf97853e517a1114161c9396034214a026bd1f3f501a91dd0b9f0':raise SystemExit('ARTIFACT_CHANGED')
result=json.loads((ROOT.parent/'review-paper-history-guard-20261201/build/result.json').read_text())
if result['rc'] or result['dirty'] or not result['head_after'].startswith('46e78907'):raise SystemExit('FRONTEND_NOT_VALIDATED')
validation=json.loads((ROOT.parent/'review-delete-guard-final-20261201/validation-result.json').read_text())
if validation['tests']['failed'] or validation['tests']['errors'] or validation['unexpected_jar_sources']:raise SystemExit('BACKEND_NOT_VALIDATED')
SSH=[r'C:/Windows/System32/OpenSSH/ssh.exe','-F',r'C:/Users/SangJoon_Lee/.ssh/config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod']
def record(n,p):
    (ROOT/(n+'-transport.json')).write_text(json.dumps(dict(rc=p.returncode,stderr_bytes=len(p.stderr),stderr_sha256=hashlib.sha256(p.stderr).hexdigest()))+'\n',encoding='utf-8')
    if p.stdout:(ROOT/(n+'-result.json')).write_bytes(p.stdout)
    if p.returncode or p.stderr:raise SystemExit(n.upper()+'_UNCONFIRMED_NO_RETRY')
remote='umask 077; mkdir -p ~/work-batches; mkdir ~/work-batches/deleteguard-rollout-20261201-r1 && cat > ~/work-batches/deleteguard-rollout-20261201-r1/candidate.jar'
p=subprocess.run(SSH+[remote],input=jar,capture_output=True);record('upload',p)
starter="""import base64,hashlib,json,os,pathlib,subprocess,sys,time
c=json.load(sys.stdin);r=pathlib.Path.home()/'work-batches/deleteguard-rollout-20261201-r1';os.umask(0o077)
b=base64.b64decode(c['worker'])
if hashlib.sha256(b).hexdigest()!=c['sha256']:raise SystemExit('WORKER_CHANGED')
with (r/'worker.py').open('xb') as f:f.write(b)
(r/'worker.sha256').write_text(c['sha256']+'\\n')
with (r/'worker.log').open('xb') as log:p=subprocess.Popen([sys.executable,'-I','-B','-u',str(r/'worker.py')],stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True,cwd=r)
(r/'launch.json').write_text(json.dumps(dict(pid=p.pid,sha256=c['sha256'])))
time.sleep(2)
print(json.dumps(dict(pid=p.pid,alive=p.poll() is None,job=str(r),worker_sha256=c['sha256'],error=json.loads((r/'error.json').read_text()) if (r/'error.json').exists() else None)))
"""
p=subprocess.run(SSH+['python3 -c '+shlex.quote(starter)],input=json.dumps(dict(worker=base64.b64encode(worker).decode(),sha256=hashlib.sha256(worker).hexdigest())).encode(),capture_output=True)
record('launch',p);print(p.stdout.decode())
