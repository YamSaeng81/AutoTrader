"""Parent full regression -> exact LIVE owner red/green -> PG -> commit -> LF jar.
No deployment, configuration, lease, session or order operations.
"""
import datetime,hashlib,json,os,pathlib,subprocess,sys,time,xml.etree.ElementTree as ET,zipfile
R=pathlib.Path(__file__).resolve().parent;P=R.parent/'evaluation-attempt-r5-20261207'
W=pathlib.Path('C:/Users/SangJoon_Lee/orca/workspaces/crypto-auto-trader/cat-eval-attempt-1207')
LEDGER='web-api/src/main/java/com/cryptoautotrader/api/service/EvaluationAttemptLedger.java'
TEST='web-api/src/test/java/com/cryptoautotrader/api/service/EvaluationAttemptLedgerTest.java'
EXPECTED='53a2f6f8'
def git(*args):return subprocess.check_output(['git',*args],cwd=W,text=True).strip()
def save(name,v):(R/name).write_text(json.dumps(v,indent=2)+'\n',encoding='utf-8')
def state(s,**kw):save('state.json',dict(status=s,at=datetime.datetime.now(datetime.timezone.utc).isoformat(),deployment=0,**kw))
def run_tests(label):
    env=dict(os.environ,JAVA_HOME='C:/Program Files/Java/jdk-17',TEST_NET_GUARD='on');env.pop('EVAL_LEDGER_PG_URL',None)
    cmd=[str(W/'gradlew.bat'),'--offline',':web-api:test','--tests','com.cryptoautotrader.api.service.EvaluationAttemptLedgerTest.liveRealOwnerCanClaim',
         '--tests','com.cryptoautotrader.api.service.EvaluationAttemptLedgerTest.livePaperAndUnknownOwnerCannotBeRelabeledReal','--no-daemon']
    with (R/(label+'-build.txt')).open('wb') as log:p=subprocess.run(cmd,cwd=W,env=env,stdout=log,stderr=subprocess.STDOUT,timeout=180)
    raw=(W/'web-api/build/test-results/test/TEST-com.cryptoautotrader.api.service.EvaluationAttemptLedgerTest.xml').read_bytes()
    (R/(label+'-tests.xml')).write_bytes(raw);x=ET.fromstring(raw)
    return {'rc':p.returncode,**{k:int(x.get(k,'0')) for k in ('tests','failures','errors','skipped')}}
