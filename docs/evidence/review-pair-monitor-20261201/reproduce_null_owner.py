"""SQL three-valued-logic counterexample; file-only SQLite, no network."""
import json, pathlib, sqlite3, hashlib
ROOT=pathlib.Path(__file__).resolve().parent
SOURCE=ROOT.parent/'dynamic-pair-monitor-20261201'
con=sqlite3.connect(':memory:')
cases=[('LIVE',None),('DYNAMIC',None),(None,None),('LIVE',203),('DYNAMIC',94),('LIVE',215)]
rows=[]
for kind,sid in cases:
 old,new=con.execute("WITH o(session_kind,session_id) AS (VALUES (?,?)) SELECT NOT ((session_kind='LIVE' AND session_id=203) OR (session_kind='DYNAMIC' AND session_id=94)), NOT COALESCE(((session_kind='LIVE' AND session_id=203) OR (session_kind='DYNAMIC' AND session_id=94)),0) FROM o",(kind,sid)).fetchone()
 rows.append({'kind':kind,'sid':sid,'old_not_member':old,'null_safe_not_member':new,'old_where_includes':old==1,'null_safe_where_includes':new==1})
assert all(not x['old_where_includes'] and x['null_safe_where_includes'] for x in rows[:3])
assert all(not x['null_safe_where_includes'] for x in rows[3:5])
assert rows[5]['null_safe_where_includes']
checks=[]
for line in (SOURCE/'SHA256SUMS').read_text().splitlines():
 if not line.strip():continue
 digest,name=line.split(None,1);name=name.strip().lstrip('*')
 path=SOURCE/name
 checks.append({'file':name,'match':hashlib.sha256(path.read_bytes()).hexdigest()==digest})
assert all(x['match'] for x in checks)
v={'method':'SQLite SQL NULL/NOT/OR truth table; not PostgreSQL candidate integration test','cases':rows,'candidate_checksums':checks,'production_calls':0,'candidate_modified':False,'original_synthetic_reviewer_run':'38/38 passed; console output only, no raw log file captured'}
(ROOT/'null-owner-result.json').write_bytes((json.dumps(v,indent=2)+'\n').encode())
print(json.dumps({'null_owner_counterexamples':3,'checksum_count':len(checks),'mismatches':0,'network_calls':0}))
