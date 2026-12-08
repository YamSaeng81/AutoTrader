import json,os,pathlib,subprocess,xml.etree.ElementTree as ET
R=pathlib.Path(__file__).resolve().parent
W=R.parents[2]/'output/cache-isolation-581994e6'
import sys
label=sys.argv[1]
out=R/label;out.mkdir(exist_ok=False)
env=dict(os.environ,JAVA_HOME='C:/Program Files/Java/jdk-17',TEST_NET_GUARD='on')
args=[str(W/'gradlew.bat'),'--offline',':web-api:test','--no-daemon','--tests','com.cryptoautotrader.api.service.MarketDataCacheTransactionBoundaryTest']
if label!='baseline':
    for name in ['MarketDataFetchFallbackTest','MarketDataUpsertIsolationTest','MarketDataCacheJpaBoundaryTest']:
        args+=['--tests','com.cryptoautotrader.api.service.'+name]
with (out/'build.txt').open('xb') as f:
    p=subprocess.run(args,cwd=W,env=env,stdout=f,stderr=subprocess.STDOUT,timeout=600)
results=[]
for xml in (W/'web-api/build/test-results/test').glob('TEST-*.xml'):
    raw=xml.read_bytes();(out/xml.name).write_bytes(raw);t=ET.fromstring(raw)
    results.append(dict(name=t.get('name'),tests=int(t.get('tests')),failures=int(t.get('failures')),errors=int(t.get('errors')),skipped=int(t.get('skipped'))))
(out/'result.json').write_text(json.dumps(dict(rc=p.returncode,suites=results),indent=2)+'\n')
print(json.dumps(dict(rc=p.returncode,suites=results)))
