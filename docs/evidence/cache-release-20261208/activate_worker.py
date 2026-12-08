"""One planned empty #95 stop, backend cache fix activation, and monitored restart preparation.
No #203 control, no session creation/deletion, no automatic rollback or repeated stop/start.
"""
import datetime,hashlib,json,os,pathlib,re,subprocess,sys,time,urllib.parse,urllib.request
R=pathlib.Path(__file__).resolve().parent;B=pathlib.Path.home()/'work-batches';H=B/'ui-adopt-rollout-20261202-r1'
if hashlib.sha256((H/'ui_worker.py').read_bytes()).hexdigest()!='17c3f1d1aa1d5f820702bb7b346b8e14e5e5c90c910f4e14b582e8a1990521f4':raise RuntimeError('HELPER_CHANGED')
sys.path.insert(0,str(H));import ui_worker as u
APP=u.APP;run=u.run;get=u.get;info=u.info
OLD='581994e630a84910d8409d9388114c87774482f1';NEW='d7e582c991c93378849dfb1bf361334f157ffa9d'
OLD_IMAGE='sha256:60c5da7d71441998150d943d1db89b3806bdf9593fd7000292d1487c9ec24c52'
NEW_IMAGE='sha256:a47fa28303ecc5887d312f60fa268d24f84a759f6c7962bb9c2282d075b59bb2'
FE='sha256:0eb3f975295438172062b5e6534695ed77374cfdcf723d57fef5fd480a03fcc5'
OLD_PIN='baf287c60af4c554d471df30aff299e31665627a2e6f349bc8b5b0d0c6f2bd41'
PRED=B/'pair95-cont-20261207-r1';NEXT=B/'pair95-cont-20261208-r1';SOURCE=R/'monitor95'
sha=lambda b:hashlib.sha256(b).hexdigest()
def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def save(n,v):
    with (R/n).open('x') as f:json.dump(v,f,default=str,indent=2);f.flush();os.fsync(f.fileno())
def db():
    return json.loads(u.m.sql_query("""SELECT json_build_object(
 'status',(SELECT status FROM dynamic_session WHERE id=95),'mode',(SELECT trading_mode FROM dynamic_session WHERE id=95),
 'started_epoch',(SELECT extract(epoch from started_at)::text FROM dynamic_session WHERE id=95),
 'orders',(SELECT count(*) FROM "order" WHERE session_kind='DYNAMIC' AND session_id=95),
 'positions',(SELECT count(*) FROM position WHERE session_kind='DYNAMIC' AND session_id=95),
 'cleanup',(SELECT count(*) FROM position_cleanup WHERE session_kind='DYNAMIC' AND session_id=95 AND done_at IS NULL),
 'foreign_running',(SELECT count(*) FROM dynamic_session WHERE trading_mode='REAL' AND status IN ('RUNNING','PAUSED') AND id<>95)+(SELECT count(*) FROM live_trading_session WHERE session_type='REAL' AND status IN ('RUNNING','PAUSED') AND id<>203),
 'live203',(SELECT status FROM live_trading_session WHERE id=203),
 'old94',(SELECT status FROM dynamic_session WHERE id=94),
 'old94_orders',(SELECT json_agg(id ORDER BY id) FROM "order" WHERE session_kind='DYNAMIC' AND session_id=94),
 'failed',(SELECT count(*) FROM flyway_schema_history WHERE NOT success));"""))
def flat(expected_status):
    x=db()
    if x['status']!=expected_status or x['mode']!='REAL' or x['started_epoch']!='1796625431.948852' or any(x[k]!=0 for k in ('orders','positions','cleanup','foreign_running','failed')) or x['live203']!='EMERGENCY_STOPPED' or x['old94']!='STOPPED' or x['old94_orders']!=[12341,12344]:raise RuntimeError('EMPTY95_OR_HISTORY_CHANGED')
    return x
def post_stop(expected):
    path='dynamic-sessions/95/stop?'+urllib.parse.urlencode({'expectedStartedAt':expected})
    req=urllib.request.Request('http://127.0.0.1:8080/api/v1/'+path,data=b'',headers={'Authorization':'Bearer '+u.m.token(),'Content-Type':'application/json'},method='POST')
    with urllib.request.urlopen(req,timeout=45) as z:v=json.load(z)
    if v.get('success') is not True or type(v.get('data')) is not dict:raise RuntimeError('STOP_UNCONFIRMED_NO_RETRY')
    return v['data']