def main():
    with (R/'run-once').open('x') as f:f.write(str(os.getpid()))
    state('WAITING_PARENT_FULL');end=time.monotonic()+2600
    while not (P/'full-result.json').exists():
        if time.monotonic()>end:raise RuntimeError('PARENT_FULL_UNCONFIRMED')
        time.sleep(2)
    full=json.loads((P/'full-result.json').read_bytes());t=full['totals'];pin=git('rev-parse','HEAD')
    if (git('branch','--show-current')!='candidate/evaluation-attempt-bf2514f5a'
            or not pin.startswith(EXPECTED) or full['source']!=pin or full['after_source']!=pin or full['rc'] or t['failures'] or t['errors']
            or t['tests']<1000 or full['after_tracked_diff'] or git('diff','--name-only')):raise RuntimeError('PARENT_FULL_NOT_ACCEPTABLE')
    guard=(W/'web-api/build/test-results/test/NET-GUARD-summary.txt').read_bytes()
    fields=dict(x.split('=',1) for x in guard.decode().splitlines() if '=' in x)
    if fields.get('installed_during_run')!='true' or fields.get('blocked_external_attempts')!='0':raise RuntimeError('PARENT_NET_GUARD_NOT_ACCEPTABLE')
    (R/'parent-full-network-guard.txt').write_bytes(guard)
    (R/'parent-full-result.json').write_bytes((P/'full-result.json').read_bytes())
    with zipfile.ZipFile(R/'parent-full-test-results.zip','w',zipfile.ZIP_DEFLATED) as z:
        for item in full['xml_files']:
            raw=(W/item['path']).read_bytes()
            if hashlib.sha256(raw).hexdigest()!=item['sha256']:raise RuntimeError('PARENT_XML_CHANGED')
            z.writestr(item['path'],raw)
    before=(W/LEDGER).read_bytes();after=(R/'source/EvaluationAttemptLedger.java').read_bytes()
    old=b"SELECT 'REAL' AS trading_mode, started_at, status FROM live_trading_session"
    new=b"SELECT session_type AS trading_mode, started_at, status FROM live_trading_session"
    if before.count(old)!=1 or before.replace(old,new)!=after:raise RuntimeError('PATCH_NOT_THE_REVIEWED_SINGLE_CHANGE')
    # Red test is added without touching the product; source must reproduce the missing owner check.
    (W/TEST).write_bytes((R/'source/EvaluationAttemptLedgerTest.java').read_bytes());state('OWNER_RED_RUNNING')
    red=run_tests('owner-red');save('red-result.json',red)
    if red!={'rc':1,'tests':2,'failures':1,'errors':0,'skipped':0}:raise RuntimeError('OWNER_COUNTEREXAMPLE_NOT_REPRODUCED')
    (W/LEDGER).write_bytes(after);state('OWNER_GREEN_RUNNING');green=run_tests('owner-green');save('green-result.json',green)
    if green!={'rc':0,'tests':2,'failures':0,'errors':0,'skipped':0}:raise RuntimeError('OWNER_FIX_NOT_VERIFIED')
    with (R/'pg-runner.txt').open('wb') as log:p=subprocess.run([sys.executable,'-I','-B','-X','utf8',str(R/'run_java_pg.py')],stdout=log,stderr=subprocess.STDOUT,timeout=240)
    if p.returncode:raise RuntimeError('OWNER_PG_FAILED')
    pg=ET.parse(R/'pg-ledger-tests.xml').getroot()
    if any(int(pg.get(k,'0'))!=v for k,v in {'tests':2,'failures':0,'errors':0,'skipped':0}.items()):raise RuntimeError('OWNER_PG_SHAPE')
    if set(git('diff','--name-only').splitlines())!={LEDGER,TEST}:raise RuntimeError('UNEXPECTED_SOURCE_CHANGE')
    if git('branch','--show-current')!='candidate/evaluation-attempt-bf2514f5a':raise RuntimeError('BRANCH_CHANGED')
    if (W/LEDGER).read_bytes()!=after or (W/TEST).read_bytes()!=(R/'source/EvaluationAttemptLedgerTest.java').read_bytes():raise RuntimeError('REVIEWED_SOURCE_CHANGED')
    subprocess.run(['git','add','--',LEDGER,TEST],cwd=W,check=True)
    subprocess.run(['git','commit','-m','Validate LIVE evaluation ownership against persisted session type'],cwd=W,check=True)
    final=git('rev-parse','HEAD');validation={'parent_full_source':pin,'parent_full_totals':t,'owner_only_change':True,'owner_h2':green,'owner_pg_tests':2,
        'full_suite_on_final_source':False,'final_source':final,'ledger_sha256':hashlib.sha256(after).hexdigest()}
    save('validation-matrix.json',validation)
    with (R/'candidate-push.txt').open('wb') as log:push=subprocess.run(['git','push','origin','candidate/evaluation-attempt-bf2514f5a'],cwd=W,stdout=log,stderr=subprocess.STDOUT)
    validation['push_rc']=push.returncode;save('validation-matrix.json',validation)
    state('LF_JAR_BUILDING',source=final)
    import runpy
    build=runpy.run_path(str(R/'build_lf.py'),run_name='lf_builder')['build']
    jar=build(final,validation)
    state('JAR_READY_FOR_REVIEW' if jar['rc']==0 else 'JAR_BUILD_FAILED',source=final,push_rc=push.returncode)
if __name__=='__main__':
    try:main()
    except BaseException as exc:
        state('STOPPED_UNCONFIRMED',category=type(exc).__name__,reason=str(exc) if str(exc).isupper() else 'WITHHELD')
        raise
