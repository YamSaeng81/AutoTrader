"""One-shot pinned image build and rollout. No trading controls or DB writes."""
import datetime as dt, hashlib, io, json, os, pathlib, subprocess, sys, tarfile, time, urllib.request
from decimal import Decimal as D
ROOT=pathlib.Path(__file__).resolve().parent
APP=pathlib.Path.home()/'crypto_trader/AutoTrader'
OLD='44ab73de7b6458dfcb7a0e50816f31e020286074'
NEW='46e78907884d3664c40094f86e05764f942711c9'
BASE='4af5bf6c4b3cc1bd97f424ccd0160d1fd1f63855'
BE='sha256:7b936521a30cb23e379e904f29e9b331b5b09e3372dd187a0e76233c2ce8351d'
FE='sha256:710131b51c4f5200d53208d50c76b2b19c01d22c7338e9610f402938ae177752'
JAR='b43770def07bf97853e517a1114161c9396034214a026bd1f3f501a91dd0b9f0'
DC=['docker','compose','-f','docker-compose.prod.yml']
sys.path.insert(0,str(pathlib.Path.home()/'work-batches/live-dynamic-20261129-r1'))
import monitor as m

def now():return dt.datetime.now(dt.timezone.utc).isoformat()
def save(name,value):
    tmp=ROOT/(name+'.uncommitted')
    with tmp.open('x') as f:json.dump(value,f,default=str);f.flush();os.fsync(f.fileno())
    if (ROOT/name).exists():raise RuntimeError('RECORD_EXISTS')
    os.rename(tmp,ROOT/name)
def run(args,allow_stderr=False):
    p=subprocess.run(args,cwd=APP,capture_output=True,timeout=90)
    if p.returncode or (p.stderr and not allow_stderr):raise RuntimeError('COMMAND_FAILED_'+args[0].upper())
    return p.stdout
def info(name):
    x=json.loads(run(['docker','inspect',name]))[0]
    return dict(image=x['Image'],started=x['State']['StartedAt'],running=x['State']['Running'],restarts=x['RestartCount'])
def get(path):
    req=urllib.request.Request('http://127.0.0.1:8080/api/v1/'+path,headers={'Authorization':'Bearer '+m.token()})
    with urllib.request.urlopen(req,timeout=15) as z:v=json.load(z)
    if v.get('success') is not True:raise RuntimeError('API_FAILED')
    return v['data']
SQL="""SELECT json_build_object(
 'live203',(SELECT status FROM live_trading_session WHERE id=203 AND session_type='REAL'),
 'dyn94',(SELECT status FROM dynamic_session WHERE id=94 AND trading_mode='REAL'),
 'foreign_running',(SELECT count(*) FROM live_trading_session WHERE session_type='REAL' AND status IN('RUNNING','PAUSED') AND id<>203)+(SELECT count(*) FROM dynamic_session WHERE trading_mode='REAL' AND status IN('RUNNING','PAUSED')),
 'positions',(SELECT count(*) FROM position WHERE session_kind IN('LIVE','DYNAMIC') AND (status IN('OPEN','CLOSING') OR status IS NULL)),
 'active',(SELECT count(*) FROM "order" WHERE session_kind IN('LIVE','DYNAMIC') AND (state IN('PENDING','INTENT_READY','SUBMITTING','UNKNOWN','SUBMITTED','PARTIAL_FILLED') OR state IS NULL)),
 'cleanup',(SELECT count(*) FROM position_cleanup WHERE done_at IS NULL),
 'v96',(SELECT count(*) FROM flyway_schema_history WHERE version='96' AND success AND checksum=-424836241),
 'failed_migrations',(SELECT count(*) FROM flyway_schema_history WHERE NOT success));"""
