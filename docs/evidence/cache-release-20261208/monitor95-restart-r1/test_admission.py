"""러너 lease 전달·최초 부여 뒤 시작·인수 실패/기동 변경 보류 시험 — 외부 호출 0. python -I test_admission.py

실제 cont_runner.run → observer-config → cont_monitor.main(감시기) / cont_monitor.watchdog(보조 감시) → lease_keeper 를
대역 프로세스(스레드)로 연결한다. 세 '프로세스'는 가상 시계 하나를 공유하고, 각자 SLEEP 에서 멈추면 시뮬레이터가 가장 이른
깨어날 시각의 하나만 진행시킨다(결정적). 제품 임대 API·DB·계좌·시작/정지는 대역이다(판정 정확성은 제품 시험 몫).

같은 파일을 수정 전 사본(h1)과 수정 뒤 사본에 모두 돌릴 수 있게 설정 키는 각 모듈의 키 집합으로 거른다.
"""
import copy
import hashlib
import itertools
import json
import pathlib
import sys
import tempfile
import threading
import time as _time
import unittest
from decimal import Decimal as D

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import test_cont as tc  # noqa: E402   # subprocess/urlopen 차단도 여기서 걸린다
import pair_monitor as base  # noqa: E402
import cont_monitor as cm  # noqa: E402
import cont_runner as cr  # noqa: E402
import lease_api  # noqa: E402
import lease_keeper as lk  # noqa: E402

BOOT = '11111111-2222-4333-8444-555555555555'
NEW_BOOT = '99999999-2222-4333-8444-555555555555'
KBOOT = 'aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee'
PIN = 'f' * 64
LEASE = {'holder': 'pair95-cont', 'review_pin': PIN, 'accepted_product_boot_id': BOOT, 'accepted_kernel_boot_id': KBOOT}
BE_IMAGE = 'sha256:1c25538fc21c418a1a9127676ee5dd07dd93449daa56e7146bfc47803d432277'
FE_IMAGE = 'sha256:caadedb6ece7ff54baacb2618df8c1c65e36fe88befed5296f51e5714669499e'
STOPS = (base.STOP, base.EMERGENCY)


def keys_of(mod, name):
    return getattr(mod, name)


# ── 결정적 시뮬레이터 ────────────────────────────────────────────────

class Sim:
    def __init__(self, clock):
        self.clock = clock
        self.cv = threading.Condition()
        self.waiting = {}           # ident -> (wake, seq)
        self.active = set()
        self.turn = None
        self.seq = itertools.count()

    def sleep(self, s):
        me = threading.get_ident()
        with self.cv:
            if me not in self.active:
                self.clock.t += s
                return
            self.waiting[me] = (self.clock.t + s, next(self.seq))
            self.cv.notify_all()
            while self.turn != me:
                self.cv.wait(0.5)
            self.turn = None
            self.cv.notify_all()

    def start(self, fn):
        ready = threading.Event()

        def body():
            with self.cv:
                self.active.add(threading.get_ident())
            ready.set()
            try:
                fn()
            finally:
                with self.cv:
                    self.active.discard(threading.get_ident())
                    self.waiting.pop(threading.get_ident(), None)
                    self.cv.notify_all()
        th = threading.Thread(target=body, daemon=True)
        th.start()
        ready.wait()
        return th

    def run(self, until, max_seconds):
        stop_at = self.clock.t + max_seconds
        real_end = _time.monotonic() + 120
        with self.cv:
            while True:
                while self.turn is not None or len(self.waiting) < len(self.active):
                    if _time.monotonic() > real_end:
                        raise AssertionError('SIM_STALL')
                    self.cv.wait(0.5)
                if not self.active or until():
                    return
                ident, (wake, _) = min(self.waiting.items(), key=lambda kv: kv[1])
                if wake > stop_at:
                    return
                self.clock.t = max(self.clock.t, wake)
                del self.waiting[ident]
                self.turn = ident
                self.cv.notify_all()


