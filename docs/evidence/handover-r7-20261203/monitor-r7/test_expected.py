"""adopt-r4 — 서버 기대 실행 비교 API(expectedStartedAt) 연결 경계 시험. 외부 호출 0. python -I test_expected.py

test_adopt 의 실제 러너→감시기→보조 감시→keeper 대역을 그대로 쓴다. 서버 응답(409/400/503/응답 불명)은 test_cont.World 의
control_reject 대역이 만든다(서버가 변경 없이 거절했으므로 대역 세계의 #94 상태도 바뀌지 않는다). 값은 모두 합성이다.

확인하는 계약:
- adopt 의 자동 stop/emergency 에만 사용자 등록 started_at_kst 원문을 퍼센트 인코딩해 붙인다(부동소수 왕복으로 만든 값이 아니다).
- POST 직전 DB 확인(guard)은 그대로 먼저 한다.
- 409 EXECUTION_CHANGED → 무임대 HOLD, 후속 POST 0. 400·503 EXECUTION_CHECK_UNAVAILABLE → 성공 아님, 재시도·비상 승격 0.
- adopt-r5: 그 밖의 409(다른 코드·코드 없음)·503(코드 없음·다른 코드) 도 무임대 HOLD(CONFLICT/UNAVAILABLE_UNCONFIRMED),
  비상 승격·재전송 0. 상태·형식 맞는 코드만 남기고 본문 원문은 내보내지 않는다. (r4 의 옛 기대값 — 비상 1회 — 은 adopt-r4 원문에 남는다)
- 응답 불명(시간 초과)은 r4 와 같다: stop 재전송 0, 이미 종료면 추가 0, 같은 실행 RUNNING 이면 기대값 포함 비상 1회,
  새 실행·DB 불명이면 비상 전 HOLD. 500 등 그 밖의 HTTP 오류도 종전 경로다.
- CANCEL·start/takeover 는 쿼리가 없다. safe_api 는 #94 두 제어 경로·단일 expectedStartedAt 형식만 연다.
"""
import io
import json
import pathlib
import sys
import unittest
import urllib.error
from decimal import Decimal as D

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import test_adopt as tad  # noqa: E402   # (test_cont 가 subprocess/urlopen 을 막는다)
import pair_monitor as base  # noqa: E402
import cont_monitor as cm  # noqa: E402
import cont_runner as cr  # noqa: E402
import safe_api  # noqa: E402

Q = '?expectedStartedAt=2026-12-02T12%3A42%3A47.594155%2B09%3A00'    # tad.USER_STARTED_KST 를 인코딩한 것
STOP_Q, EMERG_Q = base.STOP + Q, base.EMERGENCY + Q


def rejected(status, code):
    return lambda: safe_api.ControlRejected(status, code)


class ExpectedBase(tad.AdoptBase):
    # test_adopt.AdoptControlGuard 의 주입 도구를 그대로 쓴다(그 시험 자체를 다시 돌리지 않으려고 상속하지 않는다).
    restart = tad.AdoptControlGuard.restart
    after_stop = tad.AdoptControlGuard.after_stop
    armed = tad.AdoptControlGuard.armed
    run_guarded = tad.AdoptControlGuard.run_guarded
    cap_stale = tad.AdoptControlGuard.cap_stale
    broken_state = tad.AdoptControlGuard.broken_state
    watchdog_fire = tad.AdoptControlGuard.watchdog_fire

    def raw(self):
        return [e.split(' ', 1)[1] for e in self.raw_control_posts()]

    def reject(self, path, factory, restart=False):
        """path 에 대한 서버 거절. restart=True 면 서버가 본 실행이 이미 새 실행이다(사용자 재시작이 guard 읽기와 POST 사이)."""
        def make():
            if restart:
                self.restart()
            return factory()
        self.w.control_reject[path] = make

    def assert_server_hold(self, reason, raw, *, watchdog=False):
        self.assertEqual(self.raw(), raw)                                  # 그 뒤 POST·재전송·비상 승격 0
        h = self.hold()
        self.assertEqual(h['reason'], reason)
        self.assertTrue(h['stop_sent_by_this_monitor'])                   # 그 POST 는 보냈고 서버가 변경 없이 거절했다
        self.assertEqual(h['lease_renewal'], 'STOPPED')
        txt = self.block_text()
        self.assertIn('HOLD_NO_LEASE:' + reason, txt)
        self.assertNotIn('OBSERVER_FAILURE:', txt)
        self.assertNotIn('WATCHDOG_HEARTBEAT_STALE', txt)
        self.assertFalse((self.out / 'watchdog-fired.json').exists())
        if raw == [STOP_Q]:
            self.assertFalse((self.out / 'sent-emergency-stop').exists())
            self.assertFalse((self.out / 'stop-response.json').exists()) # 거절된 POST 는 성공 응답으로 기록되지 않았다
        else:
            self.assertFalse((self.out / 'emergency-stop-response.json').exists())


