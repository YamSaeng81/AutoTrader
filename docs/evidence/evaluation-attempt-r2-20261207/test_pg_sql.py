"""One disposable offline PG container; exact candidate DDL and competing claims."""
import concurrent.futures,hashlib,json,pathlib,subprocess,time
R=pathlib.Path(__file__).resolve().parent
NAME='cat-eval-attempt-r2-20261207-pg'
LABEL='codex.evaluation-attempt=20261207'
def docker(*args,input=None,check=True):
    p=subprocess.run(['docker',*args],input=input,capture_output=True,timeout=40)
    if check and p.returncode:raise RuntimeError('DOCKER_STEP_FAILED:'+args[0]+':'+p.stderr.decode(errors='replace'))
    return p
def sql(statement):
    return docker('exec','-i',NAME,'psql','-X','-qAt','-v','ON_ERROR_STOP=1','-U','postgres','-d','postgres',input=statement.encode()).stdout.decode().strip()
def insert(sid=94,coin='KRW-BTC'):
    return f"INSERT INTO evaluation_attempt(engine,trading_mode,session_id,run_started_at,ruleset_hash,coin_pair,timeframe,closed_candle_time) VALUES ('DYNAMIC','REAL',{sid},'2026-12-02T03:42:47.594155Z','123456abcdef','{coin}','H1','2026-12-07T00:00Z') ON CONFLICT DO NOTHING RETURNING session_id;"
if __name__=='__main__':
    existing=docker('ps','-a','--filter','name=^/'+NAME+'$','--format','{{.ID}}').stdout.strip()
    if existing:raise SystemExit('TEST_CONTAINER_ALREADY_EXISTS')
    image=docker('image','inspect','postgres:15-alpine','--format','{{.Id}}').stdout.decode().strip()
    created=False;result={'image':image,'production_calls':0,'tests':[]}
    try:
        docker('run','-d','--pull','never','--network','none','--label',LABEL,'--name',NAME,
               '-e','POSTGRES_HOST_AUTH_METHOD=trust',image);created=True
        for _ in range(30):
            log=docker('logs',NAME)
            initialized=b'PostgreSQL init process complete' in log.stdout+log.stderr
            if initialized and docker('exec',NAME,'pg_isready','-U','postgres',check=False).returncode==0:break
            time.sleep(.5)
        else:raise RuntimeError('PG_NOT_READY')
        result['version']=sql('SHOW server_version;')
        ddl=(R/'source/V97__evaluation_attempt.sql').read_bytes()
        result['migration_sha256']=hashlib.sha256(ddl).hexdigest();sql(ddl.decode())
        assert sql(insert())=='94';assert sql(insert())==''
        result['tests'].append('exact migration and duplicate claim')
        assert sql(insert().replace('123456abcdef','abcdef123456'))==''
        assert sql(insert().replace("'DYNAMIC','REAL'","'DYNAMIC','PAPER'"))==''
        result['tests'].append('fingerprint and mode cannot restore the consumed run/bar')
        assert sql(insert(95))=='95';assert sql(insert(94,'KRW-XRP'))=='94'
        result['tests'].append('independent session and market')
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            outcomes=list(pool.map(lambda _:sql(insert(96)),range(8)))
        assert outcomes.count('96')==1 and outcomes.count('')==7
        result['tests'].append('eight PostgreSQL sessions exactly one winner')
        try:
            sql("INSERT INTO evaluation_attempt SELECT engine,trading_mode,0,run_started_at,ruleset_hash,coin_pair,timeframe,closed_candle_time,claimed_at FROM evaluation_attempt LIMIT 1;")
        except RuntimeError:pass
        else:raise AssertionError('INVALID_SESSION_ACCEPTED')
        result['tests'].append('DDL rejects invalid owner')
        result['rows']=int(sql('SELECT count(*) FROM evaluation_attempt;'));assert result['rows']==4
        result['status']='PASS'
    finally:
        if created:
            actual=docker('inspect',NAME,'--format','{{index .Config.Labels "codex.evaluation-attempt"}}').stdout.decode().strip()
            if actual!='20261207':raise RuntimeError('CLEANUP_TARGET_CHANGED')
            docker('rm','-f',NAME)
            result['container_removed']=not bool(docker('ps','-a','--filter','name=^/'+NAME+'$','--format','{{.ID}}').stdout.strip())
        (R/'pg-result.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(result,indent=2))
