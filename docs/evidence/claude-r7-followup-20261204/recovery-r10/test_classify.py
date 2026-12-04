"""classify.py 합성 정상/실패 파일 시험. 실제 운영 r9 실행 파일은 아직 없다 — 모든 파일은 임시 폴더에 만든 합성이다.

python -I -B -X utf8 test_classify.py
외부 호출(subprocess·소켓)은 막는다. 각 경우 분류 전후 입력 폴더의 이름·바이트가 같음을 단언한다.
"""
import contextlib
import hashlib
import io
import json
import os
import pathlib
import socket
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


def _forbidden(*a, **k):
    raise AssertionError('EXTERNAL_CALL_ATTEMPTED')


subprocess.run = subprocess.Popen = socket.create_connection = _forbidden
import classify as cl  # noqa: E402

PRED, BATCH, OTHER = 'pair94-cont-20261203-r1', 'pair94-cont-20261205-r3', 'pair94-cont-20261205-r4'
EPOCH = '1796200000.123456'
PID = 4242
MARKER = 'TRANSITION-%s-DYNAMIC-94-%s' % (PRED, EPOCH)


def wj(p, obj):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes((json.dumps(obj, sort_keys=True) + '\n').encode('utf-8'))


def snapshot(*roots):
    out = {}
    for r in roots:
        for p in sorted(pathlib.Path(r).rglob('*')):
            out[str(p)] = hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else 'DIR'
    return out


class Fixture:
    """r9 원문 순서대로 파일을 쌓는다. 각 단계는 실제 cont_runner/transition/cont_monitor/lease_keeper 가 쓰는 이름."""

    def __init__(self, tmp):
        self.root = pathlib.Path(tmp)
        self.b = self.root / 'batches' / BATCH
        self.blk = self.root / 'blocks'
        self.b.mkdir(parents=True)
        self.blk.mkdir()
        for n in ('RUN-LOCK', 'ADOPT-pair94-cont-20261202-r2-DYNAMIC-94-%s' % EPOCH, 'HANDOVER-pair94-cont-20261202-r2-DYNAMIC-94-%s' % EPOCH,
                  'BLOCKED-DYNAMIC-94-20261204T130000000000Z.json'):
            (self.blk / n).write_bytes(b'{"old": true}\n')
        wj(self.b / 'run-config.json', {'mode': 'transition', 'batch_name': BATCH, 'predecessor': PRED})
        wj(self.b / cl.RECORD, {'execution': {'started_epoch': EPOCH}})
        self.out = self.b / cl.FOLDER / cl.OUT

    def started(self):
        (self.b / 'run-once').write_text(str(PID))
        (self.b / 'pid.txt').write_text('%d\n' % PID)
        return self

    def error(self, reason):
        wj(self.b / 'error.json', {'status': 'INCOMPLETE_NO_RETRY', 'category': 'RuntimeError', 'reason': reason})
        return self

    def history(self, failed=()):
        wj(self.b / 'history.json', {'checks': {'a_ok': True, **{k: False for k in failed}}})
        return self

    def approval_copy(self):
        (self.b / cl.APPROVAL_COPY).write_bytes(b'{"approval": 1}\n')
        return 'TRANSITION-APPROVAL-' + hashlib.sha256(b'{"approval": 1}\n').hexdigest()

    def marker(self, batch=BATCH, pid=PID, name=MARKER):
        wj(self.blk / name, {'batch': batch, 'pid': pid, 'mode': 'transition', 'from_batch': PRED, 'started_epoch': EPOCH})
        return self

    def consumed_through(self, stage):
        """소비: 승인 사본 → TRANSITION 표지 → 승인 표지 → 소비 기록 → 감시기 설정/phase."""
        self.started().history()
        am = self.approval_copy()
        self.marker()
        if stage == 'marker':
            return self
        (self.blk / am).write_bytes((self.blk / MARKER).read_bytes())
        if stage == 'approval_marker':
            return self
        wj(self.b / cl.CONSUMED, {'markers': [MARKER, am], 'spec': {}, 'at': 'x'})
        if stage == 'consumed':
            return self
        wj(self.b / cl.FOLDER / 'observer-config.json', {'mode': 'adopt', 'transition': {}})
        wj(self.b / cl.FOLDER / 'phase.json', {'phase': 'ADMITTING'})
        wj(self.out / 'armed.json', {'mode': 'adopt'})
        return self

    def runner_failed(self, reason):
        self.error(reason)
        wj(self.blk / ('BLOCKED-RUNNER-%d.json' % PID), {'reason': 'RuntimeError:' + reason})
        return self

    def lease(self, *rows):
        self.out.mkdir(parents=True, exist_ok=True)
        (self.out / 'lease.jsonl').write_text(''.join(json.dumps(r) + '\n' for r in rows))
        return self

    def hold(self, reason):
        wj(self.out / 'hold.json', {'status': 'HOLD_NO_LEASE_OPERATOR_REVIEW', 'reason': reason, 'sid': 94,
                                    'stop_sent_by_this_monitor': False, 'at': '2026-12-05T01:00:00Z'})
        wj(self.blk / 'BLOCKED-DYNAMIC-94-20261205T010000500000Z.json', {'reason': 'HOLD_NO_LEASE:' + reason})
        return self

    def granted(self):
        wj(self.out / cl.GRANTED, {'at': 1.0, 'first_grant': True, 'product_boot_id': 'boot', 'ttl_seconds': 90, 'target': 'x'})
        return self.lease({'at': 1.0, 'ok': True, 'first_grant': True, 'remaining_seconds': 90},
                          {'at': 31.0, 'ok': True, 'first_grant': False, 'remaining_seconds': 90})