# ── 1. 전송 형식 ──────────────────────────────────────────────────────────

class WireForm(ExpectedBase):
    def test_same_execution_stop_and_emergency_carry_registered_iso(self):
        cfg, ctx, keeper = self.armed()
        self.assertEqual(cfg['adopt_expected_started_at'], tad.USER_STARTED_KST)        # 러너가 등록 원문을 그대로 옮겼다
        self.assertEqual(ctx['adopted_execution']['expected_started_at'], tad.USER_STARTED_KST)
        self.cap_stale()
        self.w.stop_effect = False                                         # 같은 실행이 대기 뒤에도 RUNNING → 기존 비상 1회
        self.run_guarded(cfg, ctx, keeper)
        self.assertEqual(self.raw(), [STOP_Q, EMERG_Q])
        self.assertIsNone(self.hold())
        for p in self.raw():
            self.assertTrue(safe_api.allowed('POST', p))

    def test_short_fraction_sent_verbatim_not_float_roundtrip(self):
        """등록 원문 '.5' 를 그대로 보낸다 — epoch float 에서 다시 만들면 '.500000' 이 된다."""
        self.w.t['started_epoch'] = 1796182967.5
        self.w.decide_now()
        reg = self.registration(started_at_kst='2026-12-02T12:42:47.5+09:00', started_epoch='1796182967.5')
        self.launch(self.make_root(reg=reg))
        self.assertEqual(self.phase(), 'OBSERVING')
        self.w.foreign['foreign_active'] = 1                               # 확정 외부 활동 → 기존 정책상 정지(같은 실행)
        self.proceed(200)
        self.assertEqual(self.raw(), [base.STOP + '?expectedStartedAt=2026-12-02T12%3A42%3A47.5%2B09%3A00'])

    def test_operator_cancel_has_no_query(self):
        self.launch()
        (self.root / 'CANCEL').write_text('x')
        here = cm.HERE
        cm.HERE = self.root
        try:
            self.proceed(200)
        finally:
            cm.HERE = here
        self.assertEqual(self.raw(), [base.STOP])                          # 명시 중단은 기존 계약(기대값 없음)

    def test_non_adopt_guard_absent_and_default_path_unchanged(self):
        self.assertIsNone(cm.execution_guard({'mode': 'takeover'}))
        self.assertIsNone(cm.execution_guard({'mode': 'start', 'adopted_execution': None}))
        self.assertEqual(base.control_path(base.STOP, None, 'STOP'), base.STOP)
        self.assertEqual(base.control_path(base.STOP, lambda: None, 'STOP'), base.STOP)   # 원문 시각이 없는 guard(r3 형태)
        out = self.dir / 'u'
        out.mkdir()
        base.SLEEP = self.clock.sleep
        self.assertEqual(base.stop_once('x', out, 'RUNNING', True), 'STOPPED')
        self.assertEqual(self.raw(), [base.STOP])


# ── 2. 서버 거절 — 무임대 HOLD, 후속 POST 0 ───────────────────────────────────

