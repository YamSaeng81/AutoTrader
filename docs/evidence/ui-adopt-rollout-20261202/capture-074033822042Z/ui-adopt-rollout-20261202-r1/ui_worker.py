"""One-shot UI image deployment and lease-pin maintenance. No trading/lease POSTs. Unique module name avoids legacy helper collision."""
import copy,datetime as dt,hashlib,io,json,os,pathlib,re,subprocess,sys,tarfile,time,urllib.request
ROOT=pathlib.Path(__file__).resolve().parent
PRIOR=pathlib.Path.home()/'work-batches/supervised-rollout-20261202-r1'
if hashlib.sha256((PRIOR/'rollout_worker.py').read_bytes()).hexdigest()!='24afff4b8025b82a06569822f64bb33834bd9552f1a809d8981433b1b124a1b3':raise RuntimeError('PRIOR_HELPER_CHANGED')
sys.path.insert(0,str(PRIOR));import rollout_worker as w
APP=w.APP;DC=w.DC;m=w.m;run=w.run;info=w.info;get=w.get;cap_check=w.cap_check
NEW='43e13c767ed63e83ba46cfc97c2ab344bc03fcaf'
OLD='48f441098fbb09ac4a0998113b5ff6cb4a9ce3cf'
BE='sha256:f4ab5abff9d16221c1f42e66398482b6284818009734eaa6e94d0f7e6d7dfef2'
FE='sha256:43a1daa19974937133c050cb031c09fdca2bd22d705c8d21840d52c66000ed21'
PIN='a1d5895c8a6ab856bcafd10fbc8d8ff89ad9c89055d5b83b8483f03d16cf2522'
OLDPIN='0cd03c4ac156384bff020c8b84d81ee7726d0585b3a9a551b5ea298e6bf62368'
BRANCH='candidate/ui-supervision-lease-48f44109'
TAG='autotrader-frontend:lease-ui-43e13c76'
EXPECTED={'live203':'RUNNING','dyn94':'RUNNING','started_epoch':'1796182967.594155','live_orders':0,'dyn_orders':2,
          'positions':0,'active':0,'pending':0,'cleanup':0,'foreign_running':0,'v96':1,'failed':0}
SQL="""SELECT json_build_object(
 'live203',(SELECT status FROM live_trading_session WHERE id=203 AND session_type='REAL'),
 'dyn94',(SELECT status FROM dynamic_session WHERE id=94 AND trading_mode='REAL'),
 'started_epoch',(SELECT extract(epoch from started_at)::text FROM dynamic_session WHERE id=94),
 'live_orders',(SELECT count(*) FROM "order" WHERE session_kind='LIVE' AND session_id=203),
 'dyn_orders',(SELECT count(*) FROM "order" WHERE session_kind='DYNAMIC' AND session_id=94),
 'positions',(SELECT count(*) FROM position WHERE session_kind IN('LIVE','DYNAMIC') AND (status IN('OPEN','CLOSING') OR status IS NULL)),
 'active',(SELECT count(*) FROM "order" WHERE session_kind IN('LIVE','DYNAMIC') AND (state IN('FILLED','CANCELLED','FAILED')) IS NOT TRUE),
 'pending',(SELECT count(*) FROM "order" WHERE session_kind IN('LIVE','DYNAMIC') AND fill_accounting_pending),
 'cleanup',(SELECT count(*) FROM position_cleanup WHERE done_at IS NULL),
 'foreign_running',(SELECT count(*) FROM live_trading_session WHERE session_type='REAL' AND status IN('RUNNING','PAUSED') AND id<>203)+(SELECT count(*) FROM dynamic_session WHERE trading_mode='REAL' AND status IN('RUNNING','PAUSED') AND id<>94),
 'v96',(SELECT count(*) FROM flyway_schema_history WHERE version='96' AND success AND checksum=-424836241),
 'failed',(SELECT count(*) FROM flyway_schema_history WHERE NOT success));"""
def now():return dt.datetime.now(dt.timezone.utc).isoformat()
def save(name,v):
    p=ROOT/name;t=ROOT/(name+'.uncommitted')
    with t.open('x') as f:json.dump(v,f,default=str);f.flush();os.fsync(f.fileno())
    if p.exists():raise RuntimeError('RECORD_EXISTS')
    os.rename(t,p)
def state():return json.loads(m.sql_query(SQL))
def lease_check(v):return w.lease_check(v)
def safe():
    if state()!=EXPECTED:raise RuntimeError('REAL_STATE_CHANGED')
    cap_check(get('trading/trial-cost-cap'));lease_check(get('trading/supervision-lease'))
def config_without_pin(c):
    c=copy.deepcopy(c);c['services']['backend']['environment'].pop('TRADING_SUPERVISIONLEASE_REVIEWPIN',None);return c
def patched_env(raw):
    pattern=rb'(?m)^(SUPERVISION_LEASE_REVIEW_PIN=)'+OLDPIN.encode()+rb'(\r?)$'
    result,n=re.subn(pattern,lambda m:m[1]+PIN.encode()+m[2],raw)
    if n!=1:raise RuntimeError('PIN_ENV_NOT_EXACTLY_ONCE')
    return result
