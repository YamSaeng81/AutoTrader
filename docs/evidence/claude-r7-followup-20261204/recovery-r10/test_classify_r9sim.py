"""classify.py 교차 확인 — r9 실제 러너·감시기·임대 갱신기를 r9 제출 시험의 결정적 시뮬레이터로 돌려 남은 파일을 분류한다.

python -I -B -X utf8 test_classify_r9sim.py
- 시뮬레이터·체인 준비는 transition-r9-20261203/monitor-r9/test_transition.py 를 읽기만 하고 그대로 쓴다(그 폴더 파일 변경 0).
- 운영의 `cont_runner.__main__` 예외 처리(BLOCKED-RUNNER·error.json 기록)는 시험이 cr.main 을 직접 부르므로 실행되지 않는다.
  아래 main_wrapper 가 그 6줄과 같은 순서·같은 내용으로 남긴다(원문 cont_runner.py 698~705행).
- 파일은 모두 임시 폴더의 합성이다. 실제 운영 r9 실행 파일은 아직 없다.
"""
import hashlib
import json
import os
import pathlib
import sys
import unittest
from unittest.mock import patch

HERE = pathlib.Path(__file__).resolve().parent
R9 = HERE.parent.parent / 'transition-r9-20261203' / 'monitor-r9'   # r10 사본: 폴더가 한 단계 깊다
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))
sys.path.insert(1, str(R9))

import classify as cl  # noqa: E402
import test_transition as tt  # noqa: E402

base, cr, ho, tr, cm, tadopt = tt.base, tt.cr, tt.ho, tt.tr, tt.cm, tt.tadopt


def snap(*roots):
    return {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for r in roots for p in sorted(pathlib.Path(r).rglob('*')) if p.is_file()}


class Sim(tt.TransitionBase):
    def main_wrapper(self, root, exc):
        """cont_runner.py __main__ 의 예외 처리와 같은 기록."""
        try:
            if cr.STATE['lock_owned'] and (self.dir / 'blocks').is_dir():
                base.record(self.dir / 'blocks' / ('BLOCKED-RUNNER-%d.json' % os.getpid()),
                            {'reason': type(exc).__name__ + ':' + base.safe_reason(exc)})
        except Exception:
            pass
        base.record(root / 'error.json', {'status': 'INCOMPLETE_NO_RETRY', 'category': type(exc).__name__, 'reason': base.safe_reason(exc)})

    def classify(self, root, state):
        before = snap(root, self.dir / 'blocks')
        r = cl.classify(root, self.dir / 'blocks')
        self.assertEqual(snap(root, self.dir / 'blocks'), before)
        self.assertEqual(r['state'], state, json.dumps(r, ensure_ascii=False, default=str)[:2000])
        return r

    def test_pre_consume_failure_real_refusal(self):
        self.prepare_chain()
        root, ap = self.make_trans(tt.S1)
        self.lease.get_shows_valid = True
        cr.STATE['lock_owned'] = False
        base.SLEEP = self.clock.sleep
        with self.assertRaises(RuntimeError) as e:
            cr.main(root, self.dir / 'blocks', self.dir / 'prev', self.dir, transition_approval=str(ap))
        self.main_wrapper(root, e.exception)
        r = self.classify(root, 'PRE_CONSUME_FAILURE')
        self.assertEqual(r['report']['stage'], 'checks_refused')
        self.assertEqual(r['report']['failed_checks'], ['no_valid_lease_held'])
        self.assertEqual(r['report']['runner_error']['reason'], 'TRANSITION_PRECONDITION_FAILED')
        self.assertEqual(r['report']['runner_block'], cl.ABSENT)
        self.assertEqual(r['anomalies'], [])

    def test_post_marker_failure_real_enospc(self):
        self.prepare_chain()
        root, ap = self.make_trans(tt.S1)
        real = ho._write_excl

        def write_excl(path, data):
            if pathlib.Path(path).name.startswith('TRANSITION-APPROVAL-'):
                raise OSError(28, 'ENOSPC')
            return real(path, data)
        base.SLEEP = self.clock.sleep
        cr.STATE['lock_owned'] = False
        with patch.object(ho, '_write_excl', write_excl):
            with self.assertRaises(OSError) as e:
                cr.main(root, self.dir / 'blocks', self.dir / 'prev', self.dir, transition_approval=str(ap))
        self.main_wrapper(root, e.exception)
        r = self.classify(root, 'POST_MARKER_FAILURE')
        self.assertEqual(r['report']['stage'], 'between_markers_or_before_consumed_record')
        self.assertEqual(r['report']['markers']['transition'], 'TRANSITION-%s-DYNAMIC-94-%s' % (tt.HAND, tadopt.USER_STARTED_TXT))
        self.assertEqual(r['report']['markers']['approval'], cl.ABSENT)
        self.assertEqual(r['report']['runner_block'], 'BLOCKED-RUNNER-%d.json' % os.getpid())
        self.assertEqual(r['anomalies'], [])

    def test_pregrant_hold_real_monitor(self):
        self.prepare_chain()
        root, ap = self.make_trans(tt.S1)
        real = cm.arm

        def arm(*a, **k):
            res = real(*a, **k)
            base.record(self.dir / 'blocks' / 'BLOCKED-DYNAMIC-94-20261204T090000000000Z.json', {'sid': 94, 'reason': 'X', 'at': 'x'})
            return res
        with patch.object(cm, 'arm', arm):
            self.launch_transition(root, ap, until_observing=False)
            self.assert_pregrant_hold_t(['block_dir_exactly_expected'])
        self.main_wrapper(root, self.runner.exc)
        r = self.classify(root, 'PREGRANT_HOLD')
        rep = r['report']
        self.assertEqual(rep['hold']['reason'], 'LEASE_HALTED_HANDOVER_PREGRANT_REFUSED')
        self.assertEqual(rep['lease_rows']['last_code'], 'HANDOVER_PREGRANT_REFUSED:block_dir_exactly_expected')
        self.assertEqual(rep['lease_rows']['ok'], 0)
        self.assertEqual(rep['runner_error']['reason'], 'TRANSITION_NOT_ADMITTED')
        self.assertEqual(rep['consumed_record'], 'present')
        self.assertEqual(r['anomalies'], [])

    def test_admitted_then_next_planned_deploy_hold(self):
        self.prepare_chain()
        s1, _ = self.accept()
        r = self.classify(s1, 'TRANSITION_ADMITTED_OBSERVING')
        self.assertTrue(r['report']['first_grant']['first_grant'])
        self.assertEqual(r['anomalies'], [])
        self.pins['backend'] = dict(self.pins['backend'], image=tt.NEW3_BE_IMAGE, started_at=tt.NEW3_BE_AT)
        self.lease.boot, self.lease.granted = tt.NEW3_BOOT, False
        self.sim.run(until=lambda: all(p.rc is not None for p in self.procs.values()) and self.runner.rc is not None, max_seconds=1800)
        if self.runner.exc is not None:
            self.main_wrapper(s1, self.runner.exc)
        r = self.classify(s1, 'NEXT_PLANNED_DEPLOY_HOLD')
        self.assertIn(r['report']['hold']['reason'], cl.PLANNED_HOLD_REASONS)
        self.assertEqual(r['anomalies'], [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