class ServerRejects(ExpectedBase):
    def test_conclude_409_execution_changed_at_stop_hold(self):
        cfg, ctx, keeper = self.armed()
        self.cap_stale()
        self.reject(base.STOP, rejected(409, 'EXECUTION_CHANGED'), restart=True)
        exc = self.run_guarded(cfg, ctx, keeper)
        self.assertIsInstance(exc, cm.Hold)
        self.assert_server_hold('SERVER_EXECUTION_CHANGED_AT_STOP:CAP_READ_STALE', [STOP_Q])
        err = json.loads((self.out / 'stop-error.json').read_text())
        self.assertEqual((err['http_status'], err['code']), (409, 'EXECUTION_CHANGED'))

    def test_conclude_409_execution_changed_at_emergency_hold(self):
        cfg, ctx, keeper = self.armed()
        self.cap_stale()
        self.w.stop_effect = False
        self.reject(base.EMERGENCY, rejected(409, 'EXECUTION_CHANGED'), restart=True)
        exc = self.run_guarded(cfg, ctx, keeper)
        self.assertIsInstance(exc, cm.Hold)
        self.assert_server_hold('SERVER_EXECUTION_CHANGED_AT_EMERGENCY_STOP:CAP_READ_STALE', [STOP_Q, EMERG_Q])

    def test_conclude_503_check_unavailable_no_retry_no_emergency(self):
        cfg, ctx, keeper = self.armed()
        self.cap_stale()
        self.reject(base.STOP, rejected(503, 'EXECUTION_CHECK_UNAVAILABLE'))
        exc = self.run_guarded(cfg, ctx, keeper)
        self.assertIsInstance(exc, cm.Hold)
        self.assert_server_hold('SERVER_EXECUTION_CHECK_UNAVAILABLE_AT_STOP:CAP_READ_STALE', [STOP_Q])
        self.assertEqual(self.w.t['status'], 'RUNNING')                    # 성공으로 세지 않았다(정지되지 않았다)

    def test_conclude_400_param_rejected_no_retry_no_emergency(self):
        cfg, ctx, keeper = self.armed()
        self.cap_stale()
        self.reject(base.STOP, rejected(400, 'BAD_REQUEST'))
        exc = self.run_guarded(cfg, ctx, keeper)
        self.assertIsInstance(exc, cm.Hold)
        self.assert_server_hold('SERVER_EXPECTED_PARAM_REJECTED_AT_STOP:CAP_READ_STALE', [STOP_Q])

    def test_real_loop_409_hold_and_lease_not_renewed_after(self):
        self.launch()
        self.assertTrue(self.lease.granted)
        self.w.foreign['foreign_active'] = 1
        self.reject(base.STOP, rejected(409, 'EXECUTION_CHANGED'), restart=True)
        self.proceed(400)
        self.assertEqual(self.raw(), [STOP_Q])
        self.assertTrue(self.hold()['reason'].startswith('SERVER_EXECUTION_CHANGED_AT_STOP:'), self.hold())
        t_stop = [t for t, e in self.events if e == 'POST ' + STOP_Q][0]
        self.assertEqual([t for t, e in self.events if e == 'LEASE_POST' and t > t_stop], [])   # 보류 뒤 갱신 0
        self.assertFalse((self.out / 'watchdog-fired.json').exists())

    def test_fallback_409_and_503_hold(self):
        for status, code, reason in ((409, 'EXECUTION_CHANGED', 'SERVER_EXECUTION_CHANGED'),
                                     (503, 'EXECUTION_CHECK_UNAVAILABLE', 'SERVER_EXECUTION_CHECK_UNAVAILABLE')):
            with self.subTest(status=status):
                self.tearDown()
                self.setUp()
                cfg, ctx, keeper = self.armed()
                self.broken_state()
                self.reject(base.STOP, rejected(status, code), restart=status == 409)
                exc = self.run_guarded(cfg, ctx, keeper)
                self.assertIsInstance(exc, OSError)                        # 원래 예외는 그대로, 정지 대신 보류
                self.assert_server_hold(reason + '_AT_STOP:OBSERVER_FAILURE_OSError', [STOP_Q])

    def test_watchdog_409_and_503_held(self):
        for status, code, reason in ((409, 'EXECUTION_CHANGED', 'SERVER_EXECUTION_CHANGED'),
                                     (503, 'EXECUTION_CHECK_UNAVAILABLE', 'SERVER_EXECUTION_CHECK_UNAVAILABLE')):
            with self.subTest(status=status):
                self.tearDown()
                self.setUp()
                self.assertEqual(self.watchdog_fire(lambda: self.reject(base.STOP, rejected(status, code),
                                                                       restart=status == 409)), 'HELD')
                self.assert_server_hold('WATCHDOG_' + reason + '_AT_STOP', [STOP_Q])
                self.assertTrue((self.out / 'watchdog-held.json').exists())


# ── 3. adopt-r5 — 다른 409·코드 없는/손상 503 도 HOLD(정확한 코드는 사유 구분 유지) ─────────────

