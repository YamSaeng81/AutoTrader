"""Use an existing PG image on a random loopback-only port; destroy our container."""
import json,os,pathlib,subprocess,time
R=pathlib.Path(__file__).resolve().parent
WT=pathlib.Path('C:/Users/SangJoon_Lee/orca/workspaces/crypto-auto-trader/cat-eval-attempt-1207')
NAME='cat-eval-attempt-r6-20261207-pg'
def d(*args,check=True):
    p=subprocess.run(['docker',*args],capture_output=True,timeout=40)
    if check and p.returncode:raise RuntimeError('DOCKER_STEP_FAILED:'+args[0])
    return p
if __name__=='__main__':
    if d('ps','-a','--filter','name=^/'+NAME+'$','--format','{{.ID}}').stdout.strip():raise SystemExit('CONTAINER_EXISTS')
    image=d('image','inspect','postgres:15-alpine','--format','{{.Id}}').stdout.decode().strip()
    created=False;receipt={'image':image,'production_calls':0,'scope':'Java ledger plus actual local PG only'}
    try:
        d('run','-d','--pull','never','--name',NAME,'--label','codex.evaluation-attempt=r6-20261207',
          '-p','127.0.0.1::5432','-e','POSTGRES_HOST_AUTH_METHOD=trust',image);created=True
        for _ in range(30):
            p=d('logs',NAME)
            if b'PostgreSQL init process complete' in p.stdout+p.stderr and d('exec',NAME,'pg_isready','-U','postgres',check=False).returncode==0:break
            time.sleep(.5)
        else:raise RuntimeError('PG_NOT_READY')
        endpoint=d('port',NAME,'5432/tcp').stdout.decode().strip()
        if not endpoint.startswith('127.0.0.1:') or not endpoint.split(':')[1].isdigit():raise RuntimeError('NON_LOOPBACK_BINDING')
        receipt['version']=d('exec',NAME,'psql','-U','postgres','-Atqc','show server_version').stdout.decode().strip()
        env=dict(os.environ,JAVA_HOME='C:/Program Files/Java/jdk-17',TEST_NET_GUARD='on',
                 EVAL_LEDGER_PG_URL='jdbc:postgresql://'+endpoint+'/postgres')
        cmd=[str(WT/'gradlew.bat'),'--offline',':web-api:test',
             '--tests','com.cryptoautotrader.api.service.EvaluationAttemptLedgerPgTest.liveRealOwnerCanClaim',
             '--tests','com.cryptoautotrader.api.service.EvaluationAttemptLedgerPgTest.livePaperAndUnknownOwnerCannotBeRelabeledReal','--no-daemon']
        with (R/'pg-java-build.txt').open('wb') as log:
            p=subprocess.run(cmd,cwd=WT,env=env,stdout=log,stderr=subprocess.STDOUT,timeout=180)
        receipt['gradle_rc']=p.returncode
        for f in (WT/'web-api/build/test-results/test').glob('TEST-*EvaluationAttemptLedgerPgTest.xml'):
            (R/'pg-ledger-tests.xml').write_bytes(f.read_bytes())
        if p.returncode:raise RuntimeError('PG_LEDGER_TEST_FAILED')
    finally:
        if created:
            label=d('inspect',NAME,'--format','{{index .Config.Labels "codex.evaluation-attempt"}}').stdout.decode().strip()
            if label!='r6-20261207':raise RuntimeError('CLEANUP_TARGET_CHANGED')
            d('rm','-f',NAME)
            receipt['container_removed']=not bool(d('ps','-a','--filter','name=^/'+NAME+'$','--format','{{.ID}}').stdout.strip())
        (R/'pg-java-receipt.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(receipt,indent=2))
