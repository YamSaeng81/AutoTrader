"""Independent local counterexamples; no operational calls."""
import importlib.util,json,pathlib,sys,tempfile
ROOT=pathlib.Path(__file__).resolve().parent
EV=ROOT.parent
def load(name,p):
 spec=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
c=EV/'claude-cause-r7-20261204/cause-r7';sys.path.insert(0,str(c))
tests=load('r7tests',c/'test_segments_r7.py');sg=tests.sg
windows=[{'kind':'SCAN_LOG_WINDOW','first':tests.T('2026-12-03T04:20:14Z'),'last':tests.T('2026-12-03T04:35:00Z'),'src':'part1'},
         {'kind':'SCAN_LOG_WINDOW','first':tests.T('2026-12-03T04:55:00Z'),'last':tests.T('2026-12-03T05:16:54Z'),'src':'part2'}]
result=tests.xdecide(tests.xscans(tests.m5())[:2],windows)['log_vs_db_after_split']
rows=[{'case':'disjoint_log_windows_20min_gap','actual':result,'incorrect_match':result['verdict']=='일치'}]
t=EV/'transition-recovery-r9-20261204';sys.path.insert(0,str(t));tc=load('classifytests',t/'test_classify.py')
for label,data in [('invalid_json',b'not-json'),('empty_object',b'{}'),('first_grant_false',b'{"first_grant":false}')]:
 with tempfile.TemporaryDirectory() as td:
  f=tc.Fixture(td).consumed_through('monitor').granted()
  (f.out/tc.cl.GRANTED).write_bytes(data)
  v=tc.cl.classify(f.b,f.blk)
  rows.append({'case':'grant_'+label,'state':v['state'],'anomalies':v['anomalies'],
               'incorrect_admitted':v['state']=='TRANSITION_ADMITTED_OBSERVING'})
(ROOT/'counterexamples.json').write_text(json.dumps(rows,indent=2,ensure_ascii=True)+'\n')
print(json.dumps(rows,ensure_ascii=True))
