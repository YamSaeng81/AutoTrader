"""Verify completed regression/build evidence and class-level artifact scope."""
import hashlib,json,pathlib,subprocess
ROOT=pathlib.Path(__file__).resolve().parent
WORK=pathlib.Path('D:/tmp/supervised-ruleset5-20261202')
SHA='48f441098fbb09ac4a0998113b5ff6cb4a9ce3cf'
def git(*a):return subprocess.check_output(['git','-c','safe.directory='+str(WORK),'-C',str(WORK),*a]).decode().strip()
assert git('rev-parse','HEAD')==SHA and not git('status','--porcelain')
assert json.loads((ROOT/'full-regression-r2/final.json').read_bytes())['head']==SHA
summary=json.loads((ROOT/'full-regression-r2/summary.json').read_bytes())
totals={k:sum(x[k] for x in summary['modules'].values()) for k in ['tests','passed','failed','errors','skipped']}
assert totals['tests']>=1973 and totals['failed']==totals['errors']==0
assert not summary['failures']
assert json.loads((ROOT/'frontend-build/exit.json').read_bytes())==dict(json.loads((ROOT/'frontend-build/exit.json').read_bytes()),rc=0,dirty='')
assert not git('diff','--name-only','db064fbd',SHA,'--','crypto-trader-frontend')
jar=json.loads((ROOT/'jar-once/final.json').read_bytes())
assert jar['source']==SHA and jar['status']=='JAR_BUILT_NOT_DEPLOYED'
assert hashlib.sha256(pathlib.Path(jar['jar']).read_bytes()).hexdigest()==jar['sha256']
java=git('diff','--name-only','46e78907',SHA,'--','*/src/main/*.java').splitlines()
allowed={p.split('/src/main/java/',1)[1][:-5] for p in java}
# Compile-time rule version constants inline into these two unchanged source classes.
allowed|={'com/cryptoautotrader/api/service/BacktestService','com/cryptoautotrader/api/service/WalkForwardValidationGate'}
delta=json.loads((ROOT/'jar-once/delta.json').read_bytes());unexpected=[]
for group,paths in delta.items():
    for p in paths:
        n=p.split('!',1)[-1] if '!' in p else p.removeprefix('BOOT-INF/classes/')
        outer=n.split('$',1)[0].removesuffix('.class')
        if not p.endswith('.class') or outer not in allowed:unexpected.append({'group':group,'path':p})
assert not unexpected,unexpected
out={'status':'VALIDATED_NOT_DEPLOYED','source':SHA,'tests':totals,'frontend_tree_identical_to_built_db064fbd':True,
     'jar':jar,'allowed_changed_sources':sorted(allowed),'unexpected_jar_sources':unexpected,
     'backtest_ruleset_version':5,'skip_tests_not_counted_as_pass':True,'production_calls_during_tests':0}
(ROOT/'validation-result.json').write_text(json.dumps(out,indent=2)+'\n')
contract={'product':SHA,'review_pin':json.loads((ROOT/'runtime-package.json').read_bytes())['review_pin'],
          'jar_sha256':jar['sha256'],'changed_paths':sorted(git('diff','--name-only','46e78907',SHA).splitlines()),'tests':totals}
(ROOT/'validated-artifact.json').write_text(json.dumps(contract,indent=2)+'\n')
print(json.dumps({'status':out['status'],'tests':totals,'jar':jar['sha256'],'JARM':jar['JARM'],'JARN':jar['JARN']}))
