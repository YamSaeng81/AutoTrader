"""After staging succeeds, request normal observer shutdown only if LIVE has no activity."""
import base64,hashlib,json,pathlib,subprocess
ROOT=pathlib.Path(__file__).resolve().parent
stage=json.loads((ROOT/'server-stage-r1/result.json').read_text())
if stage.get('status')!='IMAGE_STAGED_NOT_DEPLOYED':raise SystemExit('IMAGE_NOT_VALIDATED')
if (ROOT/'stop-for-deploy.json').exists():raise SystemExit('STOP_ATTEMPT_ALREADY_RECORDED')
remote=r'''import datetime,json,os,pathlib,sys
r=pathlib.Path.home()/'work-batches/live-dynamic-20261129-r1'
sys.path.insert(0,str(r));import monitor as m
s=m.read('LIVE');t=s['target']
if t['status']=='RUNNING':
 if t.get('orders') or t.get('open_positions') or t.get('active_orders'):raise SystemExit('LIVE_HAS_ACTIVITY_KEEP_CURRENT_OBSERVER')
 p=r/'CANCEL'
 with p.open('x') as f:f.write('OPERATOR_CANCEL_FOR_VALIDATED_COST_CAP_DEPLOY\n');f.flush();os.fsync(f.fileno())
 result={'action':'CANCEL_REQUESTED','sid':215,'orders':0,'at':datetime.datetime.now(datetime.timezone.utc).isoformat()}
elif t['status']=='STOPPED':result={'action':'ALREADY_STOPPED_VERIFY_FINAL','sid':215}
else:raise SystemExit('UNEXPECTED_STATE_NO_ACTION')
print(json.dumps(result))
'''
b=base64.b64encode(remote.encode()).decode()
p=subprocess.run([r'C:\Windows\System32\OpenSSH\ssh.exe','-F',r'C:\Users\SangJoon_Lee\.ssh\config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod',"printf '%s' '"+b+"' | base64 -d | python3 -I -"],capture_output=True)
(ROOT/'stop-for-deploy-transport.json').write_text(json.dumps({'rc':p.returncode,'stderr_bytes':len(p.stderr),'stderr_sha256':hashlib.sha256(p.stderr).hexdigest()})+'\n')
if p.returncode or p.stderr:raise SystemExit('STOP_UNCONFIRMED_NO_RETRY')
(ROOT/'stop-for-deploy.json').write_bytes(p.stdout);print(p.stdout.decode())
