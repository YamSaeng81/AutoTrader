"""Pinned backend-only deployment and transition preparation. No lease/control POST."""
import ast,copy,datetime as dt,hashlib,json,os,pathlib,re,subprocess,sys,time
ROOT=pathlib.Path(__file__).resolve().parent
BATCHES=pathlib.Path.home()/'work-batches'
HELPER=BATCHES/'ui-adopt-rollout-20261202-r1'
if hashlib.sha256((HELPER/'ui_worker.py').read_bytes()).hexdigest()!='17c3f1d1aa1d5f820702bb7b346b8e14e5e5c90c910f4e14b582e8a1990521f4':raise RuntimeError('HELPER_CHANGED')
sys.path.insert(0,str(HELPER));import ui_worker as u
APP,run,get,info=u.APP,u.run,u.get,u.info
OLD='b2da889cdabef3cc068e87b8db08f6eb3745f2dd'
NEW='bf2514f5a6cf79196c5ad65de667baf5ebd27497'
BRANCH='integration/input-integrity-b2-20261203'
BE='sha256:efec83a5b9d3804a2dcb5f0afc2b5592c7da5459eac1f9de553cd041fc2a5605'
IMAGE='sha256:f6ef5ba9e1c923eb35b0ff356b040d440566ab01fa70fd32d2e5f07601674194'
FE='sha256:0eb3f975295438172062b5e6534695ed77374cfdcf723d57fef5fd480a03fcc5'
OLDPIN='2aa3670ecace8ec22a190ea9edd4eab7c38dbc402c7fb1b1182d27f03f7b550e'
PIN='c9cf1cfe7576e1418a87b04d940682c76e7ca7e9a8cbd8f9aa7edc7f0607433c'
SOURCE=BATCHES/'input-integrity-stage-20261204-r1/monitor-bf'
PRED=BATCHES/'pair94-cont-20261203-r1'
NEXT=BATCHES/'pair94-cont-20261204-r1'
BLOCK=BATCHES/'pair94-continuous-blocks'
BOOT='94606738-0b94-422f-a982-2d7a1459e359'
sha=lambda b:hashlib.sha256(b).hexdigest()
def now():return dt.datetime.now(dt.timezone.utc).isoformat()
def kst():return dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).isoformat(timespec='microseconds')
def save(name,v):
 with (ROOT/name).open('x') as f:json.dump(v,f,sort_keys=True,default=str);f.flush();os.fsync(f.fileno())
def read(p):return json.loads(p.read_bytes())
def listing(p):
 out={}
 for f in sorted(p.iterdir()):
  if f.is_symlink() or not f.is_file():raise RuntimeError('UNEXPECTED_BLOCK_ENTRY')
  out[f.name]=sha(f.read_bytes())
 return out
def safe():
 if u.state()!=u.EXPECTED:raise RuntimeError('EXPOSURE_OR_EXECUTION_CHANGED')
 cap=get('trading/trial-cost-cap');u.cap_check(cap);return cap
