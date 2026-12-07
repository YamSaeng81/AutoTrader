"""Finite follow-up: preserve 5ba full/jar results, then validate alarm-only source.
Never deploy, issue a lease, alter a session, or ignore an UNKNOWN order.
"""
import datetime, hashlib, json, os, pathlib, runpy, subprocess, sys, time, xml.etree.ElementTree as ET, zipfile
P=pathlib.Path(__file__).resolve().parent
R=P.parent/'protection-alarm-final-20261207'
W=pathlib.Path('C:/Users/SangJoon_Lee/orca/workspaces/crypto-auto-trader/cat-eval-attempt-1207')
def git(*a):return subprocess.check_output(['git',*a],cwd=W,text=True).strip()
def save(n,v):(R/n).write_text(json.dumps(v,indent=2)+'\n',encoding='utf-8')
def state(s,**kw):save('state.json',dict(status=s,at=datetime.datetime.now(datetime.timezone.utc).isoformat(),production_calls=0,**kw))
def tests(label,args,seconds):
    env=dict(os.environ,JAVA_HOME='C:/Program Files/Java/jdk-17',TEST_NET_GUARD='on');env.pop('EVAL_LEDGER_PG_URL',None)
    with (R/(label+'-build.txt')).open('xb') as f:
        p=subprocess.run([str(W/'gradlew.bat'),'--offline',*args,'--no-daemon'],cwd=W,env=env,stdout=f,stderr=subprocess.STDOUT,timeout=seconds)
    totals=dict(tests=0,failures=0,errors=0,skipped=0)
    modules=('core-engine','strategy-lib','exchange-adapter','web-api') if args[0]=='test' else ('web-api',)
    with zipfile.ZipFile(R/(label+'-results.zip'),'x',zipfile.ZIP_DEFLATED) as z:
        for m in modules:
            for path in (W/m/'build/test-results/test').glob('TEST-*.xml'):
                raw=path.read_bytes();x=ET.fromstring(raw);z.writestr(path.relative_to(W).as_posix(),raw)
                for k in totals:totals[k]+=int(x.get(k,'0'))
    guard=(W/'web-api/build/test-results/test/NET-GUARD-summary.txt').read_bytes();(R/(label+'-network.txt')).write_bytes(guard)
    fields=dict(l.split('=',1) for l in guard.decode().splitlines() if '=' in l)
    save(label+'-result.json',dict(source=git('rev-parse','HEAD'),rc=p.returncode,totals=totals,network=fields))
    assert p.returncode==0 and totals['failures']==totals['errors']==0
    assert fields.get('installed_during_run')=='true' and fields.get('blocked_external_attempts')=='0'
    return totals
def main():
    R.mkdir(exist_ok=True)
    with (R/'run-once').open('x') as f:f.write(str(os.getpid()))
    state('WAITING_PRESERVED_5BA_VALIDATION')
    deadline=time.monotonic()+2400
    while True:
        s=json.loads((P/'state.json').read_bytes())['status']
        if s=='BUILD_VALIDATED_DEPLOYMENT_PREFLIGHT_PENDING':break
        assert s!='STOPPED_UNCONFIRMED',s
        assert time.monotonic()<deadline,'PARENT_VALIDATION_TIMEOUT'
        time.sleep(3)
    parent='5ba31072ed7602be573338ba9ba3691fb3ca55c7'
    assert git('rev-parse','HEAD')==parent and not git('status','--porcelain')
    probe=json.loads((P/'unknown-sell-alarm/result.json').read_bytes())
    assert probe['green']==dict(rc=0,tests=3,failures=0,errors=0,skipped=0)
    names={
        'LiveTradingService.java.txt':'web-api/src/main/java/com/cryptoautotrader/api/service/LiveTradingService.java',
        'UnknownSellProtectionAlarmTest.java.txt':'web-api/src/test/java/com/cryptoautotrader/api/service/UnknownSellProtectionAlarmTest.java'}
    for n,target in names.items():
        raw=(P/'unknown-sell-alarm'/n).read_bytes()
        assert (pathlib.Path(probe['scratch'])/target).read_bytes()==raw
        (W/target).write_bytes(raw)
    assert set(git('ls-files','--modified','--others','--exclude-standard').splitlines())==set(names.values())
    state('TARGETED_RUNNING')
    args=[':web-api:test']
    for c in ('UnknownSellProtectionAlarmTest','WeekendNewPositionInvalidationProbeTest','RealtimeProtectionFairnessTest','RealtimeProtectionSaturationTest','RealtimeProtectLinesTest','RealtimeThrottleCrossingTest','StaleRealtimeExitTest','EvaluationAttemptProtectionTest','EvaluationAttemptGateTest','GateQueueTest','EvaluationAttemptRestartRegressionTest'):
        args+=['--tests','com.cryptoautotrader.api.service.'+c]
    target=tests('targeted',args,600);assert target['tests']==83 and target['skipped']==0,target
    subprocess.run(['git','add','--',*names.values()],cwd=W,check=True)
    subprocess.run(['git','commit','-m','Warn when unresolved sell blocks realtime protective exit'],cwd=W,check=True)
    pin=git('rev-parse','HEAD');save('source.json',dict(source=pin,parent=parent,paths=list(names.values()),automatic_unblock=False))
    state('FULL_RUNNING',source=pin)
    full=tests('full',['test'],2400);assert full['tests']>2100
    assert git('rev-parse','HEAD')==pin and not git('status','--porcelain')
    state('LF_JAR_BUILDING',source=pin)
    builder=(P/'build_lf_integrated.py').read_text(encoding='utf-8')
    old='R=pathlib.Path('+repr(str(P))+')';new='R=pathlib.Path('+repr(str(R))+')'
    assert builder.count(old)==1;builder=builder.replace(old,new)
    file=R/'build_lf_alarm.py';file.write_text(builder,encoding='utf-8',newline='\n')
    matrix=dict(final_source=pin,full_suite_on_final_source=True,full_totals=full,targeted=target,automatic_unblock=False,production_calls=0)
    save('validation-matrix.json',matrix)
    jar=runpy.run_path(str(file),run_name='alarm_lf')['build'](pin,matrix);assert jar['rc']==0
    state('BUILD_VALIDATED_DEPLOYMENT_PREFLIGHT_PENDING',source=pin,jar_sha256=jar['jar_sha256'])
    print(json.dumps(dict(source=pin,full=full,jar_sha256=jar['jar_sha256'])),flush=True)
if __name__=='__main__':
    try:main()
    except BaseException as ex:
        if R.exists():state('STOPPED_UNCONFIRMED',category=type(ex).__name__)
        raise
