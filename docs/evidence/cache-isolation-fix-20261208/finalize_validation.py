import hashlib,json,pathlib,subprocess,sys,zipfile,xml.etree.ElementTree as ET
R=pathlib.Path(__file__).resolve().parent;repo=R.parents[2]
v=json.loads((R/'fixture-state.json').read_text());assert v['status']=='VALIDATION_COMPLETE_AFTER_FIXTURE_RECHECK_NOT_DEPLOYED'
old_meta=json.loads((R.parent/'protection-alarm-final-20261207/recovery-r1/lf-jar-result.json').read_text())
old=pathlib.Path(old_meta['jar']);new=pathlib.Path(v['jar'])
assert hashlib.sha256(old.read_bytes()).hexdigest()=='b12eb42d6adc8ea78f4dbd9c242e8f891b9a1d2167e1511d1c752318b6962107'
assert hashlib.sha256(new.read_bytes()).hexdigest()==v['jar_sha256']
tool=R.parent/'d81b-exp1-src-20261125/jarcmp/jarm_u1.py'
assert tool.read_bytes()==subprocess.check_output(['git','show','HEAD:'+tool.relative_to(repo).as_posix()],cwd=repo)
def jarm(path,label):
    code="import runpy,sys;sys.stdout.reconfigure(encoding='utf-8',newline='\\n');sys.argv=sys.argv[1:];runpy.run_path(sys.argv[0],run_name='__main__')"
    p=subprocess.run([sys.executable,'-I','-B','-X','utf8','-c',code,str(tool),str(path)],capture_output=True,timeout=60)
    if p.returncode or p.stderr:raise RuntimeError('JARM_FAILED')
    (R/(label+'-jarm.txt')).write_bytes(p.stdout)
    rows=[s.split('\t',1) for s in p.stdout.decode().splitlines()];assert len(dict(rows))==len(rows)
    return dict(rows),hashlib.sha256(p.stdout).hexdigest()
a,ah=jarm(old,'old');b,bh=jarm(new,'new')
changed=sorted(n for n in a.keys()&b.keys() if a[n]!=b[n]);added=sorted(b.keys()-a.keys());deleted=sorted(a.keys()-b.keys())
expected_changed={'com/cryptoautotrader/api/entity/MarketDataCacheEntity.class','com/cryptoautotrader/api/service/MarketDataSyncService.class','com/cryptoautotrader/api/service/MarketDataUpsertService.class'}
expected_added={'db/migration/V98__market_data_cache_volume_capacity.sql'}
def strip(n):return n.removeprefix('BOOT-INF/classes/')
unexpected=[n for n in changed if strip(n) not in expected_changed]+[n for n in added if strip(n) not in expected_added]+deleted
with zipfile.ZipFile(new) as z:raw_entries=len(z.namelist())
result=dict(source=v['source'],jar_sha256=v['jar_sha256'],old_jar_sha256=hashlib.sha256(old.read_bytes()).hexdigest(),old_jarn=len(a),new_jarn=len(b),old_jarm=ah,new_jarm=bh,raw_zip_entries=raw_entries,changed=changed,added=added,deleted=deleted,unexpected=unexpected)
(R/'jar-comparison.json').write_text(json.dumps(result,indent=2)+'\n')
assert not unexpected
full=json.loads((R/'full-results.json').read_text());resolved=set(v['resolved_failed_suites'])
replacements={}
for p in (R/'fixture-results').glob('*.xml'):
    t=ET.fromstring(p.read_bytes());replacements['web-api-'+p.name]={k:int(t.get(k)) for k in ['tests','failures','errors','skipped']}
totals={k:0 for k in ['tests','failures','errors','skipped']}
for p in (R/'full-results').glob('*.xml'):
    t=ET.fromstring(p.read_bytes());counts={k:int(t.get(k)) for k in totals}
    if p.name in replacements:
        assert counts['tests']==replacements[p.name]['tests'];counts=replacements[p.name]
    for k in totals:totals[k]+=counts[k]
assert totals['tests']==2146 and totals['failures']==0 and totals['errors']==0 and totals['skipped']==169
(R/'validation-result.json').write_text(json.dumps(dict(status='COMPOSITE_VALIDATION_COMPLETE_NOT_DEPLOYED',source=v['source'],original_full_rc=full['rc'],original_full_counts=full['counts'],resolved_suites=sorted(resolved),effective_counts=totals,passed=totals['tests']-totals['skipped'],note='Original two fixture failures remain preserved. Effective counts substitute only the two rechecked classes, not a second clean full run.',jar=result),indent=2)+'\n')
print(json.dumps(dict(effective_counts=totals,jar=result)))
