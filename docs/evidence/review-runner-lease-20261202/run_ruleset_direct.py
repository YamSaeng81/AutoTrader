import datetime,json,os,pathlib,subprocess,zipfile,xml.etree.ElementTree as ET
ROOT=pathlib.Path(__file__).resolve().parent
WORK=pathlib.Path('D:/tmp/supervised-ruleset5-20261202')
OUT=ROOT/'ruleset-direct';OUT.mkdir()
env=dict(os.environ,JAVA_HOME='C:/Program Files/Java/jdk-17')
for k in list(env):
    if '_PG_' in k or k.startswith(('UPBIT_','TELEGRAM_','SPRING_DATASOURCE_','API_AUTH_')):env.pop(k)
cmd=['C:/Program Files/Git/bin/bash.exe','./gradlew','--offline',
     ':core-engine:test','--tests','com.cryptoautotrader.core.StrategyBehaviourFingerprintTest',
     '--tests','com.cryptoautotrader.core.backtest.BacktestExitRuleParityTest',
     ':web-api:test','--tests','com.cryptoautotrader.api.service.WalkForwardGateTimeframeTest',
     '--tests','com.cryptoautotrader.api.service.WalkForwardGateEnabledSessionCreationTest']
(OUT/'before.json').write_text(json.dumps({'command':cmd,'at':datetime.datetime.now(datetime.timezone.utc).isoformat()}))
with (OUT/'gradle.log').open('xb') as log:p=subprocess.run(cmd,cwd=WORK,env=env,stdout=log,stderr=subprocess.STDOUT)
rows=[]
with zipfile.ZipFile(OUT/'results.zip','x',zipfile.ZIP_DEFLATED) as z:
    for mod in ['core-engine','web-api']:
        for f in (WORK/mod/'build/test-results/test').glob('TEST-*.xml'):
            z.writestr(mod+'/'+f.name,f.read_bytes());r=ET.fromstring(f.read_bytes())
            rows.append({k:r.get(k) for k in ['name','tests','failures','errors','skipped']})
(OUT/'result.json').write_text(json.dumps({'rc':p.returncode,'suites':rows},indent=2)+'\n')
print(json.dumps({'rc':p.returncode,'suites':rows}))
raise SystemExit(p.returncode)
