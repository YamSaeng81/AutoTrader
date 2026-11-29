"""Build exactly one LF jar after the accepted regression passes; compare stored running-product jar."""
import datetime,hashlib,json,pathlib,subprocess,sys
ROOT=pathlib.Path(__file__).resolve().parent
REG=ROOT/'full-and-jar-r1'
WORK=pathlib.Path('D:/tmp/trialcap-lf-7afb5df5')
OUT=ROOT/'lf-jar-r1'
def load(p):return json.loads(p.read_text())
e=load(REG/'regression-exit.json');s=load(REG/'summary.json')
if e['rc'] or s['failures'] or e['dirty']:raise SystemExit('REGRESSION_NOT_ACCEPTABLE')
OUT.mkdir()
def git(*args):return subprocess.check_output(['git','-c','safe.directory='+str(WORK),'-C',str(WORK),*args]).decode().strip()
head=git('rev-parse','HEAD')
if head!='7afb5df5ef29e3ace6dcff57173422bacab25436' or git('status','--porcelain'):raise SystemExit('SOURCE_PIN_MISMATCH')
resources=[]
for n in git('ls-files').splitlines():
 if '/src/main/resources/' not in n:continue
 b=(WORK/n).read_bytes();expected=subprocess.check_output(['git','-c','safe.directory='+str(WORK),'-C',str(WORK),'show','HEAD:'+n])
 resources.append({'path':n,'crlf':b'\r\n' in b,'blob_match':b==expected})
(OUT/'resources.json').write_text(json.dumps(resources,indent=2)+'\n')
if any(x['crlf'] or not x['blob_match'] for x in resources):raise SystemExit('NOT_LF')
cmd=[r'C:\Program Files\Git\bin\bash.exe','./gradlew','--offline',':web-api:bootJar','-x','test']
(OUT/'command.json').write_text(json.dumps(cmd)+'\n')
start=datetime.datetime.now(datetime.timezone.utc).isoformat()
with (OUT/'bootjar.log').open('xb') as f:p=subprocess.run(cmd,cwd=WORK,stdout=f,stderr=subprocess.STDOUT)
(OUT/'execution.json').write_text(json.dumps({'rc':p.returncode,'head':head,'after_head':git('rev-parse','HEAD'),'dirty':git('status','--porcelain'),'start':start,'end':datetime.datetime.now(datetime.timezone.utc).isoformat()})+'\n')
if p.returncode:raise SystemExit('JAR_BUILD_FAILED')
cmp=ROOT.parent/'dec-final-abc-20261119/jar-d81c3f2f/jarm_u1.py'
jar=WORK/'web-api/build/libs/web-api-0.1.0.jar'
old=pathlib.Path('D:/tmp/oe-final/jar-1b719645/web-api-0.1.0.jar')
def manifest(j):
 p=subprocess.run([sys.executable,'-B','-X','utf8',str(cmp),str(j)],capture_output=True)
 if p.returncode or p.stderr:raise RuntimeError('JAR_MANIFEST_FAILED')
 return p.stdout.replace(b'\r\n',b'\n')
a,b=manifest(old),manifest(jar)
if hashlib.sha256(a).hexdigest()!='e8f425079d0fb77a9f224ba027ad16a18415e74238dac41edcbe2f9a2018a546':raise SystemExit('OLD_JARM_MISMATCH')
(OUT/'old-1b719645-manifest.txt').write_bytes(a);(OUT/'new-7afb5df5-manifest.txt').write_bytes(b)
def mapping(v):return dict(x.split('\t') for x in v.decode().splitlines())
am,bm=mapping(a),mapping(b)
diff={'changed':sorted(k for k in am.keys()&bm.keys() if am[k]!=bm[k]),'added':sorted(bm.keys()-am.keys()),'deleted':sorted(am.keys()-bm.keys())}
(OUT/'jar-diff.json').write_text(json.dumps(diff,indent=2)+'\n')
allowed=('BOOT-INF/classes/com/cryptoautotrader/api/service/CapitalReservationService','BOOT-INF/classes/com/cryptoautotrader/api/service/TrialCostCap','BOOT-INF/classes/com/cryptoautotrader/api/service/TrialCostLedger')
if diff['deleted'] or any(not n.endswith('.class') or not n.startswith(allowed) for n in diff['changed']+diff['added']):raise SystemExit('UNEXPECTED_JAR_DIFF')
result={'status':'LOCAL_VALIDATED_BUILT','head':head,'jar_path':str(jar),'jar_sha256':hashlib.sha256(jar.read_bytes()).hexdigest(),'jarm':hashlib.sha256(b).hexdigest(),'jarn':len(bm),'old_jarn':len(am),'changed':len(diff['changed']),'added':len(diff['added']),'production_calls':0}
(OUT/'final.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