class FakeProc:
    pids = itertools.count(5000)

    def __init__(self, sim, fn):
        self.pid = next(self.pids)
        self.rc = None
        self.exc = None
        self.result = None

        def run():
            try:
                self.result = fn()
                self.rc = 0
            except BaseException as e:      # noqa: BLE001 — 프로세스 종료 코드 흉내
                self.exc = e
                self.rc = 1
        sim.start(run)

    def poll(self):
        return self.rc

    def wait(self):
        while self.rc is None:
            base.SLEEP(1)
        return self.rc


# ── 제품 임대 대역 ────────────────────────────────────────────────────

class FakeLease:
    def __init__(self, clock, events):
        self.clock, self.events = clock, events
        self.boot = BOOT
        self.enabled = True
        self.reject = None
        self.get_shows_valid = False
        self.granted = False

    def request(self, method, path, token, body=None, opener=None, parse_float=None):
        if not lease_api.allowed(method, path, body):
            raise ValueError('PATH_METHOD_OR_BODY_REJECTED')
        self.events.append((self.clock.t, 'LEASE_' + method))
        if method == 'GET':
            targets = [{'target': 'DYNAMIC:95', 'valid': True, 'remainingMillis': 80000}] if self.get_shows_valid else []
            return {'enabled': self.enabled, 'configValid': self.enabled, 'productBootId': self.boot, 'targets': targets}
        if self.reject:
            raise lease_api.LeaseRejected(self.reject)
        if body['productBootId'] != self.boot:
            raise lease_api.LeaseRejected('SUPERVISION_LEASE_BOOT_MISMATCH')
        first = not self.granted
        self.granted = True
        return {'target': 'DYNAMIC:95', 'firstGrant': first, 'remainingMillis': 90000, 'productBootId': self.boot}


