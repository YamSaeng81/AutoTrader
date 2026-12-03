"""반례 고정 — 기존 start/takeover 로는 사용자가 직접 시작한 RUNNING #94 를 정당하게 이어받을 수 없다. python -I test_existing_refuse.py

기점 monitor-r2 사본과 adopt-r1 사본 양쪽에서 같은 결과가 나와야 한다(기존 경로 조건을 느슨하게 하지 않았다는 근거).
실제 cr.main(이력·잠금 검사 포함)을 부른다 — run() 직접 호출로 우회하지 않는다. 외부 호출 0(test_cont 차단 + 대역).
상태: 12-02 12:43~12:46 KST 실제 관측과 같은 모양(#94 REAL/RUNNING·무보유·무미결, 준비 배치 pair94-cont-20261202-r1 은
run-once/pid 없음, 12-01 유한 배치는 COMPLETE). 값은 합성이다.
"""
import hashlib
import json
import pathlib
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import test_admission as ta  # noqa: E402
import test_cont as tc  # noqa: E402
import pair_monitor as base  # noqa: E402
import cont_monitor as cm  # noqa: E402
import cont_runner as cr  # noqa: E402

USER_STARTED = 1796182967.594155        # 12-02 12:42:47.594155 KST (#94 사용자 직접 시작, 실제 관측 epoch)


def history_db(status='RUNNING', started=USER_STARTED):
    return {'dyn94': {'status': status, 'mode': 'REAL', 'started_epoch': started, 'active': 0, 'fill_pending': 0,
                      'open_positions': 0, 'cleanup_pending': 0, 'order_ids': [1, 2]},
            'live215': {'status': 'STOPPED', 'mode': 'REAL'}, 'live203': {'status': 'RUNNING', 'mode': 'REAL'}}


class Existing(ta.Harness):
    mode = 'takeover'           # World: #94 RUNNING

    def setUp(self):
        super().setUp()
        self.w.t['started_epoch'] = USER_STARTED
        self.w.decide_now()
        base.sql_query = lambda sql, sid=None, tabular=False: json.dumps(history_db()).encode()
        (self.dir / 'prev').mkdir()
        staged = self.dir / 'pair94-cont-20261202-r1'        # 준비만 된 배치(STAGED_NOT_STARTED)
        staged.mkdir()
        (staged / 'run-config.json').write_text('{}')
        finite = self.dir / 'pair94-20261201-r1'              # 12-01 유한 배치(완료)
        finite.mkdir()
        (finite / 'final.json').write_text(json.dumps({'status': 'COMPLETE', 'gate': 'PASS'}))
        (finite / 'pid.txt').write_text('424242\n')

    def make_root(self, name, mode, predecessor, extra=None):
        root = self.dir / name
        root.mkdir()
        for n in cr.SOURCES:
            (root / n).write_bytes((HERE / n).read_bytes())
        manifest = cr.policy_manifest(cm.PRODUCT, {n: hashlib.sha256((HERE / n).read_bytes()).hexdigest() for n in cr.SOURCES})
        raw = cr.manifest_bytes(manifest)
        (root / 'policy-manifest.json').write_bytes(raw)
        cfg = {'batch_name': name, 'mode': mode, 'predecessor': predecessor, 'interval_budget': '11027.50',
               'live203_reserve': '20050', 'no_decision_grace_seconds': 4200, 'backend_started_at': tc.BE_AT,
               'frontend_started_at': tc.FE_AT, 'allow_emergency_escalation': True,
               'lease': dict(ta.LEASE, review_pin=hashlib.sha256(raw).hexdigest()),
               'backend_image': ta.BE_IMAGE, 'frontend_image': ta.FE_IMAGE}
        cfg.update(extra or {})
        (root / 'run-config.json').write_text(json.dumps(cfg))
        return root

    def run_main(self, root):
        with self.assertRaises(RuntimeError) as e:
            cr.main(root, self.dir / 'blocks', self.dir / 'prev', self.dir)
        self.assertEqual(self.control_posts(), [])          # 시작·정지·비상정지 0
        self.assertEqual(self.lease_posts(), [])            # 임대 부여 요청 0
        self.assertFalse((self.dir / 'blocks' / 'RUN-LOCK').exists())     # 잠금을 만들거나 넘겨받지 않았다
        self.assertEqual(self.blocked(), [])
        return str(e.exception)

    def test_start_refuses_running_without_restart_request(self):
        root = self.make_root('pair94-cont-20261202-r2', 'start', 'pair94-20261201-r1')
        self.assertEqual(self.run_main(root), 'HISTORY_NOT_CLOSED')
        hist = json.loads((root / 'history.json').read_text())
        self.assertFalse(hist['checks']['dyn94_stopped_real_settled'])       # RUNNING 은 start 대상이 아니다
        self.assertNotIn(('POST', base.START), self.w.calls)

    def test_takeover_from_staged_unstarted_batch_refused(self):
        root = self.make_root('pair94-cont-20261202-r2', 'takeover', 'pair94-cont-20261202-r1')
        self.assertEqual(self.run_main(root), 'TAKEOVER_PRECONDITION_FAILED')
        c = json.loads((root / 'history.json').read_text())['checks']
        self.assertFalse(c['predecessor_was_armed'])                         # 실제로 armed 된 적 없음
        self.assertFalse(c['predecessor_processes_dead'])                    # pid 기록 없음 — 확인 불가
        self.assertFalse((self.dir / 'pair94-cont-20261202-r1' / '01-DYNAMIC-94').exists())   # 이력을 만들지 않았다

    def test_takeover_from_finite_complete_batch_rejected_by_config(self):
        root = self.make_root('pair94-cont-20261202-r2', 'takeover', 'pair94-20261201-r1')
        self.assertEqual(self.run_main(root), 'TAKEOVER_ONLY_FROM_CONTINUOUS_BATCH')

    def test_unknown_mode_without_its_registration_rejected(self):
        root = self.make_root('pair94-cont-20261202-r2', 'adopt', 'pair94-cont-20261202-r1')
        self.assertEqual(self.run_main(root), 'CONFIG_KEYS_REJECTED')

    def test_start_monitor_arm_on_running_held_without_post(self):
        cfg = dict(self.cfg_obj, mode='start', baseline_started_epoch=tc.PREV_STARTED)
        self.cfg_path.write_text(json.dumps(cfg))
        with self.assertRaises(RuntimeError) as e:
            cm.main(str(self.cfg_path), max_loops=5)
        self.assertEqual(str(e.exception), 'INITIAL_TARGET_NOT_STOPPED_EMPTY')
        self.assertEqual(self.control_posts(), [])
        self.assertEqual(self.lease_posts(), [])
        self.assertEqual(self.w.t['status'], 'RUNNING')


if __name__ == '__main__':
    unittest.main(verbosity=2)
