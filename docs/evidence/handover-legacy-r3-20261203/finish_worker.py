"""Complete the legacy-r3 handover compatibility pin; no control or lease POSTs."""
import copy,datetime as dt,hashlib,json,os,pathlib,re,subprocess,sys,time
ROOT=pathlib.Path(__file__).resolve().parent
HOME=pathlib.Path.home();BATCHES=HOME/'work-batches'
HELPER=BATCHES/'ui-adopt-rollout-20261202-r1'
if hashlib.sha256((HELPER/'ui_worker.py').read_bytes()).hexdigest()!='17c3f1d1aa1d5f820702bb7b346b8e14e5e5c90c910f4e14b582e8a1990521f4':raise RuntimeError('HELPER_CHANGED')
sys.path.insert(0,str(HELPER));import ui_worker as u
APP=u.APP;run=u.run;get=u.get;info=u.info
IMAGE='sha256:efec83a5b9d3804a2dcb5f0afc2b5592c7da5459eac1f9de553cd041fc2a5605'
PRODUCT='b2da889cdabef3cc068e87b8db08f6eb3745f2dd'
OLDPIN='2b3d34d1d8af3a40f3a538b37f85618c2b1bd953b9241bf90c07a1d10dad21a1'
PIN='2aa3670ecace8ec22a190ea9edd4eab7c38dbc402c7fb1b1182d27f03f7b550e'
SOURCE=ROOT/'monitor-r8a'
PRED=BATCHES/'pair94-cont-20261202-r2';NEXT=BATCHES/'pair94-cont-20261203-r1';BLOCK=BATCHES/'pair94-continuous-blocks'
def now():return dt.datetime.now(dt.timezone.utc).isoformat()
def kst():return dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).isoformat(timespec='microseconds')
def sha(data):return hashlib.sha256(data).hexdigest()
def save(name,obj):
 with (ROOT/name).open('x') as f:json.dump(obj,f,default=str,sort_keys=True);f.flush();os.fsync(f.fileno())
def listing(root):
 out={}
 for p in sorted(root.iterdir()):
  if p.is_symlink() or not p.is_file():raise RuntimeError('UNEXPECTED_BLOCK_ENTRY')
  out[p.name]=sha(p.read_bytes())
 return out
def safe():
 if u.state()!=u.EXPECTED:raise RuntimeError('TRADING_STATE_CHANGED')
 u.cap_check(get('trading/trial-cost-cap'))
def swap_env(data):
 p=APP/'.env.execguard-legacy.uncommitted'
 with p.open('xb') as f:f.write(data);f.flush();os.fsync(f.fileno())
 os.chmod(p,0o600);os.replace(p,APP/'.env')

import shutil
def prepare_handover(begin, end, lease, db):
    out = PRED / '01-DYNAMIC-94/observer-output'
    ph = json.loads((PRED / '01-DYNAMIC-94/phase.json').read_bytes())
    oc = json.loads((PRED / '01-DYNAMIC-94/observer-config.json').read_bytes())
    hold = json.loads((out / 'hold.json').read_bytes())
    next_cfg = {
        'batch_name': NEXT.name, 'mode': 'handover', 'predecessor': PRED.name,
        'interval_budget': '11027.50', 'live203_reserve': '20050', 'no_decision_grace_seconds': 4200,
        'allow_emergency_escalation': True,
        'backend_image': IMAGE, 'backend_started_at': info('autotrader-backend-1')['started'],
        'frontend_image': info('autotrader-frontend-1')['image'], 'frontend_started_at': info('autotrader-frontend-1')['started'],
        'lease': {'holder': 'pair94-cont', 'review_pin': PIN, 'accepted_product_boot_id': lease['productBootId'],
                  'accepted_kernel_boot_id': pathlib.Path('/proc/sys/kernel/random/boot_id').read_text().strip()},
    }
    rec = {
        'schema': 'pair94-planned-handover/2',
        'predecessor': {'batch': PRED.name, 'runner_pid': int((PRED / 'pid.txt').read_text()),
                        'observer_pid': ph['observer_pid'], 'watchdog_pid': ph['watchdog_pid'],
                        'run_config_sha256': sha((PRED / 'run-config.json').read_bytes()),
                        'observer_config_sha256': sha((PRED / '01-DYNAMIC-94/observer-config.json').read_bytes())},
        'execution': {'session': {'kind': 'DYNAMIC', 'id': 94, 'trading_mode': 'REAL'},
                      'started_at_kst': json.loads((PRED / 'adopt-registration.json').read_bytes())['started_at_kst'], 'started_epoch': '1796182967.594155',
                      'dyn94_order_ids': db['dyn94']['order_ids']},
        'deploy': {'window': {'begin_kst': begin, 'end_kst': end}},
        'hold': {'reason': hold['reason'], 'at': hold['at'], 'hold_sha256': sha((out / 'hold.json').read_bytes()),
                 'error_sha256': sha((out / 'error.json').read_bytes()),
                 'watchdog_held_sha256': sha((out / 'watchdog-held.json').read_bytes()) if (out / 'watchdog-held.json').is_file() else None,
                 'root_error_sha256': sha((PRED / 'error.json').read_bytes()) if (PRED / 'error.json').is_file() else None},
        'block_dir': listing(BLOCK), 'successor': {'batch': NEXT.name, 'review_pin': PIN},
    }
    raw = (json.dumps(rec, sort_keys=True, indent=1) + '\n').encode()
    NEXT.mkdir(mode=0o700)
    manifest = json.loads((SOURCE / 'policy-manifest.json').read_bytes())
    for name in list(manifest['sources']) + ['policy-manifest.json']:
        with (NEXT / name).open('xb') as f:
            f.write((SOURCE / name).read_bytes())
    with (NEXT / 'handover-record.json').open('xb') as f:
        f.write(raw)
    next_cfg['handover'] = {'record_sha256': sha(raw)}
    with (NEXT / 'run-config.json').open('x') as f:
        json.dump(next_cfg, f, sort_keys=True, indent=1)
    save('handover-prepared.json', {'at': now(), 'batch': str(NEXT), 'record_sha256': sha(raw),
                                    'review_pin': PIN, 'operator_approval_created': False, 'runner_executed': False})

