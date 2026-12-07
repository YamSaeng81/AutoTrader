"""Pinned backend activation and fresh #95 monitor preparation. No session start."""
import copy,datetime as dt,hashlib,json,os,pathlib,subprocess,sys,time
ROOT=pathlib.Path(__file__).resolve().parent
BATCHES=pathlib.Path.home()/'work-batches'
HELPER=BATCHES/'ui-adopt-rollout-20261202-r1'
if hashlib.sha256((HELPER/'ui_worker.py').read_bytes()).hexdigest()!='17c3f1d1aa1d5f820702bb7b346b8e14e5e5c90c910f4e14b582e8a1990521f4':raise RuntimeError('HELPER_CHANGED')
sys.path.insert(0,str(HELPER));import ui_worker as u
APP,run,get,info=u.APP,u.run,u.get,u.info
OLD='bf2514f5a6cf79196c5ad65de667baf5ebd27497'
NEW='581994e630a84910d8409d9388114c87774482f1'
BE='sha256:f6ef5ba9e1c923eb35b0ff356b040d440566ab01fa70fd32d2e5f07601674194'
IMAGE='sha256:60c5da7d71441998150d943d1db89b3806bdf9593fd7000292d1487c9ec24c52'
FE='sha256:0eb3f975295438172062b5e6534695ed77374cfdcf723d57fef5fd480a03fcc5'
PIN='baf287c60af4c554d471df30aff299e31665627a2e6f349bc8b5b0d0c6f2bd41'
SOURCE=ROOT/'monitor95'
NEXT=BATCHES/'pair95-cont-20261207-r1'
sha=lambda raw:hashlib.sha256(raw).hexdigest()
def now():return dt.datetime.now(dt.timezone.utc).isoformat(timespec='microseconds')
def save(n,v):
    with (ROOT/n).open('x') as f:json.dump(v,f,default=str,indent=2);f.flush();os.fsync(f.fileno())
def state():
    x=u.state()
    if x['live203']!='RUNNING' or x['dyn94']!='STOPPED' or x['live_orders']!=0 or x['dyn_orders']!=2 or any(x[k]!=0 for k in ('positions','active','pending','cleanup','foreign_running','failed')):raise RuntimeError('EXPOSURE_OR_OLD_STATE_CHANGED')
    s=get('dynamic-sessions/95')
    if s.get('status')!='CREATED' or s.get('tradingMode')!='REAL' or s.get('startedAt') is not None or s.get('initialCapital')!=10000:raise RuntimeError('NEW_SESSION_CHANGED')
    return dict(old=x,new=s)
def patch_env(raw,changes):
    text=raw.decode();rows=text.splitlines()
    for key,value in changes.items():
        matches=[i for i,row in enumerate(rows) if row.startswith(key+'=')]
        if len(matches)>1:raise RuntimeError('ENV_DUPLICATE_KEY')
        if matches:rows[matches[0]]=key+'='+value
        else:rows.append(key+'='+value)
    return ('\n'.join(rows)+'\n').encode()
