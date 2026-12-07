"""Validate the previously reviewed protection overlay with exact 14c gate blobs.
Disposable copy only; no branch, production, lease or session changes.
"""
import hashlib, json, os, pathlib, shutil, subprocess, tempfile, xml.etree.ElementTree as ET, zipfile, sys
R = pathlib.Path(__file__).resolve().parent
ROOT = R.parents[2]
SHA = '14c8d600b062aac5471a4932e2b7951a9dd33894'

def main():
    attempt = sys.argv[1] if len(sys.argv) == 2 else 'r1'
    assert attempt in ('r1', 'r2')
    with (R/('queue-overlay-once-'+attempt)).open('x') as f: f.write(str(os.getpid()))
    prior = json.loads((R/'integration-result.json').read_bytes())
    src = pathlib.Path(prior['scratch'])
    dst = pathlib.Path(tempfile.mkdtemp(prefix='protection-14c-validate-'))
    for name in ('web-api','core-engine','strategy-lib','exchange-adapter','gradle'):
        shutil.copytree(src/name, dst/name, ignore=shutil.ignore_patterns('build','.gradle'))
    for name in ('build.gradle','settings.gradle','gradle.properties','gradlew','gradlew.bat'):
        if (src/name).exists(): shutil.copyfile(src/name,dst/name)
    for row in prior['overlay_rows']:
        assert hashlib.sha256((dst/row['path']).read_bytes()).hexdigest() == row['sha256']
    changes = subprocess.run(['git','diff','--name-only',prior['ledger_source'],SHA],cwd=ROOT,capture_output=True,check=True).stdout.decode().splitlines()
    expected = ['web-api/src/main/java/com/cryptoautotrader/api/service/EvaluationAttemptGate.java',
                'web-api/src/test/java/com/cryptoautotrader/api/service/GateQueueTest.java']
    assert sorted(changes) == sorted(expected), changes
    for name in changes:
        raw = subprocess.run(['git','show',SHA+':'+name],cwd=ROOT,capture_output=True,check=True).stdout
        (dst/name).write_bytes(raw)
    cmd = [str(dst/'gradlew.bat'),'--offline',':web-api:test']
    for c in ('WeekendNewPositionInvalidationProbeTest','RealtimeProtectionFairnessTest','RealtimeProtectionSaturationTest','RealtimeProtectLinesTest','RealtimeThrottleCrossingTest','StaleRealtimeExitTest','EvaluationAttemptProtectionTest','EvaluationAttemptGateTest','GateQueueTest','EvaluationAttemptRestartRegressionTest'):
        cmd += ['--tests','com.cryptoautotrader.api.service.'+c]
    cmd += ['--no-daemon']
    env = dict(os.environ,JAVA_HOME='C:/Program Files/Java/jdk-17',TEST_NET_GUARD='on')
    env.pop('EVAL_LEDGER_PG_URL',None)
    (R/'queue-overlay-state.json').write_text(json.dumps({'status':'RUNNING','scratch':str(dst),'source':SHA}),encoding='utf-8')
    with (R/'queue-overlay-build.txt').open('xb') as f:
        run = subprocess.run(cmd,cwd=dst,env=env,stdout=f,stderr=subprocess.STDOUT,timeout=600)
    totals = dict(tests=0,failures=0,errors=0,skipped=0)
    with zipfile.ZipFile(R/'queue-overlay-results.zip','x',zipfile.ZIP_DEFLATED) as z:
        for p in (dst/'web-api/build/test-results/test').glob('TEST-*.xml'):
            raw=p.read_bytes(); z.writestr(p.name,raw); x=ET.fromstring(raw)
            for k in totals: totals[k]+=int(x.get(k,'0'))
    guard=(dst/'web-api/build/test-results/test/NET-GUARD-summary.txt').read_text()
    (R/'queue-overlay-network.txt').write_text(guard,encoding='utf-8')
    good=run.returncode==0 and totals['tests']>70 and totals['failures']==totals['errors']==totals['skipped']==0 and 'blocked_external_attempts=0' in guard
    result={'status':'PASS_REQUIRES_FINAL_SOURCE_FREEZE' if good else 'FAILED','source':SHA,'scratch':str(dst),'rc':run.returncode,'totals':totals,'production_calls':0,'full_suite':False,'jar_built':False}
    (R/'queue-overlay-state.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(result)); assert good

if __name__=='__main__': main()
