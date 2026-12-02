"""Pinned one-shot rollout. No session start/stop/order calls. Private backup stays on server."""
import copy,datetime as dt,hashlib,io,json,os,pathlib,re,subprocess,sys,tarfile,time,urllib.request
ROOT=pathlib.Path(__file__).resolve().parent
PRIOR=pathlib.Path.home()/'work-batches/deleteguard-rollout-20261201-r1'
if hashlib.sha256((PRIOR/'worker.py').read_bytes()).hexdigest()!='a3c33a82fddcfd8fa88c4e804a4927b26e3ae440c3fac3f29888d0d91fcda887':raise RuntimeError('PRIOR_HELPER_CHANGED')
sys.path.insert(0,str(PRIOR))
import worker as old
APP=old.APP;DC=old.DC;m=old.m
run=old.run;info=old.info;get=old.get;cap_check=old.cap_check
NEW='48f441098fbb09ac4a0998113b5ff6cb4a9ce3cf'
OLD='46e78907884d3664c40094f86e05764f942711c9'
BRANCH='integration/supervised-ruleset5-20261202'
BE='sha256:1c25538fc21c418a1a9127676ee5dd07dd93449daa56e7146bfc47803d432277'
FE='sha256:caadedb6ece7ff54baacb2618df8c1c65e36fe88befed5296f51e5714669499e'
PIN='0cd03c4ac156384bff020c8b84d81ee7726d0585b3a9a551b5ea298e6bf62368'
ENV={'SUPERVISION_LEASE_MEMBERS':'DYNAMIC:94','SUPERVISION_LEASE_HOLDER':'pair94-cont',
     'SUPERVISION_LEASE_REVIEW_PIN':PIN,'SUPERVISION_LEASE_SETTLE_GRACE_SECONDS':'900'}
PASS_ENV={'TRADING_SUPERVISIONLEASE_MEMBERS':'DYNAMIC:94','TRADING_SUPERVISIONLEASE_HOLDER':'pair94-cont',
          'TRADING_SUPERVISIONLEASE_REVIEWPIN':PIN,'TRADING_SUPERVISIONLEASE_SETTLEGRACESECONDS':'900'}

def now():return dt.datetime.now(dt.timezone.utc).isoformat()
def save(name,value):
    p=ROOT/name;t=ROOT/(name+'.uncommitted')
    with t.open('x') as f:json.dump(value,f,default=str);f.flush();os.fsync(f.fileno())
    if p.exists():raise RuntimeError('RECORD_EXISTS')
    os.rename(t,p)
def state():return old.state()
def safe():
    if state()!=old.EXPECTED:raise RuntimeError('REAL_STATE_CHANGED')
    cap_check(get('trading/trial-cost-cap'))
def single_backend():
    names=run(['docker','ps','--filter','label=com.docker.compose.project=autotrader','--filter',
               'label=com.docker.compose.service=backend','--format','{{.Names}}']).decode().splitlines()
    if names!=['autotrader-backend-1']:raise RuntimeError('BACKEND_INSTANCE_COUNT_INVALID')
    return len(names)
def cfg_without_lease(c):
    c=copy.deepcopy(c);e=c['services']['backend']['environment']
    for k in PASS_ENV:e.pop(k,None)
    return c
def lease_check(v):
    if (v.get('enabled') is not True or v.get('configValid') is not True or v.get('configProblem')
        or v.get('holder')!='pair94-cont' or v.get('settleGraceSeconds')!=900 or v.get('ttlMaxSeconds')!=90):
        raise RuntimeError('LEASE_SETTINGS_NOT_ACCEPTED')
    t=v.get('targets')
    if not isinstance(t,list) or len(t)!=1 or t[0].get('target')!='DYNAMIC:94' or t[0].get('valid') is not False or t[0].get('renewCount') is not None:
        raise RuntimeError('LEASE_NOT_ABSENT_AFTER_BOOT')
    if not re.fullmatch(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}',v.get('productBootId','')):raise RuntimeError('LEASE_BOOT_INVALID')
def build(tag,ctx,logname,offline=False):
    with (ROOT/logname).open('xb') as log:
        p=subprocess.run(['docker','build','--pull=false']+(['--network=none'] if offline else [])+['-t',tag,str(ctx)],
            cwd=APP,stdout=log,stderr=subprocess.STDOUT,env=dict(os.environ,DOCKER_BUILDKIT='0'))
    save(logname+'.exit.json',{'rc':p.returncode,'at':now()})
    if p.returncode:raise RuntimeError('IMAGE_BUILD_FAILED')
    return run(['docker','image','inspect','--format','{{.Id}}',tag]).decode().strip()