def swap_env(raw):
 p=APP/'.env.input-integrity.uncommitted'
 with p.open('xb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
 os.chmod(p,0o600);os.replace(p,APP/'.env')
def pid_control(pid):
 try:b=(pathlib.Path('/proc')/str(pid)/'cmdline').read_bytes()
 except (FileNotFoundError,ProcessLookupError):return False
 return any(x in b for x in (b'cont_runner.py',b'cont_monitor.py',b'pair_runner.py',b'pair_monitor.py'))
def old_hold():
 out=PRED/'01-DYNAMIC-94/observer-output'
 if not (out/'hold.json').is_file():return None
 h=read(out/'hold.json')
 if h.get('reason') not in {'PIN_CHANGED','WATCHDOG_PIN_CHANGED','LEASE_HALTED_PRODUCT_BOOT_NOT_ACCEPTED','LEASE_HALTED_SUPERVISION_LEASE_BOOT_MISMATCH'} or h.get('stop_sent_by_this_monitor') is not False:raise RuntimeError('UNPLANNED_HOLD')
 ph=read(PRED/'01-DYNAMIC-94/phase.json')
 return h if not any(pid_control(p) for p in [int((PRED/'pid.txt').read_text()),ph['observer_pid'],ph['watchdog_pid']]) else None
def prepare(begin,end,lease):
 sys.path.insert(0,str(SOURCE));import cont_runner as cr,transition as tr,handover as ho,cont_monitor as cm,lease_api
 oc=read(PRED/'01-DYNAMIC-94/observer-config.json');ph=read(PRED/'01-DYNAMIC-94/phase.json')
 hrec=read(PRED/'handover-record.json');origin=BATCHES/hrec['predecessor']['batch']
 out=PRED/'01-DYNAMIC-94/observer-output';hold=read(out/'hold.json')
 db=ho.read_db()
 cfg=read(PRED/'run-config.json')
 cfg.update(batch_name=NEXT.name,mode='transition',predecessor=PRED.name,
            backend_image=IMAGE,backend_started_at=info('autotrader-backend-1')['started'])
 cfg.pop('handover');cfg['lease']=dict(cfg['lease'],review_pin=PIN,accepted_product_boot_id=lease['productBootId'])
 rec={'schema':tr.RECORD_SCHEMA,
 'origin':{'batch':origin.name,'run_config_sha256':sha((origin/'run-config.json').read_bytes())},
 'predecessor':{'batch':PRED.name,'runner_pid':int((PRED/'pid.txt').read_text()),'observer_pid':ph['observer_pid'],'watchdog_pid':ph['watchdog_pid'],
 'run_config_sha256':sha((PRED/'run-config.json').read_bytes()),'observer_config_sha256':sha((PRED/'01-DYNAMIC-94/observer-config.json').read_bytes()),
 'handover_record_sha256':sha((PRED/'handover-record.json').read_bytes()),'handover_approval_sha256':sha((PRED/'handover-approval.used.json').read_bytes()),
 'handover_consumed_sha256':sha((PRED/'handover-consumed.json').read_bytes())},
 'execution':dict(hrec['execution'],dyn94_order_ids=db['dyn94']['order_ids']),
 'deploy':{'window':{'begin_kst':begin,'end_kst':end}},
 'hold':{'reason':hold['reason'],'at':hold['at'],'hold_sha256':sha((out/'hold.json').read_bytes()),'error_sha256':sha((out/'error.json').read_bytes()),
 'watchdog_held_sha256':sha((out/'watchdog-held.json').read_bytes()) if (out/'watchdog-held.json').is_file() else None,
 'root_error_sha256':sha((PRED/'error.json').read_bytes()) if (PRED/'error.json').is_file() else None},
 'block_dir':listing(BLOCK),'successor':{'batch':NEXT.name,'review_pin':PIN}}
 tr.validate_record(rec)
 raw=(json.dumps(rec,sort_keys=True,indent=1)+'\n').encode();cfg['transition']={'record_sha256':sha(raw)}
 cr.validate_run_config(cfg)
 chain,pc,_=tr._all_checks(rec,PRED,origin,BLOCK,cfg)
 checks=dict(chain,**pc,**ho.db_checks(db,rec));checks['pins']=cm.pins_ok(cfg)
 contract,free=cr.lease_view_checks(lease)
 checks.update(lease_contract=contract,lease_absent=free,no_other_process=cr.control_procs(os.getpid())==[])
 save('transition-preview.json',{'checks':checks,'failed':[k for k,v in checks.items() if not v],'record':rec,'db':db})
 if not all(checks.values()):raise RuntimeError('TRANSITION_ACTUAL_PREVIEW_REFUSED')
 NEXT.mkdir(mode=0o700)
 manifest=read(SOURCE/'policy-manifest.json')
 for n in list(manifest['sources'])+['policy-manifest.json']:
  with (NEXT/n).open('xb') as f:f.write((SOURCE/n).read_bytes())
 with (NEXT/'transition-record.json').open('xb') as f:f.write(raw)
 with (NEXT/'run-config.json').open('x') as f:json.dump(cfg,f,sort_keys=True,indent=1)
 with (NEXT/'approve_and_run.py').open('xb') as f:f.write((ROOT/'approve_and_run.py').read_bytes())
 p=subprocess.run([sys.executable,'-I','-B',str(NEXT/'approve_and_run.py'),'--check',sha(raw)],capture_output=True,timeout=30)
 if p.returncode or p.stderr:raise RuntimeError('USER_HELPER_CHECK_FAILED')
 save('transition-prepared.json',{'at':now(),'batch':str(NEXT),'record_sha256':sha(raw),'pin':PIN,'approval_created':False,'runner_executed':False})
 return sha(raw)
def main():
 os.umask(0o077);save('run-once.json',{'at':now(),'pid':os.getpid()})
 if NEXT.exists():raise RuntimeError('SUCCESSOR_ALREADY_EXISTS')
 staged=read(SOURCE.parent/'final.json')
 if staged.get('image')!=IMAGE or staged.get('product')!=NEW:raise RuntimeError('STAGED_IMAGE_CHANGED')
 raw=(SOURCE/'policy-manifest.json').read_bytes()
 if sha(raw)!=PIN:raise RuntimeError('MANIFEST_CHANGED')
 for n,h in json.loads(raw)['sources'].items():
  if sha((SOURCE/n).read_bytes())!=h:raise RuntimeError('MONITOR_SOURCE_CHANGED')
 if run(['git','rev-parse','HEAD']).decode().strip()!=OLD or run(['git','status','--porcelain','--untracked-files=no']).strip():raise RuntimeError('SOURCE_CHANGED')
 before={n:info('autotrader-'+n+'-1') for n in ['backend','frontend']}
 if before['backend']!={'image':BE,'started':'2026-12-03T04:10:17.134985681Z','running':True,'restarts':0} or before['frontend']!={'image':FE,'started':'2026-12-02T07:32:28.926916884Z','running':True,'restarts':0}:raise RuntimeError('RUNTIME_CHANGED')
 safe();u.w.single_backend()
 l=get('trading/supervision-lease')
 if l.get('productBootId')!=BOOT or l.get('configValid') is not True or not l['targets'][0].get('valid'):raise RuntimeError('OLD_LEASE_UNCONFIRMED')
 ph=read(PRED/'01-DYNAMIC-94/phase.json')
 if ph.get('phase')!='OBSERVING' or not all(pid_control(ph[k]) for k in ['observer_pid','watchdog_pid']):raise RuntimeError('OLD_MONITOR_UNCONFIRMED')
 env=(APP/'.env').read_bytes();cron=run(['crontab','-l']);cfg=json.loads(run(u.DC+['config','--format','json']))
 newenv,n=re.subn(rb'(?m)^(SUPERVISION_LEASE_REVIEW_PIN=)'+OLDPIN.encode()+rb'(\r?)$',lambda m:m[1]+PIN.encode()+m[2],env)
 if n!=1 or cfg['services']['backend']['environment'].get('TRADING_SUPERVISIONLEASE_REVIEWPIN')!=OLDPIN:raise RuntimeError('OLD_PIN_CHANGED')
 save('before.json',{'at':now(),'containers':before,'db':u.state(),'cap':get('trading/trial-cost-cap'),'env_sha256':sha(env),'cron_sha256':sha(cron),'blocks':listing(BLOCK)})
 with (ROOT/'private.env.backup').open('xb') as f:f.write(env);f.flush();os.fsync(f.fileno())
 run(['git','fetch','--quiet','origin','refs/heads/'+BRANCH+':refs/remotes/origin/'+BRANCH])
 if run(['git','rev-parse','refs/remotes/origin/'+BRANCH]).decode().strip()!=NEW:raise RuntimeError('REMOTE_SOURCE_CHANGED')
 expected=read(ROOT/'source-paths.json')
 if run(['git','diff','--name-only',OLD,NEW]).decode().splitlines()!=expected:raise RuntimeError('SOURCE_PATHS_CHANGED')
 run(['docker','tag',BE,'autotrader-backend:pre-input-integrity-b2da889c'])
 safe();begin=kst();save('activation-intent.json',{'at':now(),'begin_kst':begin,'source':NEW,'image':IMAGE,'pin':PIN})
 run(['git','switch','--detach',NEW],True)
 deadline=time.monotonic()+390
 while time.monotonic()<deadline:
  safe()
  if old_hold() is not None:break
  time.sleep(3)
 else:raise RuntimeError('OLD_MONITOR_NOT_QUIESCENT_NO_RESTART')
 safe()
 if (APP/'.env').read_bytes()!=env or run(['crontab','-l'])!=cron:raise RuntimeError('SETTINGS_CHANGED')
 swap_env(newenv);cfgnew=json.loads(run(u.DC+['config','--format','json']))
 if u.config_without_pin(cfgnew)!=u.config_without_pin(cfg) or cfgnew['services']['backend']['environment'].get('TRADING_SUPERVISIONLEASE_REVIEWPIN')!=PIN:raise RuntimeError('UNRELATED_CONFIG_CHANGED')
 save('restart-intent.json',{'at':now(),'image':IMAGE});run(['docker','tag',IMAGE,'autotrader-backend:latest'])
 run(u.DC+['up','-d','--no-deps','--no-build','--force-recreate','backend'],True)
 deadline=time.monotonic()+240
 while time.monotonic()<deadline:
  b=info('autotrader-backend-1')
  if b['image']!=IMAGE or b['restarts']:raise RuntimeError('BACKEND_RUNTIME_FAILED')
  try:
   safe();lease=get('trading/supervision-lease');u.lease_check(lease)
   if lease['productBootId']==BOOT:raise RuntimeError('BOOT_NOT_CHANGED')
   if get('trading/health/exchange').get('status')=='UP':break
  except Exception:pass
  time.sleep(3)
 else:raise RuntimeError('BACKEND_ACCEPT_TIMEOUT')
 if info('autotrader-frontend-1')!=before['frontend'] or (APP/'.env').read_bytes()!=newenv or run(['crontab','-l'])!=cron:raise RuntimeError('UNRELATED_STATE_CHANGED')
 safe();checks=u.authenticated_reads();record=prepare(begin,kst(),lease)
 save('final.json',{'status':'DEPLOYED_TRANSITION_READY_USER_EXECUTION_REQUIRED','at':now(),'source':NEW,'backend':info('autotrader-backend-1'),'frontend':info('autotrader-frontend-1'),
 'db':u.state(),'cap':get('trading/trial-cost-cap'),'lease':lease,'pin':PIN,'checks':checks,'record_sha256':record,'lease_grants':0,'trading_controls':0,'cron_unchanged':True})
if __name__=='__main__':
 try:main()
 except Exception as e:
  save('error.json',{'at':now(),'reason':str(e) if isinstance(e,RuntimeError) else type(e).__name__,'automatic_retry':False,'automatic_rollback':False,'operator_review_required':True});raise SystemExit(1)