def probe(next_root=False):
 code="""import json,pathlib,sys
r=pathlib.Path(sys.argv[1]);sys.path.insert(0,str(r));import handover as h
p=pathlib.Path.home()/'work-batches/pair94-cont-20261202-r2'
oc=h.strict_json((p/'01-DYNAMIC-94/observer-config.json').read_bytes());reg=h.strict_json((p/'adopt-registration.json').read_bytes())
assert h.predecessor_execution_matches(p,oc,reg),'LEGACY_EXECUTION_CHECK_FAILED'
if len(sys.argv)>2:
 import cont_runner as cr,cont_monitor as cm,lease_api
 n=pathlib.Path(sys.argv[2]);cfg=json.loads((n/'run-config.json').read_bytes());cr.validate_run_config(cfg);cr.check_manifest(n,cfg)
 rec=h.validate_record(h.strict_json((n/'handover-record.json').read_bytes()));checks,_=h.predecessor_checks(rec,p,cr.BLOCK_DIR,cfg)
 checks.update(h.db_checks(h.read_db(),rec));checks['pins']=cm.pins_ok(cfg)
 v=lease_api.request('GET',lease_api.GET_PATH,h.base.token());contract,free=cr.lease_view_checks(v)
 checks.update(lease_contract=contract,lease_absent=free,no_other_process=cr.control_procs(__import__('os').getpid())==[])
 print(json.dumps({'checks':checks,'failed':[k for k,v in checks.items() if not v]}));assert all(checks.values()),'HANDOVER_PREVIEW_FAILED'
else: print(json.dumps({'legacy_execution_matches':True}))
"""
 args=[sys.executable,'-I','-B','-c',code,str(SOURCE)]+([str(NEXT)] if next_root else [])
 p=subprocess.run(args,capture_output=True,timeout=90)
 save('handover-preview.json' if next_root else 'legacy-precheck.json',{'rc':p.returncode,'stderr_bytes':len(p.stderr),'result':json.loads(p.stdout) if p.stdout else None})
 if p.returncode or p.stderr:raise RuntimeError('HANDOVER_PREVIEW_FAILED' if next_root else 'LEGACY_PRECHECK_FAILED')
