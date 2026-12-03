"""One pinned, offline affected-suite run. No production configuration or calls."""
import datetime,hashlib,json,os,pathlib,subprocess,xml.etree.ElementTree as ET
R=pathlib.Path(__file__).resolve().parent
W=pathlib.Path('D:/tmp/cat-input-integrity-20261203')
CLASSES=['ReservedInputCreateGuardTest','DynamicTradingModeInputTest','DynamicEntryLimitsTest','StrategyEnablementGateTest','WalkForwardGateDisabledSessionCreationTest','WalkForwardGateEnabledSessionCreationTest','InsufficientCandleTallyTest','DynamicInsufficientCandleBreakdownTest','DynamicMinimumCandleGuardTest','CandleFreshnessGuardTest','DynamicJudgeClockTest','BtcGateUnknownEntryTest']
def git(*a):return subprocess.check_output(['git','-C',str(W),*a]).decode().strip()
def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
if __name__=='__main__':
 out=R/'affected-r1';out.mkdir()
 source=git('rev-parse','HEAD')
 if not source.startswith('bf2514f5a') or git('status','--porcelain'):raise SystemExit('SOURCE_CHANGED')
 env=dict(os.environ,JAVA_HOME='C:/Program Files/Java/jdk-17')
 for k in list(env):
  if '_PG_' in k or k.startswith(('UPBIT_','TELEGRAM_','SPRING_DATASOURCE_','API_AUTH_')) or k in ('DRAIN_GAP_GATE_MS','G1_OUTBOUND_GUARD','TEST_NET_GUARD'):env.pop(k)
 init=R.parent/'review-trialcap-20261129/binding.init.gradle'
 cmd=['C:/Program Files/Git/bin/bash.exe','./gradlew','--offline','-I',str(init),':web-api:test']
 for c in CLASSES:cmd+=['--tests','com.cryptoautotrader.api.service.'+c]
 before={'source':source,'at':now(),'command':cmd,'classes':CLASSES}
 (out/'before.json').write_text(json.dumps(before,indent=2),encoding='utf-8')
 with (out/'gradle.txt').open('xb') as f:p=subprocess.run(cmd,cwd=W,env=env,stdout=f,stderr=subprocess.STDOUT)
 rows=[]
 for c in CLASSES:
  path=W/'web-api/build/test-results/test'/('TEST-com.cryptoautotrader.api.service.'+c+'.xml')
  if not path.is_file():rows.append({'class':c,'missing':True});continue
  b=path.read_bytes();x=ET.fromstring(b)
  (out/path.name).write_bytes(b)
  rows.append({'class':c,**{k:int(x.get(k,0)) for k in ['tests','failures','errors','skipped']},'sha256':hashlib.sha256(b).hexdigest()})
 result={'source':source,'at':now(),'rc':p.returncode,'head_after':git('rev-parse','HEAD'),'dirty_after':git('status','--porcelain'),'results':rows}
 (out/'result.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
 print(json.dumps(result))
 raise SystemExit(p.returncode or int(any(x.get('missing') or x.get('failures') or x.get('errors') for x in rows)))
