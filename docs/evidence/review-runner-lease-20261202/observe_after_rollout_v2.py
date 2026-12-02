"""Replace the old pinned read-only observer after accepted rollout; no session controls."""
import ast,base64,hashlib,json,pathlib,shlex,subprocess
ROOT=pathlib.Path(__file__).resolve().parent
src=(ROOT/'day-observe.py').read_text(encoding='utf-8')
changes={"/'work-batches/deleteguard-rollout-20261201-r1'":"/'work-batches/supervised-rollout-20261202-r1'",
         'import worker as w':'import rollout_worker as w',
         "FROM dynamic_session WHERE trading_mode='REAL' AND status IN('RUNNING','PAUSED'))":"FROM dynamic_session WHERE trading_mode='REAL' AND status IN('RUNNING','PAUSED') AND id<>94)",
         "AND (session_kind='LIVE' AND session_id=203) IS NOT TRUE)":"AND ((session_kind='LIVE' AND session_id=203) OR (session_kind='DYNAMIC' AND session_id=94)) IS NOT TRUE)",
         "db['dyn94']!='STOPPED' or db['dyn94_positions']":"db['dyn94'] not in ('STOPPED','RUNNING') or (db['dyn94']=='STOPPED' and db['dyn94_positions'])"}
for old,new in changes.items():
    assert src.count(old)==1,old
    src=src.replace(old,new)
needle="    if health.get('status')!='UP':alerts.append('EXCHANGE_HEALTH_NOT_UP')"
assert src.count(needle)==1
src=src.replace(needle,needle+"\n    lease=w.get('trading/supervision-lease')\n    if db['dyn94']=='RUNNING' and not any(t.get('target')=='DYNAMIC:94' and t.get('valid') is True for t in lease.get('targets',[])):alerts.append('DYN94_RUNNING_WITHOUT_VALID_LEASE')")
ast.parse(src);source=src.encode('utf-8');(ROOT/'postdeploy-observe.py').write_bytes(source)
remote='''import base64,hashlib,json,os,pathlib,signal,subprocess,sys,time
c=json.load(sys.stdin);os.umask(0o077);r=pathlib.Path.home()/'work-batches/dec-supervised-observe-20261202-r1'
d=pathlib.Path.home()/'work-batches/supervised-rollout-20261202-r1'
if json.loads((d/'acceptance.json').read_text())['status']!='AUTHENTICATED_READ_ADMISSION_PASSED_WITH_WARNINGS':raise SystemExit('DEPLOYMENT_NOT_ACCEPTED')
if r.exists():raise SystemExit('OBSERVER_JOB_EXISTS')
b=base64.b64decode(c['source'])
if hashlib.sha256(b).hexdigest()!=c['sha256']:raise SystemExit('SOURCE_CHANGED')
r.mkdir(mode=0o700);(r/'observe.py').write_bytes(b);(r/'source.sha256').write_text(c['sha256']+'\\n')
with (r/'collector.log').open('xb') as log:p=subprocess.Popen([sys.executable,'-I','-B','-u',str(r/'observe.py')],stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True,cwd=r)
(r/'launch.json').write_text(json.dumps(dict(pid=p.pid,sha256=c['sha256'])))
time.sleep(2)
first=json.loads((r/'sample-0001.json').read_text()) if (r/'sample-0001.json').is_file() else None
if p.poll() is not None or first is None:raise SystemExit('OBSERVER_LAUNCH_UNCONFIRMED')
old=pathlib.Path.home()/'work-batches/dec-day-20261202-r1';pid=json.loads((old/'launch.json').read_text())['pid'];cmd=pathlib.Path('/proc/%s/cmdline'%pid)
before=cmd.exists() and str(old/'observe.py').encode() in cmd.read_bytes()
if before:
 if (old/'source.sha256').read_text().strip()!='9d40647628365df0824c402efdc282630fd7ee6a3dcbb6456b19fa2ce7f27927':raise SystemExit('PREDECESSOR_SOURCE_CHANGED')
 os.kill(pid,signal.SIGTERM);time.sleep(0.3)
after=cmd.exists() and str(old/'observe.py').encode() in cmd.read_bytes()
rec=dict(reason='PLANNED_DEPLOYMENT_REPLACED_PINNED_READ_ONLY_OBSERVER',pid=pid,was_running=before,still_running=after,last_state=json.loads((old/'state.json').read_text()))
(r/'predecessor-stop.json').write_text(json.dumps(rec))
print(json.dumps(dict(job=str(r),pid=p.pid,first=first,predecessor=rec)))
if after:raise SystemExit('PREDECESSOR_NOT_STOPPED')
'''
ssh=['C:/Windows/System32/OpenSSH/ssh.exe','-F','C:/Users/SangJoon_Lee/.ssh/config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod']
p=subprocess.run(ssh+['python3 -c '+shlex.quote(remote)],input=json.dumps({'source':base64.b64encode(source).decode(),'sha256':hashlib.sha256(source).hexdigest()}).encode(),capture_output=True)
(ROOT/'postdeploy-observer-launch.json').write_bytes(p.stdout)
(ROOT/'postdeploy-observer-transport.json').write_text(json.dumps({'rc':p.returncode,'stderr_bytes':len(p.stderr),'stderr_sha256':hashlib.sha256(p.stderr).hexdigest()}))
if p.returncode or p.stderr:raise SystemExit('OBSERVER_ADMISSION_UNCONFIRMED_NO_RETRY')
print(p.stdout.decode())
