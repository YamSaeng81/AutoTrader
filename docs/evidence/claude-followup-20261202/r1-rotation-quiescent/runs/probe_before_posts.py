"""수정 전 후보에서 반복 시험 2건이 어떤 사유로 몇 번 POST 했는지 기록(외부 호출 0)."""
import os, sys, json, pathlib, unittest
os.environ['R1_SRC'] = str(pathlib.Path(__file__).resolve().parent.parent.parent.parent / 'dynamic94-continuous-20261201')
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import test_r1_quiescent as t
out = {}
for name in ('test_transient_sol_arrival_across_midnight_defers_then_recovers_match_no_stop', 'test_never_quiet_within_window_stays_deferred_not_match'):
    case = t.MidnightLoop(name)
    case.setUp()
    try:
        try:
            getattr(case, name)()
            res = 'PASSED'
        except Exception as e:
            res = type(e).__name__ + ':' + str(e)[:80]
        so = case.out / 'segments' / '20261202' / 'summary-open.json'
        sm = case.out / 'segments' / '20261202' / 'summary.json'
        out[name] = {'result': res, 'posts': case.posts(), 'ended_by': json.loads(so.read_text()).get('ended_by') if so.exists() else None,
                     'rotation_reconcile': json.loads(sm.read_text())['reconcile'] if sm.exists() else None, 'blocked': case.blocked()}
    finally:
        case.tearDown()
print(json.dumps(out, indent=1, ensure_ascii=False))