def main():
    os.umask(0o077)
    with (ROOT/'run-once').open('x') as f:f.write(str(os.getpid()))
    contract=json.loads((ROOT/'validated-artifact.json').read_bytes());jar=ROOT/'candidate.jar'
    if contract['product']!=NEW or contract['review_pin']!=PIN or hashlib.sha256(jar.read_bytes()).hexdigest()!=contract['jar_sha256']:
        raise RuntimeError('ARTIFACT_CONTRACT_MISMATCH')
    be=info('autotrader-backend-1');fe=info('autotrader-frontend-1')
    if be!={'image':BE,'started':'2026-12-01T08:04:03.280601224Z','running':True,'restarts':0} or fe!={'image':FE,'started':'2026-12-01T08:04:22.937081426Z','running':True,'restarts':0}:
        raise RuntimeError('RUNTIME_CHANGED')
    if run(['git','rev-parse','HEAD']).decode().strip()!=OLD or run(['git','status','--porcelain','--untracked-files=no']).strip():raise RuntimeError('SOURCE_CHANGED')
    safe();single_backend()
    env=(APP/'.env').read_bytes();cfg=json.loads(run(DC+['config','--format','json']));cron=run(['crontab','-l'])
    if any(re.search(rb'^\s*'+k.encode()+rb'\s*=',env,re.M) for k in ENV):raise RuntimeError('LEASE_ENV_ALREADY_PRESENT')
    if any(k in cfg['services']['backend']['environment'] for k in PASS_ENV):raise RuntimeError('LEASE_ALREADY_IN_COMPOSE')
    save('before.json',dict(at=now(),backend=be,frontend=fe,source=OLD,db=state(),env_sha256=hashlib.sha256(env).hexdigest(),cron_sha256=hashlib.sha256(cron).hexdigest()))
    (ROOT/'private.env.backup').write_bytes(env);os.chmod(ROOT/'private.env.backup',0o600)
    run(['git','fetch','--quiet','origin','refs/heads/'+BRANCH+':refs/remotes/origin/'+BRANCH])
    if run(['git','rev-parse','refs/remotes/origin/'+BRANCH]).decode().strip()!=NEW:raise RuntimeError('REMOTE_REF_CHANGED')
    paths=run(['git','diff','--name-only',OLD,NEW]).decode().splitlines()
    if sorted(paths)!=contract['changed_paths']:raise RuntimeError('SOURCE_DIFF_CHANGED')
    tags=dict(x.rsplit(' ',1) for x in run(['docker','image','ls','--no-trunc','--format','{{.Repository}}:{{.Tag}} {{.ID}}']).decode().splitlines())
    for tag,img in [('autotrader-backend:lease-base-46e78907',BE),('autotrader-frontend:lease-base-46e78907',FE)]:
        if tag in tags and tags[tag]!=img:raise RuntimeError('KEEP_TAG_CONFLICT')
        if tag not in tags:run(['docker','tag',img,tag])
    bt='autotrader-backend:supervised-48f44109';ft='autotrader-frontend:supervised-48f44109'
    if bt in tags or ft in tags:raise RuntimeError('TARGET_IMAGE_EXISTS_NO_REBUILD')
    bc=ROOT/'backend-context';bc.mkdir();os.link(jar,bc/'candidate.jar')
    (bc/'Dockerfile').write_text('FROM autotrader-backend:lease-base-46e78907\nCOPY candidate.jar /app/app.jar\n')
    (bc/'.dockerignore').write_text('*\n!Dockerfile\n!candidate.jar\n')
    bi=build(bt,bc,'backend-build.log',True)
    b0=json.loads(run(['docker','image','inspect',BE]))[0];b1=json.loads(run(['docker','image','inspect',bi]))[0]
    if b0['Config']!=b1['Config'] or b1['RootFS']['Layers'][:len(b0['RootFS']['Layers'])]!=b0['RootFS']['Layers']:raise RuntimeError('BACKEND_RUNTIME_BASE_CHANGED')
    cid=run(['docker','create',bi]).decode().strip()
    try:run(['docker','cp',cid+':/app/app.jar',str(ROOT/'image.jar')])
    finally:run(['docker','rm',cid])
    if hashlib.sha256((ROOT/'image.jar').read_bytes()).hexdigest()!=contract['jar_sha256']:raise RuntimeError('IMAGE_JAR_CHANGED')
    ctx=ROOT/'frontend-context';ctx.mkdir()
    with tarfile.open(fileobj=io.BytesIO(run(['git','archive',NEW,'crypto-trader-frontend']))) as tar:
        for member in tar.getmembers():
            p=pathlib.PurePosixPath(member.name)
            if p.is_absolute() or '..' in p.parts or member.issym() or member.islnk() or any(x.startswith('.env') for x in p.parts):raise RuntimeError('UNSAFE_ARCHIVE')
        tar.extractall(ctx)
    fi=build(ft,ctx/'crypto-trader-frontend','frontend-build.log')
    save('stage-final.json',dict(status='BOTH_IMAGES_STAGED',source=NEW,backend_image=bi,frontend_image=fi,jar_sha256=contract['jar_sha256'],at=now()))
    if info('autotrader-backend-1')!=be or info('autotrader-frontend-1')!=fe:raise RuntimeError('RUNTIME_CHANGED_DURING_BUILD')
    safe()
    if (APP/'.env').read_bytes()!=env or json.loads(run(DC+['config','--format','json']))!=cfg or run(['crontab','-l'])!=cron:raise RuntimeError('SETTINGS_CHANGED')
    activation=False
    try:
        run(['git','switch','--detach',NEW],True)
        addition=('\n'+'\n'.join(k+'='+v for k,v in ENV.items())+'\n').encode()
        newenv=env+addition
        temp=APP/'.env.supervision.uncommitted'
        with temp.open('xb') as f:f.write(newenv);f.flush();os.fsync(f.fileno())
        os.chmod(temp,0o600);os.replace(temp,APP/'.env')
        cfgnew=json.loads(run(DC+['config','--format','json']))
        if cfg_without_lease(cfgnew)!=cfg or any(cfgnew['services']['backend']['environment'].get(k)!=v for k,v in PASS_ENV.items()):raise RuntimeError('UNRELATED_COMPOSE_CHANGE')
        safe()
        save('activation-intent.json',dict(at=now(),backend_image=bi,frontend_image=fi,lease_env=ENV))
        activation=True;run(['docker','tag',bi,'autotrader-backend:latest']);run(DC+['up','-d','--no-deps','--no-build','backend'],True)
        end=time.monotonic()+240
        while time.monotonic()<end:
            b=info('autotrader-backend-1')
            if b['image']!=bi or b['restarts']:raise RuntimeError('NEW_BACKEND_FAILED')
            try:
                cap_check(get('trading/trial-cost-cap'));lease=get('trading/supervision-lease');lease_check(lease)
                if get('trading/health/exchange').get('status')=='UP':break
            except Exception:pass
            time.sleep(3)
        else:raise RuntimeError('BACKEND_ACCEPT_TIMEOUT')
        if state()!=old.EXPECTED:raise RuntimeError('STATE_CHANGED_AFTER_RESTART')
        run(['docker','tag',fi,'autotrader-frontend:latest']);run(DC+['up','-d','--no-deps','--no-build','frontend'],True)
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
        cap=get('trading/trial-cost-cap');cap_check(cap);lease_check(get('trading/supervision-lease'));safe();instances=single_backend()
        if (APP/'.env').read_bytes()!=newenv or json.loads(run(DC+['config','--format','json']))!=cfgnew or run(['crontab','-l'])!=cron:raise RuntimeError('UNRELATED_SETTINGS_CHANGED')
        save('final.json',dict(status='DEPLOYED_API_ACCEPTED',source=NEW,backend_product=NEW,backend=info('autotrader-backend-1'),frontend=info('autotrader-frontend-1'),
             jar_sha256=contract['jar_sha256'],review_pin=PIN,lease=get('trading/supervision-lease'),kernel_boot_id=pathlib.Path('/proc/sys/kernel/random/boot_id').read_text().strip(),
             cap=cap,db=state(),backend_instances=instances,env_changed_keys=sorted(ENV),cron_unchanged=True,trading_controls=0,at=now(),authenticated_frontend_acceptance_pending=True))
    except Exception:
        # Never downgrade while there is live exposure or unrecognized config mutation.
        currentenv=(APP/'.env').read_bytes()
        try:empty=state()==old.EXPECTED
        except Exception:empty=False
        if empty and currentenv in (env,locals().get('newenv')):
            rollback_env=APP/'.env.supervision.rollback'
            with rollback_env.open('xb') as f:f.write(env);f.flush();os.fsync(f.fileno())
            os.chmod(rollback_env,0o600);os.replace(rollback_env,APP/'.env');run(['git','switch','--detach',OLD],True)
            if activation:
                run(['docker','tag',BE,'autotrader-backend:latest']);run(['docker','tag',FE,'autotrader-frontend:latest'])
                run(DC+['up','-d','--no-deps','--no-build','backend','frontend'],True)
            save('rollback.json',dict(status='OLD_SOURCE_ENV_RESTORED_HEALTH_NOT_ACCEPTED',at=now(),containers_restarted=activation))
        else:save('rollback-hold.json',dict(reason='EXPOSURE_OR_UNEXPECTED_ENV_NO_AUTOMATIC_ROLLBACK',at=now()))
        raise

if __name__=='__main__':
    try:main()
    except Exception as e:
        save('error.json',dict(status='ROLLOUT_STOPPED',category=type(e).__name__,reason=str(e) if str(e).isupper() else 'WITHHELD',at=now(),automatic_retry=False))
        raise SystemExit(1)