def state():return json.loads(m.sql_query(SQL))
EXPECTED={'live203':'RUNNING','dyn94':'STOPPED','foreign_running':0,'positions':0,'active':0,'cleanup':0,'v96':1,'failed_migrations':0}
def cap_check(c,exact=True):
    if c.get('enabled') is not True or c.get('configProblem') or c.get('blockingProblem') or c.get('rowProblem'):raise RuntimeError('CAP_INVALID')
    if D(str(c.get('capKrw')))!=50000 or D(str(c.get('priorKrw')))!=D('9954.18210375') or D(str(c.get('feeRate')))!=D('.0025') or c.get('epoch')!='2026-10-30T04:16:58Z' or c.get('nonMembers')!='REJECT':raise RuntimeError('CAP_SETTINGS_CHANGED')
    if sorted((x.get('kind'),x.get('id')) for x in c['members'])!=sorted([('LIVE',203),('LIVE',215),('DYNAMIC',94)]) or not all(x.get('memberValid') for x in c['members']):raise RuntimeError('CAP_MEMBERS_CHANGED')
    u=c['usage']
    if u['unconfirmedRows']!=0 or u['exceeded']:raise RuntimeError('CAP_UNCONFIRMED')
    if exact and (D(str(u['confirmedKrw']))!=D('15456.93132836') or D(str(u['boundKrw']))!=D('15467.93210375')):raise RuntimeError('CAP_SPENDING_CHANGED')
def safe_before():
    if state()!=EXPECTED:raise RuntimeError('REAL_STATE_CHANGED')
    cap_check(get('trading/trial-cost-cap'))
def build(tag,context,logname,offline=False):
    args=['docker','build','--pull=false']+(['--network=none'] if offline else [])+['-t',tag,str(context)]
    with (ROOT/logname).open('xb') as log:
        p=subprocess.run(args,cwd=APP,stdout=log,stderr=subprocess.STDOUT,env=dict(os.environ,DOCKER_BUILDKIT='0'))
    save(logname+'.exit.json',{'rc':p.returncode,'at':now()})
    if p.returncode:raise RuntimeError('IMAGE_BUILD_FAILED')
    return run(['docker','image','inspect','--format','{{.Id}}',tag]).decode().strip()

