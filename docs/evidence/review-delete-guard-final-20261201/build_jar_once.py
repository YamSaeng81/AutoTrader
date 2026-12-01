"""Build one LF jar only after this full regression passed; never deploy."""
import pathlib,subprocess,json,hashlib,os,zipfile,datetime
ROOT=pathlib.Path(__file__).resolve().parent;WORK=pathlib.Path('D:/tmp/deleteguard-final-lf-20261201');OUT=ROOT/'jar-once'
def git(*a):return subprocess.check_output(['git','-c','safe.directory='+str(WORK),'-C',str(WORK),*a]).decode().strip()
v=json.loads((ROOT/'full-regression/final.json').read_text())
assert v['status']=='REGRESSION_PASSED_NO_REBUILD' and v['head']==git('rev-parse','HEAD') and not git('status','--porcelain')
assert json.loads((ROOT/'frontend-build/exit.json').read_text())['rc']==0
OUT.mkdir()
env=dict(os.environ)
for k in list(env):
 if '_PG_' in k or k.startswith(('UPBIT_','TELEGRAM_','SPRING_DATASOURCE_','API_AUTH_')):env.pop(k)
cmd=[r'C:/Program Files/Git/bin/bash.exe','./gradlew','--offline',':web-api:bootJar','-x','test']
with (OUT/'bootjar.log').open('xb') as log:p=subprocess.run(cmd,cwd=WORK,env=env,stdout=log,stderr=subprocess.STDOUT)
(OUT/'exit.json').write_bytes(json.dumps({'rc':p.returncode,'at':datetime.datetime.now(datetime.timezone.utc).isoformat()}).encode())
if p.returncode:raise SystemExit('JAR_FAILED_NO_RETRY')
artifact=WORK/'web-api/build/libs/web-api-0.1.0.jar';old=pathlib.Path('D:/tmp/readapi-lf-12af16c0/web-api/build/libs/web-api-0.1.0.jar')
def entries(path):
 with zipfile.ZipFile(path) as z:return {n:hashlib.sha256(z.read(n)).hexdigest() for n in sorted(z.namelist()) if not n.endswith('/')}
a=entries(artifact);b=entries(old)
assert hashlib.sha256(old.read_bytes()).hexdigest()=='6abcadf16b1b231320ccdbfa28f0f797b67f9f7777e74267d4b0f24d4782d734'
delta={'changed':[n for n in b if n in a and a[n]!=b[n]],'added':[n for n in a if n not in b],'deleted':[n for n in b if n not in a]}
(OUT/'entries.json').write_bytes((json.dumps(a,indent=2)+'\n').encode());(OUT/'delta.json').write_bytes((json.dumps(delta,indent=2)+'\n').encode())
final={'status':'JAR_BUILT_NOT_DEPLOYED','source':git('rev-parse','HEAD'),'jar':str(artifact),'sha256':hashlib.sha256(artifact.read_bytes()).hexdigest(),'entries':len(a),'delta_counts':{k:len(v) for k,v in delta.items()},'non_class_delta':[n for names in delta.values() for n in names if not n.endswith('.class')],'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'production_changes':0}
(OUT/'final.json').write_bytes((json.dumps(final,indent=2)+'\n').encode());print(json.dumps(final))
