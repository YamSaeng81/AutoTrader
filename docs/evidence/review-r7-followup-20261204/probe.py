"""Rerun the lead review's four counterexamples against the new copies; file only."""
import importlib.util,json,pathlib,sys,tempfile
R=pathlib.Path(__file__).resolve().parent
S=R.parent/'claude-r7-followup-20261204'
def load(n,p):
    s=importlib.util.spec_from_file_location(n,p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
c=S/'cause-r8';sys.path.insert(0,str(c))
t=load('review_segments',c/'test_segments_r7.py')
ws=[{'kind':'SCAN_LOG_WINDOW','first':t.T('2026-12-03T04:20:14Z'),'last':t.T('2026-12-03T04:35:00Z'),'src':'part1'},
    {'kind':'SCAN_LOG_WINDOW','first':t.T('2026-12-03T04:55:00Z'),'last':t.T('2026-12-03T05:16:54Z'),'src':'part2'}]
v=t.xdecide(t.xscans(t.m5())[:2],ws)['log_vs_db_after_split']
assert v['verdict']!='일치' and '공백' in v['log_HOLD']
rows=[{'case':'20min_gap','result':v}]
c=S/'recovery-r10';sys.path.insert(0,str(c));t=load('review_classify',c/'test_classify.py')
for name,data in [('invalid_json',b'not-json'),('empty_object',b'{}'),('first_grant_false',b'{"first_grant":false}')]:
    with tempfile.TemporaryDirectory() as td:
        f=t.Fixture(td).consumed_through('monitor').granted()
        (f.out/t.cl.GRANTED).write_bytes(data)
        v=t.cl.classify(f.b,f.blk)
        assert v['state']=='GRANT_EVIDENCE_INVALID',v
        rows.append({'case':name,'state':v['state']})
(R/'counterexamples.json').write_text(json.dumps(rows,ensure_ascii=False,indent=1),encoding='utf-8')
print('Four prior counterexamples closed')