def main():
 os.umask(0o077);save('run-once.json',{'at':now(),'pid':os.getpid()})
 prior=BATCHES/'execguard-activate-20261203-r2'
 if json.loads((prior/'error.json').read_bytes()).get('reason')!='KeyError' or not (prior/'restart-intent.json').is_file():raise RuntimeError('UNEXPECTED_PRIOR_RESULT')
 if NEXT.exists():raise RuntimeError('SUCCESSOR_ALREADY_EXISTS')
 if run(['git','rev-parse','HEAD']).decode().strip()!=PRODUCT:raise RuntimeError('PRODUCT_CHANGED')
 before={'backend':info('autotrader-backend-1'),'frontend':info('autotrader-frontend-1')}
 if before['backend']!={'image':IMAGE,'started':'2026-12-03T04:01:19.729892716Z','running':True,'restarts':0}:raise RuntimeError('BACKEND_CHANGED')
 if before['frontend']['image']!='sha256:0eb3f975295438172062b5e6534695ed77374cfdcf723d57fef5fd480a03fcc5' or before['frontend']['restarts']:raise RuntimeError('FRONTEND_CHANGED')
 raw=(SOURCE/'policy-manifest.json').read_bytes()
 if sha(raw)!=PIN:raise RuntimeError('MANIFEST_CHANGED')
 for n,h in json.loads(raw)['sources'].items():
  if sha((SOURCE/n).read_bytes())!=h:raise RuntimeError('SOURCE_CHANGED')
 safe();probe();u.lease_check(get('trading/supervision-lease'))
 env=(APP/'.env').read_bytes();cfg=json.loads(run(u.DC+['config','--format','json']));cron=run(['crontab','-l'])
 newenv,n=re.subn(rb'(?m)^(SUPERVISION_LEASE_REVIEW_PIN=)'+OLDPIN.encode()+rb'(\r?)$',lambda m:m[1]+PIN.encode()+m[2],env)
 if n!=1 or cfg['services']['backend']['environment'].get('TRADING_SUPERVISIONLEASE_REVIEWPIN')!=OLDPIN:raise RuntimeError('OLD_PIN_CHANGED')
 save('before.json',{'at':now(),'containers':before,'env_sha256':sha(env),'cron_sha256':sha(cron)})
 with (ROOT/'private.env.backup').open('xb') as f:f.write(env)
 swap_env(newenv);cfgnew=json.loads(run(u.DC+['config','--format','json']));a,b=copy.deepcopy(cfg),copy.deepcopy(cfgnew)
 for c in (a,b):c['services']['backend']['environment'].pop('TRADING_SUPERVISIONLEASE_REVIEWPIN',None)
 if a!=b or cfgnew['services']['backend']['environment'].get('TRADING_SUPERVISIONLEASE_REVIEWPIN')!=PIN:raise RuntimeError('UNRELATED_CONFIG_CHANGED')
 safe();save('restart-intent.json',{'at':now(),'reason':'EXACT_LEGACY_R3_REGISTRATION_COMPATIBILITY_PIN','image':IMAGE,'pin':PIN})
 run(['docker','tag',IMAGE,'autotrader-backend:latest']);run(u.DC+['up','-d','--no-deps','--no-build','--force-recreate','backend'],True)
 deadline=time.monotonic()+240
 while time.monotonic()<deadline:
  be=info('autotrader-backend-1')
  if be['image']!=IMAGE or be['restarts']:raise RuntimeError('BACKEND_RUNTIME_FAILED')
  try:
   safe();lease=get('trading/supervision-lease');u.lease_check(lease)
   if get('trading/health/exchange').get('status')=='UP':break
  except Exception:pass
  time.sleep(3)
 else:raise RuntimeError('BACKEND_ACCEPT_TIMEOUT')
 if info('autotrader-frontend-1')!=before['frontend'] or run(['crontab','-l'])!=cron or (APP/'.env').read_bytes()!=newenv:raise RuntimeError('UNRELATED_STATE_CHANGED')
 # Reuse the exact SQL string from the pinned r8 source, without importing its runtime into this helper.
 import ast
 tree=ast.parse((SOURCE/'handover.py').read_bytes())
 sql=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='HANDOVER_SQL' for t in n.targets))
 db=json.loads(u.m.sql_query(sql));begin=json.loads((BATCHES/'execguard-activate-20261203-r1/activation-intent.json').read_bytes())['begin_kst']
 prepare_handover(begin,kst(),lease,db)
 shutil.copyfile(ROOT/'approve_and_run.py',NEXT/'approve_and_run.py');probe(True)
 record_sha=sha((NEXT/'handover-record.json').read_bytes())
 p=subprocess.run([sys.executable,'-I','-B',str(NEXT/'approve_and_run.py'),'--check',record_sha],capture_output=True,timeout=30)
 if p.returncode or p.stderr:raise RuntimeError('USER_HELPER_CHECK_FAILED')
 checks=u.authenticated_reads();safe()
 save('final.json',{'status':'DEPLOYED_AND_HANDOVER_READY_USER_EXECUTION_REQUIRED','at':now(),'source':PRODUCT,'backend':info('autotrader-backend-1'),'frontend':info('autotrader-frontend-1'),
 'lease':lease,'cap':get('trading/trial-cost-cap'),'state':u.state(),'checks':checks,'pin':PIN,'handover_batch':str(NEXT),'record_sha256':record_sha,'lease_grants':0,'trading_controls':0,'cron_unchanged':True})
if __name__=='__main__':
 try:main()
 except Exception as exc:
  save('error.json',{'at':now(),'reason':str(exc) if isinstance(exc,RuntimeError) else type(exc).__name__,'automatic_retry':False});raise SystemExit(1)