class Harness(unittest.TestCase):
    mode = 'start'

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = pathlib.Path(self.tmp.name)
        self.clock = tc.Clock(tc.NEAR_MIDNIGHT - 7200)
        self.w = tc.World(self.clock, self.mode)
        self.events = []
        self.lease = FakeLease(self.clock, self.events)
        orig_api = self.w.api

        def api(method, path):
            self.events.append((self.clock.t, method + ' ' + path))
            return orig_api(method, path)
        self.w.api = api
        self.saved = {k: getattr(base, k) for k in ('read', 'api', 'read_cap', 'SLEEP', 'MONO', 'WALL', 'run_gate', 'sql_query',
                                                    'record', 'token')}
        self.saved_cm = {'read_pins': cm.read_pins}
        self.saved_cr = {'SPAWN': cr.SPAWN}
        self.saved_la = {'request': lease_api.request}
        self.saved_lk = {k: getattr(lk, k) for k in ('read_kernel_boot_id',)}
        orig_record, clock = base.record, self.clock

        def record(path, value):
            orig_record(path, value)
            import os
            os.utime(path, (clock.wall(), clock.wall()))
        base.record = record
        base.read = self.w.read
        base.api = self.w.api
        base.read_cap = lambda: self.w.api('GET', base.CAP_GET)
        base.SLEEP, base.MONO, base.WALL = self.clock.sleep, self.clock.mono, self.clock.wall
        base.run_gate = lambda out: (True, 'PASS')
        base.sql_query = lambda sql, sid=None, tabular=False: b'{"total":3}'
        base.token = lambda: 'tok'
        lease_api.request = self.lease.request
        self.kboot = KBOOT
        lk.read_kernel_boot_id = lambda: self.kboot
        self.saved_defaults = lk.Keeper.__init__.__defaults__
        lk.Keeper.__init__.__defaults__ = (lambda: self.kboot,)      # 수정 전 사본은 기본 인자를 정의 때 묶는다
        full = {'kind': 'DYNAMIC', 'sid': 95, 'mode': self.mode, 'interval_budget': '11027.50', 'live203_reserve': '20050',
                'no_decision_grace_seconds': 4200, 'baseline_started_epoch': tc.PREV_STARTED if self.mode == 'start' else None,
                'backend_started_at': tc.BE_AT, 'frontend_started_at': tc.FE_AT, 'output': str(self.dir / 'observer-output'),
                'block_dir': str(self.dir / 'blocks'), 'allow_emergency_escalation': True, 'lease': dict(LEASE),
                'backend_image': BE_IMAGE, 'frontend_image': FE_IMAGE, 'adopt_expected_started_at': None}
        self.cfg_obj = {k: v for k, v in full.items() if k in cm.CONFIG_KEYS | {'lease'}}
        (self.dir / 'blocks').mkdir()
        self.pins = cm.expected_pins(self.cfg_obj)
        cm.read_pins = lambda: copy.deepcopy(self.pins)
        self.out = self.dir / 'observer-output'
        self.cfg_path = self.dir / 'observer-config.json'
        self.cfg_path.write_text(json.dumps(self.cfg_obj))

    def tearDown(self):
        for k, v in self.saved.items():
            setattr(base, k, v)
        cm.read_pins = self.saved_cm['read_pins']
        cr.SPAWN = self.saved_cr['SPAWN']
        lease_api.request = self.saved_la['request']
        for k, v in self.saved_lk.items():
            setattr(lk, k, v)
        lk.Keeper.__init__.__defaults__ = self.saved_defaults
        self.tmp.cleanup()

    # 공통 조회
    def posts(self):
        return [e for _, e in self.events if e.startswith('POST ')]

    def control_posts(self):
        return [e.split('?', 1)[0] for e in self.posts() if e.split(' ', 1)[1].split('?', 1)[0] in STOPS + (base.START,)]

    def raw_control_posts(self):
        """adopt-r4: 쿼리까지 포함한 제어 POST 원문."""
        return [e for e in self.posts() if e.split(' ', 1)[1].split('?', 1)[0] in STOPS + (base.START,)]

    def stops(self):
        return [e.split('?', 1)[0] for e in self.posts() if e.split(' ', 1)[1].split('?', 1)[0] in STOPS]

    def lease_posts(self):
        return [t for t, e in self.events if e == 'LEASE_POST']

    def first(self, name):
        return next((t for t, e in self.events if e == name), None)

    def blocked(self):
        return sorted(x.name for x in (self.dir / 'blocks').glob('BLOCKED-*'))

    def block_text(self):
        return ' '.join((self.dir / 'blocks' / b).read_text() for b in self.blocked())

    def error(self):
        p = self.out / 'error.json'
        return json.loads(p.read_text()) if p.exists() else None

    def heartbeat_by_reads(self):
        """단일 스레드 시험에서 보조 감시 heartbeat 를 대신 쓴다(test_cont 와 같은 방식)."""
        def tick():
            if self.out.exists():
                base.record(pathlib.Path(str(self.out) + '.watchdog-ready.json'), {'pid': 1})
                base.record(self.out / 'watchdog-heartbeat.json', {'at': self.clock.wall()})
        self.w.on_read = tick


# ── 1. 러너 설정: lease 필수·동일 전달 ─────────────────────────────────

class RunnerConfig(Harness):
    def run_cfg(self, **over):
        full = {'batch_name': 'pair95-cont-20261203-r1', 'mode': 'start', 'predecessor': 'pair95-20261201-r1',
                'interval_budget': '11027.50', 'live203_reserve': '20050', 'no_decision_grace_seconds': 4200,
                'backend_started_at': tc.BE_AT, 'frontend_started_at': tc.FE_AT, 'allow_emergency_escalation': True,
                'lease': dict(LEASE), 'backend_image': BE_IMAGE, 'frontend_image': FE_IMAGE}
        full.update(over)
        return full

    def test_runner_accepts_valid_lease_and_rejects_missing_or_bad_before_any_post(self):
        cfg = {k: v for k, v in self.run_cfg().items() if k in cr.RUN_KEYS | {'lease'}}
        cr.validate_run_config(cfg)                                     # 수정 전: lease 키를 CONFIG_KEYS_REJECTED 로 거절
        no_lease = {k: v for k, v in cfg.items() if k != 'lease'}
        bads = [no_lease, dict(cfg, lease=dict(LEASE, review_pin='x')), dict(cfg, lease=dict(LEASE, extra=1)),
                dict(cfg, lease=dict(LEASE, accepted_product_boot_id='FILL')), dict(cfg, lease=None)]
        for bad in bads:
            with self.assertRaises(RuntimeError):
                cr.validate_run_config(bad)
        self.assertEqual(self.events, [])


