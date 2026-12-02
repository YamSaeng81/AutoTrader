"""One-shot detached maintenance launch or read-only status. Never grants lease/controls sessions."""
import ast,base64,datetime,hashlib,json,pathlib,shlex,subprocess,sys
ROOT=pathlib.Path(__file__).resolve().parent
JOB='ui-adopt-rollout-20261202-r1'
SSH=['C:/Windows/System32/OpenSSH/ssh.exe','-F','C:/Users/SangJoon_Lee/.ssh/config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod']
def call(code,payload=None,label='read'):
    p=subprocess.run(SSH+['python3 -c '+shlex.quote(code)],input=payload,capture_output=True)
    stamp=datetime.datetime.now(datetime.timezone.utc).strftime('%H%M%S%fZ')
    (ROOT/(label+'-'+stamp+'.json')).write_bytes(p.stdout)
    (ROOT/(label+'-'+stamp+'-transport.json')).write_text(json.dumps({'rc':p.returncode,'stderr_bytes':len(p.stderr),'stderr_sha256':hashlib.sha256(p.stderr).hexdigest()}))
    if p.returncode or p.stderr:raise SystemExit('REMOTE_UNCONFIRMED_NO_RETRY')
    return p.stdout
if __name__=='__main__':
    if sys.argv[1]=='launch':
        repo=ROOT.parents[2]
        for name in ['ui_worker.py','control.py','contract.json']:
            if subprocess.check_output(['git','show','HEAD:'+(ROOT/name).relative_to(repo).as_posix()],cwd=repo)!=(ROOT/name).read_bytes():raise SystemExit('SOURCE_NOT_COMMITTED')
        files={n:base64.b64encode((ROOT/n).read_bytes()).decode() for n in ['ui_worker.py','contract.json']}
        ast.parse((ROOT/'ui_worker.py').read_bytes())
        print(call('''import base64,hashlib,json,os,pathlib,subprocess,sys,time
c=json.load(sys.stdin);os.umask(0o077);r=pathlib.Path.home()/'work-batches'/c['job'];r.mkdir(mode=0o700)
for name,encoded in c['files'].items():
 if name not in ('ui_worker.py','contract.json'):raise SystemExit('FILE_REJECTED')
 with (r/name).open('xb') as f:f.write(base64.b64decode(encoded))
if hashlib.sha256((r/'ui_worker.py').read_bytes()).hexdigest()!=c['worker_sha256']:raise SystemExit('WORKER_CHANGED')
(r/'source.sha256').write_text(c['worker_sha256']+'\\n')
with (r/'worker.log').open('xb') as log:p=subprocess.Popen([sys.executable,'-I','-B','-u',str(r/'ui_worker.py')],stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True,cwd=r)
(r/'launch.json').write_text(json.dumps({'pid':p.pid,'sha256':c['worker_sha256']}))
time.sleep(2)
print(json.dumps({'job':str(r),'pid':p.pid,'alive':p.poll() is None,'error':json.loads((r/'error.json').read_text()) if (r/'error.json').is_file() else None}))
''',json.dumps({'job':JOB,'files':files,'worker_sha256':hashlib.sha256((ROOT/'ui_worker.py').read_bytes()).hexdigest()}).encode(),'launch').decode())
    elif sys.argv[1]=='status':
        print(call('''import pathlib,json,hashlib
r=pathlib.Path.home()/'work-batches/ui-adopt-rollout-20261202-r1'
names=['launch.json','before.json','build-exit.json','stage-final.json','activation-intent.json','final.json','error.json','rollback.json','rollback-hold.json']
v={n:json.loads((r/n).read_text()) if (r/n).is_file() else None for n in names}
v['logs']={n:{'bytes':(r/n).stat().st_size,'sha256':hashlib.sha256((r/n).read_bytes()).hexdigest()} for n in ['worker.log','frontend-build.log'] if (r/n).is_file()}
if v['launch.json']:
 p=pathlib.Path('/proc/%s/cmdline'%v['launch.json']['pid']);v['process_matches']=p.exists() and str(r).encode() in p.read_bytes()
print(json.dumps(v))
''',label='status').decode())
    else:raise SystemExit('UNKNOWN_MODE')
