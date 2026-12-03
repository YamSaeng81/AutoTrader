"""인계 판정 모형 시험 — 외부 호출 0. python -I -B test_handover_model.py

값은 합성이며 모양만 현재 r3(pair94-cont-20261202-r2, 핀 a1d5895c, #94 started 1796182967.594155)와
계획 배포(b2da889c, 감시 r6 핀 362267c9)를 따른다. 실제 이미지·boot 값이 아니다.
"""
import copy
import datetime
import pathlib
import sys
import tempfile
import threading
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import handover_model as hm  # noqa: E402

KST = datetime.timezone(datetime.timedelta(hours=9))
EPOCH = '1796182967.594155'
OLD = {'product_commit': '43e13c76' + '0' * 32, 'backend': {'image': 'sha256:' + 'a' * 64, 'started_at': '2026-12-02T07:32:11.2Z'},
       'frontend': {'image': 'sha256:' + 'c' * 64, 'started_at': '2026-12-02T07:32:28.9Z'},
       'product_boot_id': 'old-boot', 'kernel_boot_id': 'kboot', 'monitor_review_pin': 'a1d5895c' + '0' * 56}
NEW = {'product_commit': 'b2da889c' + '0' * 32, 'backend': {'image': 'sha256:' + 'b' * 64, 'started_at': '2026-12-03T03:00:00.1Z'},
       'frontend': OLD['frontend'], 'product_boot_id': 'new-boot', 'kernel_boot_id': 'kboot',
       'monitor_review_pin': '362267c9' + '0' * 56}
HOLD = {'status': 'HOLD_NO_LEASE_OPERATOR_REVIEW', 'reason': 'PIN_CHANGED', 'stop_sent_by_this_monitor': False}
BLOCK = 'BLOCKED-DYNAMIC-94-20261203T030005000000Z.json'


def fixture():
    record = {'schema': hm.RECORD_SCHEMA,
              'deploy': {'old': copy.deepcopy(OLD), 'new': copy.deepcopy(NEW),
                         'window': {'begin_kst': '2026-12-03T11:55:00+09:00', 'end_kst': '2026-12-03T12:15:00+09:00'}},
              'execution': {'session': {'kind': 'DYNAMIC', 'id': 94, 'trading_mode': 'REAL'}, 'started_epoch': EPOCH,
                            'started_at_kst': '2026-12-02T12:42:47.594155+09:00', 'dyn94_order_ids': [1, 2]},
              'predecessor': {'batch': 'pair94-cont-20261202-r2', 'runner_pid': 282298, 'observer_pid': 282399,
                              'watchdog_pid': 282703, 'config_pins': copy.deepcopy(OLD), 'hold_reason': 'PIN_CHANGED',
                              'hold_at_kst': '2026-12-03T12:00:05+09:00', 'hold_sha256': 'h' * 64, 'error_sha256': 'e' * 64},
              'locks': {'run_lock_sha256': 'l' * 64, 'adopt_marker_sha256': 'm' * 64, 'blocked': {BLOCK: 'k' * 64}},
              'successor': {'batch': 'pair94-cont-20261203-r1', 'review_pin': NEW['monitor_review_pin'], 'registration_sha256': 'r' * 64}}
    approval = {'schema': hm.APPROVAL_SCHEMA, 'handover_record_sha256': hm.sha(hm.canonical(record)),
                'approver_statement': '계획 배포 뒤 인계 기록을 확인하고 1회 승계를 승인(합성)',
                'approved_at_kst': '2026-12-03T12:20:00+09:00', 'expires_at_kst': '2026-12-03T12:50:00+09:00', 'nonce': 'n1'}
    observed = {'now': datetime.datetime(2026, 12, 3, 12, 25, tzinfo=KST), 'approval_consumed': False, 'handover_marker_exists': False,
                'pins': {'git': NEW['product_commit'], 'backend': dict(NEW['backend'], running=True, restarts=0),
                         'frontend': dict(NEW['frontend'], running=True, restarts=0)},
                'product_boot_id': 'new-boot', 'kernel_boot_id': 'kboot',
                'successor_review_pin': NEW['monitor_review_pin'], 'successor_registration_sha256': 'r' * 64,
                'hold': dict(HOLD), 'hold_sha256': 'h' * 64, 'error_sha256': 'e' * 64,
                'output_markers': {m: False for m in hm.FORBIDDEN_OUTPUT_MARKERS},
                'pids_alive': {282298: False, 282399: False, 282703: False}, 'control_procs': [],
                'lease': {'contract': True, 'no_valid': True},
                'run_lock_sha256': 'l' * 64, 'run_lock': {'batch_name': 'pair94-cont-20261202-r2', 'mode': 'adopt', 'started_epoch': EPOCH},
                'adopt_marker_name': 'ADOPT-DYNAMIC-94-' + EPOCH, 'adopt_marker_sha256': 'm' * 64,
                'blocked': {BLOCK: 'k' * 64}, 'blocked_reasons': {BLOCK: 'HOLD_NO_LEASE:PIN_CHANGED'}, 'unknown_block_files': [],
                'dyn94': {'status': 'RUNNING', 'mode': 'REAL', 'started_epoch': EPOCH, 'active': 0, 'fill_pending': 0,
                          'open_positions': 0, 'cleanup_pending': 0, 'order_ids': [1, 2]},
                'live215': {'status': 'STOPPED'}, 'live203': {'mode': 'REAL'}}
    return record, approval, observed