def main():
    os.umask(0o077);save('run-once.json',{'at':now(),'pid':os.getpid()})
    before=flat('RUNNING');oldbe=info('autotrader-backend-1');oldfe=info('autotrader-frontend-1')
    if oldbe!={'image':OLD_IMAGE,'running':True,'started':'2026-12-07T06:34:07.824558018Z','restarts':0} or oldfe['image']!=FE or oldfe['restarts']!=0:raise RuntimeError('RUNTIME_PIN_CHANGED')
    if run(['git','rev-parse','HEAD']).decode().strip()!=OLD or run(['git','status','--porcelain','--untracked-files=no']).strip():raise RuntimeError('OLD_SOURCE_CHANGED')
    cap=get('trading/trial-cost-cap');session=get('dynamic-sessions/95');lease=get('trading/supervision-lease')
    sys.path.insert(0,str(SOURCE));import cont_runner as cr,cont_monitor as cm,pair_ledger as pl,lease_keeper as lk
    problem,usage=pl.check_cap_view(cap)
    if problem or lease.get('configValid') is not True or lease.get('holder')!='pair95-cont' or session.get('status')!='RUNNING' or session.get('availableKrw')!=10000:raise RuntimeError('CAP_OR_LEASE_OR_CASH_CHANGED')
    if sha((PRED/'policy-manifest.json').read_bytes())!=OLD_PIN:raise RuntimeError('OLD_MONITOR_PIN_CHANGED')
    if NEXT.exists():raise RuntimeError('NEXT_BATCH_EXISTS')
    stage=json.loads((B/'cache-isolation-stage-20261208-r1/final.json').read_bytes())
    if stage['image']!=NEW_IMAGE or stage['jar_sha256']!='70a19ef0f57f0012e7c225da8f3f41ea4e9ba0dc3331ed4c436b66deba689b57':raise RuntimeError('STAGED_IMAGE_CHANGED')
    cfg=json.loads(run(u.DC+['config','--format','json']));env=(APP/'.env').read_bytes();cron=run(['crontab','-l'])
    save('before.json',dict(at=now(),db=before,backend=oldbe,frontend=oldfe,cap=cap,env_sha256=sha(env),cron_sha256=sha(cron)))
    (R/'private.env.backup').write_bytes(env);os.chmod(R/'private.env.backup',0o600)
    run(['git','fetch','--quiet','origin','refs/heads/candidate/cache-isolation-581994e6:refs/remotes/origin/candidate/cache-isolation-581994e6'])
    if run(['git','rev-parse','refs/remotes/origin/candidate/cache-isolation-581994e6']).decode().strip()!=NEW:raise RuntimeError('REMOTE_SOURCE_CHANGED')
    if sorted(run(['git','diff','--name-only',OLD,NEW]).decode().splitlines())!=json.loads((R/'source-paths.json').read_bytes()):raise RuntimeError('SCOPE_CHANGED')
    flat('RUNNING');save('stop-sent.json',{'at':now(),'sid':95,'expectedStartedAt':session['startedAt'],'effect':'empty session only; refuse if any orders/positions exist'})
    save('stop-response.json',post_stop(session['startedAt']));flat('STOPPED')
    end=time.monotonic()+240
    while time.monotonic()<end:
        dead,alive=cr.procs_dead(PRED)
        if dead and (PRED/'01-DYNAMIC-95/observer-output/final.json').is_file():break
        time.sleep(2)
    else:raise RuntimeError('OLD_MONITOR_NOT_CLOSED_NO_RETRY')
    NEXT.mkdir(mode=0o700)
    for n in cr.SOURCES:
        if n!='restart-proof.json':
            with (NEXT/n).open('xb') as f:f.write((SOURCE/n).read_bytes())
    blocks=B/'pair95-continuous-blocks'
    proof={'schema':'empty95-planned-restart/1','old_final_sha256':sha((PRED/'01-DYNAMIC-95/observer-output/final.json').read_bytes()),'old_blocks':{p.name:sha(p.read_bytes()) for p in blocks.iterdir() if p.is_file()}}
    with (NEXT/'restart-proof.json').open('x') as f:json.dump(proof,f,sort_keys=True)
    cr.ROOT=NEXT
    ok,hist=cr.check_start_history(PRED,cr.PREV_BLOCK_DIR);save('stopped-history-check.json',{'ok':ok,'history':hist})
    if not ok:raise RuntimeError('STOPPED_HISTORY_REFUSED')
    manifest=cr.manifest_bytes(cr.policy_manifest(NEW,{n:sha((NEXT/n).read_bytes()) for n in cr.SOURCES}))
    with (NEXT/'policy-manifest.json').open('xb') as f:f.write(manifest)
    pin=sha(manifest);save('monitor-fixed.json',{'review_pin':pin,'manifest':json.loads(manifest),'proof':proof})
    pattern=rb'(?m)^(SUPERVISION_LEASE_REVIEW_PIN=)'+OLD_PIN.encode()+rb'(\r?)$'
    newenv,n=re.subn(pattern,lambda m:m[1]+pin.encode()+m[2],env)
    if n!=1 or (APP/'.env').read_bytes()!=env:raise RuntimeError('ENV_PIN_NOT_EXACT')
    save('restart-intent.json',{'at':now(),'source':NEW,'image':NEW_IMAGE,'sid':95,'new_review_pin':pin,'session_stopped_empty':True,'new_run_required':True})
    run(u.DC+['stop','backend'],True)
    if info('autotrader-backend-1')['running'] is not False:raise RuntimeError('BACKEND_NOT_STOPPED')
    run(['git','switch','--detach',NEW],True)
    p=APP/'.env.cache95.uncommitted'
    with p.open('xb') as f:f.write(newenv);f.flush();os.fsync(f.fileno())
    os.chmod(p,0o600);os.replace(p,APP/'.env')
    def comparable(x):
        x=json.loads(json.dumps(x));x['services']['backend']['environment'].pop('TRADING_SUPERVISIONLEASE_REVIEWPIN',None);return x
    if comparable(cfg)!=comparable(json.loads(run(u.DC+['config','--format','json']))):raise RuntimeError('UNRELATED_COMPOSE_CHANGED')
    run(['docker','tag',NEW_IMAGE,'autotrader-backend:latest']);run(u.DC+['up','-d','--no-deps','--no-build','--force-recreate','backend'],True)
    end=time.monotonic()+300
    while time.monotonic()<end:
        b=info('autotrader-backend-1')
        if b['image']!=NEW_IMAGE or b['restarts']!=0:raise RuntimeError('NEW_RUNTIME_FAILED')
        try:
            lease=get('trading/supervision-lease')
            if lease.get('configValid') is True and get('trading/health/exchange').get('status')=='UP':break
        except Exception:pass
        time.sleep(3)
    else:raise RuntimeError('STARTUP_ACCEPT_TIMEOUT')
    after=flat('STOPPED');newcap=get('trading/trial-cost-cap');problem,newusage=pl.check_cap_view(newcap)
    if problem or newusage['bound']!=usage['bound'] or newusage['remaining']!=usage['remaining']:raise RuntimeError('CAP_COST_CHANGED')
    row=lease['targets']
    if lease['holder']!='pair95-cont' or len(row)!=1 or row[0]['target']!='DYNAMIC:95' or row[0]['valid'] is not False or row[0]['remainingMillis']!=0:raise RuntimeError('NEW_LEASE_NOT_EMPTY')
    migration=json.loads(u.m.sql_query("SELECT json_build_object('v97',(SELECT count(*) FROM flyway_schema_history WHERE version='97' AND success),'v98',(SELECT count(*) FROM flyway_schema_history WHERE version='98' AND success),'failed',(SELECT count(*) FROM flyway_schema_history WHERE NOT success),'precision',(SELECT numeric_precision FROM information_schema.columns WHERE table_schema='public' AND table_name='market_data_cache' AND column_name='volume'),'scale',(SELECT numeric_scale FROM information_schema.columns WHERE table_schema='public' AND table_name='market_data_cache' AND column_name='volume'));"))
    if migration!={'v97':1,'v98':1,'failed':0,'precision':38,'scale':8}:raise RuntimeError('V98_NOT_ACCEPTED')
    if info('autotrader-frontend-1')!=oldfe or run(['crontab','-l'])!=cron or (APP/'.env').read_bytes()!=newenv:raise RuntimeError('UNRELATED_RUNTIME_CHANGED')
    cfg95={'batch_name':NEXT.name,'mode':'start','predecessor':PRED.name,'interval_budget':'11027.50','live203_reserve':'20050','no_decision_grace_seconds':4200,
      'backend_started_at':b['started'],'frontend_started_at':oldfe['started'],'backend_image':NEW_IMAGE,'frontend_image':FE,'allow_emergency_escalation':True,
      'lease':{'holder':'pair95-cont','review_pin':pin,'accepted_product_boot_id':lease['productBootId'],'accepted_kernel_boot_id':lk.read_kernel_boot_id()}}
    cr.validate_run_config(cfg95);cr.check_manifest(NEXT,cfg95)
    with (NEXT/'run-config.json').open('x') as f:json.dump(cfg95,f,indent=2)
    ok,hist=cr.check_start_history(PRED,cr.PREV_BLOCK_DIR)
    if not ok or not cm.pins_ok(cfg95):raise RuntimeError('RESTART95_PREFLIGHT_FAILED')
    save('final.json',{'status':'CACHE_RELEASE_ACCEPTED_95_RESTART_READY','at':now(),'source':NEW,'backend':b,'frontend':oldfe,'db':after,'migration':migration,'cap':newcap,'lease':lease,'batch':str(NEXT),'review_pin':pin,'stop_requests':1,'start_requests':0,'lease_grants':0,'live203_controlled':False})
if __name__=='__main__':
    try:main()
    except BaseException as ex:
        save('error.json',{'status':'STOPPED_NO_AUTOMATIC_RETRY_OR_ROLLBACK','at':now(),'error_type':type(ex).__name__,'reason':str(ex) if isinstance(ex,RuntimeError) else 'WITHHELD'});raise SystemExit(1)