OTHER_409 = ((409, 'CONFLICT'), (409, None))
OTHER_503 = ((503, None), (503, 'SERVICE_UNAVAILABLE'))
UNCONF = {409: 'SERVER_CONFLICT_UNCONFIRMED', 503: 'SERVER_UNAVAILABLE_UNCONFIRMED'}
BODY_SECRET = 'select pg_advisory_xact_lock(94); ERROR 55P03 secret-body'


def body_rejected(status, code):
    """실제 safe_api 분류기를 거친 거절 — 본문 message 에 원문(SQL 등)이 들어 있어도 밖으로 나가면 안 된다."""
    def make():
        body = json.dumps({'success': False, 'error': ({'code': code} if code else {}) | {'message': BODY_SECRET}}).encode()
        return safe_api._rejected(urllib.error.HTTPError('http://127.0.0.1:8080' + STOP_Q, status, 'x', {}, io.BytesIO(body)))
    return make


class OtherConflictUnavailableHold(ExpectedBase):
    def fresh(self):
        self.tearDown()
        self.setUp()

    def assert_no_body(self):
        for f in self.out.rglob('*'):
            if f.is_file():
                self.assertNotIn('secret-body', f.read_text(encoding='utf-8', errors='replace'), f.name)
        self.assertNotIn('secret-body', self.block_text())

    def test_conclude_stop_stage_hold_keeps_status_code(self):
        for status, code in OTHER_409 + OTHER_503:
            with self.subTest(status=status, code=code):
                self.fresh()
                cfg, ctx, keeper = self.armed()
                self.cap_stale()
                self.reject(base.STOP, body_rejected(status, code))
                exc = self.run_guarded(cfg, ctx, keeper)
                self.assertIsInstance(exc, cm.Hold)
                self.assert_server_hold(UNCONF[status] + '_AT_STOP:CAP_READ_STALE', [STOP_Q])   # 비상 승격 0
                err = json.loads((self.out / 'stop-error.json').read_text())
                self.assertEqual((err['http_status'], err['code']), (status, code))         # 원상태·코드 보존
                self.assertEqual(self.w.t['status'], 'RUNNING')                              # 성공으로 세지 않았다
                self.assertNotIn('EXECUTION_CHANGED', self.hold()['reason'])                 # 실행 변경으로 오분류하지 않음
                self.assert_no_body()

    def test_conclude_emergency_stage_hold(self):
        for status, code in (OTHER_409[0], OTHER_503[0]):
            with self.subTest(status=status):
                self.fresh()
                cfg, ctx, keeper = self.armed()
                self.cap_stale()
                self.w.stop_effect = False
                self.reject(base.EMERGENCY, body_rejected(status, code))
                exc = self.run_guarded(cfg, ctx, keeper)
                self.assertIsInstance(exc, cm.Hold)
                self.assert_server_hold(UNCONF[status] + '_AT_EMERGENCY_STOP:CAP_READ_STALE', [STOP_Q, EMERG_Q])
                err = json.loads((self.out / 'emergency-stop-error.json').read_text())
                self.assertEqual((err['http_status'], err['code']), (status, code))
                self.assert_no_body()

    def test_fallback_hold(self):
        for status, code in (OTHER_409[1], OTHER_503[0]):
            with self.subTest(status=status):
                self.fresh()
                cfg, ctx, keeper = self.armed()
                self.broken_state()
                self.reject(base.STOP, rejected(status, code))
                exc = self.run_guarded(cfg, ctx, keeper)
                self.assertIsInstance(exc, OSError)
                self.assert_server_hold(UNCONF[status] + '_AT_STOP:OBSERVER_FAILURE_OSError', [STOP_Q])

    def test_watchdog_hold(self):
        for status, code in (OTHER_409[0], OTHER_503[0]):
            with self.subTest(status=status):
                self.fresh()
                self.assertEqual(self.watchdog_fire(lambda: self.reject(base.STOP, rejected(status, code))), 'HELD')
                self.assert_server_hold('WATCHDOG_' + UNCONF[status] + '_AT_STOP', [STOP_Q])
                self.assertTrue((self.out / 'watchdog-held.json').exists())

    def test_real_loop_hold_and_lease_not_renewed_after(self):
        for status, code in (OTHER_409[0], OTHER_503[0]):
            with self.subTest(status=status):
                self.fresh()
                self.launch()
                self.assertTrue(self.lease.granted)
                self.w.foreign['foreign_active'] = 1
                self.reject(base.STOP, rejected(status, code))
                self.proceed(400)
                self.assertEqual(self.raw(), [STOP_Q])
                self.assertTrue(self.hold()['reason'].startswith(UNCONF[status] + '_AT_STOP:'), self.hold())
                t_stop = [t for t, e in self.events if e == 'POST ' + STOP_Q][0]
                self.assertEqual([t for t, e in self.events if e == 'LEASE_POST' and t > t_stop], [])
                self.assertFalse((self.out / 'watchdog-fired.json').exists())