# ── 2. 실제 러너→감시기→보조 감시→keeper (시작) ────────────────────────

class StartIntegration(Harness):
    OBSERVER_LOOPS = 60          # 5초 × 60 = 300초
    WATCHDOG_LOOPS = 200

    def run_cfg(self):
        full = {'batch_name': 'pair95-cont-20261203-r1', 'mode': 'start', 'predecessor': 'pair95-20261201-r1',
                'interval_budget': '11027.50', 'live203_reserve': '20050', 'no_decision_grace_seconds': 4200,
                'backend_started_at': tc.BE_AT, 'frontend_started_at': tc.FE_AT, 'allow_emergency_escalation': True,
                'lease': dict(LEASE), 'backend_image': BE_IMAGE, 'frontend_image': FE_IMAGE}
        return full

    def launch(self, watchdog='normal', seconds=400):
        """cr.run 을 대역 프로세스로 실행. watchdog: normal | dead(준비 전 종료)."""
        sim = Sim(self.clock)
        base.SLEEP = sim.sleep
        self.procs = {}

        def spawn(args, **kw):
            path = args[-1]
            if '--watchdog' in args:
                if watchdog == 'dead':
                    fn = lambda: None                                   # noqa: E731
                else:
                    fn = lambda: cm.watchdog(path, max_loops=self.WATCHDOG_LOOPS)   # noqa: E731
                p = FakeProc(sim, fn)
                self.procs['watchdog'] = p
            else:
                p = FakeProc(sim, lambda: cm.main(path, max_loops=self.OBSERVER_LOOPS))
                self.procs['observer'] = p
            return p
        cr.SPAWN = spawn
        folder = self.dir / '01-DYNAMIC-95'
        folder.mkdir()
        self.folder = folder
        self.out = folder / 'observer-output'
        runner = FakeProc(sim, lambda: cr.run(self.run_cfg(), folder, self.dir / 'blocks', tc.PREV_STARTED))
        self.runner = runner
        sim.run(until=lambda: runner.rc is not None, max_seconds=seconds)
        return runner

    def observer_config(self):
        return json.loads((self.folder / 'observer-config.json').read_text())

    def test_lease_passed_identically_then_first_grant_then_single_start_then_periodic_renew(self):
        r = self.launch()
        self.assertEqual(self.observer_config().get('lease'), LEASE)            # 설정 동일 전달
        grant, start = self.first('LEASE_POST'), self.first('POST ' + base.START)
        self.assertIsNotNone(grant, self.events)
        self.assertIsNotNone(start)
        self.assertLess(grant, start)                                           # 최초 부여 확인 뒤 시작
        self.assertTrue((self.out / 'lease-granted.json').exists())
        self.assertEqual(self.control_posts(), ['POST ' + base.START])          # 시작 1회, 정지 0
        posts = self.lease_posts()
        self.assertGreaterEqual(len(posts), 8)                                  # 300초 동안 주기 갱신
        gaps = [b - a for a, b in zip(posts, posts[1:])]
        self.assertTrue(all(30 <= g <= 35 for g in gaps), gaps)
        self.assertEqual(self.blocked(), [])
        self.assertIsInstance(r.exc, RuntimeError)                              # 감시기 LOOP_LIMIT(시험 한도) → 러너 미확정
        self.assertEqual(str(r.exc), 'OBSERVER_UNCONFIRMED_FINAL')

    def test_watchdog_not_ready_no_lease_no_start(self):
        r = self.launch(watchdog='dead')
        self.assertEqual(self.lease_posts(), [])
        self.assertEqual(self.control_posts(), [])
        self.assertTrue((self.out / 'cancel-start.flag').exists())
        self.assertEqual(str(r.exc), 'WATCHDOG_NOT_READY_NO_START')

    def test_grant_refused_or_get_only_never_starts(self):
        self.lease.reject = 'SUPERVISION_LEASE_NOT_QUIET'
        self.lease.get_shows_valid = True                                       # GET 이 유효 임대를 보여도 부여로 보지 않는다
        r = self.launch()
        self.assertEqual(self.control_posts(), [])                              # 수정 전: 시작 POST 가 나간다
        self.assertFalse((self.out / 'lease-granted.json').exists())
        self.assertIn(str(r.exc), ('LEASE_NOT_GRANTED_NO_START', 'OBSERVER_EXITED_BEFORE_LEASE'))

    def test_new_product_boot_at_start_no_grant_no_start_hold(self):
        self.lease.boot = NEW_BOOT                                              # 수용값과 다른 기동
        r = self.launch()
        self.assertEqual(self.lease_posts(), [])
        self.assertEqual(self.control_posts(), [])
        self.assertTrue(self.blocked())
        self.assertIsNotNone(r.exc)


