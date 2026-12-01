import pathlib,os,json,subprocess,sys,datetime
ROOT=pathlib.Path(__file__).resolve().parent;WORK=pathlib.Path('D:/tmp/deleteguard-final-lf-20261201')
name=sys.argv[1];OUT=ROOT/name;OUT.mkdir()
env=dict(os.environ)
for k in list(env):
 if '_PG_' in k or k.startswith(('UPBIT_','TELEGRAM_','SPRING_DATASOURCE_','API_AUTH_')) or k in ('DRAIN_GAP_GATE_MS','G1_OUTBOUND_GUARD','TEST_NET_GUARD'):env.pop(k)
cmd=[r'C:/Program Files/Git/bin/bash.exe','./gradlew','--offline','-I',str(ROOT.parent/'review-trialcap-20261129/binding.init.gradle'),':web-api:test','--tests','com.cryptoautotrader.api.service.DeleteGuardFollowupTest.dynamicPaperConcurrentStartRejectedAfterLock','--rerun-tasks']
head=subprocess.check_output(['git','-C',str(WORK),'rev-parse','HEAD']).decode().strip()
(OUT/'before.json').write_bytes(json.dumps({'head':head,'command':cmd,'at':datetime.datetime.now(datetime.timezone.utc).isoformat()}).encode())
with (OUT/'gradle.log').open('xb') as f:p=subprocess.run(cmd,cwd=WORK,env=env,stdout=f,stderr=subprocess.STDOUT)
(OUT/'exit.json').write_bytes(json.dumps({'rc':p.returncode,'at':datetime.datetime.now(datetime.timezone.utc).isoformat()}).encode())
for n in (WORK/'web-api/build/test-results/test').glob('TEST-*DeleteGuardFollowupTest.xml'):(OUT/n.name).write_bytes(n.read_bytes())
print(json.dumps({'run':name,'rc':p.returncode,'head':head}))
