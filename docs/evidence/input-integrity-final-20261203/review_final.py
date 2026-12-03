"""Audit final jar/class differences; publish selected metadata, keep raw test archive local."""
import hashlib,json,pathlib,subprocess
R=pathlib.Path(__file__).resolve().parent;raw=R/'run1';out=R/'public';out.mkdir()
v=json.loads((raw/'final.json').read_bytes());delta=json.loads((raw/'delta.json').read_bytes())
assert v['source']=='bf2514f5a6cf79196c5ad65de667baf5ebd27497'
assert v['production_changes']==0 and v['status']=='REGRESSION_AND_LF_JAR_PASSED_NOT_DEPLOYED'
jar=pathlib.Path(v['jar']);assert hashlib.sha256(jar.read_bytes()).hexdigest()==v['jar_sha256']
known=['DynamicTradingService','LiveTradingService','InsufficientCandleTally','ReservedStrategyInputs'];base='BOOT-INF/classes/com/cryptoautotrader/api/service/'
entries=[]
for kind,paths in delta.items():
 for path in paths:
  root=path.removeprefix(base).split('$')[0].removesuffix('.class')
  ok=path.startswith(base) and path.endswith('.class') and root in known
  entries.append({'kind':kind,'path':path,'expected_source_class':root,'expected':ok})
assert all(r['expected'] for r in entries) and not delta['deleted']
resources=json.loads((raw/'resources.json').read_bytes());assert all(not r['crlf'] and r['matches_blob'] for r in resources)
guard=(raw/'NET-GUARD-summary.txt').read_text();assert 'installed_during_run=true\n' in guard and 'blocked_external_attempts=0\n' in guard
totals={k:sum(m[k] for m in v['tests'].values()) for k in ['tests','passed','failed','errors','skipped']}
assert totals=={'tests':2066,'passed':1919,'failed':0,'errors':0,'skipped':147}
review={'status':v['status'],'source':v['source'],'completed_at':v['at'],'totals':totals,'modules':v['tests'],'jar_sha256':v['jar_sha256'],'JARM':v['JARM'],'JARN':v['JARN'],'old_JARN':v['old_JARN'],'delta':entries,'resources_checked':len(resources),'resource_mismatches':0,'network_guard':guard.split('\n\n')[0],
 'before':json.loads((raw/'before.json').read_bytes()),'after':json.loads((raw/'regression-exit.json').read_bytes()),'frontend_rebuilt':False,'production_changes':0,
 'local_only_files':{n:{'bytes':(raw/n).stat().st_size,'sha256':hashlib.sha256((raw/n).read_bytes()).hexdigest()} for n in ['test-results.zip','regression.log','bootjar.log']}}
(out/'validation.json').write_text(json.dumps(review,ensure_ascii=False,indent=2)+'\n',encoding='utf-8',newline='\n')
for n in ['jar-exit.json','new-jarm.txt','old-jarm.txt','jar-diff.txt']:(out/n).write_bytes((raw/n).read_bytes())
print(json.dumps({'totals':totals,'delta':v['delta_counts'],'resources':len(resources),'jar_sha256':v['jar_sha256']},ensure_ascii=False))
