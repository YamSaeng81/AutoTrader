"""Complete only the existing unstarted package's staging record; no launch or control."""
import pathlib,subprocess,shlex,json,hashlib
ROOT=pathlib.Path(__file__).resolve().parent
remote='''import pathlib,sys,json,hashlib,decimal
r=pathlib.Path.home()/'work-batches/pair94-cont-20261202-r1';sys.path.insert(0,str(r));import cont_runner as cr
if (r/'run-once').exists() or (r/'pid.txt').exists() or (r/'staging.json').exists():raise SystemExit('STAGING_ALREADY_USED_OR_RECORDED')
cfg=json.loads((r/'run-config.json').read_text());cr.validate_run_config(cfg);cr.check_manifest(r,cfg)
ok,h=cr.check_start_history(cr.BATCHES/cfg['predecessor'],cr.PREV_BLOCK_DIR)
if not ok:raise SystemExit('HISTORY_NOT_ADMITTED')
if cr.BLOCK_DIR.exists() and (list(cr.BLOCK_DIR.glob('BLOCKED-*')) or (cr.BLOCK_DIR/'RUN-LOCK').exists()):raise SystemExit('MONITOR_LOCKED_OR_BLOCKED')
try:json.dumps(h);plain_json_failure=None
except TypeError as e:plain_json_failure=type(e).__name__+': Decimal in history record'
v=dict(status='STAGED_NOT_STARTED',job=str(r),config=cfg,history=h,plain_json_failure_reproduced=plain_json_failure,
       process_launched=False,lease_grants=0,trading_controls=0,note='Serialization-only follow-up. User must initiate actual trading directly.')
with (r/'staging.json').open('x') as f:json.dump(v,f,default=str)
print(json.dumps(v,default=str))
'''
ssh=['C:/Windows/System32/OpenSSH/ssh.exe','-F','C:/Users/SangJoon_Lee/.ssh/config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod']
p=subprocess.run(ssh+['python3 -c '+shlex.quote(remote)],capture_output=True)
(ROOT/'monitor-staging-final.json').write_bytes(p.stdout)
(ROOT/'monitor-staging-final-transport.json').write_text(json.dumps({'rc':p.returncode,'stderr_bytes':len(p.stderr),'stderr_sha256':hashlib.sha256(p.stderr).hexdigest()}))
if p.returncode or p.stderr:raise SystemExit('STAGING_RECORD_UNCONFIRMED')
print(p.stdout.decode())
