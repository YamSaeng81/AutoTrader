"""Complete interrupted acceptance only; no restart, env mutation or lease grant."""
import pathlib,runpy
R=pathlib.Path(__file__).resolve().parent
c=runpy.run_path(str(R.parent/'ui-adopt-rollout-20261202/control.py'),run_name='finish95_transport')
c['call'].__globals__['ROOT']=R
code='''import hashlib,json,pathlib,runpy,textwrap
r=pathlib.Path.home()/'work-batches/eval-ledger-activate95-20261207-r1'
launch=json.loads((r/'launch.json').read_bytes())
path=r/'activate95_worker.py';raw_worker=path.read_bytes()
if hashlib.sha256(raw_worker).hexdigest()!=launch['hashes']['activate95_worker.py']:raise RuntimeError('WORKER_CHANGED')
m=runpy.run_path(str(path),run_name='acceptance_recovery')
scope=m['state'].__globals__
before=json.loads((r/'before.json').read_bytes());intent=json.loads((r/'activation-intent.json').read_bytes())
if json.loads((r/'error.json').read_bytes())['reason']!='NEW_LEASE_NOT_EMPTY':raise RuntimeError('DIFFERENT_FAILURE')
u=scope['u'];app=scope['APP'];cutoff=intent['cutoff']
env=(r/'private.env.backup').read_bytes()
if hashlib.sha256(env).hexdigest()!=before['env_sha256']:raise RuntimeError('BACKUP_CHANGED')
newenv=scope['patch_env'](env,{'TRIAL_COST_CAP_MEMBERS':'LIVE:203,LIVE:215,DYNAMIC:94,DYNAMIC:95','SUPERVISION_LEASE_MEMBERS':'DYNAMIC:95','SUPERVISION_LEASE_HOLDER':'pair95-cont','SUPERVISION_LEASE_REVIEW_PIN':scope['PIN'],'EVALUATION_ATTEMPT_ENABLED':'true','EVALUATION_ATTEMPT_ACTIVATE_AFTER':cutoff})
if (app/'.env').read_bytes()!=newenv:raise RuntimeError('ENV_CHANGED')
if u.run(['git','rev-parse','HEAD']).decode().strip()!=scope['NEW']:raise RuntimeError('SOURCE_CHANGED')
b=u.info('autotrader-backend-1')
if b['image']!=scope['IMAGE'] or b['restarts']!=0 or b['running'] is not True:raise RuntimeError('BACKEND_CHANGED')
cron=u.run(['crontab','-l'])
if hashlib.sha256(cron).hexdigest()!=before['cron_sha256']:raise RuntimeError('CRON_CHANGED')
scope.update(b=b,oldfe=before['frontend'],newenv=newenv,cron=cron,cutoff=cutoff,cap=before['cap'],raw=(scope['SOURCE']/'policy-manifest.json').read_bytes())
body=raw_worker.decode();start=body.index('        after=state();newcap=');end=body.index('    except BaseException:',start)
tail=textwrap.dedent(body[start:end])
needle='remainingMillis=0,renewCount=0,consecutiveFailures=0'
if tail.count(needle)!=1:raise RuntimeError('RECOVERY_SCOPE_CHANGED')
tail=tail.replace(needle,'remainingMillis=0,renewCount=None,consecutiveFailures=0')
scope['save']('acceptance-recovery-intent.json',{'reason':'Initial absent lease uses renewCount=null, not zero','restart_repeated':False,'at':scope['now']()})
exec(compile(tail,'read_only_acceptance_tail','exec'),scope)
print(json.dumps(json.loads((r/'final.json').read_bytes())))
'''
raw=c['call'](code,label='acceptance-recovery')
with (R/'acceptance-recovery.json').open('xb') as f:f.write(raw)
print(raw.decode())
