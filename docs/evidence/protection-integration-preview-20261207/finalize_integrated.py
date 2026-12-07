"""Freeze exact 14c+reviewed protection sources, full regression, then LF jar.
No production, lease or session control. Failures stop the sequence.
"""
import datetime, hashlib, json, os, pathlib, runpy, subprocess, sys, xml.etree.ElementTree as ET, zipfile
P=pathlib.Path(__file__).resolve().parent
R=P.parent/'protection-final-20261207'
W=pathlib.Path('C:/Users/SangJoon_Lee/orca/workspaces/crypto-auto-trader/cat-eval-attempt-1207')
def git(*args): return subprocess.check_output(['git',*args],cwd=W,text=True).strip()
def save(name,value): (R/name).write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8')
def state(value,**more): save('state.json',dict(status=value,at=datetime.datetime.now(datetime.timezone.utc).isoformat(),production_calls=0,**more))
def main():
    R.mkdir(exist_ok=True)
    with (R/'run-once').open('x') as f: f.write(str(os.getpid()))
    receipt=json.loads((P/'queue-overlay-state.json').read_bytes())
    assert receipt['status']=='PASS_REQUIRES_FINAL_SOURCE_FREEZE' and receipt['totals']==dict(tests=80,failures=0,errors=0,skipped=0)
    assert git('rev-parse','HEAD')==receipt['source'] and not git('status','--porcelain')
    rows=json.loads((P/'integration-result.json').read_bytes())['overlay_rows']
    for row in rows:
        src=P/'merged-source-lf'/row['path']; raw=src.read_bytes()
        assert hashlib.sha256(raw).hexdigest()==row['sha256']
        assert (pathlib.Path(receipt['scratch'])/row['path']).read_bytes()==raw
    for row in rows:
        dst=W/row['path']; dst.parent.mkdir(parents=True,exist_ok=True); dst.write_bytes((P/'merged-source-lf'/row['path']).read_bytes())
    assert set(git('ls-files','--modified','--others','--exclude-standard').splitlines())=={x['path'] for x in rows}
    subprocess.run(['git','add','--',*[x['path'] for x in rows]],cwd=W,check=True)
    subprocess.run(['git','commit','-m','Integrate committed exposure invalidation and protection retry safeguards'],cwd=W,check=True)
    pin=git('rev-parse','HEAD'); save('source.json',dict(source=pin,parent=receipt['source'],overlay=rows))
    state('FULL_RUNNING',source=pin)
    env=dict(os.environ,JAVA_HOME='C:/Program Files/Java/jdk-17',TEST_NET_GUARD='on'); env.pop('EVAL_LEDGER_PG_URL',None)
    with (R/'full-build.txt').open('xb') as log:
        process=subprocess.run([str(W/'gradlew.bat'),'--offline','test','--no-daemon'],cwd=W,env=env,stdout=log,stderr=subprocess.STDOUT,timeout=2400)
    totals=dict(tests=0,failures=0,errors=0,skipped=0)
    with zipfile.ZipFile(R/'full-results.zip','x',zipfile.ZIP_DEFLATED) as z:
        for module in ('core-engine','strategy-lib','exchange-adapter','web-api'):
            for path in (W/module/'build/test-results/test').glob('TEST-*.xml'):
                raw=path.read_bytes(); x=ET.fromstring(raw); z.writestr(path.relative_to(W).as_posix(),raw)
                for key in totals: totals[key]+=int(x.get(key,'0'))
    save('full-result.json',dict(source=pin,rc=process.returncode,totals=totals))
    assert process.returncode==0 and totals['tests']>2100 and totals['failures']==totals['errors']==0
    assert git('rev-parse','HEAD')==pin and not git('status','--porcelain')
    guard=(W/'web-api/build/test-results/test/NET-GUARD-summary.txt').read_bytes(); (R/'full-network-guard.txt').write_bytes(guard)
    fields=dict(line.split('=',1) for line in guard.decode().splitlines() if '=' in line)
    assert fields.get('installed_during_run')=='true' and fields.get('blocked_external_attempts')=='0'
    state('LF_JAR_BUILDING',source=pin)
    old=P.parent/'evaluation-full-r7-20261207/build_lf.py'; original=old.read_text(encoding='utf-8')
    text=original.replace("R=pathlib.Path(__file__).resolve().parent",'R=pathlib.Path('+repr(str(R))+')')
    before="'EvaluationAttemptLedger','EvaluationAttemptGate')"
    after="'EvaluationAttemptLedger','EvaluationAttemptGate','OrderExecutionEngine','OrderSettlementService','PositionExposureChangedEvent','RealtimeProtectLines')"
    assert text.count(before)==1; text=text.replace(before,after)
    builder=R/'build_lf_integrated.py'; builder.write_text(text,encoding='utf-8',newline='\n')
    save('builder-source.json',dict(original_sha256=hashlib.sha256(old.read_bytes()).hexdigest(),derived_sha256=hashlib.sha256(builder.read_bytes()).hexdigest(),changes=['output directory','reviewed protection class allowlist']))
    matrix=dict(final_source=pin,full_suite_on_final_source=True,full_totals=totals,production_calls=0)
    save('validation-matrix.json',matrix)
    result=runpy.run_path(str(builder),run_name='integrated_lf')['build'](pin,matrix)
    assert result['rc']==0
    state('BUILD_VALIDATED_DEPLOYMENT_PREFLIGHT_PENDING',source=pin,jar_sha256=result['jar_sha256'])
    print(json.dumps(result),flush=True)
if __name__=='__main__':
    try: main()
    except BaseException as exc:
        if R.exists(): state('STOPPED_UNCONFIRMED',category=type(exc).__name__)
        raise