# ── 4. 대조군 — 응답 불명·그 밖의 HTTP 오류는 종전 경로(안전한 거절과 혼동하지 않는다) ─────────────

class UnknownResponseControl(ExpectedBase):
    def _conclude(self, path, factory, stop_effect=True):
        cfg, ctx, keeper = self.armed()
        self.cap_stale()
        self.reject(path, factory)
        self.w.stop_effect = stop_effect
        return self.run_guarded(cfg, ctx, keeper)

    def test_unknown_response_server_did_stop_no_rerequest(self):
        def timeout_after_effect():
            self.w.t['status'] = 'STOPPED'                                 # 서버는 처리했고 응답만 잃었다
            return TimeoutError('timed out')
        self._conclude(base.STOP, timeout_after_effect)
        self.assertEqual(self.raw(), [STOP_Q])                             # 재요청 0, 비상 0
        self.assertEqual(json.loads((self.out / 'stop-error.json').read_text())['category'], 'TimeoutError')
        self.assertIsNone(self.hold())

    def test_unknown_response_still_running_stop_not_resent(self):
        self._conclude(base.STOP, lambda: TimeoutError('timed out'))
        raw = self.raw()
        self.assertEqual(raw.count(STOP_Q), 1)                             # stop 재요청 0
        self.assertEqual(raw, [STOP_Q, EMERG_Q])                           # 같은 실행 RUNNING → 기대값 포함 비상 1회
        self.assertIsNone(self.hold())

    def test_unknown_response_then_new_execution_holds_before_emergency(self):
        def timeout_then_restart():
            self.restart()                                                 # 응답을 잃은 사이 사용자 재시작(새 실행)
            return TimeoutError('timed out')
        exc = self._conclude(base.STOP, timeout_then_restart)
        self.assertIsInstance(exc, cm.Hold)
        self.assertEqual(self.raw(), [STOP_Q])                             # stop 재전송 0, 새 실행에 비상 0
        self.assertEqual(self.hold()['reason'], 'ADOPTED_START_CHANGED_BEFORE_EMERGENCY_STOP:CAP_READ_STALE')
        self.assertFalse((self.out / 'sent-emergency-stop').exists())

    def test_unknown_response_then_db_unknown_holds_before_emergency(self):
        orig_wait = base.wait_status
        self.addCleanup(setattr, base, 'wait_status', orig_wait)
        base.wait_status = lambda since, out, seconds: 'RUNNING'

        def timeout_then_db_fail():
            self.w.read_fail = True                                        # 그 뒤 DB 읽기 불가
            return TimeoutError('timed out')
        exc = self._conclude(base.STOP, timeout_then_db_fail, stop_effect=False)
        self.assertIsInstance(exc, cm.Hold)
        self.assertEqual(self.raw(), [STOP_Q])
        self.assertEqual(self.hold()['reason'], 'ADOPTED_EXECUTION_UNCONFIRMED_BEFORE_EMERGENCY_STOP:CAP_READ_STALE')

    def test_other_http_error_500_is_existing_path(self):
        self._conclude(base.STOP, rejected(500, 'INTERNAL_ERROR'))
        self.assertEqual(self.raw(), [STOP_Q, EMERG_Q])                    # 409·503 이 아니면 r4 와 같다(재전송 0, 비상 1회)
        self.assertIsNone(self.hold())


# ── 5. 설정·guard 경계 ─────────────────────────────────────────────────────