OK_ROW = {'at': 1.0, 'ok': True, 'first_grant': True, 'remaining_seconds': 90}
PREGRANT_ROW = {'at': 1.0, 'ok': False, 'code': 'HANDOVER_PREGRANT_REFUSED:no_valid_lease_held', 'api_post_called': False,
                'consecutive_failures': 1, 'action': 'HALT_RENEWAL_HOLD'}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.f = Fixture(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def run_(self, state=None):
        before = snapshot(self.f.b, self.f.blk)
        r = cl.classify(self.f.b, self.f.blk)
        self.assertEqual(snapshot(self.f.b, self.f.blk), before, '입력 폴더 변경')
        if state:
            self.assertEqual(r['state'], state, r)
        self.assertEqual(r['forbidden'][:len(cl.COMMON_FORBIDDEN)], cl.COMMON_FORBIDDEN)
        return r


class States(Base):
    def test_not_run(self):
        self.run_('NOT_RUN')

    def test_runner_in_progress_or_unknown(self):
        self.f.started()
        self.run_('RUNNER_IN_PROGRESS_OR_UNKNOWN')

    def test_pre_consume_before_checks(self):
        self.f.started().error('RUNTIME_PIN_MISMATCH')
        r = self.run_('PRE_CONSUME_FAILURE')
        self.assertEqual(r['report']['stage'], 'before_checks')
        self.assertEqual(r['report']['runner_error']['reason'], 'RUNTIME_PIN_MISMATCH')
        self.assertEqual(r['report']['markers']['transition'], cl.ABSENT)
        self.assertEqual(r['report']['runner_block'], cl.ABSENT)

    def test_pre_consume_checks_refused(self):
        self.f.started().history(['no_valid_lease_held', 'approval_unexpired']).error('TRANSITION_PRECONDITION_FAILED')
        r = self.run_('PRE_CONSUME_FAILURE')
        self.assertEqual(r['report']['stage'], 'checks_refused')
        self.assertEqual(r['report']['failed_checks'], ['approval_unexpired', 'no_valid_lease_held'])

    def test_pre_consume_marker_taken_by_other_runner(self):
        self.f.started().history()
        self.f.approval_copy()
        self.f.marker(batch=OTHER, pid=999).error('TRANSITION_ALREADY_CONSUMED')
        r = self.run_('PRE_CONSUME_FAILURE')
        self.assertEqual(r['report']['stage'], 'consume_started_before_first_marker')
        self.assertEqual(r['report']['predecessor_consumed_by'], OTHER)

    def test_post_marker_failure_stages(self):
        for stage, want in (('marker', 'between_markers_or_before_consumed_record'),
                            ('approval_marker', 'between_markers_or_before_consumed_record'),
                            ('consumed', 'consumed_before_monitor'), ('monitor', 'monitor_started')):
            with self.subTest(stage=stage):
                self.tearDown()
                self.setUp()
                self.f.consumed_through(stage).runner_failed('APPROVAL_ALREADY_CONSUMED' if stage == 'marker' else 'WATCHDOG_NOT_READY')
                r = self.run_('POST_MARKER_FAILURE')
                self.assertEqual(r['report']['stage'], want)
                self.assertEqual(r['report']['markers']['transition'], MARKER)
                self.assertEqual(r['report']['runner_block'], 'BLOCKED-RUNNER-%d.json' % PID)
                self.assertTrue(any('transition 재시도' in x for x in r['forbidden']))
                self.assertFalse(r['anomalies'], r['anomalies'])

    def test_post_marker_failure_without_runner_block_is_flagged(self):
        self.f.consumed_through('consumed').error('BLOCK_DIR_CHANGED_DURING_CONSUME')
        r = self.run_('POST_MARKER_FAILURE')
        self.assertTrue(any('BLOCKED-RUNNER 없음' in a for a in r['anomalies']))

    def test_post_marker_in_progress(self):
        self.f.consumed_through('monitor')
        self.run_('POST_MARKER_IN_PROGRESS_OR_UNKNOWN')

    def test_pregrant_hold(self):
        self.f.consumed_through('monitor').lease(PREGRANT_ROW).hold('LEASE_HALTED_HANDOVER_PREGRANT_REFUSED')
        self.f.runner_failed('TRANSITION_NOT_ADMITTED')
        r = self.run_('PREGRANT_HOLD')
        rep = r['report']
        self.assertEqual(rep['hold']['reason'], 'LEASE_HALTED_HANDOVER_PREGRANT_REFUSED')
        self.assertEqual(rep['lease_rows'], {'rows': 1, 'ok': 0, 'post_called_failures': 0,
                                             'last_code': 'HANDOVER_PREGRANT_REFUSED:no_valid_lease_held'})
        self.assertIn('BLOCKED-DYNAMIC-94-20261205T010000500000Z.json', rep['blocked_dynamic'])
        self.assertNotIn('first_grant', rep)

    def test_pregrant_hold_admission_timeout(self):
        self.f.consumed_through('monitor').hold('ADOPT_LEASE_NOT_GRANTED')
        self.run_('PREGRANT_HOLD')

    def test_admitted_observing(self):
        self.f.consumed_through('monitor').granted()
        r = self.run_('TRANSITION_ADMITTED_OBSERVING')
        self.assertEqual(r['report']['first_grant']['first_grant'], True)
        self.assertEqual(r['report']['lease_rows']['ok'], 2)
        self.assertIn('프로세스 생존(/proc 읽지 않음)', r['unconfirmed_by_design'])

    def test_next_planned_deploy_hold(self):
        for reason in sorted(cl.PLANNED_HOLD_REASONS):
            with self.subTest(reason=reason):
                self.tearDown()
                self.setUp()
                self.f.consumed_through('monitor').granted().hold(reason)
                r = self.run_('NEXT_PLANNED_DEPLOY_HOLD')
                self.assertTrue(r['report']['hold_reason_planned'])
                self.assertTrue(any('재전환' in x for x in r['forbidden']))

    def test_post_grant_hold_other_and_final(self):
        self.f.consumed_through('monitor').granted().hold('EXEC_CHANGED')
        self.run_('POST_GRANT_HOLD_OTHER')
        self.tearDown()
        self.setUp()
        self.f.consumed_through('monitor').granted()
        wj(self.f.out / 'final.json', {'status': 'STOPPED', 'reason': 'X'})
        r = self.run_('POST_GRANT_FINAL')
        self.assertEqual(r['report']['final'], {'status': 'STOPPED', 'reason': 'X'})


class Inconsistent(Base):
    def test_two_transition_markers(self):
        self.f.consumed_through('consumed')
        self.f.marker(name='TRANSITION-%s-DYNAMIC-94-1796299999.000001' % PRED)
        self.run_('INCONSISTENT')

    def test_marker_name_not_from_record_epoch(self):
        self.f.started().marker(name='TRANSITION-%s-DYNAMIC-94-1796299999.000001' % PRED)
        self.run_('INCONSISTENT')

    def test_marker_pid_mismatch(self):
        self.f.started().marker(pid=PID + 1)
        self.run_('INCONSISTENT')

    def test_granted_without_consumed_record(self):
        self.f.consumed_through('approval_marker')
        wj(self.f.b / cl.FOLDER / 'observer-config.json', {})
        self.f.granted()
        self.run_('INCONSISTENT')

    def test_ok_lease_rows_without_granted_marker(self):
        self.f.consumed_through('monitor').lease(OK_ROW)
        self.run_('INCONSISTENT')

    def test_successor_marker_from_this_batch(self):
        self.f.consumed_through('monitor').granted().hold('PIN_CHANGED')
        wj(self.f.blk / ('TRANSITION-%s-DYNAMIC-94-%s' % (BATCH, EPOCH)), {})
        self.run_('INCONSISTENT')

    def test_monitor_folder_without_marker(self):
        self.f.started().error('X')
        wj(self.f.b / cl.FOLDER / 'observer-config.json', {})
        self.run_('INCONSISTENT')

    def test_marker_body_not_json(self):
        self.f.started()
        (self.f.blk / MARKER).write_bytes(b'not json')
        r = self.run_('INCONSISTENT')
        self.assertTrue(r['anomalies'])

    def test_block_dir_missing(self):
        self.f.started()
        r = cl.classify(self.f.b, self.f.root / 'nope')
        self.assertEqual(r['state'], 'INCONSISTENT')


class NotTransition(Base):
    def test_wrong_config(self):
        for cfg in ({'mode': 'handover', 'batch_name': BATCH, 'predecessor': PRED}, {'mode': 'transition', 'batch_name': OTHER,
                                                                                       'predecessor': PRED},
                    {'mode': 'transition', 'batch_name': BATCH, 'predecessor': ''}, [1]):
            with self.subTest(cfg=cfg):
                wj(self.f.b / 'run-config.json', cfg)
                self.run_('NOT_TRANSITION_BATCH')

    def test_missing_malformed_duplicate(self):
        for raw in (None, b'{', b'{"mode": "transition", "mode": "handover"}', b'{"a": NaN}'):
            with self.subTest(raw=raw):
                p = self.f.b / 'run-config.json'
                if raw is None:
                    p.unlink()
                else:
                    p.write_bytes(raw)
                r = self.run_('NOT_TRANSITION_BATCH')
                if raw is not None:
                    self.assertTrue(r['anomalies'], r)
                wj(p, {'mode': 'transition', 'batch_name': BATCH, 'predecessor': PRED})


class Unconfirmed(Base):
    def test_missing_files_are_unconfirmed_not_zero(self):
        self.f.started().error('X')
        (self.f.b / 'pid.txt').unlink()
        (self.f.b / cl.RECORD).unlink()
        r = self.run_('PRE_CONSUME_FAILURE')
        self.assertEqual(r['report']['runner_pid'], cl.UNKNOWN)
        self.assertEqual(r['report']['runner_block'], cl.UNKNOWN)
        self.assertEqual(r['report']['expected_marker'], cl.UNKNOWN)
        self.assertEqual(r['report']['failed_checks'], cl.ABSENT)
        self.assertEqual(r['report']['markers']['approval'], cl.UNKNOWN)

    def test_runner_block_unknown_without_pid_but_marker_found(self):
        self.f.consumed_through('consumed').runner_failed('X')
        (self.f.b / 'pid.txt').unlink()
        r = self.run_('POST_MARKER_FAILURE')
        self.assertEqual(r['report']['runner_block'], cl.UNKNOWN)

    def test_symlink_not_followed(self):
        self.f.started().error('X')
        target = self.f.root / 'elsewhere.json'
        wj(target, {'status': 'INCOMPLETE_NO_RETRY', 'reason': 'FAKE'})
        (self.f.b / 'error.json').unlink()
        try:
            os.symlink(target, self.f.b / 'error.json')
        except (OSError, NotImplementedError):
            self.skipTest('symlink not permitted here')
        r = self.run_()
        self.assertNotEqual(r['report'].get('runner_error', {}), {'status': 'INCOMPLETE_NO_RETRY', 'category': None, 'reason': 'FAKE'})
        self.assertTrue(any('SYMLINK' in a for a in r['anomalies']))


class DocAndCli(unittest.TestCase):
    def test_recovery_doc_lists_every_state(self):
        doc = (HERE / 'RECOVERY.md').read_text(encoding='utf-8')
        for k in cl.GUIDE:
            self.assertIn('`%s`' % k, doc, k)

    def test_cli(self):
        with tempfile.TemporaryDirectory() as t:
            f = Fixture(t)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = cl.main(['--batch', str(f.b), '--block-dir', str(f.blk)])
            self.assertEqual(rc, 0)
            self.assertEqual(json.loads(buf.getvalue())['state'], 'NOT_RUN')
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cl.main(['--batch', 'x']), 2)


if __name__ == '__main__':
    unittest.main(verbosity=2)
