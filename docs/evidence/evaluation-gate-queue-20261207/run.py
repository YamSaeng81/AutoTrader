"""Finite baseline and targeted validation; no production calls or jar build."""
import os,pathlib,subprocess,sys,json,xml.etree.ElementTree as ET
R=pathlib.Path(__file__).resolve().parent
W=pathlib.Path('C:/Users/SangJoon_Lee/orca/workspaces/crypto-auto-trader/cat-eval-attempt-1207')
P=W/'web-api/src/main/java/com/cryptoautotrader/api/service/EvaluationAttemptGate.java'
T=W/'web-api/src/test/java/com/cryptoautotrader/api/service/GateQueueTest.java'
env=dict(os.environ,JAVA_HOME='C:/Program Files/Java/jdk-17',TEST_NET_GUARD='on')
env.pop('EVAL_LEDGER_PG_URL',None)
def run(label,classes):
    cmd=[str(W/'gradlew.bat'),'--offline',':web-api:test','--no-daemon']
    for c in classes:cmd+=['--tests','com.cryptoautotrader.api.service.'+c]
    with (R/(label+'.txt')).open('xb') as f:
        p=subprocess.run(cmd,cwd=W,env=env,stdout=f,stderr=subprocess.STDOUT,timeout=300)
    counts=dict(tests=0,failures=0,errors=0,skipped=0)
    for c in classes:
        x=W/('web-api/build/test-results/test/TEST-com.cryptoautotrader.api.service.'+c+'.xml')
        data=x.read_bytes();(R/(label+'-'+c+'.xml')).write_bytes(data)
        node=ET.fromstring(data)
        for k in counts:counts[k]+=int(node.get(k,'0'))
    result=dict(rc=p.returncode,counts=counts)
    (R/(label+'.json')).write_text(json.dumps(result,indent=2)+'\n')
    print(label,result,flush=True)
    return result
assert subprocess.check_output(['git','rev-parse','HEAD'],cwd=W,text=True).strip()=='709cfd4d4e0401deca62a7560057cf828eecdab3'
assert not subprocess.check_output(['git','diff','--name-only'],cwd=W,text=True).strip()
assert not T.exists() or T.read_bytes()==(R/'GateQueueTest.java').read_bytes()
original=P.read_text(encoding='utf-8');(R/'Gate-before.java.txt').write_text(original,encoding='utf-8',newline='\n')
T.write_bytes((R/'GateQueueTest.java').read_bytes())
red=json.loads((R/'red.json').read_text()) if (R/'red.json').exists() else run('red',['GateQueueTest'])
# The old zero-queue executor also rejects the immediate recovery probe while
# its released workers are still unwinding. Preserve both baseline failures.
assert red['rc']!=0 and red['counts']['failures']==2 and red['counts']['errors']==0,red
s=original.replace('private final ExecutorService workers;','private final ThreadPoolExecutor workers;')
s=s.replace('new SynchronousQueue<>()','new ArrayBlockingQueue<>(2)')
s=s.replace('        Future<Decision> future;','        long deadline=System.nanoTime()+TimeUnit.MILLISECONDS.toNanos(waitMillis);\n        Future<Decision> future;')
s=s.replace('                var key=keySource.get();','                if (System.nanoTime() >= deadline) return Decision.UNCONFIRMED;\n                var key=keySource.get();')
s=s.replace('                Boolean verdict=claim.apply(key);','                if (System.nanoTime() >= deadline) return Decision.UNCONFIRMED;\n                Boolean verdict=claim.apply(key);')
s=s.replace('future.get(waitMillis,TimeUnit.MILLISECONDS)','future.get(Math.max(0,deadline-System.nanoTime()),TimeUnit.NANOSECONDS)')
s=s.replace('future.cancel(true);','future.cancel(true);workers.remove((Runnable)future);')
assert s!=original
P.write_text(s,encoding='utf-8',newline='\n')
(R/'Gate-after.java.txt').write_text(s,encoding='utf-8',newline='\n')
green=run('green',['GateQueueTest','EvaluationAttemptGateTest','EvaluationAttemptProtectionTest','EvaluationAttemptRestartRegressionTest'])
assert green['rc']==0 and green['counts']['failures']==green['counts']['errors']==green['counts']['skipped']==0,green
