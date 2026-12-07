"""After a clean full pass, build one commit-byte/LF jar. Never deploys anything."""
import datetime,hashlib,json,os,pathlib,subprocess,time,uuid,zipfile
R=pathlib.Path(__file__).resolve().parent
W=pathlib.Path('C:/Users/SangJoon_Lee/orca/workspaces/crypto-auto-trader/cat-eval-attempt-1207')
def save(name,v):(R/name).write_text(json.dumps(v,indent=2)+'\n',encoding='utf-8')
if __name__=='__main__':
    with (R/'post-build-once').open('x') as f:f.write(str(os.getpid()))
    deadline=time.monotonic()+2500
    save('post-build-state.json',{'status':'WAITING_FULL_RESULT','deployment':0})
    while not (R/'full-result.json').exists():
        if time.monotonic()>deadline:
            save('post-build-state.json',{'status':'FULL_RESULT_UNCONFIRMED_NO_BUILD','deployment':0});raise SystemExit(1)
        time.sleep(2)
    full=json.loads((R/'full-result.json').read_bytes());totals=full['totals'];pin=full['source']
    actual=subprocess.check_output(['git','rev-parse','HEAD'],cwd=W,text=True).strip()
    if full['rc'] or totals['failures'] or totals['errors'] or totals['tests']<1000 or actual!=pin or full['after_tracked_diff']:
        save('post-build-state.json',{'status':'FULL_NOT_ACCEPTABLE_NO_BUILD','deployment':0,'source':pin});raise SystemExit(1)
    guard=W/'web-api/build/test-results/test/NET-GUARD-summary.txt'
    guard_raw=guard.read_bytes();guard_fields=dict(line.split('=',1) for line in guard_raw.decode().splitlines() if '=' in line)
    if guard_fields.get('installed_during_run')!='true' or guard_fields.get('blocked_external_attempts')!='0':
        save('post-build-state.json',{'status':'NETWORK_GUARD_NOT_ACCEPTABLE_NO_BUILD','deployment':0});raise SystemExit(1)
    (R/'full-network-guard.txt').write_bytes(guard_raw)
    # Preserve all XML before any separate build. No replay or test re-execution.
    with zipfile.ZipFile(R/'full-test-results.zip','w',zipfile.ZIP_DEFLATED) as z:
        for item in full['xml_files']:
            p=W/item['path'];raw=p.read_bytes()
            if hashlib.sha256(raw).hexdigest()!=item['sha256']:raise RuntimeError('XML_CHANGED')
            z.writestr(item['path'],raw)
    scratch=pathlib.Path(os.environ['TEMP'])/('eval-r5-lf-'+uuid.uuid4().hex)
    scratch.mkdir();resources=[]
    listing=subprocess.check_output(['git','ls-tree','-r','-z',pin],cwd=W).split(b'\0')
    roots=('web-api/','core-engine/','strategy-lib/','exchange-adapter/','gradle/')
    top={'build.gradle','settings.gradle','gradle.properties','gradlew','gradlew.bat','docker-compose.prod.yml'}
    cat=subprocess.Popen(['git','cat-file','--batch'],cwd=W,stdin=subprocess.PIPE,stdout=subprocess.PIPE)
    try:
        for row in listing:
            if not row:continue
            meta,rawname=row.split(b'\t',1);name=rawname.decode('utf-8');mode,kind,blob=meta.split()
            if name not in top and not name.startswith(roots):continue
            if kind!=b'blob' or mode not in (b'100644',b'100755'):raise RuntimeError('SOURCE_TYPE_REJECTED')
            parts=pathlib.PurePosixPath(name).parts
            if '..' in parts or pathlib.PurePosixPath(name).is_absolute():raise RuntimeError('SOURCE_PATH_REJECTED')
            cat.stdin.write(blob+b'\n');cat.stdin.flush()
            header=cat.stdout.readline().split();size=int(header[2]);raw=cat.stdout.read(size)
            if header[0]!=blob or header[1]!=b'blob' or cat.stdout.read(1)!=b'\n':raise RuntimeError('SOURCE_STREAM_CHANGED')
            dest=scratch.joinpath(*parts);dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(raw)
            if '/src/main/resources/' in name:
                if b'\r\n' in raw:raise RuntimeError('RESOURCE_NOT_LF')
                resources.append({'path':name,'sha256':hashlib.sha256(raw).hexdigest()})
    finally:
        cat.stdin.close();cat.wait(timeout=10)
    save('post-build-state.json',{'status':'LF_JAR_BUILDING','source':pin,'scratch':str(scratch),'deployment':0})
    env=dict(os.environ,JAVA_HOME='C:/Program Files/Java/jdk-17')
    with (R/'lf-jar-build.txt').open('wb') as log:
        p=subprocess.run([str(scratch/'gradlew.bat'),'--offline',':web-api:bootJar','--no-daemon'],cwd=scratch,env=env,stdout=log,stderr=subprocess.STDOUT,timeout=600)
    receipt={'source':pin,'rc':p.returncode,'resources':resources,'scratch':str(scratch),'deployment':0}
    if p.returncode==0:
        jars=[p for p in (scratch/'web-api/build/libs').glob('*.jar') if not p.name.endswith('-plain.jar')]
        if len(jars)!=1:raise RuntimeError('JAR_OUTPUT_UNCONFIRMED')
        jar=jars[0];receipt.update(jar=str(jar),jar_sha256=hashlib.sha256(jar.read_bytes()).hexdigest())
        with zipfile.ZipFile(jar) as z:receipt['jar_entries']=len(z.namelist())
    save('lf-jar-result.json',receipt)
    save('post-build-state.json',{'status':'LF_JAR_READY_FOR_REVIEW' if p.returncode==0 else 'LF_JAR_FAILED','source':pin,'deployment':0})
    print(json.dumps({k:v for k,v in receipt.items() if k!='resources'},indent=2))
