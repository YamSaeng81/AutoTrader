"""review-cause-r7/probe.py 와 같은 입력 4건을 r8 집계·r10 검사기로 다시 돌린다. 원래 probe.py 는 고치지 않았다(r7·r9 경로 고정).

python -I -B -X utf8 runs/probe_after.py   → runs/counterexamples-after.json
외부 호출 없음. 입력은 probe.py 와 같은 합성 값(창 두 개·부여 파일 바이트 3종)이다.
"""
import importlib.util
import json
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent


def load(name, p):
    spec = importlib.util.spec_from_file_location(name, p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


c = ROOT / 'cause-r8'
sys.path.insert(0, str(c))
tests = load('r7tests', c / 'test_segments_r7.py')
sg = tests.sg
assert pathlib.Path(sg.__file__).resolve().parent == c
windows = [{'kind': 'SCAN_LOG_WINDOW', 'first': tests.T('2026-12-03T04:20:14Z'), 'last': tests.T('2026-12-03T04:35:00Z'), 'src': 'part1'},
           {'kind': 'SCAN_LOG_WINDOW', 'first': tests.T('2026-12-03T04:55:00Z'), 'last': tests.T('2026-12-03T05:16:54Z'), 'src': 'part2'}]
result = tests.xdecide(tests.xscans(tests.m5())[:2], windows)['log_vs_db_after_split']
rows = [{'case': 'disjoint_log_windows_20min_gap', 'code': 'cause-r8', 'actual': result,
         'incorrect_match': result['verdict'] == '일치'}]
t = ROOT / 'recovery-r10'
sys.path.insert(0, str(t))
tc = load('classifytests', t / 'test_classify.py')
assert pathlib.Path(tc.cl.__file__).resolve().parent == t
for label, data in [('invalid_json', b'not-json'), ('empty_object', b'{}'), ('first_grant_false', b'{"first_grant":false}')]:
    with tempfile.TemporaryDirectory() as td:
        f = tc.Fixture(td).consumed_through('monitor').granted()
        (f.out / tc.cl.GRANTED).write_bytes(data)
        v = tc.cl.classify(f.b, f.blk)
        rows.append({'case': 'grant_' + label, 'code': 'recovery-r10', 'state': v['state'], 'anomalies': v['anomalies'],
                     'incorrect_admitted': v['state'] == 'TRANSITION_ADMITTED_OBSERVING'})
(ROOT / 'runs' / 'counterexamples-after.json').write_bytes((json.dumps(rows, indent=2, ensure_ascii=False) + '\n').encode('utf-8'))
print(json.dumps([(r['case'], r.get('incorrect_match', r.get('incorrect_admitted'))) for r in rows], ensure_ascii=False))