def swap_env(raw,name):
    p=APP/name
    with p.open('xb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
    os.chmod(p,0o600);os.replace(p,APP/'.env')
def authenticated_reads():
    x=json.loads(run(['docker','inspect','autotrader-frontend-1']))[0]
    secret=dict(x.split('=',1) for x in x['Config']['Env']).get('AUTH_SECRET')
    if not secret:raise RuntimeError('FRONTEND_AUTH_MISSING')
    rows=[]
    for path in ['/trading/203','/trading/dynamic/94','/api/proxy/api/v1/trading/trial-cost-cap','/api/proxy/api/v1/trading/supervision-lease','/api/proxy/api/v1/trading/sessions/203/orders?page=0&size=20','/api/proxy/api/v1/dynamic-sessions/94/orders?page=0&size=20']:
        req=urllib.request.Request('http://127.0.0.1:3000'+path,headers={'Cookie':'auth_session='+secret})
        with urllib.request.urlopen(req,timeout=20) as z:b=z.read();status=z.status;url=z.geturl()
        if status!=200 or '/login' in url:raise RuntimeError('AUTHENTICATED_GET_FAILED')
        if '/api/proxy/' in path:
            v=json.loads(b)
            if v.get('success') is not True:raise RuntimeError('PROXY_API_FAILED')
            if 'trial-cost-cap' in path:cap_check(v['data'])
            elif 'supervision-lease' in path:lease_check(v['data'])
            else:
                orders=v['data'].get('content')
                if not isinstance(orders,list) or any({'responseJson','failedReason','exchangeOrderId','intentOwner','clientOrderId'}.intersection(o) for o in orders):raise RuntimeError('PRIVATE_ORDER_FIELD')
        rows.append({'path':path,'status':status,'bytes':len(b)})
    return rows
def main():
    os.umask(0o077)
    with (ROOT/'run-once').open('x') as f:f.write(str(os.getpid()))
    contract=json.loads((ROOT/'contract.json').read_text())
    if contract['product_commit']!=NEW or contract['final_combined_review_pin']!=PIN:raise RuntimeError('CONTRACT_CHANGED')
    be=info('autotrader-backend-1');fe=info('autotrader-frontend-1')
    if be!={'image':BE,'started':'2026-12-02T02:12:07.206636238Z','running':True,'restarts':0} or fe!={'image':FE,'started':'2026-12-02T02:12:27.013792532Z','running':True,'restarts':0}:raise RuntimeError('RUNTIME_CHANGED')
    if run(['git','rev-parse','HEAD']).decode().strip()!=OLD or run(['git','status','--porcelain','--untracked-files=no']).strip():raise RuntimeError('SOURCE_CHANGED')
    safe();w.single_backend()
    env=(APP/'.env').read_bytes();newenv=patched_env(env);cfg=json.loads(run(DC+['config','--format','json']));cron=run(['crontab','-l'])
    if cfg['services']['backend']['environment'].get('TRADING_SUPERVISIONLEASE_REVIEWPIN')!=OLDPIN:raise RuntimeError('OLD_COMPOSE_PIN_CHANGED')
    save('before.json',dict(at=now(),backend=be,frontend=fe,source=OLD,db=state(),env_sha256=hashlib.sha256(env).hexdigest(),cron_sha256=hashlib.sha256(cron).hexdigest()))
    (ROOT/'private.env.backup').write_bytes(env);os.chmod(ROOT/'private.env.backup',0o600)
    run(['git','fetch','--quiet','origin','refs/heads/'+BRANCH+':refs/remotes/origin/'+BRANCH])
    if run(['git','rev-parse','refs/remotes/origin/'+BRANCH]).decode().strip()!=NEW:raise RuntimeError('REMOTE_REF_CHANGED')
    if run(['git','diff','--name-only',OLD,NEW]).decode().splitlines()!=contract['frontend_diff_paths']:raise RuntimeError('SOURCE_DIFF_CHANGED')
    tags=dict(x.rsplit(' ',1) for x in run(['docker','image','ls','--no-trunc','--format','{{.Repository}}:{{.Tag}} {{.ID}}']).decode().splitlines())
    if TAG in tags:raise RuntimeError('TARGET_TAG_EXISTS_NO_REBUILD')
    for tag,img in [('autotrader-backend:adopt-base-48f44109',BE),('autotrader-frontend:adopt-base-48f44109',FE)]:
        if tag in tags and tags[tag]!=img:raise RuntimeError('KEEP_TAG_CONFLICT')
        if tag not in tags:run(['docker','tag',img,tag])
    ctx=ROOT/'frontend-context';ctx.mkdir()
    with tarfile.open(fileobj=io.BytesIO(run(['git','archive',NEW,'crypto-trader-frontend']))) as tar:
        for item in tar.getmembers():
            p=pathlib.PurePosixPath(item.name)
            if p.is_absolute() or '..' in p.parts or item.issym() or item.islnk() or any(x.startswith('.env') for x in p.parts):raise RuntimeError('UNSAFE_ARCHIVE')
        tar.extractall(ctx,filter='data')
    with (ROOT/'frontend-build.log').open('xb') as log:
        p=subprocess.run(['docker','build','--pull=false','-t',TAG,str(ctx/'crypto-trader-frontend')],cwd=APP,stdout=log,stderr=subprocess.STDOUT,env=dict(os.environ,DOCKER_BUILDKIT='0'))
    save('build-exit.json',{'rc':p.returncode,'at':now()})
    if p.returncode:raise RuntimeError('FRONTEND_BUILD_FAILED')
    fi=run(['docker','image','inspect','--format','{{.Id}}',TAG]).decode().strip()
    save('stage-final.json',dict(status='FRONTEND_IMAGE_STAGED',backend_image=BE,frontend_image=fi,source=NEW,at=now()))
    if info('autotrader-backend-1')!=be or info('autotrader-frontend-1')!=fe:raise RuntimeError('RUNTIME_CHANGED_DURING_BUILD')
    safe()
    if (APP/'.env').read_bytes()!=env or json.loads(run(DC+['config','--format','json']))!=cfg or run(['crontab','-l'])!=cron:raise RuntimeError('SETTINGS_CHANGED')
    activation=False
    try:
        run(['git','switch','--detach',NEW],True);swap_env(newenv,'.env.adopt.uncommitted')
        cfgnew=json.loads(run(DC+['config','--format','json']))
        if config_without_pin(cfgnew)!=config_without_pin(cfg) or cfgnew['services']['backend']['environment'].get('TRADING_SUPERVISIONLEASE_REVIEWPIN')!=PIN:raise RuntimeError('UNRELATED_CONFIG_CHANGED')
        safe();save('activation-intent.json',dict(at=now(),source=NEW,pin=PIN,backend_image=BE,frontend_image=fi))
        activation=True;run(['docker','tag',BE,'autotrader-backend:latest']);run(DC+['up','-d','--no-deps','--no-build','--force-recreate','backend'],True)
        end=time.monotonic()+240
        while time.monotonic()<end:
            b=info('autotrader-backend-1')
            if b['image']!=BE or b['restarts']:raise RuntimeError('BACKEND_RUNTIME_FAILED')
            try:
                safe()
                if get('trading/health/exchange').get('status')=='UP':break
            except Exception:pass
            time.sleep(3)
        else:raise RuntimeError('BACKEND_ACCEPT_TIMEOUT')
        run(['docker','tag',fi,'autotrader-frontend:latest']);run(DC+['up','-d','--no-deps','--no-build','frontend'],True)
        end=time.monotonic()+90
        while time.monotonic()<end:
            f=info('autotrader-frontend-1')
            if f['image']!=fi or f['restarts']:raise RuntimeError('FRONTEND_RUNTIME_FAILED')
            try:
                with urllib.request.urlopen('http://127.0.0.1:3000/login',timeout=5) as z:
                    if z.status==200:break
            except Exception:pass
            time.sleep(2)
        else:raise RuntimeError('FRONTEND_ACCEPT_TIMEOUT')
        safe();checks=authenticated_reads();w.single_backend()
        if (APP/'.env').read_bytes()!=newenv or json.loads(run(DC+['config','--format','json']))!=cfgnew or run(['crontab','-l'])!=cron:raise RuntimeError('UNRELATED_SETTINGS_CHANGED')
        save('final.json',dict(status='DEPLOYED_API_ACCEPTED',at=now(),source=NEW,backend_product=OLD,backend=info('autotrader-backend-1'),frontend=info('autotrader-frontend-1'),
             review_pin=PIN,lease=get('trading/supervision-lease'),kernel_boot_id=pathlib.Path('/proc/sys/kernel/random/boot_id').read_text().strip(),
             cap=get('trading/trial-cost-cap'),db=state(),checks=checks,backend_rebuilt=False,env_changed_keys=['SUPERVISION_LEASE_REVIEW_PIN'],cron_unchanged=True,
             lease_grants=0,trading_controls=0,browser_visual_checked=False,startup_error_review_pending=True))
    except Exception:
        try:empty=state()==EXPECTED
        except Exception:empty=False
        if empty and (APP/'.env').read_bytes() in (env,newenv):
            swap_env(env,'.env.adopt.rollback');run(['git','switch','--detach',OLD],True)
            if activation:
                run(['docker','tag',BE,'autotrader-backend:latest']);run(['docker','tag',FE,'autotrader-frontend:latest']);run(DC+['up','-d','--no-deps','--no-build','--force-recreate','backend','frontend'],True)
            save('rollback.json',dict(status='OLD_SETTINGS_RESTORED_HEALTH_UNCONFIRMED',at=now()))
        else:save('rollback-hold.json',dict(reason='EXPOSURE_OR_STATE_OR_ENV_CHANGED_NO_AUTO_ROLLBACK',at=now()))
        raise
if __name__=='__main__':
    try:main()
    except Exception as e:
        save('error.json',dict(status='ROLLOUT_STOPPED',category=type(e).__name__,reason=str(e) if str(e).isupper() else 'WITHHELD',at=now(),automatic_retry=False))
        raise SystemExit(1)
