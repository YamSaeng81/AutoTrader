"""Resolve the missing final NET summary. Full regression only; never rebuild jar or change production."""
import hashlib,json,os,pathlib,runpy,subprocess,zipfile,xml.etree.ElementTree as ET,datetime
R=pathlib.Path(__file__).resolve().parent;v=runpy.run_path(str(R/'run_final_r2.py'),run_name='clean_helpers');W=v['W'];repo=v['repo'];pin=v['candidate']
def state(s,**kw):(R/'clean-full-state.json').write_text(json.dumps(dict(status=s,pid=os.getpid(),source=pin,at=datetime.datetime.now(datetime.timezone.utc).isoformat(),**kw),indent=2)+'\n')
try:
    (R/'clean-full-once').open('x').close();v['check_source']()
    assert (W/'docker-compose.prod.yml').read_bytes()==subprocess.check_output(['git','show',pin+':docker-compose.prod.yml'],cwd=repo)
    state('CLEAN_FULL_RUNNING')
    rc=v['run'](['test'],'clean-full-build.txt');counts={k:0 for k in ['tests','failures','errors','skipped']}
    with zipfile.ZipFile(R/'clean-full-results.zip','x',compression=zipfile.ZIP_DEFLATED) as z:
        for m in ['core-engine','strategy-lib','exchange-adapter','web-api']:
            for p in (W/m/'build/test-results/test').glob('TEST-*.xml'):
                raw=p.read_bytes();z.writestr(m+'/'+p.name,raw);t=ET.fromstring(raw)
                for k in counts:counts[k]+=int(t.get(k))
    net=(W/'web-api/build/test-results/test/NET-GUARD-summary.txt').read_bytes();(R/'clean-full-network.txt').write_bytes(net)
    if rc or counts['failures'] or counts['errors'] or b'installed_during_run=true\n' not in net or b'blocked_external_attempts=0\n' not in net:state('CLEAN_FULL_FAILED',rc=rc,counts=counts);raise SystemExit(1)
    v['check_source']();j=json.loads((R/'fixture-state.json').read_text());assert hashlib.sha256(pathlib.Path(j['jar']).read_bytes()).hexdigest()==j['jar_sha256']
    state('CLEAN_FULL_PASSED_JAR_UNCHANGED',rc=rc,counts=counts,jar_sha256=j['jar_sha256'],jar_rebuilt=False)
except Exception as ex:state('CLEAN_FULL_UNCONFIRMED',reason=type(ex).__name__);raise
