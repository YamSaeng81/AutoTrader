"""Compile a jar from exact commit blobs after explicit composite validation."""
import hashlib,json,os,pathlib,subprocess,uuid,zipfile
R=pathlib.Path(__file__).resolve().parent
W=pathlib.Path('C:/Users/SangJoon_Lee/orca/workspaces/crypto-auto-trader/cat-eval-attempt-1207')
def build(pin,validation):
    if subprocess.check_output(['git','rev-parse','HEAD'],cwd=W,text=True).strip()!=pin:raise RuntimeError('SOURCE_CHANGED')
    scratch=pathlib.Path(os.environ['TEMP'])/('eval-full-r7-lf-'+uuid.uuid4().hex);scratch.mkdir()
    roots=('web-api/','core-engine/','strategy-lib/','exchange-adapter/','gradle/')
    top={'build.gradle','settings.gradle','gradle.properties','gradlew','gradlew.bat','docker-compose.prod.yml'}
    listing=subprocess.check_output(['git','ls-tree','-r','-z',pin],cwd=W).split(b'\0');resources=[]
    cat=subprocess.Popen(['git','cat-file','--batch'],cwd=W,stdin=subprocess.PIPE,stdout=subprocess.PIPE)
    try:
        for row in listing:
            if not row:continue
            meta,name=row.split(b'\t',1);name=name.decode();mode,kind,blob=meta.split()
            if name not in top and not name.startswith(roots):continue
            if kind!=b'blob' or mode not in (b'100644',b'100755'):raise RuntimeError('SOURCE_TYPE_REJECTED')
            parts=pathlib.PurePosixPath(name).parts
            if '..' in parts or pathlib.PurePosixPath(name).is_absolute():raise RuntimeError('SOURCE_PATH_REJECTED')
            cat.stdin.write(blob+b'\n');cat.stdin.flush();header=cat.stdout.readline().split();raw=cat.stdout.read(int(header[2]))
            if header[0]!=blob or header[1]!=b'blob' or cat.stdout.read(1)!=b'\n':raise RuntimeError('SOURCE_STREAM_CHANGED')
            p=scratch.joinpath(*parts);p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw)
            if '/src/main/resources/' in name:
                if b'\r\n' in raw:raise RuntimeError('RESOURCE_NOT_LF')
                resources.append({'path':name,'sha256':hashlib.sha256(raw).hexdigest()})
    finally:cat.stdin.close();cat.wait(timeout=10)
    env=dict(os.environ,JAVA_HOME='C:/Program Files/Java/jdk-17')
    with (R/'lf-jar-build.txt').open('wb') as log:
        p=subprocess.run([str(scratch/'gradlew.bat'),'--offline',':web-api:bootJar','--no-daemon'],cwd=scratch,env=env,stdout=log,stderr=subprocess.STDOUT,timeout=600)
    result={'source':pin,'validation_basis':validation,'full_suite_on_this_exact_commit':validation['full_suite_on_final_source'],
            'rc':p.returncode,'resources':resources,'scratch':str(scratch),'deployment':0}
    if p.returncode==0:
        jars=[p for p in (scratch/'web-api/build/libs').glob('*.jar') if not p.name.endswith('-plain.jar')]
        if len(jars)!=1:raise RuntimeError('JAR_OUTPUT_UNCONFIRMED')
        jar=jars[0];result.update(jar=str(jar),jar_sha256=hashlib.sha256(jar.read_bytes()).hexdigest())
        with zipfile.ZipFile(jar) as z:result['jar_entries']=len(z.namelist())
    (R/'lf-jar-result.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    if p.returncode==0:
        baseline=pathlib.Path('D:/tmp/cat-input-integrity-20261203/web-api/build/libs/web-api-0.1.0.jar')
        if hashlib.sha256(baseline.read_bytes()).hexdigest()!='b291fc79b9b76217036d25d4289a3994223809503917927d4d8c72aaeaae5c59':raise RuntimeError('BASELINE_JAR_CHANGED')
        def contents(path):
            with zipfile.ZipFile(path) as z:
                names=z.namelist()
                if len(set(names))!=len(names):raise RuntimeError('DUPLICATE_JAR_ENTRY')
                return {n:hashlib.sha256(z.read(n)).hexdigest() for n in names if not n.endswith('/')}
        old,new=contents(baseline),contents(jar)
        changed=sorted(n for n in old.keys()&new.keys() if old[n]!=new[n])
        added=sorted(new.keys()-old.keys());deleted=sorted(old.keys()-new.keys())
        prefix='BOOT-INF/classes/com/cryptoautotrader/api/service/'
        allowed_classes=('DynamicTradingService','LiveTradingService','PaperTradingService','RulesetRegistry','EvaluationAttemptLedger','EvaluationAttemptGate')
        def allowed(n):
            return n=='BOOT-INF/classes/db/migration/V97__evaluation_attempt.sql' or any(n==prefix+c+'.class' or n.startswith(prefix+c+'$') and n.endswith('.class') for c in allowed_classes)
        unexpected=[n for n in changed+added+deleted if not allowed(n)]
        comparison=dict(baseline_sha256=hashlib.sha256(baseline.read_bytes()).hexdigest(),candidate_sha256=result['jar_sha256'],changed=changed,added=added,deleted=deleted,unexpected=unexpected)
        (R/'jar-comparison.json').write_text(json.dumps(comparison,indent=2)+'\n',encoding='utf-8')
        if deleted or unexpected:raise RuntimeError('JAR_UNEXPECTED_DIFF')
    return result
