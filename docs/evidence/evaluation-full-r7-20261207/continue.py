"""Fix two preserved full-suite failures plus reviewed owner check; validate then build.
No production or trading operations. Every phase has a durable receipt.
"""
import datetime,hashlib,json,os,pathlib,runpy,subprocess,sys,xml.etree.ElementTree as ET,zipfile
R=pathlib.Path(__file__).resolve().parent
W=pathlib.Path('C:/Users/SangJoon_Lee/orca/workspaces/crypto-auto-trader/cat-eval-attempt-1207')
ENV=dict(os.environ,JAVA_HOME='C:/Program Files/Java/jdk-17',TEST_NET_GUARD='on');ENV.pop('EVAL_LEDGER_PG_URL',None)
PATHS={
 'EvaluationAttemptLedger.java':'web-api/src/main/java/com/cryptoautotrader/api/service/EvaluationAttemptLedger.java',
 'EvaluationAttemptLedgerTest.java':'web-api/src/test/java/com/cryptoautotrader/api/service/EvaluationAttemptLedgerTest.java',
 'EvaluationAttemptRestartRegressionTest.java':'web-api/src/test/java/com/cryptoautotrader/api/service/EvaluationAttemptRestartRegressionTest.java',
 'V97__evaluation_attempt.sql':'web-api/src/main/resources/db/migration/V97__evaluation_attempt.sql'}
def save(n,v):(R/n).write_text(json.dumps(v,indent=2)+'\n',encoding='utf-8')
def state(s,**kw):save('state.json',dict(status=s,at=datetime.datetime.now(datetime.timezone.utc).isoformat(),deployment=0,**kw))
def git(*a):return subprocess.check_output(['git',*a],cwd=W,text=True).strip()
def gradle(label,args,timeout=300):
    state(label.upper()+'_RUNNING');cmd=[str(W/'gradlew.bat'),'--offline',*args,'--no-daemon']
    with (R/(label+'-build.txt')).open('xb') as f:p=subprocess.run(cmd,cwd=W,env=ENV,stdout=f,stderr=subprocess.STDOUT,timeout=timeout)
    totals=dict(tests=0,failures=0,errors=0,skipped=0);xml=[]
    modules=('core-engine','strategy-lib','exchange-adapter','web-api') if args[0]=='test' else ('web-api',)
    with zipfile.ZipFile(R/(label+'-results.zip'),'x',zipfile.ZIP_DEFLATED) as z:
        for m in modules:
            for f in (W/m/'build/test-results/test').glob('TEST-*.xml'):
                b=f.read_bytes();x=ET.fromstring(b)
                for k in totals:totals[k]+=int(x.get(k,'0'))
                z.writestr(str(f.relative_to(W)),b);xml.append({'path':str(f.relative_to(W)),'sha256':hashlib.sha256(b).hexdigest()})
    v=dict(rc=p.returncode,totals=totals,source=git('rev-parse','HEAD'),xml=xml)
    save(label+'-result.json',v);return v
def clean(v):return v['rc']==0 and v['totals']['failures']==v['totals']['errors']==0
def main():
    with (R/'run-once').open('x') as f:f.write(str(os.getpid()))
    if not git('rev-parse','HEAD').startswith('53a2f6f8') or git('diff','--name-only'):raise RuntimeError('UNEXPECTED_CANDIDATE')
    if not (R/'failed-full-53a2f6f8.zip').is_file():raise RuntimeError('FAILURE_NOT_PRESERVED')
    # Reproduce owner defect before applying the single product SQL change.
    (W/PATHS['EvaluationAttemptLedgerTest.java']).write_bytes((R/'source/EvaluationAttemptLedgerTest.java').read_bytes())
    base='com.cryptoautotrader.api.service.'
    red=gradle('owner-red',[':web-api:test','--tests',base+'EvaluationAttemptLedgerTest.liveRealOwnerCanClaim','--tests',base+'EvaluationAttemptLedgerTest.livePaperAndUnknownOwnerCannotBeRelabeledReal'])
    if red['rc']!=1 or red['totals']!={'tests':2,'failures':1,'errors':0,'skipped':0}:raise RuntimeError('OWNER_RED_UNEXPECTED')
    for n,p in PATHS.items():(W/p).write_bytes((R/'source'/n).read_bytes())
    args=[':web-api:test']
    for c in ('EvaluationAttemptLedgerTest','EvaluationAttemptGateTest','EvaluationAttemptProtectionTest','EvaluationAttemptRestartRegressionTest','TimestampConventionTest'):
        args+=['--tests',base+c]
    green=gradle('targeted',args)
    if not clean(green) or green['totals']['tests']<40:raise RuntimeError('TARGETED_FAILED')
    state('PG_RUNNING')
    with (R/'pg-runner.txt').open('xb') as log:p=subprocess.run([sys.executable,'-I','-B','-X','utf8',str(R/'run_java_pg.py')],stdout=log,stderr=subprocess.STDOUT,timeout=300)
    if p.returncode:raise RuntimeError('PG_FAILED')
    x=ET.parse(R/'pg-ledger-tests.xml').getroot()
    if any(int(x.get(k,'0'))!=v for k,v in {'tests':20,'failures':0,'errors':0,'skipped':0}.items()):raise RuntimeError('PG_SHAPE')
    if set(git('diff','--name-only').splitlines())!=set(PATHS.values()):raise RuntimeError('UNEXPECTED_DIFF')
    if git('branch','--show-current')!='candidate/evaluation-attempt-bf2514f5a':raise RuntimeError('BRANCH_CHANGED')
    subprocess.run(['git','add','--',*PATHS.values()],cwd=W,check=True)
    subprocess.run(['git','commit','-m','Validate LIVE owner and isolate evaluation regression evidence'],cwd=W,check=True)
    pin=git('rev-parse','HEAD');state('FULL_RUNNING',source=pin)
    full=gradle('full',['test'],timeout=2400)
    if not clean(full) or full['totals']['tests']<2000 or git('rev-parse','HEAD')!=pin or git('diff','--name-only'):raise RuntimeError('FULL_FAILED')
    guard=(W/'web-api/build/test-results/test/NET-GUARD-summary.txt').read_bytes();(R/'full-network-guard.txt').write_bytes(guard)
    fields=dict(line.split('=',1) for line in guard.decode().splitlines() if '=' in line)
    if fields.get('installed_during_run')!='true' or fields.get('blocked_external_attempts')!='0':raise RuntimeError('NETWORK_GUARD_FAILED')
    with (R/'candidate-push.txt').open('xb') as log:p=subprocess.run(['git','push','origin','candidate/evaluation-attempt-bf2514f5a'],cwd=W,stdout=log,stderr=subprocess.STDOUT,timeout=90)
    if p.returncode:raise RuntimeError('PUSH_FAILED')
    matrix=dict(final_source=pin,full_suite_on_final_source=True,full_totals=full['totals'],owner_red=red['totals'],targeted=green['totals'],pg_tests=20,deployment=0)
    save('validation-matrix.json',matrix);state('LF_JAR_BUILDING',source=pin)
    jar=runpy.run_path(str(R/'build_lf.py'),run_name='lf_builder')['build'](pin,matrix)
    state('JAR_READY_FOR_REVIEW' if jar['rc']==0 else 'JAR_BUILD_FAILED',source=pin)
if __name__=='__main__':
    try:main()
    except BaseException as ex:
        state('STOPPED_UNCONFIRMED',category=type(ex).__name__,reason=str(ex) if str(ex).isupper() else 'WITHHELD');raise
