"""One full offline regression; only on pass, one LF-resource bootJar. No production access."""
import datetime,hashlib,json,os,pathlib,subprocess,zipfile,xml.etree.ElementTree as ET
ROOT=pathlib.Path(__file__).resolve().parent
WORK=pathlib.Path('D:/tmp/readapi-lf-12af16c0')
OUT=ROOT/'full-and-jar-r2'
OUT.mkdir()
def git(*args):return subprocess.check_output(['git','-c','safe.directory='+str(WORK),'-C',str(WORK),*args]).strip().decode()
def record(n,v):(OUT/n).write_text(json.dumps(v,ensure_ascii=True,indent=2)+'\n',encoding='utf-8')
def stamp():return datetime.datetime.now(datetime.timezone.utc).isoformat()
head=git('rev-parse','HEAD')
if head!='532d321adfa473a7728dd8f10f46bf02627e38ff' or git('status','--porcelain'):raise SystemExit('SOURCE_NOT_CLEAN_PINNED')
resources=[]
for n in git('ls-files').splitlines():
 if '/src/main/resources/' not in n:continue
 b=(WORK/n).read_bytes();blob=subprocess.check_output(['git','-c','safe.directory='+str(WORK),'-C',str(WORK),'show','HEAD:'+n])
 resources.append({'path':n,'crlf':b'\r\n' in b,'matches_blob':b==blob,'sha256':hashlib.sha256(b).hexdigest()})
record('resources.json',resources)
env=dict(os.environ)
for k in list(env):
 if '_PG_' in k or k.startswith(('UPBIT_', 'TELEGRAM_', 'SPRING_DATASOURCE_', 'API_AUTH_')) or k in ('DRAIN_GAP_GATE_MS','G1_OUTBOUND_GUARD','TEST_NET_GUARD'):env.pop(k)
cmd=[r'C:\Program Files\Git\bin\bash.exe','./gradlew','--offline','-I',str(ROOT.parent/'review-trialcap-20261129/binding.init.gradle'),'cleanTest','test','--continue']
record('before.json',{'head':head,'at':stamp(),'command':cmd,'extra_test_source':str(ROOT.parent/'review-trialcap-20261129/java'),'removed_pg_env':True})
with (OUT/'regression.log').open('xb') as f:p=subprocess.run(cmd,cwd=WORK,env=env,stdout=f,stderr=subprocess.STDOUT)
record('regression-exit.json',{'rc':p.returncode,'at':stamp(),'head':git('rev-parse','HEAD'),'dirty':git('status','--porcelain')})
summary={};failures=[];manifest=[]
with zipfile.ZipFile(OUT/'test-results.zip','x',zipfile.ZIP_DEFLATED) as z:
 for m in ['core-engine','exchange-adapter','strategy-lib','web-api']:
  total=passed=failed=errors=skipped=0
  for f in sorted((WORK/m/'build/test-results/test').rglob('*')):
   if not f.is_file():continue
   rel=m+'/'+f.relative_to(WORK/m/'build/test-results/test').as_posix();b=f.read_bytes();z.writestr(rel,b)
   manifest.append({'path':rel,'sha256':hashlib.sha256(b).hexdigest(),'bytes':len(b)})
   if f.name.startswith('TEST-') and f.suffix=='.xml':
    r=ET.fromstring(b);t=int(r.get('tests',0));a=int(r.get('failures',0));e=int(r.get('errors',0));s=int(r.get('skipped',0));total+=t;failed+=a;errors+=e;skipped+=s;passed+=t-a-e-s
    for tc in r.findall('testcase'):
     for bad in list(tc):
      if bad.tag in ('failure','error'):failures.append({'class':r.get('name'),'test':tc.get('name'),'message':bad.get('message')})
  summary[m]={'tests':total,'passed':passed,'failed':failed,'errors':errors,'skipped':skipped}
record('test-results-manifest.json',manifest);record('summary.json',{'modules':summary,'failures':failures})
if p.returncode or failures:raise SystemExit('REGRESSION_FAILED_NO_BUILD')
if git('rev-parse','HEAD')!=head or git('status','--porcelain'):raise SystemExit('SOURCE_CHANGED_NO_BUILD')
if any(r['crlf'] or not r['matches_blob'] for r in resources):raise SystemExit('RESOURCES_NOT_LF_NO_BUILD')
cmd=[r'C:\Program Files\Git\bin\bash.exe','./gradlew','--offline',':web-api:clean',':web-api:bootJar','-x','test']
record('jar-command.json',cmd)
with (OUT/'bootjar.log').open('xb') as f:p=subprocess.run(cmd,cwd=WORK,env=env,stdout=f,stderr=subprocess.STDOUT)
record('jar-exit.json',{'rc':p.returncode,'at':stamp()})
if p.returncode:raise SystemExit('BUILD_FAILED')
j=WORK/'web-api/build/libs/web-api-0.1.0.jar'
entries={}
with zipfile.ZipFile(j) as z:
 for n in sorted(z.namelist()):
  if not n.endswith('/'):entries[n]=hashlib.sha256(z.read(n)).hexdigest()
record('jar-entries.json',entries)
record('final.json',{'status':'LOCAL_VALIDATION_BUILT','head':head,'jar_path':str(j),'jar_sha256':hashlib.sha256(j.read_bytes()).hexdigest(),'jar_entries':len(entries),'resources':len(resources),'finished':stamp(),'production_calls':0})
print('COMPLETE local validation and jar')
