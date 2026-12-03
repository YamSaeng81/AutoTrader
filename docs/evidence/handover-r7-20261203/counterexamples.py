"""총괄 check_model.py 의 세 반례 — 수정 전(808579a5 순수 모형)과 r7 실제 러너 경로 비교. 외부 호출 0.
python -I -B -X utf8 counterexamples.py  →  counterexamples.json
수정 전: 모형이 잘못 수용(ACCEPT)해야 한다(반례 재현). r7: 같은 세 장면을 실제 cr.main→handover.check_runner 로 돌려 거절해야 한다.
"""
import json, pathlib, subprocess, sys
sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
GAP = HERE.parent / 'handover-gap-20261203'
sys.path.insert(0, str(GAP))
import test_handover_model as fx, handover_model as model   # noqa: E402

rows = []
for name in ('unknown_live215_status', 'conflicting_started_at', 'boolean_active_count'):
    record, approval, observed = fx.fixture()
    if name == 'unknown_live215_status':
        observed['live215']['status'] = None
    elif name == 'conflicting_started_at':
        record['execution']['started_at_kst'] = '2020-01-01T00:00:00+09:00'
        fx.rebind(record, approval)
    else:
        observed['dyn94']['active'] = False
    rows.append({'case': name, 'before_808579a5_model': 'ACCEPT' if not model.evaluate(record, approval, observed) else 'REJECT'})
tests = {'unknown_live215_status': 'Unknown.test_counterexample_live215_null_status',
         'conflicting_started_at': 'Unknown.test_counterexample_started_at_2020_rebound',
         'boolean_active_count': 'Unknown.test_counterexample_boolean_active_count'}
for r in rows:
    p = subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8', 'test_handover.py', tests[r['case']]], cwd=HERE / 'monitor-r7',
                       capture_output=True, text=True, encoding='utf-8')
    r['r7_runner_test'] = tests[r['case']]
    r['r7_result'] = 'REJECT_ASSERTED' if p.returncode == 0 else 'TEST_FAILED'
    r['r7_tail'] = p.stderr.strip().splitlines()[-1]
out = {'counterexamples': rows, 'production_calls': 0}
(HERE / 'counterexamples.json').write_text(json.dumps(out, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
print(json.dumps(out, ensure_ascii=False, indent=2))
assert all(r['before_808579a5_model'] == 'ACCEPT' and r['r7_result'] == 'REJECT_ASSERTED' for r in rows)
