"""Stage reviewed monitor and actual accepted pins. No process launch, lease grant or session control."""
import base64,hashlib,json,pathlib,shlex,subprocess
ROOT=pathlib.Path(__file__).resolve().parent;MON=ROOT/'monitor-r2'
names=['cont_runner.py','cont_monitor.py','pair_monitor.py','pair_ledger.py','safe_api.py','lease_api.py','lease_keeper.py','dyn_gate_check.py','gate-dynamic.sql','policy-manifest.json']
payload={n:base64.b64encode((MON/n).read_bytes()).decode() for n in names}
remote='''import base64,hashlib,json,os,pathlib,sys
os.umask(0o077);d=pathlib.Path.home()/'work-batches/supervised-rollout-20261202-r1';sys.path.insert(0,str(d));import rollout_worker as w
a=json.loads((d/'acceptance.json').read_bytes())
if a['status']!='AUTHENTICATED_READ_ADMISSION_PASSED_WITH_WARNINGS' or w.info('autotrader-backend-1')!=a['backend'] or w.info('autotrader-frontend-1')!=a['frontend']:raise SystemExit('RUNTIME_NOT_ACCEPTED')
w.safe();w.lease_check(w.get('trading/supervision-lease'))
if pathlib.Path('/proc/sys/kernel/random/boot_id').read_text().strip()!=a['kernel_boot_id']:raise SystemExit('KERNEL_BOOT_CHANGED')
r=pathlib.Path.home()/'work-batches/pair94-cont-20261202-r1'
if r.exists():raise SystemExit('MONITOR_FOLDER_EXISTS')
c=json.load(sys.stdin);raw={n:base64.b64decode(b) for n,b in c.items()}
man=json.loads(raw['policy-manifest.json'])
if hashlib.sha256(raw['policy-manifest.json']).hexdigest()!=w.PIN or man['product_commit']!=w.NEW:raise SystemExit('MANIFEST_NOT_ACCEPTED')
if set(raw)!=set(man['sources'])|{'policy-manifest.json'}:raise SystemExit('SOURCE_SET_CHANGED')
if any(hashlib.sha256(raw[n]).hexdigest()!=h for n,h in man['sources'].items()):raise SystemExit('SOURCE_HASH_CHANGED')
r.mkdir(mode=0o700)
for n,b in raw.items():
 if pathlib.Path(n).name!=n:raise SystemExit('PATH_INVALID')
 (r/n).write_bytes(b)
cfg=dict(batch_name=r.name,mode='start',predecessor='pair94-20261201-r1',interval_budget='11027.50',live203_reserve='20050',no_decision_grace_seconds=4200,
         backend_started_at=a['backend']['started'],frontend_started_at=a['frontend']['started'],backend_image=a['backend']['image'],frontend_image=a['frontend']['image'],allow_emergency_escalation=True,
         lease=dict(holder='pair94-cont',review_pin=w.PIN,accepted_product_boot_id=a['lease']['productBootId'],accepted_kernel_boot_id=a['kernel_boot_id']))
(r/'run-config.json').write_text(json.dumps(cfg,indent=1)+'\\n')
sys.path.insert(0,str(r));import cont_runner as cr
cr.validate_run_config(cfg);cr.check_manifest(r,cfg)
ok,history=cr.check_start_history(cr.BATCHES/cfg['predecessor'],cr.PREV_BLOCK_DIR)
if not ok:raise SystemExit('HISTORY_NOT_ADMITTED')
if cr.BLOCK_DIR.exists() and (list(cr.BLOCK_DIR.glob('BLOCKED-*')) or (cr.BLOCK_DIR/'RUN-LOCK').exists()):raise SystemExit('CONTINUOUS_MONITOR_ALREADY_LOCKED_OR_BLOCKED')
v=dict(status='STAGED_NOT_STARTED',at=w.now(),job=str(r),config=cfg,source_hashes=man['sources'],history=history,process_launched=False,lease_grants=0,trading_controls=0,
       note='Starting trading must be initiated directly by the user; this staging tool does not send a start request or run cont_runner')
(r/'staging.json').write_text(json.dumps(v));print(json.dumps(v))
'''
ssh=['C:/Windows/System32/OpenSSH/ssh.exe','-F','C:/Users/SangJoon_Lee/.ssh/config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod']
p=subprocess.run(ssh+['python3 -c '+shlex.quote(remote)],input=json.dumps(payload).encode(),capture_output=True)
(ROOT/'monitor-staging.json').write_bytes(p.stdout)
(ROOT/'monitor-staging-transport.json').write_text(json.dumps({'rc':p.returncode,'stderr_bytes':len(p.stderr),'stderr_sha256':hashlib.sha256(p.stderr).hexdigest()}))
if p.returncode or p.stderr:raise SystemExit('STAGING_UNCONFIRMED_NO_RETRY')
print(p.stdout.decode())
