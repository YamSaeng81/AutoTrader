"""One LF jar, using the adopted U1 expanded-module comparator for JARN/JARM."""
import pathlib,subprocess,json,hashlib,os,datetime,sys
ROOT=pathlib.Path(__file__).resolve().parent;WORK=pathlib.Path('D:/tmp/supervised-ruleset5-20261202');OUT=ROOT/'jar-once'
TOOLS=ROOT.parent/'d81b-exp1-src-20261125/jarcmp'
def git(*a):return subprocess.check_output(['git','-c','safe.directory='+str(WORK),'-C',str(WORK),*a]).decode().strip()
v=json.loads((ROOT/'full-regression-r2/final.json').read_text())
assert v['status']=='REGRESSION_PASSED_NO_REBUILD' and v['head']==git('rev-parse','HEAD') and not git('status','--porcelain')
assert json.loads((ROOT/'frontend-build/exit.json').read_text())['rc']==0
guard=(WORK/'web-api/build/test-results/test/NET-GUARD-summary.txt').read_text()
assert 'installed_during_run=true\n' in guard and 'blocked_external_attempts=0\n' in guard
OUT.mkdir();(OUT/'NET-GUARD-summary.txt').write_bytes(guard.encode())
env=dict(os.environ,JAVA_HOME="C:/Program Files/Java/jdk-17")
for k in list(env):
 if '_PG_' in k or k.startswith(('UPBIT_','TELEGRAM_','SPRING_DATASOURCE_','API_AUTH_')):env.pop(k)
cmd=[r'C:/Program Files/Git/bin/bash.exe','./gradlew','--offline',':web-api:bootJar','-x','test']
(OUT/'before.json').write_bytes(json.dumps({'command':cmd,'source':git('rev-parse','HEAD'),'at':datetime.datetime.now(datetime.timezone.utc).isoformat()}).encode())
with (OUT/'bootjar.log').open('xb') as log:p=subprocess.run(cmd,cwd=WORK,env=env,stdout=log,stderr=subprocess.STDOUT)
(OUT/'exit.json').write_bytes(json.dumps({'rc':p.returncode,'at':datetime.datetime.now(datetime.timezone.utc).isoformat()}).encode())
if p.returncode:raise SystemExit('JAR_FAILED_NO_RETRY')
artifact=WORK/'web-api/build/libs/web-api-0.1.0.jar';old=pathlib.Path('D:/tmp/deleteguard-final-lf-20261201/web-api/build/libs/web-api-0.1.0.jar')
assert hashlib.sha256(old.read_bytes()).hexdigest()=='b43770def07bf97853e517a1114161c9396034214a026bd1f3f501a91dd0b9f0'
def tool(name,args,out):
 script=TOOLS/name
 code="import sys,runpy;sys.stdout.reconfigure(encoding='utf-8',newline='\\n');sys.argv=sys.argv[1:];runpy.run_path(sys.argv[0],run_name='__main__')"
 p=subprocess.run([sys.executable,'-B','-I','-X','utf8','-c',code,str(script)]+[str(x) for x in args],capture_output=True)
 (OUT/out).write_bytes(p.stdout)
 if p.returncode or p.stderr:raise RuntimeError('ADOPTED_JAR_COMPARISON_FAILED')
 return p.stdout
oldlist=tool('jarm_u1.py',[old],'old-jarm.txt');newlist=tool('jarm_u1.py',[artifact],'new-jarm.txt');diff=tool('jarcmp_v2_u1.py',[old,artifact],'jar-diff.txt')
assert hashlib.sha256(oldlist).hexdigest()=='b21cea1414e495f4505d7f9d75c8406078258d1844cc4ba761b0b50146aaf98d'
a=dict(x.split('\t',1) for x in oldlist.decode().splitlines());b=dict(x.split('\t',1) for x in newlist.decode().splitlines())
delta={'changed':[n for n in a if n in b and a[n]!=b[n]],'added':[n for n in b if n not in a],'deleted':[n for n in a if n not in b]}
(OUT/'delta.json').write_bytes((json.dumps(delta,indent=2)+'\n').encode())
final={'status':'JAR_BUILT_NOT_DEPLOYED','source':git('rev-parse','HEAD'),'jar':str(artifact),'sha256':hashlib.sha256(artifact.read_bytes()).hexdigest(),'JARM':hashlib.sha256(newlist).hexdigest(),'old_JARN':len(a),'JARN':len(b),'delta_counts':{k:len(v) for k,v in delta.items()},'non_class_delta':[n for names in delta.values() for n in names if not n.endswith('.class')],'tool_hashes':{n:hashlib.sha256((TOOLS/n).read_bytes()).hexdigest() for n in ['jarm_u1.py','jarcmp_v2_u1.py']},'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'production_changes':0}
(OUT/'final.json').write_bytes((json.dumps(final,indent=2)+'\n').encode());print(json.dumps(final))
