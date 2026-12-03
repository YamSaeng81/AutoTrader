"""One full offline regression, then exactly one LF jar on success. No production access."""
import datetime,hashlib,json,os,pathlib,subprocess,sys,zipfile,xml.etree.ElementTree as ET
ROOT=pathlib.Path(__file__).resolve().parent
WORK=pathlib.Path('D:/tmp/execguard-final-lf-b2da889c')
SHA='b2da889cdabef3cc068e87b8db08f6eb3745f2dd'
OUT=ROOT/'run1'
def git(*a):return subprocess.check_output(['git','-c','safe.directory='+str(WORK),'-C',str(WORK),*a]).decode().strip()
def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def record(name,v):
    p=OUT/name;t=OUT/(name+'.uncommitted')
    with t.open('x',encoding='utf-8') as f:json.dump(v,f,indent=2,ensure_ascii=True);f.write('\n');f.flush();os.fsync(f.fileno())
    if p.exists():raise RuntimeError('RECORD_EXISTS')
    os.rename(t,p)
def state(phase):
    p=OUT/'state.tmp';p.write_text(json.dumps({'phase':phase,'at':now(),'pid':os.getpid(),'source':SHA}));os.replace(p,OUT/'state.json')
def env():
    e=dict(os.environ,JAVA_HOME='C:/Program Files/Java/jdk-17')
    for k in list(e):
        if '_PG_' in k or k.startswith(('UPBIT_','TELEGRAM_','SPRING_DATASOURCE_','API_AUTH_')) or k in ('DRAIN_GAP_GATE_MS','G1_OUTBOUND_GUARD','TEST_NET_GUARD'):e.pop(k)
    return e
def jarm_tool(name,args,output):
    script=ROOT.parent/'d81b-exp1-src-20261125/jarcmp'/name
    code="import sys,runpy;sys.stdout.reconfigure(encoding='utf-8',newline='\\n');sys.argv=sys.argv[1:];runpy.run_path(sys.argv[0],run_name='__main__')"
    p=subprocess.run([sys.executable,'-I','-B','-X','utf8','-c',code,str(script)]+[str(a) for a in args],capture_output=True)
    (OUT/output).write_bytes(p.stdout)
    if p.returncode or p.stderr:raise RuntimeError('PINNED_JAR_COMPARATOR_FAILED')
    return p.stdout