class TakeoverIntegration(StartIntegration):
    """실제 cr.run(takeover) → 감시기·보조 감시·keeper. 러너는 어떤 요청도 보내지 않고, 부여 확인 뒤 OBSERVING 으로 간다."""
    mode = 'takeover'

    def setUp(self):
        super().setUp()
        self.w.dyn_buy()
        self.w.decide_now()

    def run_cfg(self):
        return dict(super().run_cfg(), mode='takeover', predecessor='pair95-cont-20261202-r1')

    def launch(self, watchdog='normal', seconds=400):
        sim = Sim(self.clock)
        self.sim = sim
        base.SLEEP = sim.sleep
        self.procs = {}

        def spawn(args, **kw):
            path = args[-1]
            if '--watchdog' in args:
                fn = (lambda: None) if watchdog == 'dead' else (lambda: cm.watchdog(path, max_loops=self.WATCHDOG_LOOPS))
                self.procs['watchdog'] = FakeProc(sim, fn)
                return self.procs['watchdog']
            self.procs['observer'] = FakeProc(sim, lambda: cm.main(path, max_loops=self.OBSERVER_LOOPS))
            return self.procs['observer']
        cr.SPAWN = spawn
        self.folder = self.dir / '01-DYNAMIC-95'
        self.folder.mkdir()
        self.out = self.folder / 'observer-output'
        self.runner = FakeProc(sim, lambda: cr.run(self.run_cfg(), self.folder, self.dir / 'blocks', None))
        sim.run(until=lambda: self.runner.rc is not None or (self.folder / 'phase.json').is_file()
                and json.loads((self.folder / 'phase.json').read_text())['phase'] == 'OBSERVING', max_seconds=seconds)
        return self.runner

    def test_takeover_admitted_by_first_grant_no_control_post(self):
        self.launch()
        self.assertEqual(json.loads((self.folder / 'phase.json').read_text())['phase'], 'OBSERVING')
        self.assertEqual(self.observer_config().get('lease'), LEASE)
        self.assertTrue((self.out / 'lease-granted.json').exists())
        self.assertEqual(self.control_posts(), [])                              # 인수는 시작·정지 0
        self.assertEqual(self.w.t['open_positions'], 1)

    def test_takeover_watchdog_not_ready_runner_stops_nothing_monitor_holds(self):
        r = self.launch(watchdog='dead')
        self.assertEqual(str(r.exc), 'WATCHDOG_NOT_READY')
        self.sim.run(until=lambda: self.procs['observer'].rc is not None, max_seconds=400)
        self.assertEqual(self.stops(), [])
        self.assertFalse(self.lease.granted)
        self.assertTrue((self.out / 'hold.json').exists())
        self.assertIn('TAKEOVER_NOT_ADMITTED', json.loads((self.out / 'hold.json').read_text())['reason'])
        self.assertTrue(self.blocked())
        self.assertEqual(self.w.t['open_positions'], 1)

    # 시작 전용 시험은 이 클래스에서 돌리지 않는다
    test_lease_passed_identically_then_first_grant_then_single_start_then_periodic_renew = None
    test_watchdog_not_ready_no_lease_no_start = None
    test_grant_refused_or_get_only_never_starts = None
    test_new_product_boot_at_start_no_grant_no_start_hold = None


