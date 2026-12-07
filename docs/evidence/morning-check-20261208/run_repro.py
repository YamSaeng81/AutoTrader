"""Run a minimal local red-contract reproduction; never touches production."""
import hashlib,json,os,pathlib,subprocess,xml.etree.ElementTree as ET
R=pathlib.Path(__file__).resolve().parent
W=pathlib.Path('C:/Users/SangJoon_Lee/orca/workspaces/crypto-auto-trader/cat-eval-attempt-1207')
PIN='581994e630a84910d8409d9388114c87774482f1'
def state(status,**fields):(R/'repro-state.json').write_text(json.dumps(dict(status=status,**fields),indent=2)+'\n',encoding='utf-8')
def main():
    with (R/'repro-run-once').open('x') as f:f.write(str(os.getpid()))
    assert subprocess.check_output(['git','rev-parse','HEAD'],cwd=W,text=True).strip()==PIN
    assert not subprocess.check_output(['git','status','--porcelain'],cwd=W).strip()
    target=W/'web-api/src/test/java/com/cryptoautotrader/api/service/CacheUpsertRollbackReproTest.java'
    with target.open('xb') as f:f.write((R/'CacheUpsertRollbackReproTest.java.txt').read_bytes())
    state('LOCAL_H2_REPRO_RUNNING',pid=os.getpid(),source=PIN,production_calls=0,product_code_changes=0)
    env=dict(os.environ,JAVA_HOME='C:/Program Files/Java/jdk-17',TEST_NET_GUARD='on')
    with (R/'repro-build.txt').open('xb') as log:
        p=subprocess.run([str(W/'gradlew.bat'),'--offline',':web-api:test','--tests','com.cryptoautotrader.api.service.CacheUpsertRollbackReproTest','--no-daemon'],cwd=W,env=env,stdout=log,stderr=subprocess.STDOUT,timeout=600)
    xml=W/'web-api/build/test-results/test/TEST-com.cryptoautotrader.api.service.CacheUpsertRollbackReproTest.xml'
    raw=xml.read_bytes();(R/'repro.xml').write_bytes(raw);tree=ET.fromstring(raw)
    state('REPRO_COMPLETED',source=PIN,rc=p.returncode,tests=int(tree.get('tests')),failures=int(tree.get('failures')),errors=int(tree.get('errors')),skipped=int(tree.get('skipped')),production_calls=0,product_code_changes=0,
          note='The overflow contract is expected to fail on the deployed baseline; H2 is not PostgreSQL validation')
if __name__=='__main__':
    try:main()
    except BaseException as ex:
        state('REPRO_UNCONFIRMED',category=type(ex).__name__,production_calls=0);raise