def swap(raw):
    p=APP/'.env.eval95.uncommitted'
    with p.open('xb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
    os.chmod(p,0o600);os.replace(p,APP/'.env')
def comparable(cfg):
    cfg=copy.deepcopy(cfg)
    env=cfg['services']['backend']['environment']
    for k in ('JAVA_TOOL_OPTIONS','TRADING_TRIALCOSTCAP_MEMBERS','TRADING_SUPERVISIONLEASE_MEMBERS','TRADING_SUPERVISIONLEASE_HOLDER','TRADING_SUPERVISIONLEASE_REVIEWPIN'):env.pop(k,None)
    return cfg
def main():
    os.umask(0o077);save('run-once.json',{'pid':os.getpid(),'at':now()})
    raw=(SOURCE/'policy-manifest.json').read_bytes()
    if sha(raw)!=PIN:raise RuntimeError('MONITOR_PIN_CHANGED')
    for n,h in json.loads(raw)['sources'].items():
        if sha((SOURCE/n).read_bytes())!=h:raise RuntimeError('MONITOR_SOURCE_CHANGED')
    oldbe=info('autotrader-backend-1');oldfe=info('autotrader-frontend-1')
    if oldbe['image']!=BE or oldbe['restarts']!=0 or oldfe['image']!=FE or oldfe['restarts']!=0:raise RuntimeError('CONTAINER_PIN_CHANGED')
    if run(['git','rev-parse','HEAD']).decode().strip()!=OLD or run(['git','status','--porcelain','--untracked-files=no']).strip():raise RuntimeError('OLD_SOURCE_CHANGED')
    before=state();cap=get('trading/trial-cost-cap');u.cap_check(cap)
    cfg=json.loads(run(u.DC+['config','--format','json']));env=(APP/'.env').read_bytes();cron=run(['crontab','-l'])
    save('before.json',dict(at=now(),backend=oldbe,frontend=oldfe,db=before,cap=cap,env_sha256=sha(env),cron_sha256=sha(cron)))
    (ROOT/'private.env.backup').write_bytes(env);os.chmod(ROOT/'private.env.backup',0o600)
    run(['git','fetch','--quiet','origin','refs/heads/candidate/evaluation-attempt-bf2514f5a:refs/remotes/origin/candidate/evaluation-attempt-bf2514f5a'])
    if run(['git','rev-parse','refs/remotes/origin/candidate/evaluation-attempt-bf2514f5a']).decode().strip()!=NEW:raise RuntimeError('REMOTE_SOURCE_CHANGED')
    if sorted(run(['git','diff','--name-only',OLD,NEW]).decode().splitlines())!=json.loads((ROOT/'source-paths.json').read_bytes()):raise RuntimeError('SOURCE_SCOPE_CHANGED')
    if run(['docker','image','inspect','--format','{{.Id}}','autotrader-backend:eval-ledger-9c056d60-r1']).decode().strip()!=IMAGE:raise RuntimeError('IMAGE_CHANGED')
    # Build-only image receipt already proves the embedded jar. Preserve its exact receipt.
    staged=json.loads((BATCHES/'eval-ledger-stage-20261207-r1/final.json').read_bytes())
    if staged['image']!=IMAGE or staged['jar_sha256']!='b12eb42d6adc8ea78f4dbd9c242e8f891b9a1d2167e1511d1c752318b6962107':raise RuntimeError('IMAGE_JAR_RECEIPT_CHANGED')
    state()
    save('restart-intent.json',{'at':now(),'source':NEW,'backend_image':IMAGE,'new_target':95,'old_id':94,'old_history_retained':True})
    activated=False;newenv=None
    try:
        run(u.DC+['stop','backend'],True)
        if info('autotrader-backend-1')['running'] is not False:raise RuntimeError('OLD_BACKEND_NOT_STOPPED')
        cutoff=now()
        newenv=patch_env(env,{'TRIAL_COST_CAP_MEMBERS':'LIVE:203,LIVE:215,DYNAMIC:94,DYNAMIC:95',
            'SUPERVISION_LEASE_MEMBERS':'DYNAMIC:95','SUPERVISION_LEASE_HOLDER':'pair95-cont',
            'SUPERVISION_LEASE_REVIEW_PIN':PIN,'EVALUATION_ATTEMPT_ENABLED':'true','EVALUATION_ATTEMPT_ACTIVATE_AFTER':cutoff})
        if (APP/'.env').read_bytes()!=env:raise RuntimeError('ENV_CHANGED_DURING_PREPARATION')
        run(['git','switch','--detach',NEW],True);swap(newenv)
        cfgnew=json.loads(run(u.DC+['config','--format','json']))
        if comparable(cfgnew)!=comparable(cfg):raise RuntimeError('UNRELATED_COMPOSE_CHANGED')
        tool=cfgnew['services']['backend']['environment'].get('JAVA_TOOL_OPTIONS')
        if tool!='-Dtrading.evaluation-attempt.enabled=true -Dtrading.evaluation-attempt.activate-after='+cutoff:raise RuntimeError('EVALUATION_PROPERTY_NOT_PASSED')
        save('activation-intent.json',{'at':now(),'cutoff':cutoff,'allowed_config_keys':['members','holder','review_pin','evaluation_properties']})
        run(['docker','tag',IMAGE,'autotrader-backend:latest']);activated=True
        run(u.DC+['up','-d','--no-deps','--no-build','--force-recreate','backend'],True)
        end=time.monotonic()+300
        while time.monotonic()<end:
            b=info('autotrader-backend-1')
            if b['image']!=IMAGE or b['restarts']!=0:raise RuntimeError('NEW_BACKEND_RUNTIME_FAILED')
            try:
                lease=get('trading/supervision-lease')
                if lease.get('configValid') is True and get('trading/health/exchange').get('status')=='UP':break
            except Exception:pass
            time.sleep(3)
        else:raise RuntimeError('NEW_BACKEND_ACCEPT_TIMEOUT')
        after=state();newcap=get('trading/trial-cost-cap');lease=get('trading/supervision-lease')
        sys.path.insert(0,str(SOURCE));import pair_ledger as pl,cont_runner as cr,cont_monitor as cm,lease_keeper as lk
        problem,usage=pl.check_cap_view(newcap)
        if problem or usage['bound']!=pl.D(str(cap['usage']['boundKrw'])):raise RuntimeError('CAP_HISTORY_OR_MEMBERS_CHANGED')
        if lease['holder']!='pair95-cont' or lease['targets']!=[dict(target='DYNAMIC:95',valid=False,leaseHolder=None,remainingMillis=0,renewCount=0,consecutiveFailures=0,lastFailureCode=None)]:raise RuntimeError('NEW_LEASE_NOT_EMPTY')
        migration=json.loads(u.m.sql_query("SELECT json_build_object('v97',(SELECT count(*) FROM flyway_schema_history WHERE version='97' AND success),'failed',(SELECT count(*) FROM flyway_schema_history WHERE NOT success));"))
        if migration!={'v97':1,'failed':0}:raise RuntimeError('MIGRATION_UNCONFIRMED')
        logs=subprocess.run(['docker','logs','--since',b['started'],'autotrader-backend-1'],capture_output=True,timeout=20)
        if logs.returncode:raise RuntimeError('STARTUP_LOG_UNAVAILABLE')
        lines=(logs.stdout+logs.stderr).decode(errors='replace').splitlines()
        guard=[x for x in lines if 'Evaluation attempt guard:' in x]
        if len(guard)!=1 or 'enabled=true' not in guard[0] or cutoff.rstrip('0')[:19] not in guard[0]:raise RuntimeError('EVALUATION_GUARD_STARTUP_UNCONFIRMED')
        save('startup-checks.json',{'evaluation_guard':guard,'migration':migration,'raw_logs_saved':False})
        if info('autotrader-frontend-1')!=oldfe or run(['crontab','-l'])!=cron or (APP/'.env').read_bytes()!=newenv:raise RuntimeError('UNRELATED_RUNTIME_CHANGED')
        NEXT.mkdir(mode=0o700)
        for n in list(json.loads(raw)['sources'])+['policy-manifest.json']:
            with (NEXT/n).open('xb') as f:f.write((SOURCE/n).read_bytes())
        cfg95={'batch_name':NEXT.name,'mode':'start','predecessor':'pair95-cont-20261207-r0',
            'interval_budget':'11027.50','live203_reserve':'20050','no_decision_grace_seconds':4200,
            'backend_started_at':b['started'],'frontend_started_at':oldfe['started'],'backend_image':IMAGE,'frontend_image':FE,
            'allow_emergency_escalation':True,'lease':{'holder':'pair95-cont','review_pin':PIN,
            'accepted_product_boot_id':lease['productBootId'],'accepted_kernel_boot_id':lk.read_kernel_boot_id()}}
        cr.validate_run_config(cfg95);cr.check_manifest(NEXT,cfg95)
        with (NEXT/'run-config.json').open('x') as f:json.dump(cfg95,f,indent=2)
        checks,hist=cr.check_start_history(BATCHES/cfg95['predecessor'],cr.PREV_BLOCK_DIR)
        save('fresh-start-preflight.json',{'ok':checks,'history':hist,'pins':cm.pins_ok(cfg95)})
        if not checks or not cm.pins_ok(cfg95):raise RuntimeError('FRESH_START_NOT_READY')
        save('final.json',{'status':'DEPLOYED_ACCEPTED_NEW95_READY_NOT_STARTED','at':now(),'source':NEW,'jar_source':'9c056d605e6cb01f46581ea514c28e155880dbb9',
            'backend':b,'frontend':oldfe,'db':after,'cap':newcap,'lease':lease,'evaluation_cutoff':cutoff,
            'fresh_batch':str(NEXT),'review_pin':PIN,'lease_grants':0,'session_start_requests':0,'cron_unchanged':True})
    except BaseException:
        # No automatic rollback if exposure, source or private settings became uncertain.
        safe=False
        try:
            check=state();safe=(APP/'.env').read_bytes() in (env,newenv)
        except Exception:pass
        save('rollback-boundary.json',{'at':now(),'eligible_empty':safe,'activated':activated,'automatic_rollback':False,
            'reason':'Preserve evidence; explicit fixed recovery required if activation acceptance fails'})
        raise
if __name__=='__main__':
    try:main()
    except BaseException as ex:
        save('error.json',{'status':'ACTIVATION_STOPPED_NO_RETRY','category':type(ex).__name__,
             'reason':str(ex) if isinstance(ex,RuntimeError) else 'WITHHELD','at':now()})
        raise SystemExit(1)