# ── 3. 인수 실패 — 무임대·차단·미완료, 정지 0 ───────────────────────────

class TakeoverRefusal(Harness):
    mode = 'takeover'

    def setUp(self):
        super().setUp()
        self.w.dyn_buy()                    # 이전 감시기 소실 중 OPEN 보유
        self.w.decide_now()
        self.heartbeat_by_reads()

    def assert_held(self):
        self.assertEqual(self.stops(), [])                      # 정지·비상정지 POST 0
        self.assertFalse(self.lease.granted)                    # 임대 부여 0(거절된 갱신 요청은 부여가 아니다)
        self.assertFalse((self.out / 'lease-granted.json').exists())
        self.assertTrue(self.blocked())
        e = self.error()
        self.assertIsNotNone(e)
        self.assertNotIn('STOP_SENT', e['status'])
        self.assertEqual(self.w.t['status'], 'RUNNING')         # 보유 청산 없음(제품이 무임대로 신규 매수만 막는다)
        self.assertEqual(self.w.t['open_positions'], 1)

    def test_unresolved_intent_refused_without_stop(self):
        self.w.t['orders'].append(tc.order(150, 'BUY', 'KRW-XRP', None, None, None, state='SUBMITTED'))
        self.w.t['active_orders'] = 1
        with self.assertRaises(RuntimeError):
            cm.main(str(self.cfg_path), max_loops=5)
        self.assert_held()

    def test_baseline_not_quiescent_refused_without_stop(self):
        self.w.l['active_orders'] = 1                           # #203 진행 중 — 대조 기준점이 끝내 조용하지 않음
        with self.assertRaises(RuntimeError):
            cm.main(str(self.cfg_path), max_loops=5)
        self.assert_held()

    def test_ledger_mismatch_refused_without_stop(self):
        self.w.coins['BTC'] = D('0.001')                        # #203 장부에 없는 BTC — 대조 불일치
        with self.assertRaises(RuntimeError):
            cm.main(str(self.cfg_path), max_loops=5)
        self.assert_held()

    def test_boot_not_accepted_after_arm_held_without_stop(self):
        self.lease.boot = NEW_BOOT
        try:
            cm.main(str(self.cfg_path), max_loops=40)
        except RuntimeError:
            pass
        self.assert_held()

    def test_watchdog_not_ready_during_admission_held_without_stop(self):
        self.w.on_read = None                                   # 보조 감시 없음
        try:
            cm.main(str(self.cfg_path), max_loops=40)
        except RuntimeError:
            pass
        self.assert_held()

    def test_grant_never_obtained_admission_deadline_held_without_stop(self):
        self.lease.reject = 'SUPERVISION_LEASE_NOT_QUIET'
        try:
            cm.main(str(self.cfg_path), max_loops=200)          # 1000초
        except RuntimeError:
            pass
        self.assert_held()


# ── 4. 정상 운용 중 기동 변경 — 갱신 중단·차단·사람 확인, 우회 청산 0 ──────

class RunningBase(Harness):
    def setUp(self):
        super().setUp()
        self.heartbeat_by_reads()

    def start_and_grant(self, loops=10):
        cfg, budget, reserve = cm.load_config(self.cfg_path)
        self.out.mkdir()
        ctx, view = cm.arm(cfg, budget, reserve, self.out)
        self.clock.sleep(2)
        self.w.api('POST', base.START)
        self.w.decide_now()
        self.w.dyn_buy()
        keeper = cm.make_keeper(cfg, self.out)
        self.assertIsNotNone(keeper)
        self.assertEqual(cm.loop(cfg, ctx, self.out, view, max_loops=loops, keeper=keeper), 'LOOP_LIMIT')
        self.assertTrue(self.lease_posts())
        return cfg, ctx, view, keeper

    def run_on(self, cfg, ctx, view, keeper, loops):
        try:
            return cm.loop(cfg, ctx, self.out, view, max_loops=loops, keeper=keeper)
        except RuntimeError as e:
            return e

    def assert_held_running(self, renew_before):
        self.assertEqual(self.stops(), [])                      # 수정 전: PIN_CHANGED·CAP_READ_STALE 등으로 정지(보유 청산)
        self.assertTrue(self.blocked())
        self.assertEqual(self.w.t['open_positions'], 1)
        self.assertEqual(len(self.lease_posts()), renew_before)  # 변경 감지 뒤 갱신 0
        self.assertTrue((self.out / 'hold.json').exists())