def rebind(record, approval):
    approval['handover_record_sha256'] = hm.sha(hm.canonical(record))


class Accept(unittest.TestCase):
    def test_planned_pin_hold_flat_dead_accepted(self):
        self.assertEqual(hm.evaluate(*fixture()), [])

    def test_each_planned_reason_accepted(self):
        for r in sorted(hm.PLANNED_HOLD_REASONS):
            rec, ap, ob = fixture()
            rec['predecessor']['hold_reason'] = r
            rebind(rec, ap)
            ob['hold']['reason'] = r
            ob['blocked_reasons'] = {BLOCK: 'HOLD_NO_LEASE:' + r}
            self.assertEqual(hm.evaluate(rec, ap, ob), [], r)

    def test_runner_block_alongside_hold_accepted_when_recorded(self):
        rec, ap, ob = fixture()
        rb = 'BLOCKED-RUNNER-282298.json'
        rec['locks']['blocked'][rb] = 'q' * 64
        rebind(rec, ap)
        ob['blocked'][rb] = 'q' * 64
        ob['blocked_reasons'][rb] = hm.RUNNER_BLOCK_REASON
        self.assertEqual(hm.evaluate(rec, ap, ob), [])


class Refuse(unittest.TestCase):
    def only(self, expect, mutate, rebind_record=False):
        rec, ap, ob = fixture()
        mutate(rec, ap, ob)
        if rebind_record:
            rebind(rec, ap)
        self.assertEqual(hm.evaluate(rec, ap, ob), expect)

    # 이전 감시 종료 원인 — 계획 전환과 무관하면 자동 승계 0
    def test_unplanned_reasons_refused(self):
        for r in ('OPERATOR_CANCEL', 'ADOPTED_START_CHANGED', 'ADOPTED_EXECUTION_UNCONFIRMED', 'RECONCILE_MISMATCH',
                  'SETTLEMENT_UNRESOLVED', 'WATCHDOG_LOST', 'ADOPT_LEASE_NOT_GRANTED', 'LEASE_HALTED_SUPERVISION_LEASE_HELD_BY_OTHER',
                  'ADOPTED_EXECUTION_UNCONFIRMED_BEFORE_STOP:WATCHDOG_LOST', 'PIN_CHANGED_BEFORE_STOP:CAP_READ_STALE',
                  'CONTROL_RESPONSE_UNKNOWN', 'HOLD_MARKER_PRESENT'):
            def m(rec, ap, ob, r=r):
                rec['predecessor']['hold_reason'] = r
                ob['hold']['reason'] = r
                ob['blocked_reasons'] = {BLOCK: 'HOLD_NO_LEASE:' + r}
            with self.subTest(r):
                self.only(['predecessor_hold_reason_planned'], m, rebind_record=True)

    def test_hold_outside_window_refused(self):
        self.only(['predecessor_hold_in_deploy_window'],
                  lambda rec, ap, ob: rec['predecessor'].update(hold_at_kst='2026-12-03T11:30:00+09:00'), True)

    def test_stop_markers_refused(self):
        for m in hm.FORBIDDEN_OUTPUT_MARKERS:
            with self.subTest(m):
                self.only(['predecessor_no_stop_or_final'], lambda rec, ap, ob, m=m: ob['output_markers'].update({m: True}))
        self.only(['predecessor_no_stop_sent'], lambda rec, ap, ob: ob['hold'].update(stop_sent_by_this_monitor=True))

    def test_hold_bytes_changed_refused(self):
        self.only(['predecessor_hold_bytes_recorded'], lambda rec, ap, ob: ob.update(hold_sha256='x' * 64))

    # 프로세스·임대
    def test_previous_monitor_alive_refused(self):
        self.only(['predecessor_processes_dead'], lambda rec, ap, ob: ob['pids_alive'].update({282703: True}))

    def test_other_control_process_refused(self):
        self.only(['no_other_control_process'], lambda rec, ap, ob: ob.update(control_procs=[999]))

    def test_new_lease_already_valid_refused(self):
        self.only(['no_valid_lease'], lambda rec, ap, ob: ob['lease'].update(no_valid=False))

    def test_lease_view_unknown_refused(self):
        self.only(['lease_view_contract'], lambda rec, ap, ob: ob['lease'].update(contract=False))

    # 잠금·차단
    def test_new_unknown_block_refused(self):
        def m(rec, ap, ob):
            ob['blocked']['BLOCKED-DYNAMIC-94-20261203T040000000000Z.json'] = 'z' * 64
            ob['blocked_reasons']['BLOCKED-DYNAMIC-94-20261203T040000000000Z.json'] = 'WATCHDOG_HEARTBEAT_STALE'
        self.only(['blocked_exactly_recorded', 'blocked_reasons_planned'], m)

    def test_unknown_file_in_block_dir_refused(self):
        self.only(['no_unknown_block_files'], lambda rec, ap, ob: ob.update(unknown_block_files=['TAKEOVER-x']))

    def test_block_removed_refused(self):
        self.only(['blocked_exactly_recorded', 'blocked_reasons_planned'],
                  lambda rec, ap, ob: (ob['blocked'].clear(), ob['blocked_reasons'].clear()))

    def test_lock_changed_or_other_batch_refused(self):
        self.only(['run_lock_is_predecessor'], lambda rec, ap, ob: ob.update(run_lock_sha256='y' * 64))
        self.only(['run_lock_is_predecessor'], lambda rec, ap, ob: ob['run_lock'].update(batch_name='pair94-cont-20261202-r9'))

    def test_adopt_marker_of_other_execution_refused(self):
        self.only(['adopt_marker_is_this_execution'],
                  lambda rec, ap, ob: ob.update(adopt_marker_name='ADOPT-DYNAMIC-94-1796200000.000001'))

    # 실행·보유
    def test_holding_refused(self):
        for k in ('open_positions', 'active', 'fill_pending', 'cleanup_pending'):
            with self.subTest(k):
                self.only(['flat_settled'], lambda rec, ap, ob, k=k: ob['dyn94'].update({k: 1}))

    def test_user_restarted_execution_refused(self):
        self.only(['same_execution_running_real'], lambda rec, ap, ob: ob['dyn94'].update(started_epoch='1796300000.5'))

    def test_new_order_refused(self):
        self.only(['no_order_since_record'], lambda rec, ap, ob: ob['dyn94'].update(order_ids=[1, 2, 3]))

    # 배포·핀
    def test_pins_not_new_refused(self):
        self.only(['pins_now_new'], lambda rec, ap, ob: ob['pins']['backend'].update(image='sha256:' + 'd' * 64))
        self.only(['pins_now_new'], lambda rec, ap, ob: ob['pins']['backend'].update(restarts=1))

    def test_kernel_reboot_refused(self):
        self.only(['kernel_boot_unchanged'], lambda rec, ap, ob: ob.update(kernel_boot_id='other'))

    def test_boot_not_changed_refused(self):
        self.only(['product_boot_now_new'], lambda rec, ap, ob: ob.update(product_boot_id='old-boot'))

    def test_successor_not_reviewed_pin_refused(self):
        self.only(['successor_pin_is_new_monitor'], lambda rec, ap, ob: ob.update(successor_review_pin='0' * 64))

    # 승인
    def test_approval_for_other_record_refused(self):
        # 승인 뒤 기록의 한 글자라도 바뀌면(여기선 승계 배치 이름) 승인은 그 기록의 것이 아니다
        self.only(['approval_bound_to_record'], lambda rec, ap, ob: rec['successor'].update(batch='pair94-cont-20261203-r9'))

    def test_approval_expired_or_before_hold_refused(self):
        self.only(['approval_after_hold_and_unexpired'],
                  lambda rec, ap, ob: ob.update(now=datetime.datetime(2026, 12, 3, 13, 0, tzinfo=KST)))
        self.only(['approval_after_hold_and_unexpired'], lambda rec, ap, ob: ap.update(approved_at_kst='2026-12-03T11:59:00+09:00'))
        self.only(['approval_after_hold_and_unexpired'], lambda rec, ap, ob: ap.update(expires_at_kst='2026-12-03T14:00:00+09:00'))

    def test_approval_consumed_or_handover_done_refused(self):
        self.only(['approval_not_consumed'], lambda rec, ap, ob: ob.update(approval_consumed=True))
        self.only(['handover_not_done_before'], lambda rec, ap, ob: ob.update(handover_marker_exists=True))

    def test_missing_value_refused_not_crashed(self):
        rec, ap, ob = fixture()
        del ob['lease']
        self.assertEqual(hm.evaluate(rec, ap, ob), ['lease_view_contract', 'no_valid_lease'])