def main():
    os.umask(0o077)
    with (ROOT/'run-once').open('x') as f:f.write(str(os.getpid()))
    if hashlib.sha256((ROOT/'candidate.jar').read_bytes()).hexdigest()!=JAR:raise RuntimeError('JAR_CHANGED')
    b=info('autotrader-backend-1');fe=info('autotrader-frontend-1')
    if b!={'image':BE,'started':'2026-11-30T07:36:42.351407794Z','running':True,'restarts':0} or fe['image']!=FE or not fe['running'] or fe['restarts']:raise RuntimeError('RUNTIME_CHANGED')
    if run(['git','rev-parse','HEAD']).decode().strip()!=OLD or run(['git','status','--porcelain','--untracked-files=no']).strip():raise RuntimeError('SOURCE_CHANGED')
    oldfinal=json.loads((pathlib.Path.home()/'work-batches/pair94-20261201-r1/final.json').read_text())
    if oldfinal.get('status')!='COMPLETE' or oldfinal.get('gate')!='PASS' or not all(v is True or v=='MATCH' for v in oldfinal['checks'].values()):raise RuntimeError('DYN94_NOT_RECONCILED')
    safe_before()
    env=(APP/'.env').read_bytes();cfg=json.loads(run(DC+['config','--format','json']))
    cron=run(['crontab','-l'])
    save('before.json',dict(at=now(),backend=b,frontend=fe,source=OLD,new=NEW,db=state(),env_sha256=hashlib.sha256(env).hexdigest(),cron_sha256=hashlib.sha256(cron).hexdigest()))
    # These backups may contain credentials and stay on the server only.
    (ROOT/'private.env.backup').write_bytes(env);os.chmod(ROOT/'private.env.backup',0o600)
    run(['git','fetch','--quiet','origin','refs/heads/candidate/paper-history-readability-4af5bf6c:refs/remotes/origin/candidate/paper-history-readability-4af5bf6c'])
    if run(['git','rev-parse','refs/remotes/origin/candidate/paper-history-readability-4af5bf6c']).decode().strip()!=NEW:raise RuntimeError('REMOTE_REF_CHANGED')
    if run(['git','diff',BASE,NEW,'--','web-api','core-engine','exchange-adapter','strategy-lib','docker-compose.prod.yml']).strip():raise RuntimeError('BACKEND_DIFFERENT_FROM_VALIDATED')
    if run(['git','diff',OLD,NEW,'--','docker-compose.prod.yml','web-api/src/main/resources','core-engine/src/main','exchange-adapter/src/main','strategy-lib/src/main']).strip():raise RuntimeError('UNEXPECTED_CONFIG_DIFF')
    tags=dict(x.rsplit(' ',1) for x in run(['docker','image','ls','--no-trunc','--format','{{.Repository}}:{{.Tag}} {{.ID}}']).decode().splitlines())
    for keep,image in [('autotrader-backend:deleteguard-base-44ab',BE),('autotrader-frontend:deleteguard-base-44ab',FE)]:
        if keep in tags and tags[keep]!=image:raise RuntimeError('KEEP_TAG_CONFLICT')
        if keep not in tags:run(['docker','tag',image,keep])
    bt='autotrader-backend:deleteguard-4af5bf6c';ft='autotrader-frontend:paperhistory-46e78907'
    if bt in tags or ft in tags:raise RuntimeError('TARGET_TAG_EXISTS_NO_REBUILD')
    bc=ROOT/'backend-context';bc.mkdir()
    os.link(ROOT/'candidate.jar',bc/'candidate.jar')
    (bc/'Dockerfile').write_text('FROM autotrader-backend:deleteguard-base-44ab\nCOPY candidate.jar /app/app.jar\n')
    (bc/'.dockerignore').write_text('*\n!Dockerfile\n!candidate.jar\n')
    bi=build(bt,bc,'backend-build.log',True)
    old=json.loads(run(['docker','image','inspect',BE]))[0];new=json.loads(run(['docker','image','inspect',bi]))[0]
    if new['Config']!=old['Config']:raise RuntimeError('BACKEND_RUNTIME_CONFIG_CHANGED')
    if new['RootFS']['Layers'][:len(old['RootFS']['Layers'])]!=old['RootFS']['Layers']:raise RuntimeError('BACKEND_RUNTIME_BASE_CHANGED')
    cid=run(['docker','create',bi]).decode().strip()
    try:run(['docker','cp',cid+':/app/app.jar',str(ROOT/'image.jar')])
    finally:run(['docker','rm',cid])
    if hashlib.sha256((ROOT/'image.jar').read_bytes()).hexdigest()!=JAR:raise RuntimeError('IMAGE_JAR_CHANGED')
    ctx=ROOT/'frontend-context';ctx.mkdir()
    blob=run(['git','archive',NEW,'crypto-trader-frontend'])
    with tarfile.open(fileobj=io.BytesIO(blob)) as tar:
        for x in tar.getmembers():
            p=pathlib.PurePosixPath(x.name)
            if p.is_absolute() or '..' in p.parts or x.issym() or x.islnk() or any(y.startswith('.env') for y in p.parts):raise RuntimeError('UNSAFE_ARCHIVE')
        tar.extractall(ctx)
    fi=build(ft,ctx/'crypto-trader-frontend','frontend-build.log')
    save('stage-final.json',dict(status='BOTH_IMAGES_STAGED',backend_image=bi,frontend_image=fi,backend_jar=JAR,source=NEW,at=now()))
    if info('autotrader-backend-1')!=b or info('autotrader-frontend-1')!=fe:raise RuntimeError('RUNTIME_CHANGED_DURING_BUILD')
    safe_before()
    if (APP/'.env').read_bytes()!=env or json.loads(run(DC+['config','--format','json']))!=cfg or run(['crontab','-l'])!=cron:raise RuntimeError('SETTINGS_CHANGED')
    # Restart existing RUNNING203 in place; never invoke start/stop or create sessions.
    try:
        run(['git','switch','--detach',NEW],True)
        if (APP/'.env').read_bytes()!=env or json.loads(run(DC+['config','--format','json']))!=cfg:raise RuntimeError('COMPOSE_CHANGED')
        safe_before()
        save('activation-intent.json',dict(at=now(),backend_image=bi,frontend_image=fi))
        run(['docker','tag',bi,'autotrader-backend:latest'])
        run(DC+['up','-d','--no-deps','--no-build','backend'],True)
        end=time.monotonic()+240
        while time.monotonic()<end:
            a=info('autotrader-backend-1')
            if a['image']!=bi or a['restarts']:raise RuntimeError('NEW_BACKEND_FAILED')
            try:
                cap=get('trading/trial-cost-cap');cap_check(cap)
                if get('trading/health/exchange').get('status')=='UP':break
            except Exception:pass
            time.sleep(3)
        else:raise RuntimeError('BACKEND_HEALTH_TIMEOUT')
        if state()!=EXPECTED:raise RuntimeError('STATE_CHANGED_AFTER_RESTART')
        run(['docker','tag',fi,'autotrader-frontend:latest'])
        run(DC+['up','-d','--no-deps','--no-build','frontend'],True)
        end=time.monotonic()+90
        while time.monotonic()<end:
            f=info('autotrader-frontend-1')
            if f['image']!=fi or f['restarts']:raise RuntimeError('NEW_FRONTEND_FAILED')
            try:
                with urllib.request.urlopen('http://127.0.0.1:3000/login',timeout=5) as z:
                    if z.status==200:break
            except Exception:pass
            time.sleep(2)
        else:raise RuntimeError('FRONTEND_HEALTH_TIMEOUT')
        cap=get('trading/trial-cost-cap');cap_check(cap)
        orders={}
        for name,path in [('live','trading/sessions/203/orders?page=0&size=20&sort=createdAt,desc'),('dynamic','dynamic-sessions/94/orders?page=0&size=20&sort=createdAt,desc')]:
            data=get(path);rows=data.get('content')
            if not isinstance(rows,list) or any({'responseJson','failedReason','exchangeOrderId','intentOwner','clientOrderId'}.intersection(x) for x in rows):raise RuntimeError('ORDER_DTO_CONTRACT_FAILED')
            orders[name]=len(rows)
        if (APP/'.env').read_bytes()!=env or json.loads(run(DC+['config','--format','json']))!=cfg or run(['crontab','-l'])!=cron:raise RuntimeError('UNRELATED_SETTINGS_CHANGED')
        save('final.json',dict(status='DEPLOYED_API_ACCEPTED',source=NEW,backend_product=BASE,backend=info('autotrader-backend-1'),frontend=info('autotrader-frontend-1'),jar_sha256=JAR,cap=cap,db=state(),order_rows=orders,env_unchanged=True,compose_unchanged=True,cron_unchanged=True,trading_controls=0,at=now(),browser_visual_pending=True))
    except Exception:
        # A failed activation rolls back only while there is still no real exposure.
        if state()==EXPECTED and (APP/'.env').read_bytes()==env:
            run(['git','switch','--detach',OLD],True)
            run(['docker','tag',BE,'autotrader-backend:latest']);run(['docker','tag',FE,'autotrader-frontend:latest'])
            run(DC+['up','-d','--no-deps','--no-build','backend','frontend'],True)
            save('rollback.json',dict(status='OLD_IMAGES_RESTORED_HEALTH_NOT_YET_ACCEPTED',at=now()))
        else:save('rollback-hold.json',dict(reason='EXPOSURE_OR_ENV_CHANGED_NO_AUTOMATIC_ROLLBACK',at=now()))
        raise

if __name__=='__main__':
    try:main()
    except Exception as e:
        save('error.json',dict(status='ROLLOUT_STOPPED',category=type(e).__name__,reason=str(e) if str(e).isupper() else 'WITHHELD',at=now(),automatic_retry=False))
        raise SystemExit(1)
