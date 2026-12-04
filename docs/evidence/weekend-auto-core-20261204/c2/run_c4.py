import pathlib,json,subprocess,os,time
out=pathlib.Path(__file__).resolve().parent
root=pathlib.Path(json.loads((out/'H2_SCRATCH.json').read_text(encoding='utf-8'))['root'])
env=dict(os.environ,TEST_NET_GUARD='on')
started=time.time()
with (out/'c4-full-build.txt').open('wb') as log:
 result=subprocess.run([str(root/'gradlew.bat'),'--offline',':web-api:test',':web-api:bootJar','--no-daemon'],cwd=root,env=env,stdout=log,stderr=subprocess.STDOUT)
(out/'C4_EXIT.json').write_text(json.dumps({'exit_code':result.returncode,'started_epoch':started,'ended_epoch':time.time(),'command':['gradlew.bat','--offline',':web-api:test',':web-api:bootJar','--no-daemon'],'source':'bf2514f5a + rollback-protection.patch','operational_calls':0},indent=2),encoding='utf-8')
print('C4_EXIT='+str(result.returncode))