class Consume(unittest.TestCase):
    def test_concurrent_same_handover_only_one(self):
        rec, ap, _ = fixture()
        with tempfile.TemporaryDirectory() as d:
            results, barrier = [], threading.Barrier(2)

            def go(n):
                barrier.wait()
                try:
                    results.append(('ok', hm.consume(d, rec, ap, {'batch': 'pair94-cont-20261203-r%d' % n})))
                except RuntimeError as e:
                    results.append(('refused', str(e)))
            ts = [threading.Thread(target=go, args=(n,)) for n in (1, 2)]
            [t.start() for t in ts]
            [t.join() for t in ts]
            self.assertEqual(sorted(r[0] for r in results), ['ok', 'refused'])
            self.assertEqual(sorted(p.name for p in pathlib.Path(d).iterdir()), sorted(hm.marker_names(rec, ap)))

    def test_second_approval_for_same_execution_refused(self):
        rec, ap, _ = fixture()
        with tempfile.TemporaryDirectory() as d:
            hm.consume(d, rec, ap, {'batch': 'a'})
            ap2 = dict(ap, nonce='n2')                  # 새 승인을 받아도 같은 이전 배치·같은 실행은 한 번만
            with self.assertRaises(RuntimeError) as e:
                hm.consume(d, rec, ap2, {'batch': 'b'})
            self.assertTrue(str(e.exception).startswith('HANDOVER_ALREADY_CONSUMED:HANDOVER-pair94-cont-20261202-r2'))

    def test_existing_lock_files_untouched(self):
        rec, ap, _ = fixture()
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d)
            for n, b in (('RUN-LOCK', b'{"lock": 1}\n'), ('ADOPT-DYNAMIC-94-' + EPOCH, b'{"a": 1}\n'), (BLOCK, b'{"b": 1}\n')):
                (p / n).write_bytes(b)
            before = {q.name: q.read_bytes() for q in p.iterdir()}
            hm.consume(d, rec, ap, {'batch': 'a'})
            after = {q.name: q.read_bytes() for q in p.iterdir()}
            self.assertEqual({k: after[k] for k in before}, before)
            self.assertEqual(set(after) - set(before), set(hm.marker_names(rec, ap)))


if __name__ == '__main__':
    unittest.main(verbosity=2)