class ConfigAndGuard(ExpectedBase):
    def cfg_with(self, **over):
        cfg = json.loads((self.folder / 'observer-config.json').read_text())
        cfg.update(over)
        p = self.dir / ('cfg-%d.json' % len(over))
        p.write_text(json.dumps(cfg))
        return p

    def test_monitor_config_rejects_missing_differing_or_misplaced_iso(self):
        self.launch()
        cases = {
            'missing': ({'adopt_expected_started_at': None}, 'ADOPT_EXPECTED_STARTED_AT_REJECTED'),
            '1us_off': ({'adopt_expected_started_at': '2026-12-02T12:42:47.594156+09:00'}, 'ADOPT_EXPECTED_STARTED_AT_REJECTED'),
            'utc_form': ({'adopt_expected_started_at': '2026-12-02T03:42:47.594155Z'}, 'ADOPT_EXPECTED_STARTED_AT_REJECTED'),
            'start_mode': ({'mode': 'start', 'adopt_expected_started_at': tad.USER_STARTED_KST}, 'ADOPT_EXPECTED_STARTED_AT_ONLY_FOR_ADOPT'),
        }
        for name, (over, code) in cases.items():
            with self.subTest(name):
                with self.assertRaises(RuntimeError) as e:
                    cm.load_config(self.cfg_with(**over))
                self.assertEqual(str(e.exception), code)
        cfg, _, _ = cm.load_config(self.folder / 'observer-config.json')
        self.assertEqual(cfg['adopt_expected_started_at'], tad.USER_STARTED_KST)

    def test_guard_without_registered_iso_holds_before_post(self):
        """옛 armed ctx(원문 시각 없음)로 도는 보조 감시 등 — 기대값을 보낼 수 없으면 그 POST 를 보내지 않는다."""
        cfg, ctx, keeper = self.armed()
        ctx = json.loads(json.dumps(ctx))
        del ctx['adopted_execution']['expected_started_at']
        self.cap_stale()
        exc = self.run_guarded(cfg, ctx, keeper)
        self.assertIsInstance(exc, cm.Hold)
        self.assertEqual(self.raw(), [])
        self.assertEqual(self.hold()['reason'], 'ADOPTED_EXECUTION_UNCONFIRMED_BEFORE_STOP:CAP_READ_STALE')
        self.assertFalse((self.out / 'sent-stop').exists())

    def test_guard_still_reads_db_before_each_post(self):
        cfg, ctx, keeper = self.armed()
        self.cap_stale()
        self.w.stop_effect = False
        orig = cm.current_execution_problem
        self.addCleanup(setattr, cm, 'current_execution_problem', orig)

        def traced(c):
            self.events.append((self.clock.t, 'GUARD_DB_READ'))
            return orig(c)
        cm.current_execution_problem = traced
        self.run_guarded(cfg, ctx, keeper)
        self.assertEqual(self.raw(), [STOP_Q, EMERG_Q])
        seq = [e for _, e in self.events if e == 'GUARD_DB_READ' or e.startswith('POST ' + base.STOP)
               or e.startswith('POST ' + base.EMERGENCY)]
        for i, e in enumerate(seq):
            if e.startswith('POST '):
                self.assertEqual(seq[i - 1], 'GUARD_DB_READ', seq)          # 각 POST 바로 앞에 DB 확인(기존 guard 유지)


# ── 6. safe_api 허용 범위·응답 분류 ─────────────────────────────────────────

