"""One full backend regression on an immutable candidate, with explicit receipt."""
import datetime,hashlib,json,os,pathlib,subprocess,time,xml.etree.ElementTree as ET
R=pathlib.Path(__file__).resolve().parent
W=pathlib.Path('C:/Users/SangJoon_Lee/orca/workspaces/crypto-auto-trader/cat-eval-attempt-1207')
def git(*args):return subprocess.check_output(['git',*args],cwd=W,text=True).strip()
if __name__=='__main__':
    pin=git('rev-parse','HEAD')
    if not pin.startswith('53a2f6f8') or git('diff','--name-only'):raise SystemExit('CANDIDATE_NOT_PINNED')
    if (R/'full-start.json').exists():raise SystemExit('FULL_RUN_ALREADY_STARTED')
    env=dict(os.environ,JAVA_HOME='C:/Program Files/Java/jdk-17',TEST_NET_GUARD='on')
    env.pop('EVAL_LEDGER_PG_URL',None)
    cmd=[str(W/'gradlew.bat'),'--offline','test','--no-daemon']
    start={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'source':pin,'command':cmd,'production_calls':0}
    (R/'full-start.json').write_text(json.dumps(start,indent=2)+'\n',encoding='utf-8')
    before=time.monotonic()
    with (R/'full-build.txt').open('wb') as out:
        p=subprocess.run(cmd,cwd=W,env=env,stdout=out,stderr=subprocess.STDOUT,timeout=2400)
    totals={k:0 for k in ('tests','failures','errors','skipped','suites')};files=[]
    for module in ('core-engine','strategy-lib','exchange-adapter','web-api'):
        for path in sorted((W/module/'build/test-results/test').glob('TEST-*.xml')):
            raw=path.read_bytes();node=ET.fromstring(raw)
            if node.tag!='testsuite':continue
            totals['suites']+=1
            for key in ('tests','failures','errors','skipped'):totals[key]+=int(node.get(key,'0'))
            files.append({'path':str(path.relative_to(W)).replace('\\','/'),'sha256':hashlib.sha256(raw).hexdigest()})
    receipt={**start,'ended_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'elapsed_seconds':time.monotonic()-before,'rc':p.returncode,'totals':totals,
        'after_source':git('rev-parse','HEAD'),'after_tracked_diff':git('diff','--name-only'),
        'xml_files':files,'jar_built':False}
    (R/'full-result.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({k:v for k,v in receipt.items() if k!='xml_files'},indent=2))