class RunningBootChange(RunningBase):
    def test_backend_restart_pin_and_boot_changed_held_not_liquidated(self):
        cfg, ctx, view, keeper = self.start_and_grant()
        n = len(self.lease_posts())
        self.pins['backend']['started_at'] = '2026-12-03T01:00:00.000000000Z'
        self.pins['backend']['restarts'] = 1
        self.lease.boot = NEW_BOOT
        self.run_on(cfg, ctx, view, keeper, 80)
        self.assert_held_running(n)

    def test_backend_down_cap_stale_while_pins_changed_held_not_liquidated(self):
        cfg, ctx, view, keeper = self.start_and_grant()
        n = len(self.lease_posts())
        self.w.cap_fail = True                                  # 재기동 중 API 응답 없음 → CAP_READ_STALE 이 먼저 온다
        self.pins['backend']['started_at'] = '2026-12-03T01:00:00.000000000Z'
        self.lease.boot = NEW_BOOT
        self.run_on(cfg, ctx, view, keeper, 80)
        self.assert_held_running(n)

    def test_product_boot_changed_seen_by_keeper_held(self):
        cfg, ctx, view, keeper = self.start_and_grant()
        n = len(self.lease_posts())
        self.lease.boot = NEW_BOOT
        self.run_on(cfg, ctx, view, keeper, 20)
        self.assert_held_running(n)

    def test_kernel_boot_changed_held(self):
        cfg, ctx, view, keeper = self.start_and_grant()
        n = len(self.lease_posts())
        self.kboot = 'bbbbbbbb-bbbb-4ccc-8ddd-eeeeeeeeeeee'
        self.run_on(cfg, ctx, view, keeper, 20)
        self.assert_held_running(n)

    def test_observer_read_failure_with_pin_change_not_fallback_stopped(self):
        cfg, ctx, view, keeper = self.start_and_grant()
        n = len(self.lease_posts())
        self.pins['backend']['restarts'] = 1
        self.w.read_fail = True                                 # 전체 스택 재기동 — DB 읽기 예외
        with self.assertRaises(RuntimeError):
            if hasattr(cm, 'run_armed'):                            # 수정 뒤: main 이 arm 뒤에 쓰는 경로 그대로
                cm.run_armed(cfg, ctx, self.out, view, keeper, 20)
            else:
                self._legacy_main_path(cfg, ctx, view, keeper)       # 수정 전 main 의 except(fallback) 경로
        self.w.read_fail = False
        self.assert_held_running(n)

    def _legacy_main_path(self, cfg, ctx, view, keeper):
        try:
            return cm.loop(cfg, ctx, self.out, view, max_loops=20, keeper=keeper)
        except Exception as exc:
            base.fallback(cfg, ctx, self.out, 'OBSERVER_FAILURE:' + type(exc).__name__, exc)
            raise

    def test_watchdog_after_hold_or_with_pin_change_never_stops(self):
        cfg, ctx, view, keeper = self.start_and_grant()
        n = len(self.lease_posts())
        self.pins['backend']['restarts'] = 1
        self.w.on_read = None
        base.beat(self.out)
        self.clock.sleep(base.WATCHDOG_STALE_SECONDS + 5)        # 감시기 heartbeat 멈춤(감시기 소실) + 기동 변경
        r = cm.watchdog(str(self.cfg_path), max_loops=3)
        self.assertNotEqual(r, 'FIRED')
        self.assertEqual(self.stops(), [])
        self.assertTrue(self.blocked())
        self.assertEqual(len(self.lease_posts()), n)


# ── 5. 유지되는 기존 청산 정책 ──────────────────────────────────────────