class SafeApi(unittest.TestCase):
    def test_allowlist_exact(self):
        ok = [STOP_Q, EMERG_Q, base.STOP + '?expectedStartedAt=2026-12-02T12%3A42%3A47%2B09%3A00', base.STOP, base.START]
        for p in ok:
            self.assertTrue(safe_api.allowed('POST', p), p)
        bad = [
            base.START + Q,                                                          # start 에는 쿼리 없음
            '/api/v1/dynamic-sessions/95/stop' + Q, '/api/v1/trading/sessions/94/stop' + Q,   # 다른 ID·LIVE
            STOP_Q + '&x=1', STOP_Q + '&expectedStartedAt=x', base.STOP + '?other=1',
            base.STOP + '?expectedStartedAt=2026-12-02T12:42:47.594155+09:00',      # 인코딩 안 한 + (서버에서 공백)
            base.STOP + '?expectedStartedAt=2026-12-02T12%3A42%3A47.594155%2b09%3a00',   # 소문자 인코딩
            base.STOP + '?expectedStartedAt=2026-12-02T03%3A42%3A47.594155Z',        # 등록 형식 아님
            base.STOP + '?expectedStartedAt=2026-12-02T12%3A42%3A47.5941551%2B09%3A00',  # 7자리
            base.STOP + '?expectedStartedAt=1796182967.594155',                     # epoch
            base.STOP + '?expectedStartedAt=', base.STOP + '?',
            'http://evil' + STOP_Q, STOP_Q + '#x',
        ]
        for p in bad:
            self.assertFalse(safe_api.allowed('POST', p), p)
        self.assertFalse(safe_api.allowed('GET', STOP_Q))
        for v in ('2026-12-02T03:42:47.594155Z', '1796182967.594155', '', None, 1796182967.594155,
                  '2026-12-02T12:42:47.594155+09:00&x=1', '2026-12-02T12:42:47.594155+0900'):
            with self.assertRaises(ValueError):
                safe_api.expected_query(v)
        self.assertEqual(safe_api.expected_query(tad.USER_STARTED_KST), Q)

    def _opener(self, status, body):
        def opener(req, timeout):
            raise urllib.error.HTTPError(req.full_url, status, 'x', {}, io.BytesIO(body))
        return opener

    def test_http_error_classified_only_for_expected_path(self):
        body = json.dumps({'success': False, 'error': {'code': 'EXECUTION_CHANGED', 'message': '다른 실행이다 — …'}}).encode()
        with self.assertRaises(safe_api.ControlRejected) as e:
            safe_api.request('POST', STOP_Q, 'tok', opener=self._opener(409, body))
        self.assertEqual((e.exception.status, e.exception.code), (409, 'EXECUTION_CHANGED'))
        self.assertEqual(base.safe_reason(e.exception), 'HTTP_409:EXECUTION_CHANGED')
        raw = json.dumps({'error': {'code': 'select * from x; ERROR: 55P03'}}).encode()          # 코드 형식이 아니면 버린다
        with self.assertRaises(safe_api.ControlRejected) as e:
            safe_api.request('POST', EMERG_Q, 'tok', opener=self._opener(503, raw))
        self.assertEqual((e.exception.status, e.exception.code), (503, None))
        with self.assertRaises(safe_api.ControlRejected) as e:
            safe_api.request('POST', STOP_Q, 'tok', opener=self._opener(502, b'<html>'))
        self.assertEqual((e.exception.status, e.exception.code), (502, None))
        with self.assertRaises(urllib.error.HTTPError):                   # 기대값 없는 기존 요청은 종전 그대로
            safe_api.request('POST', base.STOP, 'tok', opener=self._opener(409, body))

    def test_server_hold_classification(self):
        h = base.server_hold
        self.assertEqual(str(h(safe_api.ControlRejected(409, 'EXECUTION_CHANGED'), 'STOP')), 'SERVER_EXECUTION_CHANGED_AT_STOP')
        self.assertEqual(str(h(safe_api.ControlRejected(503, 'EXECUTION_CHECK_UNAVAILABLE'), 'EMERGENCY_STOP')),
                         'SERVER_EXECUTION_CHECK_UNAVAILABLE_AT_EMERGENCY_STOP')
        self.assertEqual(str(h(safe_api.ControlRejected(400, None), 'STOP')), 'SERVER_EXPECTED_PARAM_REJECTED_AT_STOP')
        for exc, want in ((safe_api.ControlRejected(409, 'CONFLICT'), 'SERVER_CONFLICT_UNCONFIRMED_AT_STOP'),
                          (safe_api.ControlRejected(409, None), 'SERVER_CONFLICT_UNCONFIRMED_AT_STOP'),
                          (safe_api.ControlRejected(503, None), 'SERVER_UNAVAILABLE_UNCONFIRMED_AT_STOP'),
                          (safe_api.ControlRejected(503, 'EXECUTION_CHANGED'), 'SERVER_UNAVAILABLE_UNCONFIRMED_AT_STOP'),
                          (safe_api.ControlRejected(409, 'EXECUTION_CHECK_UNAVAILABLE'), 'SERVER_CONFLICT_UNCONFIRMED_AT_STOP')):
            self.assertEqual(str(h(exc, 'STOP')), want, exc)
            self.assertIsInstance(h(exc, 'STOP'), base.ServerControlHold)
        for exc in (safe_api.ControlRejected(500, 'INTERNAL_ERROR'), safe_api.ControlRejected(502, None),
                    TimeoutError('t'), ValueError('APPLICATION_NON_SUCCESS')):
            self.assertIsNone(h(exc, 'STOP'), exc)                       # 종전 경로
        self.assertIsInstance(h(safe_api.ControlRejected(409, 'EXECUTION_CHANGED'), 'STOP'), base.ControlHold)


if __name__ == '__main__':
    unittest.main(verbosity=2)