def main():
    OUT.mkdir(exist_ok=False)
    if git('rev-parse','HEAD')!=SHA or git('status','--porcelain'):raise RuntimeError('SOURCE_NOT_CLEAN_PINNED')
    if git('diff','43e13c76',SHA,'--','crypto-trader-frontend'):raise RuntimeError('FRONTEND_CHANGED_REVIEW_REQUIRED')
    resources=[]
    for n in git('ls-files').splitlines():
        if '/src/main/resources/' not in n:continue
        b=(WORK/n).read_bytes();blob=subprocess.check_output(['git','-c','safe.directory='+str(WORK),'-C',str(WORK),'show',SHA+':'+n])
        resources.append({'path':n,'crlf':b'\r\n' in b,'matches_blob':b==blob,'sha256':hashlib.sha256(b).hexdigest()})
    record('resources.json',resources)
    if any(r['crlf'] or not r['matches_blob'] for r in resources):raise RuntimeError('RESOURCES_NOT_LF_PINNED')
    init=ROOT.parent/'review-trialcap-20261129/binding.init.gradle'
    cmd=['C:/Program Files/Git/bin/bash.exe','./gradlew','--offline','-I',str(init),'cleanTest','test','--continue']
    record('before.json',{'source':SHA,'at':now(),'command':cmd,'PG_env_removed':True,'frontend_rebuild':False})
    state('FULL_REGRESSION_RUNNING')
    with (OUT/'regression.log').open('xb') as f:p=subprocess.run(cmd,cwd=WORK,env=env(),stdout=f,stderr=subprocess.STDOUT)
    record('regression-exit.json',{'rc':p.returncode,'at':now(),'head':git('rev-parse','HEAD'),'dirty':git('status','--porcelain')})
    summary={};failures=[];manifest=[]
    with zipfile.ZipFile(OUT/'test-results.zip','x',zipfile.ZIP_DEFLATED) as z:
        for module in ['core-engine','exchange-adapter','strategy-lib','web-api']:
            total=failed=errors=skipped=0
            base=WORK/module/'build/test-results/test'
            for file in sorted(base.rglob('*')):
                if not file.is_file():continue
                rel=module+'/'+file.relative_to(base).as_posix();raw=file.read_bytes();z.writestr(rel,raw)
                manifest.append({'path':rel,'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw)})
                if file.name.startswith('TEST-') and file.suffix=='.xml':
                    r=ET.fromstring(raw);total+=int(r.get('tests',0));failed+=int(r.get('failures',0));errors+=int(r.get('errors',0));skipped+=int(r.get('skipped',0))
                    for case in r.findall('testcase'):
                        for bad in case:
                            if bad.tag in ('failure','error'):failures.append({'class':r.get('name'),'test':case.get('name'),'message':bad.get('message')})
            summary[module]={'tests':total,'passed':total-failed-errors-skipped,'failed':failed,'errors':errors,'skipped':skipped}
    record('summary.json',{'modules':summary,'failures':failures});record('test-results-manifest.json',manifest)
    if p.returncode or failures:raise RuntimeError('REGRESSION_FAILED_NO_JAR')
    guard=(WORK/'web-api/build/test-results/test/NET-GUARD-summary.txt').read_text()
    (OUT/'NET-GUARD-summary.txt').write_text(guard)
    if 'installed_during_run=true\n' not in guard or 'blocked_external_attempts=0\n' not in guard:raise RuntimeError('NETWORK_GUARD_NOT_CLEAN_NO_JAR')
    if git('rev-parse','HEAD')!=SHA or git('status','--porcelain'):raise RuntimeError('SOURCE_CHANGED_NO_JAR')
    state('LF_JAR_BUILD_RUNNING')
    cmd=['C:/Program Files/Git/bin/bash.exe','./gradlew','--offline',':web-api:bootJar','-x','test']
    with (OUT/'bootjar.log').open('xb') as f:p=subprocess.run(cmd,cwd=WORK,env=env(),stdout=f,stderr=subprocess.STDOUT)
    record('jar-exit.json',{'rc':p.returncode,'at':now(),'command':cmd})
    if p.returncode:raise RuntimeError('JAR_BUILD_FAILED_NO_RETRY')
    jar=WORK/'web-api/build/libs/web-api-0.1.0.jar';old=pathlib.Path('D:/tmp/supervised-ruleset5-20261202/web-api/build/libs/web-api-0.1.0.jar')
    if hashlib.sha256(old.read_bytes()).hexdigest()!='146cf773b5b7359e03d2e784ee1243a548534bd79dbe260b9a36fd76e7e1d183':raise RuntimeError('OLD_JAR_CHANGED')
    oldlist=jarm_tool('jarm_u1.py',[old],'old-jarm.txt');newlist=jarm_tool('jarm_u1.py',[jar],'new-jarm.txt')
    jarm_tool('jarcmp_v2_u1.py',[old,jar],'jar-diff.txt')
    a=dict(s.split('\t',1) for s in oldlist.decode().splitlines());b=dict(s.split('\t',1) for s in newlist.decode().splitlines())
    delta={'changed':[n for n in a if n in b and a[n]!=b[n]],'added':[n for n in b if n not in a],'deleted':[n for n in a if n not in b]}
    record('delta.json',delta)
    if any(not n.endswith('.class') for names in delta.values() for n in names):raise RuntimeError('UNEXPECTED_RESOURCE_DELTA')
    record('final.json',{'status':'REGRESSION_AND_LF_JAR_PASSED_NOT_DEPLOYED','source':SHA,'at':now(),'tests':summary,
        'jar':str(jar),'jar_sha256':hashlib.sha256(jar.read_bytes()).hexdigest(),'JARM':hashlib.sha256(newlist).hexdigest(),
        'old_JARN':len(a),'JARN':len(b),'delta_counts':{k:len(v) for k,v in delta.items()},'frontend_rebuilt':False,'production_changes':0})
    state('COMPLETE_NOT_DEPLOYED')
if __name__=='__main__':
    try:main()
    except Exception as e:
        if OUT.is_dir():
            record('error.json',{'at':now(),'category':type(e).__name__,'reason':str(e),'retry':False});state('STOPPED_NO_RETRY')
        raise
