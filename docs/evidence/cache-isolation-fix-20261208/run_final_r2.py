"""One full offline regression, then one LF jar only after success; no production actions."""
import datetime,hashlib,json,os,pathlib,subprocess,xml.etree.ElementTree as ET,zipfile
R=pathlib.Path(__file__).resolve().parent;repo=R.parents[2];W=repo/'output/cache-isolation-581994e6'
candidate=json.loads((R/'candidate.json').read_text())['source']
def state(status,**fields):
    p=R/'final-state.tmp';p.write_text(json.dumps(dict(status=status,source=candidate,pid=os.getpid(),at=datetime.datetime.now(datetime.timezone.utc).isoformat(),**fields),indent=2)+'\n');p.replace(R/'final-state.json')
def check_source(normalize=False):
    names=subprocess.check_output(['git','ls-tree','-r','--name-only',candidate,'build.gradle','settings.gradle','gradlew','gradlew.bat','gradle','core-engine','strategy-lib','exchange-adapter','web-api'],cwd=repo,text=True).splitlines()
    for name in names:
        raw=subprocess.check_output(['git','show',candidate+':'+name],cwd=repo)
        local=(W/name).read_bytes()
        if raw!=local:
            if normalize and raw.replace(b'\r\n',b'\n')==local.replace(b'\r\n',b'\n'):(W/name).write_bytes(raw)
            else:raise RuntimeError('SOURCE_MISMATCH:'+name)
def run(args,log):
    with (R/log).open('xb') as f:
        p=subprocess.run([str(W/'gradlew.bat'),'--offline',*args,'--no-daemon'],cwd=W,env=dict(os.environ,JAVA_HOME='C:/Program Files/Java/jdk-17',TEST_NET_GUARD='on'),stdout=f,stderr=subprocess.STDOUT,timeout=3600)
    return p.returncode
def main():
    (R/'final-run-once').open('x').close();state('VERIFYING_SOURCE');check_source(normalize=True);state('FULL_REGRESSION_RUNNING')
    rc=run(['test'],'full-build.txt');results=[]
    out=R/'full-results';out.mkdir()
    for module in ['core-engine','strategy-lib','exchange-adapter','web-api']:
        for p in (W/module/'build/test-results/test').glob('TEST-*.xml'):
            raw=p.read_bytes();(out/(module+'-'+p.name)).write_bytes(raw);t=ET.fromstring(raw)
            results.append(dict(module=module,name=t.get('name'),**{k:int(t.get(k)) for k in ['tests','failures','errors','skipped']}))
    counts={k:sum(row[k] for row in results) for k in ['tests','failures','errors','skipped']}
    (R/'full-results.json').write_text(json.dumps(dict(rc=rc,counts=counts,suites=results),indent=2)+'\n')
    if rc or counts['failures'] or counts['errors']:state('FULL_REGRESSION_FAILED',rc=rc,counts=counts);return
    check_source();state('LF_JAR_BUILD_RUNNING',counts=counts)
    resources=list((W/'web-api/src/main/resources').rglob('*'));assert not any(b'\r\n' in p.read_bytes() for p in resources if p.is_file())
    rc=run([':web-api:bootJar','-x','test'],'bootjar-build.txt')
    if rc:state('JAR_BUILD_FAILED',rc=rc,counts=counts);return
    jars=list((W/'web-api/build/libs').glob('*.jar'));jars=[p for p in jars if not p.name.endswith('-plain.jar')];assert len(jars)==1
    jar=jars[0];raw=jar.read_bytes()
    with zipfile.ZipFile(jar) as z:
        manifest='\n'.join(n+' '+hashlib.sha256(z.read(n)).hexdigest() for n in sorted(z.namelist()) if not n.endswith('/'))+'\n'
    (R/'jar-entries.sha256').write_text(manifest,encoding='utf-8',newline='\n')
    state('VALIDATION_COMPLETE_NOT_DEPLOYED',counts=counts,jar=str(jar),jar_sha256=hashlib.sha256(raw).hexdigest(),jar_entries=len(manifest.splitlines()),resources=len([p for p in resources if p.is_file()]),production_changes=0)
if __name__=='__main__':
    try:main()
    except BaseException as ex:state('VALIDATION_UNCONFIRMED',error_type=type(ex).__name__);raise
