"""Wait for full result. Repair only the proven omitted compose fixture, retest its two classes, then jar.
Any other failure stops. Original full result remains unchanged; no production calls.
"""
import datetime,hashlib,json,os,pathlib,runpy,subprocess,time,xml.etree.ElementTree as ET,zipfile
R=pathlib.Path(__file__).resolve().parent
base=runpy.run_path(str(R/'run_final_r2.py'),run_name='fixture_validation_helpers')
W=base['W'];repo=base['repo'];candidate=base['candidate']
def state(status,**fields):
    p=R/'fixture-state.tmp';p.write_text(json.dumps(dict(status=status,pid=os.getpid(),source=candidate,at=datetime.datetime.now(datetime.timezone.utc).isoformat(),**fields),indent=2)+'\n');p.replace(R/'fixture-state.json')
def main():
    (R/'fixture-run-once').open('x').close();state('WAITING_FOR_FULL_REGRESSION')
    for _ in range(240):
        v=json.loads((R/'final-state.json').read_text())
        if v['status'] not in ['VERIFYING_SOURCE','FULL_REGRESSION_RUNNING']:break
        time.sleep(10)
    else:raise RuntimeError('FULL_RESULT_TIMEOUT')
    if v['status']=='VALIDATION_COMPLETE_NOT_DEPLOYED':state('FIXTURE_REPAIR_NOT_NEEDED');return
    if v['status']!='FULL_REGRESSION_FAILED':raise RuntimeError('UNEXPECTED_FULL_STATE')
    original=json.loads((R/'full-results.json').read_text());assert original['counts']['tests']>1000
    allowed={'web-api-TEST-com.cryptoautotrader.api.service.CapitalPoolRegistrationTest.xml','web-api-TEST-com.cryptoautotrader.api.service.SupervisionLeaseConfigTest.xml'}
    failed=[]
    for p in (R/'full-results').glob('*.xml'):
        t=ET.fromstring(p.read_bytes())
        if int(t.get('failures'))+int(t.get('errors')):
            if p.name not in allowed:raise RuntimeError('NON_FIXTURE_TEST_FAILED:'+p.name)
            errors=t.findall('.//failure')+t.findall('.//error')
            if not errors or any('docker-compose.prod.yml' not in ET.tostring(e,encoding='unicode') for e in errors):raise RuntimeError('NON_FIXTURE_FAILURE_MESSAGE')
            failed.append(p.name)
    if not failed:raise RuntimeError('NO_IDENTIFIED_FIXTURE_FAILURE')
    target=W/'docker-compose.prod.yml'
    if target.exists():raise RuntimeError('FIXTURE_ALREADY_PRESENT')
    raw=subprocess.check_output(['git','show',candidate+':docker-compose.prod.yml'],cwd=repo);target.write_bytes(raw)
    state('TARGETED_FIXTURE_RECHECK_RUNNING',original_failed_suites=failed,fixture_sha256=hashlib.sha256(raw).hexdigest())
    rc=base['run']([':web-api:test','--tests','com.cryptoautotrader.api.service.CapitalPoolRegistrationTest','--tests','com.cryptoautotrader.api.service.SupervisionLeaseConfigTest'],'fixture-repair-build.txt')
    out=R/'fixture-results';out.mkdir();results=[]
    for p in (W/'web-api/build/test-results/test').glob('TEST-*.xml'):
        raw=p.read_bytes();(out/p.name).write_bytes(raw);t=ET.fromstring(raw)
        results.append(dict(name=t.get('name'),**{k:int(t.get(k)) for k in ['tests','failures','errors','skipped']}))
    (R/'fixture-results.json').write_text(json.dumps(dict(rc=rc,suites=results),indent=2)+'\n')
    if rc or any(x['failures'] or x['errors'] for x in results):raise RuntimeError('FIXTURE_RECHECK_FAILED')
    base['check_source']()
    assert target.read_bytes()==subprocess.check_output(['git','show',candidate+':docker-compose.prod.yml'],cwd=repo)
    resources=[p for p in (W/'web-api/src/main/resources').rglob('*') if p.is_file()];assert not any(b'\r\n' in p.read_bytes() for p in resources)
    state('LF_JAR_BUILD_RUNNING',original_full_result_preserved=True,targeted_results=results)
    rc=base['run']([':web-api:bootJar','-x','test'],'fixture-bootjar-build.txt')
    if rc:raise RuntimeError('JAR_BUILD_FAILED')
    jars=[p for p in (W/'web-api/build/libs').glob('*.jar') if not p.name.endswith('-plain.jar')];assert len(jars)==1
    jar=jars[0]
    with zipfile.ZipFile(jar) as z:manifest='\n'.join(n+' '+hashlib.sha256(z.read(n)).hexdigest() for n in sorted(z.namelist()) if not n.endswith('/'))+'\n'
    (R/'jar-entries.sha256').write_text(manifest,encoding='utf-8',newline='\n')
    state('VALIDATION_COMPLETE_AFTER_FIXTURE_RECHECK_NOT_DEPLOYED',jar=str(jar),jar_sha256=hashlib.sha256(jar.read_bytes()).hexdigest(),jar_entries=len(manifest.splitlines()),resources=len(resources),original_full_counts=original['counts'],resolved_failed_suites=failed,targeted_results=results,production_changes=0)
if __name__=='__main__':
    try:main()
    except BaseException as ex:state('FOLLOWUP_STOPPED',error_type=type(ex).__name__,error=str(ex)[:200]);raise