class KeptPolicies(RunningBase):
    def test_operator_cancel_still_stops_once(self):
        cfg, ctx, view, keeper = self.start_and_grant()
        (self.dir / 'CANCEL').write_text('x')
        self.run_on(cfg, ctx, view, keeper, 10)
        self.assertEqual(self.stops(), ['POST ' + base.STOP])

    def test_confirmed_foreign_activity_still_stops(self):
        cfg, ctx, view, keeper = self.start_and_grant()
        self.w.foreign['foreign_active'] = 1
        self.run_on(cfg, ctx, view, keeper, 10)
        self.assertEqual(self.stops(), ['POST ' + base.STOP])

    def test_lease_renew_failure_alone_never_stops(self):
        cfg, ctx, view, keeper = self.start_and_grant()
        self.lease.reject = 'SUPERVISION_LEASE_SETTLEMENT_STALE'
        self.assertEqual(self.run_on(cfg, ctx, view, keeper, 60), 'LOOP_LIMIT')
        self.assertEqual(self.stops(), [])
        self.assertEqual(self.blocked(), [])

    def test_watchdog_lost_after_admission_still_stops(self):
        cfg, ctx, view, keeper = self.start_and_grant()
        self.w.on_read = None
        self.run_on(cfg, ctx, view, keeper, 40)
        self.assertEqual(self.stops(), ['POST ' + base.STOP])


# ── 6. 정책 manifest 와 review-pin ──────────────────────────────────────

class PolicyManifest(Harness):
    def make_root(self, pin_override=None, product=None, tamper=None):
        root = self.dir / 'pair95-cont-20261203-r1'
        root.mkdir()
        sources = getattr(cr, 'SOURCES', ())
        for name in sources:
            (root / name).write_bytes((HERE / name).read_bytes())
        if tamper:
            (root / tamper).write_bytes((root / tamper).read_bytes() + b'\n# tampered\n')
        manifest = cr.policy_manifest(product or cm.PRODUCT, {n: hashlib.sha256((HERE / n).read_bytes()).hexdigest() for n in sources}) \
            if hasattr(cr, 'policy_manifest') else {}
        raw = (json.dumps(manifest, sort_keys=True, indent=1) + '\n').encode('ascii')
        (root / 'policy-manifest.json').write_bytes(raw)
        pin = pin_override or hashlib.sha256(raw).hexdigest()
        cfg = {'batch_name': root.name, 'mode': 'start', 'predecessor': 'pair95-20261201-r1', 'interval_budget': '11027.50',
               'live203_reserve': '20050', 'no_decision_grace_seconds': 4200, 'backend_started_at': tc.BE_AT,
               'frontend_started_at': tc.FE_AT, 'allow_emergency_escalation': True, 'lease': dict(LEASE, review_pin=pin),
               'backend_image': BE_IMAGE, 'frontend_image': FE_IMAGE}
        (root / 'run-config.json').write_text(json.dumps({k: v for k, v in cfg.items() if k in cr.RUN_KEYS | {'lease'}}))
        return root

    def run_main(self, root):
        self.pins['git'] = '0' * 40          # 매니페스트를 통과하면 핀에서 멈춘다(제어 0)
        with self.assertRaises(RuntimeError) as e:
            cr.main(root, self.dir / 'blocks', self.dir / 'prev', self.dir)
        self.assertEqual(self.events, [])
        return str(e.exception)

    def test_review_pin_must_be_manifest_hash(self):
        self.assertEqual(self.run_main(self.make_root()), 'RUNTIME_PIN_MISMATCH')
        self.assertEqual(self.run_main(self.make_root_again(pin_override='e' * 64)), 'REVIEW_PIN_NOT_MANIFEST_HASH')

    def test_manifest_product_and_sources_checked(self):
        self.assertEqual(self.run_main(self.make_root(product='1' * 40)), 'MANIFEST_PRODUCT_MISMATCH')
        self.assertEqual(self.run_main(self.make_root_again(tamper='cont_monitor.py')), 'SOURCE_HASH_MISMATCH')

    def make_root_again(self, **kw):
        import shutil
        shutil.rmtree(self.dir / 'pair95-cont-20261203-r1')
        return self.make_root(**kw)


if __name__ == '__main__':
    unittest.main(verbosity=2)
