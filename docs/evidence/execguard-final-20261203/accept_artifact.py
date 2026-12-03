"""Final local acceptance of one completed regression/jar run; no rebuilding or production access."""
import hashlib,json,pathlib,subprocess
R=pathlib.Path(__file__).resolve().parent;O=R/'run1';repo=R.parents[2]
v=json.loads((O/'final.json').read_text());assert v['status']=='REGRESSION_AND_LF_JAR_PASSED_NOT_DEPLOYED'
changed=subprocess.check_output(['git','diff','--name-only','48f44109',v['source']],cwd=repo).decode().splitlines()
allowed={p.split('/src/main/java/',1)[1][:-5] for p in changed if '/src/main/java/' in p and p.endswith('.java')}
delta=json.loads((O/'delta.json').read_text());classified=[]
for kind,names in delta.items():
    for name in names:
        key=name.removeprefix('BOOT-INF/classes/').removesuffix('.class').split('$',1)[0]
        classified.append({'kind':kind,'jar_entry':name,'source_class':key,'expected':key in allowed})
assert all(x['expected'] for x in classified),classified
assert not delta['deleted'],delta
tools=R.parent/'d81b-exp1-src-20261125/jarcmp'
expected={'jarm_u1.py':'a9fbb48cfa363b5ba5bd77d04c0f0d1acce11c777ac989eb05b5f96bac8a7d61','jarcmp_v2_u1.py':'56f5d3bab560f064ccec049fb92563b3d2a3ddfde06908da4e31a51b33383046'}
assert all(hashlib.sha256((tools/n).read_bytes()).hexdigest()==h for n,h in expected.items())
(R/'class-delta-review.json').write_text(json.dumps(classified,indent=2)+'\n')
totals={k:sum(m[k] for m in v['tests'].values()) for k in ['tests','passed','failed','errors','skipped']}
out={'status':'FINAL_LOCAL_VALIDATION_ACCEPTED_NOT_DEPLOYED','source':v['source'],'totals':totals,'jar_sha256':v['jar_sha256'],'JARM':v['JARM'],'JARN':v['JARN'],
     'delta_counts':v['delta_counts'],'unexplained_delta':0,'monitor':json.loads((R/'monitor-r6-lock.json').read_text()),'frontend_build_reused':'43e13c76','production_changed':False}
(R/'validation-final.json').write_text(json.dumps(out,indent=2)+'\n');print(json.dumps(out))
