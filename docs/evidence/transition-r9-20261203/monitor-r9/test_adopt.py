"""adopt(사용자 직접 시작 RUNNING #94 명시 인수) 시험 — 외부 호출 0. python -I test_adopt.py

실제 cr.main(설정·manifest·run-once·핀·등록·이력·잠금) → cr.run → cm.main(감시기) / cm.watchdog(보조 감시) → lease_keeper 를
test_admission 의 결정적 시뮬레이터(가상 시계 공유 스레드)로 연결한다. DB·계좌·제품 임대 API·시작/정지는 대역이며 값은 합성이다.
"""
import copy
import hashlib
import json
import pathlib
import shutil
import sys
import unittest
from decimal import Decimal as D

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import test_admission as ta  # noqa: E402
import test_cont as tc  # noqa: E402   # subprocess/urlopen 차단
import pair_monitor as base  # noqa: E402
import cont_monitor as cm  # noqa: E402
import cont_runner as cr  # noqa: E402

USER_STARTED_TXT = '1796182967.594155'
USER_STARTED_KST = '2026-12-02T12:42:47.594155+09:00'
USER_STARTED = float(USER_STARTED_TXT)
BATCH = 'pair94-cont-20261202-r2'
PRED = 'pair94-cont-20261202-r1'
ALLOWED_POSTS = {base.START, base.STOP, base.EMERGENCY}


LEASE_MEMBERS = ('LIVE:203', 'LIVE:215', 'DYNAMIC:94')     # 합성 회원 3개(운영 설정 값 아님)


def lease_row(target, valid=False, holder=None, remaining=0, renew=None, failures=0, code=None):
    """제품 48f44109 SupervisionLease.view() 의 targets 행 모양 — 무효 행의 remainingMillis 는 None 이 아니라 0(long)."""
    return {'target': target, 'valid': valid, 'leaseHolder': holder, 'remainingMillis': remaining if valid else 0,
            'renewCount': renew, 'consecutiveFailures': failures, 'lastFailureCode': code}


class AdoptLease(ta.FakeLease):
    """GET 은 48f44109 view() 공개 형태 그대로(adopt-r2): 8키, 회원마다 7키 행. 부여 전 94 는 valid=false·remainingMillis=0."""
    def request(self, method, path, token, body=None, opener=None, parse_float=None):
        out = super().request(method, path, token, body, opener, parse_float)
        if method == 'GET':
            on = self.enabled
            valid94 = bool(self.granted or self.get_shows_valid)
            rows = [lease_row(m) for m in LEASE_MEMBERS if m != 'DYNAMIC:94']
            rows.append(lease_row('DYNAMIC:94', valid=valid94, holder='pair94-cont' if valid94 else None,
                                  remaining=80000, renew=0 if valid94 else None))
            out = {'enabled': on, 'configValid': on, 'configProblem': None, 'productBootId': out['productBootId'],
                   'ttlMaxSeconds': 90, 'holder': 'pair94-cont' if on else None, 'settleGraceSeconds': 900 if on else None,
                   'targets': rows if on else []}
        return out


class AdoptBase(ta.Harness):
    mode = 'takeover'               # World: #94 RUNNING
    OBSERVER_LOOPS = 120            # 5초 × 120 = 600초
    WATCHDOG_LOOPS = 400

    def setUp(self):
        super().setUp()
        self.lease = AdoptLease(self.clock, self.events)
        import lease_api
        lease_api.request = self.lease.request
        self.w.t['started_epoch'] = USER_STARTED
        self.w.decide_now()
        self.others = []
        self.saved_cp = cr.control_procs
        cr.control_procs = lambda pid: list(self.others)
        cr.STATE['lock_owned'] = False
        base.sql_query = lambda sql, sid=None, tabular=False: json.dumps(self.db(), default=str).encode()
        self.db_over = {}
        (self.dir / 'prev').mkdir()
        staged = self.dir / PRED
        staged.mkdir()
        (staged / 'run-config.json').write_text('{}')

    def tearDown(self):
        cr.control_procs = self.saved_cp
        super().tearDown()

    # 실제 DB 를 흉내: World 상태에서 ADOPT_SQL 결과를 만든다
    def db(self):
        t = self.w.t
        d = {'status': t['status'], 'mode': 'REAL', 'started_epoch': D(repr(t['started_epoch'])),
             'active': t['active_orders'], 'fill_pending': t['fill_pending'], 'open_positions': t['open_positions'],
             'cleanup_pending': t['cleanup_pending'], 'order_ids': sorted(o['id'] for o in t['orders'])}
        d.update(self.db_over)
        return {'dyn94': d, 'live215': {'status': 'STOPPED', 'mode': 'REAL'},
                'live203': {'status': self.w.l['status'], 'mode': 'REAL'}}

    def registration(self, **over):
        reg = {'schema': cr.REGISTRATION_SCHEMA, 'user_started': True,
               'user_statement': '사용자가 12-02 화면에서 #94 를 직접 시작했다고 알림(합성 시험값)',
               'session': {'kind': 'DYNAMIC', 'id': 94, 'trading_mode': 'REAL'},
               'started_at_kst': USER_STARTED_KST, 'started_epoch': USER_STARTED_TXT, 'product_commit': cm.PRODUCT,
               'backend': {'image': ta.BE_IMAGE, 'started_at': tc.BE_AT, 'restarts': 0},
               'frontend': {'image': ta.FE_IMAGE, 'started_at': tc.FE_AT, 'restarts': 0},
               'product_boot_id': ta.BOOT, 'kernel_boot_id': ta.KBOOT, 'dyn94_order_ids': [1, 2],
               'observed_at_kst': '2026-12-02T12:46:41+09:00',
               'evidence': [{'file': 'history-current.json', 'sha256': None}]}
        reg.update(over)
        return reg

    def make_root(self, name=BATCH, reg=None, reg_sha=None, evidence=b'{"synthetic": true}\n'):
        root = self.dir / name
        root.mkdir()
        for n in cr.SOURCES:
            (root / n).write_bytes((HERE / n).read_bytes())
        raw = cr.manifest_bytes(cr.policy_manifest(cm.PRODUCT, {n: hashlib.sha256((HERE / n).read_bytes()).hexdigest()
                                                               for n in cr.SOURCES}))
        (root / cr.MANIFEST).write_bytes(raw)
        (root / cr.EVIDENCE_DIR).mkdir()
        (root / cr.EVIDENCE_DIR / 'history-current.json').write_bytes(evidence)
        reg = reg if reg is not None else self.registration()
        if reg.get('evidence') and reg['evidence'][0].get('sha256') is None:
            reg['evidence'][0]['sha256'] = hashlib.sha256(evidence).hexdigest()
        reg_raw = (json.dumps(reg, ensure_ascii=False, sort_keys=True, indent=1) + '\n').encode()
        (root / cr.REGISTRATION).write_bytes(reg_raw)
        cfg = {'batch_name': name, 'mode': 'adopt', 'predecessor': PRED, 'interval_budget': '11027.50',
               'live203_reserve': '20050', 'no_decision_grace_seconds': 4200, 'backend_started_at': tc.BE_AT,
               'frontend_started_at': tc.FE_AT, 'allow_emergency_escalation': True,
               'lease': dict(ta.LEASE, review_pin=hashlib.sha256(raw).hexdigest()),
               'backend_image': ta.BE_IMAGE, 'frontend_image': ta.FE_IMAGE,
               'adopt': {'registration_sha256': reg_sha or hashlib.sha256(reg_raw).hexdigest()}}
        (root / 'run-config.json').write_text(json.dumps(cfg))
        return root

    # 잠금 전 거절(직접 호출 — 감시기를 띄우기 전에 끝난다)
    def refuse(self, root, expect, check=None):
        with self.assertRaises(RuntimeError) as e:
            cr.main(root, self.dir / 'blocks', self.dir / 'prev', self.dir)
        self.assertEqual(str(e.exception), expect)
        self.assert_no_control()
        self.assertFalse((root / '01-DYNAMIC-94').exists())                  # 감시기·보조 감시를 띄우지 않았다
        if check:
            c = json.loads((root / 'history.json').read_text())['checks']
            self.assertFalse(c[check], c)
            self.assertEqual([k for k, v in c.items() if not v], [check])  # 정확히 그 조건만 실패
        return e

    def assert_no_control(self):
        self.assertEqual(self.control_posts(), [])                          # 시작·정지·비상정지 0
        self.assertEqual(self.lease_posts(), [])                            # 임대 부여 요청 0
        self.assertFalse(self.lease.granted)

    # 실제 러너 main → 감시기·보조 감시·keeper
    def launch(self, root=None, watchdog='normal', seconds=500, until_observing=True):
        root = root or self.make_root()
        sim = ta.Sim(self.clock)
        self.sim = sim
        base.SLEEP = sim.sleep
        self.procs = {}

        def spawn(args, **kw):
            path = args[-1]
            if '--watchdog' in args:
                fn = (lambda: None) if watchdog == 'dead' else (lambda: cm.watchdog(path, max_loops=self.WATCHDOG_LOOPS))
                self.procs['watchdog'] = ta.FakeProc(sim, fn)
                return self.procs['watchdog']
            self.procs['observer'] = ta.FakeProc(sim, lambda: cm.main(path, max_loops=self.OBSERVER_LOOPS))
            return self.procs['observer']
        cr.SPAWN = spawn
        self.root = root
        self.folder = root / '01-DYNAMIC-94'
        self.out = self.folder / 'observer-output'
        self.runner = ta.FakeProc(sim, lambda: cr.main(root, self.dir / 'blocks', self.dir / 'prev', self.dir))
        sim.run(until=lambda: self.runner.rc is not None or (until_observing and self.phase() == 'OBSERVING'), max_seconds=seconds)
        return self.runner

    def phase(self):
        p = self.folder / 'phase.json'
        return json.loads(p.read_text())['phase'] if p.is_file() else None

    def proceed(self, seconds):
        self.sim.run(until=lambda: self.procs['observer'].rc is not None, max_seconds=seconds)

    def hold(self):
        p = self.out / 'hold.json'
        return json.loads(p.read_text()) if p.exists() else None

    def all_posts_known(self):
        return all(e.split(' ', 1)[1].split('?', 1)[0] in ALLOWED_POSTS for e in self.posts())


# ── 1. 정상 인수 ─────────────────────────────────────────────────────────

class AdoptNormal(AdoptBase):
    def test_adopt_admitted_no_control_post_first_grant_then_periodic_renew(self):
        self.launch()
        self.assertEqual(self.phase(), 'OBSERVING', self.events)
        self.assertEqual(self.control_posts(), [])                          # 시작·정지 0
        self.assertTrue((self.out / 'lease-granted.json').exists())
        armed = json.loads((self.out / 'armed.json').read_text())
        self.assertEqual(armed['mode'], 'adopt')
        self.assertEqual(armed['ctx']['adopted_started_epoch'], USER_STARTED)
        self.assertEqual(json.loads((self.folder / 'observer-config.json').read_text())['baseline_started_epoch'], USER_STARTED)
        lock = json.loads((self.dir / 'blocks' / 'RUN-LOCK').read_text())
        self.assertEqual((pathlib.Path(lock['batch']).name, lock['mode'], lock['started_epoch']), (BATCH, 'adopt', USER_STARTED_TXT))
        self.assertTrue((self.dir / 'blocks' / ('ADOPT-DYNAMIC-94-' + USER_STARTED_TXT)).exists())
        self.assertFalse((self.dir / PRED / 'run-once').exists())           # 준비 배치에 손대지 않음
        first = self.first('LEASE_POST')
        self.assertGreater(first, json.loads((self.out / 'baseline.json').read_text())['db_now'])   # 기준점 대조 뒤 최초 부여
        self.proceed(300)
        posts = self.lease_posts()
        self.assertGreaterEqual(len(posts), 9)
        gaps = [b - a for a, b in zip(posts, posts[1:])]
        self.assertTrue(all(30 <= g <= 35 for g in gaps), gaps)
        self.assertEqual(self.control_posts(), [])
        self.assertEqual(self.blocked(), [])
        self.assertEqual(self.w.t['status'], 'RUNNING')

    def test_live203_normal_activity_after_admission_not_foreign(self):
        self.launch()
        self.w.l['orders'].append(tc.order(300, 'BUY', 'KRW-BTC', '5000.00000000', '2.50000000', '0.00004000'))
        self.w.krw['balance'] -= D('5002.50000000')
        self.w.coins['BTC'] = D('0.00004000')
        self.w.l['open_positions'] = [{'coin': 'KRW-BTC', 'status': 'OPEN', 'size': D('0.00004000')}]
        self.proceed(200)
        self.assertEqual(self.control_posts(), [])                          # #203 체결은 외부 이상이 아니다
        self.assertIsNone(self.hold())
        self.assertTrue(self.all_posts_known())                             # #203 제어 경로 POST 0


# ── 2. 잠금 전 거절(등록·실제 불일치) ─────────────────────────────────────

class AdoptRegistration(AdoptBase):
    def test_registration_missing(self):
        root = self.make_root()
        (root / cr.REGISTRATION).unlink()
        self.refuse(root, 'REGISTRATION_MISSING')

    def test_registration_changed_after_pin(self):
        root = self.make_root()
        p = root / cr.REGISTRATION
        p.write_text(p.read_text(encoding='utf-8').replace(USER_STARTED_TXT, '1796182999.000000'), encoding='utf-8')
        self.refuse(root, 'REGISTRATION_HASH_MISMATCH')

    def test_registration_placeholder_or_not_user_started(self):
        self.refuse(self.make_root(reg=self.registration(product_boot_id='FILL')), 'REGISTRATION_PLACEHOLDER_UNFILLED')
        shutil.rmtree(self.dir / BATCH)
        self.refuse(self.make_root(reg=self.registration(user_started=False)), 'REGISTRATION_USER_START_NOT_STATED')

    def test_registration_started_at_and_epoch_disagree(self):
        self.refuse(self.make_root(reg=self.registration(started_at_kst='2026-12-02T12:42:48.594155+09:00')),
                    'REGISTRATION_STARTED_AT_EPOCH_DIFFER')

    def test_registration_pins_must_equal_run_config(self):
        self.refuse(self.make_root(reg=self.registration(backend={'image': ta.BE_IMAGE, 'started_at': tc.BE_AT, 'restarts': 1})),
                    'REGISTRATION_PIN_NOT_CONFIG')

    def test_evidence_hash_mismatch(self):
        reg = self.registration(evidence=[{'file': 'history-current.json', 'sha256': 'a' * 64}])
        self.refuse(self.make_root(reg=reg), 'REGISTRATION_EVIDENCE_HASH_MISMATCH')

    def test_user_restarted_again_started_epoch_differs(self):
        self.w.t['started_epoch'] = USER_STARTED + 600                      # 등록 뒤 사용자가 다시 시작
        self.refuse(self.make_root(), 'ADOPT_PRECONDITION_FAILED', 'dyn94_started_epoch_registered')

    def test_new_order_since_registration(self):
        self.w.t['orders'].append(tc.order(120, 'BUY', 'KRW-XRP', '5499.00000000', '2.74950000', '1.25000000'))
        self.refuse(self.make_root(), 'ADOPT_PRECONDITION_FAILED', 'dyn94_no_order_since_registration')

    def test_not_running(self):
        self.w.t['status'] = 'STOPPED'
        self.refuse(self.make_root(), 'ADOPT_PRECONDITION_FAILED', 'dyn94_running_real')


class AdoptBootAndOthers(AdoptBase):
    def test_kernel_boot_differs(self):
        self.kboot = ta.NEW_BOOT.replace('9999', 'bbbb')
        self.refuse(self.make_root(), 'ADOPT_PRECONDITION_FAILED', 'kernel_boot_registered')

    def test_product_boot_differs(self):
        self.lease.boot = ta.NEW_BOOT
        self.refuse(self.make_root(), 'ADOPT_PRECONDITION_FAILED', 'product_boot_registered')

    def test_other_control_monitor_alive(self):
        self.others = [3812345]
        self.refuse(self.make_root(), 'ADOPT_PRECONDITION_FAILED', 'no_other_control_process')

    def test_valid_lease_already_held(self):
        self.lease.get_shows_valid = True
        self.refuse(self.make_root(), 'ADOPT_PRECONDITION_FAILED', 'no_valid_lease_held')

    def test_existing_lock_not_taken_or_removed(self):
        (self.dir / 'blocks' / 'RUN-LOCK').write_text('{"batch": "x", "pid": 1}\n')
        self.refuse(self.make_root(), 'ADOPT_PRECONDITION_FAILED', 'continuous_lock_absent')
        self.assertEqual((self.dir / 'blocks' / 'RUN-LOCK').read_text(), '{"batch": "x", "pid": 1}\n')

    def test_previous_block_present(self):
        (self.dir / 'prev' / 'BLOCKED-OLD.json').write_text('{}')
        self.refuse(self.make_root(), 'ADOPT_PRECONDITION_FAILED', 'previous_blocks_clear')
        self.assertTrue((self.dir / 'prev' / 'BLOCKED-OLD.json').exists())

    def test_holding_or_unresolved_in_db(self):
        for over, key in (({'open_positions': 1}, 'dyn94_flat_settled'), ({'active': 1}, 'dyn94_flat_settled'),
                          ({'fill_pending': 1}, 'dyn94_flat_settled'), ({'cleanup_pending': 1}, 'dyn94_flat_settled')):
            self.db_over = over
            self.refuse(self.make_root(), 'ADOPT_PRECONDITION_FAILED', key)
            shutil.rmtree(self.dir / BATCH)
        self.db_over = {}


# ── 3. 감시기 arm 단계 보류(러너 확인과 arm 사이 변화·대조) — 부여0·정지0 ─────────

class AdoptArmHold(AdoptBase):
    def assert_held(self, reason_part):
        self.launch(seconds=900)
        self.sim.run(until=lambda: self.procs.get('observer') is None or self.procs['observer'].rc is not None, max_seconds=900)
        self.assert_no_control()
        h = self.hold()
        self.assertIsNotNone(h, self.events)
        self.assertIn(reason_part, h['reason'])
        self.assertTrue(self.blocked())
        self.assertEqual(self.w.t['status'], 'RUNNING')
        self.assertIsNotNone(self.runner.exc)

    def race(self, fn, nth=1):
        """러너의 DB 확인은 통과시키고, 감시기의 nth 번째 읽기부터 실제 상태가 바뀐 것으로 만든다."""
        orig = self.w.read
        state = {'n': 0}

        def read(since):
            # adopt-r2: phase.json 조건을 뺐다. 러너는 base.read 를 부르지 않고(사전 확인은 sql_query 직접), 러너가 감시기를 띄운 뒤
            # phase.json 을 쓰기 전에 감시기 첫 읽기가 먼저 일어나면 주입이 arm 뒤로 밀리는 시험기 경합이 있었다(1/5 전체 실행).
            if True:
                state['n'] += 1
                if state['n'] == nth:
                    fn()
            return orig(since)
        base.read = read

    def test_open_position_appears(self):
        self.race(lambda: self.w.dyn_buy())
        self.assert_held('ADOPT_NOT_FLAT')               # 무보유 인수만
        self.assertEqual(self.hold()['reason'], 'ADOPT_REFUSED:ADOPT_NOT_FLAT')

    def test_open_position_appears_between_first_read_and_baseline(self):
        self.race(lambda: self.w.dyn_buy(), nth=2)      # arm 첫 읽기 뒤, 대조 기준점 읽기 전에 매수 체결
        self.assert_held('ADOPT_NOT_FLAT_AT_BASELINE')
        self.assertEqual(self.hold()['reason'], 'ADOPT_REFUSED:ADOPT_NOT_FLAT_AT_BASELINE')

    def test_user_restart_between_runner_check_and_arm(self):
        self.race(lambda: self.w.t.update(started_epoch=self.clock.wall()))
        self.assert_held('ADOPT_STARTED_NOT_REGISTERED')
        self.assertEqual(self.hold()['reason'], 'ADOPT_REFUSED:ADOPT_STARTED_NOT_REGISTERED')

    def test_user_restart_between_first_read_and_baseline(self):
        self.race(lambda: self.w.t.update(started_epoch=self.clock.wall()), nth=2)
        self.assert_held('ADOPT_STARTED_CHANGED_AT_BASELINE')

    def test_unknown_order_state(self):
        self.race(lambda: self.w.t['orders'].append(tc.order(150, 'BUY', 'KRW-XRP', None, None, None, state='WEIRD')))
        self.assert_held('ORDER_UNKNOWN_BEFORE_ARM')

    def test_active_order(self):
        def f():
            self.w.t['orders'].append(tc.order(151, 'BUY', 'KRW-XRP', None, None, None, state='SUBMITTED'))
            self.w.t['active_orders'] = 1
        self.race(f)
        self.assert_held('ADOPT_UNRESOLVED_INTENT')

    def test_baseline_not_quiescent_live203_in_progress(self):
        self.w.l['active_orders'] = 1                   # #203 진행 중 — 조용하지 않음(외부 이상으로 정지하지 않고 보류)
        self.assert_held('BASELINE_NOT_QUIESCENT')

    def test_ledger_mismatch(self):
        self.w.coins['BTC'] = D('0.001')                # #203 장부에 없는 BTC
        self.assert_held('BASELINE_BTC_NOT_LIVE203_LEDGER')

    def test_watchdog_not_ready(self):
        self.launch(watchdog='dead', seconds=900)
        self.assertEqual(str(self.runner.exc), 'WATCHDOG_NOT_READY')
        self.sim.run(until=lambda: self.procs['observer'].rc is not None, max_seconds=900)
        self.assert_no_control()
        self.assertIn('ADOPT_NOT_ADMITTED', self.hold()['reason'])


# ── 4. 임대 거절·기동 변경·시작 시각 변경 ──────────────────────────────────

class AdoptLeaseAndChange(AdoptBase):
    def test_lease_refused_admission_deadline_held(self):
        self.lease.reject = 'SUPERVISION_LEASE_NOT_QUIET'
        self.launch(seconds=900)
        self.assertEqual(str(self.runner.exc), 'ADOPT_NOT_ADMITTED')
        self.sim.run(until=lambda: self.procs['observer'].rc is not None, max_seconds=600)
        self.assertEqual(self.control_posts(), [])
        self.assertFalse(self.lease.granted)
        self.assertFalse((self.out / 'lease-granted.json').exists())
        self.assertEqual(self.hold()['reason'], 'ADOPT_LEASE_NOT_GRANTED')
        self.assertTrue(self.blocked())

    def test_product_boot_changes_after_runner_check_held(self):
        orig = self.lease.request

        def req(method, path, token, body=None, opener=None, parse_float=None):
            if self.phase() is not None:
                self.lease.boot = ta.NEW_BOOT           # 러너 확인 뒤 backend 재기동
            return orig(method, path, token, body, opener, parse_float)
        import lease_api
        lease_api.request = req
        self.launch(seconds=900)
        self.sim.run(until=lambda: self.procs['observer'].rc is not None, max_seconds=600)
        self.assert_no_control()
        self.assertIn('PRODUCT_BOOT_NOT_ACCEPTED', self.hold()['reason'])

    def test_user_restart_after_admission_held_not_stopped(self):
        self.launch()
        self.assertTrue(self.lease.granted)
        self.w.t['started_epoch'] = self.clock.wall()   # 사용자가 정지·재시작 — 다른 실행
        self.w.t['decision_count'] = 0
        self.proceed(120)
        self.assertEqual(self.control_posts(), [])      # 정지·청산 0
        self.assertEqual(self.hold()['reason'], 'ADOPTED_START_CHANGED')
        self.assertTrue(self.blocked())
        n = len(self.lease_posts())
        self.sim.run(until=lambda: False, max_seconds=120)
        self.assertEqual(len(self.lease_posts()), n)    # 갱신 중단

    def test_user_restart_before_grant_held(self):
        self.lease.reject = 'SUPERVISION_LEASE_NOT_QUIET'
        self.launch(seconds=90, until_observing=False)  # armed 뒤·부여 기한(300초) 전에 멈춘다
        self.assertTrue((self.out / 'armed.json').exists())
        # 부여 전 — 임대 거절 중 사용자 재시작
        self.w.t['started_epoch'] = self.clock.wall()
        self.sim.run(until=lambda: self.procs['observer'].rc is not None, max_seconds=600)
        self.assertEqual(self.control_posts(), [])      # 시작·정지 0(거절된 갱신 요청은 부여가 아니다)
        self.assertFalse(self.lease.granted)
        self.assertEqual(self.hold()['reason'], 'ADOPTED_START_CHANGED')


# ── 5. 중복 인수 ────────────────────────────────────────────────────────

class AdoptDuplicate(AdoptBase):
    def test_second_adoption_of_same_start_refused_even_if_lock_removed(self):
        self.launch()
        self.assertEqual(self.phase(), 'OBSERVING')
        lock_before = (self.dir / 'blocks' / 'RUN-LOCK').read_text()
        n_lease = len(self.lease_posts())
        before = list(self.events)
        root2 = self.make_root(name='pair94-cont-20261202-r3')
        base.SLEEP = self.clock.sleep
        with self.assertRaises(RuntimeError) as e:
            cr.main(root2, self.dir / 'blocks', self.dir / 'prev', self.dir)
        self.assertEqual(str(e.exception), 'ADOPT_PRECONDITION_FAILED')
        c = json.loads((root2 / 'history.json').read_text())['checks']
        self.assertFalse(c['continuous_lock_absent'])
        self.assertFalse(c['session_not_adopted_before'])
        self.assertFalse(c['no_valid_lease_held'])     # 첫 인수의 유효 임대
        self.assertEqual((self.dir / 'blocks' / 'RUN-LOCK').read_text(), lock_before)
        self.assertEqual(len(self.lease_posts()), n_lease)
        self.assertEqual([e for e in self.events[len(before):] if e[1] != 'LEASE_GET' and not e[1].startswith('GET ')], [])
        # 사람이 잠금만 지운 경우도 같은 사용자 시작은 다시 인수하지 않는다(표지는 남는다)
        (self.dir / 'blocks' / 'RUN-LOCK').unlink()
        root3 = self.make_root(name='pair94-cont-20261202-r4')
        with self.assertRaises(RuntimeError):
            cr.main(root3, self.dir / 'blocks', self.dir / 'prev', self.dir)
        c = json.loads((root3 / 'history.json').read_text())['checks']
        self.assertFalse(c['session_not_adopted_before'])
        self.assertEqual(self.control_posts(), [])

    def test_same_batch_cannot_run_twice(self):
        root = self.make_root()
        self.others = [1]
        with self.assertRaises(RuntimeError):
            cr.main(root, self.dir / 'blocks', self.dir / 'prev', self.dir)
        self.others = []
        with self.assertRaises(RuntimeError) as e:
            cr.main(root, self.dir / 'blocks', self.dir / 'prev', self.dir)
        self.assertEqual(str(e.exception), 'ALREADY_RAN')
        self.assert_no_control()


# ── 6. 부여 뒤 유지되는 기존 정책 ──────────────────────────────────────────

class AdoptKeptPolicies(AdoptBase):
    def test_operator_cancel_still_stops_once(self):
        self.launch()
        (self.root / 'CANCEL').write_text('x')
        cm_here = cm.HERE
        cm.HERE = self.root                              # 실행 폴더의 CANCEL 표지(시험: 감시기 HERE 를 배치 폴더로)
        try:
            self.proceed(200)
        finally:
            cm.HERE = cm_here
        self.assertEqual(self.stops(), ['POST ' + base.STOP])

    def test_confirmed_foreign_activity_still_stops(self):
        self.launch()
        self.w.foreign['foreign_active'] = 1
        self.proceed(200)
        self.assertEqual(self.stops(), ['POST ' + base.STOP])

    def test_watchdog_lost_after_admission_still_stops(self):
        self.launch()
        self.procs['watchdog'].rc = 1                    # 표지만이 아니라 실제 보조 감시 스레드를 멈춘다
        self.WATCHDOG_LOOPS = 0
        stop_flag = {'v': True}
        orig = base.record

        def record(path, value):
            if stop_flag['v'] and str(path).endswith('watchdog-heartbeat.json'):
                return                                   # 보조 감시 heartbeat 끊김
            orig(path, value)
        base.record = record
        self.proceed(300)
        self.assertEqual(self.stops(), ['POST ' + base.STOP])

    def test_lease_renew_failure_alone_never_stops(self):
        self.launch()
        self.lease.reject = 'SUPERVISION_LEASE_SETTLEMENT_STALE'
        self.proceed(300)
        self.assertEqual(self.stops(), [])
        self.assertEqual(self.blocked(), [])


# ── 6b. adopt-r2 F1: 정지 직전 인수 실행 확인(보조 감시·사유 우선순위·fallback) ─────────────────

class AdoptExecutionBoundary(AdoptBase):
    """인수한 실행(DYNAMIC 94·started_epoch)과 다르거나 확인할 수 없으면 정지 POST 0·보류. 같은 실행이면 기존 정지 유지(대조군)."""

    def watchdog_fire(self, change=None, read_fails=False):
        self.launch()
        self.assertTrue(self.lease.granted)
        if change is not None:
            self.w.t['started_epoch'] = change
        if read_fails:
            def fail(since):
                raise RuntimeError('DB_READ_FAILED')
            base.read = fail
        base.SLEEP = self.clock.sleep
        self.clock.sleep(base.WATCHDOG_STALE_SECONDS + 5)          # 주감시 heartbeat 오래됨
        return cm.watchdog(str(self.folder / 'observer-config.json'), max_loops=1)

    def test_watchdog_holds_when_started_epoch_changed(self):
        self.assertEqual(self.watchdog_fire(change=USER_STARTED + 600), 'HELD')
        self.assertEqual(self.control_posts(), [])
        self.assertEqual(self.hold()['reason'], 'WATCHDOG_ADOPTED_START_CHANGED')
        self.assertTrue(self.blocked())

    def test_watchdog_holds_when_execution_unreadable(self):
        self.assertEqual(self.watchdog_fire(read_fails=True), 'HELD')
        self.assertEqual(self.control_posts(), [])
        self.assertEqual(self.hold()['reason'], 'WATCHDOG_ADOPTED_EXECUTION_UNCONFIRMED')

    def test_watchdog_same_execution_still_stops_control(self):
        self.assertEqual(self.watchdog_fire(), 'FIRED')                # 대조군: 같은 실행의 감시 상실은 기존대로 정지
        self.assertEqual(self.stops(), ['POST ' + base.STOP])

    def armed_loop(self, change=None, cap_fail=False, slow=False, broken_state=False):
        self.launch()
        cfg = json.loads((self.folder / 'observer-config.json').read_text())
        ctx = json.loads((self.out / 'armed.json').read_text())['ctx']
        keeper = cm.make_keeper(cfg, self.out)
        keeper.granted_once = True
        if change is not None:
            self.w.t['started_epoch'] = change
        self.w.cap_fail = cap_fail
        base.SLEEP = self.clock.sleep
        if slow:
            original = base.read

            def slow_read(since):
                r = original(since)
                self.clock.sleep(base.STALE_SECONDS + 5)
                return r
            base.read = slow_read
        if broken_state:
            orig = base.record

            def record(path, value):
                if str(path).endswith('state.json'):
                    raise OSError('DISK')                        # 반복 중 예외 → run_armed fallback 경로
                orig(path, value)
            base.record = record
        try:
            cm.run_armed(cfg, ctx, self.out, {}, keeper, max_loops=1)
        except Exception as exc:                                       # noqa: BLE001 — 결과(보류·예외)를 돌려 단언한다
            return exc
        return None

    def test_cap_stale_does_not_mask_changed_start(self):
        exc = self.armed_loop(change=USER_STARTED + 600, cap_fail=True, slow=True)
        self.assertIsInstance(exc, cm.Hold)
        self.assertEqual(self.control_posts(), [])
        self.assertEqual(self.hold()['reason'], 'ADOPTED_START_CHANGED')

    def test_cap_stale_same_execution_still_stops_control(self):
        self.armed_loop(cap_fail=True, slow=True)                      # 대조군: 같은 실행의 감시 공백은 기존대로 정지
        self.assertEqual(self.stops(), ['POST ' + base.STOP])

    def test_fallback_exception_with_changed_start_held(self):
        exc = self.armed_loop(change=USER_STARTED + 600, broken_state=True)
        self.assertIsInstance(exc, OSError)
        self.assertEqual(self.control_posts(), [])
        self.assertEqual(self.hold()['reason'], 'ADOPTED_START_CHANGED_BEFORE_STOP:OBSERVER_FAILURE_OSError')

    def test_fallback_exception_db_unreadable_held(self):
        self.launch()
        cfg = json.loads((self.folder / 'observer-config.json').read_text())
        ctx = json.loads((self.out / 'armed.json').read_text())['ctx']
        keeper = cm.make_keeper(cfg, self.out)
        keeper.granted_once = True

        def fail(since):
            raise RuntimeError('DB_READ_FAILED')
        base.read = fail
        base.SLEEP = self.clock.sleep
        with self.assertRaises(RuntimeError):
            cm.run_armed(cfg, ctx, self.out, {}, keeper, max_loops=1)
        self.assertEqual(self.control_posts(), [])                     # 현재 실행을 확인할 수 없으면 정지하지 않는다
        self.assertTrue(self.hold()['reason'].startswith('ADOPTED_EXECUTION_UNCONFIRMED_BEFORE_STOP:'))

    def test_fallback_exception_same_execution_still_stops_control(self):
        exc = self.armed_loop(broken_state=True)                       # 대조군: 같은 실행의 감시기 예외는 기존 fallback 정지
        self.assertIsInstance(exc, OSError)
        self.assertEqual(self.stops(), ['POST ' + base.STOP])

    def test_execution_problem_unit(self):
        ctx = {'mode': 'adopt', 'adopted_execution': {'kind': 'DYNAMIC', 'id': 94, 'started_epoch': USER_STARTED}}
        same = {'id': 94, 'started_epoch': D(USER_STARTED_TXT)}
        self.assertIsNone(cm.execution_problem(ctx, same))
        self.assertEqual(cm.execution_problem(ctx, dict(same, started_epoch=D('1796183567.594155'))), cm.EXEC_CHANGED)
        self.assertEqual(cm.execution_problem(ctx, dict(same, started_epoch=None)), cm.EXEC_CHANGED)
        self.assertEqual(cm.execution_problem(ctx, dict(same, id=95)), cm.EXEC_CHANGED)
        self.assertEqual(cm.execution_problem(ctx, {'status': 'RUNNING'}), cm.EXEC_UNCONFIRMED)
        self.assertEqual(cm.execution_problem(ctx, None), cm.EXEC_UNCONFIRMED)
        self.assertEqual(cm.execution_problem({'mode': 'adopt'}, same), cm.EXEC_UNCONFIRMED)   # 고정 실행 없음
        self.assertIsNone(cm.execution_problem({'mode': 'takeover', 'adopted_execution': None}, None))   # start/takeover 불변


# ── 6d. adopt-r3: 각 자동 제어 POST(정지·비상 정지) 직전 인수 실행 확인 ─────────────────────────

NEW_START = USER_STARTED + 600          # 사용자가 같은 세션을 새로 시작한 실행(합성)


class AdoptControlGuard(AdoptBase):
    """최초 확인 뒤·정지 확인 대기 중 실행이 바뀌거나 DB 를 읽을 수 없으면 그 POST 0·무임대 보류. 같은 실행은 기존 정지·비상 정지 유지."""

    # 공통 주입
    def restart(self):
        self.w.t.update(status='RUNNING', started_epoch=NEW_START, stopped_epoch=None)

    def after_stop(self, effect):
        """첫 stop 응답 직후(정지 확인 대기 전)에 effect 를 실행한다."""
        orig = base.api

        def api(method, path):
            r = orig(method, path)
            if path.split('?', 1)[0] == base.STOP:
                effect()
            return r
        base.api = api

    def change_after_first_check(self):
        """hold_reason_before_stop(최초 확인)이 '같은 실행'으로 통과한 직후 실행을 바꾼다 — 실제 stop POST 직전 변경."""
        orig = cm.hold_reason_before_stop
        seen = []

        def wrapped(*a, **kw):
            r = orig(*a, **kw)
            seen.append(r)
            if r is None:
                self.restart()
            return r
        self.addCleanup(setattr, cm, 'hold_reason_before_stop', orig)
        cm.hold_reason_before_stop = wrapped
        return seen

    def read_fails_after_stop(self):
        """stop 뒤 정지 확인 대기는 RUNNING 으로 끝나고, 다음 DB 읽기(비상 정지 직전 확인)는 실패한다."""
        orig_wait = base.wait_status
        self.addCleanup(setattr, base, 'wait_status', orig_wait)
        base.wait_status = lambda since, out, seconds: 'RUNNING'
        self.w.stop_effect = False
        self.after_stop(lambda: setattr(self.w, 'read_fail', True))

    def armed(self):
        self.launch()
        cfg = json.loads((self.folder / 'observer-config.json').read_text())
        ctx = json.loads((self.out / 'armed.json').read_text())['ctx']
        keeper = cm.make_keeper(cfg, self.out)
        keeper.granted_once = True
        base.SLEEP = self.clock.sleep
        return cfg, ctx, keeper

    def run_guarded(self, cfg, ctx, keeper):
        try:
            cm.run_armed(cfg, ctx, self.out, {}, keeper, max_loops=1)
        except Exception as exc:                                       # noqa: BLE001
            return exc
        return None

    def cap_stale(self):
        """conclude 경로: 한도 GET 공백 → CAP_READ_STALE(정지 사유)."""
        self.w.cap_fail = True
        original = base.read

        def slow_read(since):
            r = original(since)
            self.clock.sleep(base.STALE_SECONDS + 5)
            return r
        base.read = slow_read

    def broken_state(self):
        """fallback 경로: 반복 중 기록 예외 → run_armed 의 감시기 예외 처리."""
        orig = base.record

        def record(path, value):
            if str(path).endswith('state.json'):
                raise OSError('DISK')
            orig(path, value)
        base.record = record

    def assert_held_no_post(self, reason, posts=()):
        self.assertEqual(self.control_posts(), ['POST ' + p for p in posts])
        self.assertEqual(self.hold()['reason'], reason)
        self.assertEqual(self.hold()['stop_sent_by_this_monitor'], bool(posts))
        txt = self.block_text()
        self.assertIn('HOLD_NO_LEASE:' + reason, txt)
        self.assertNotIn('OBSERVER_FAILURE:', txt)                  # fallback 차단 사유로 바뀌지 않았다
        self.assertNotIn('WATCHDOG_HEARTBEAT_STALE', txt)
        self.assertFalse((self.out / 'watchdog-fired.json').exists())
        self.assertFalse((self.out / 'sent-emergency-stop').exists())

    # ── 주감시(conclude → finish → stop_once) ──
    def test_conclude_change_after_first_check_before_stop_held(self):
        cfg, ctx, keeper = self.armed()
        self.cap_stale()
        seen = self.change_after_first_check()
        exc = self.run_guarded(cfg, ctx, keeper)
        self.assertEqual(seen, [None])                                 # 최초 확인은 같은 실행으로 통과했다
        self.assertIsInstance(exc, cm.Hold)
        self.assert_held_no_post('ADOPTED_START_CHANGED_BEFORE_STOP:CAP_READ_STALE')
        self.assertFalse((self.out / 'sent-stop').exists())

    def test_conclude_restart_during_stop_confirmation_no_emergency(self):
        cfg, ctx, keeper = self.armed()
        self.cap_stale()
        self.after_stop(self.restart)                                  # 실제 wait_status(60초) 동안 새 실행 RUNNING
        exc = self.run_guarded(cfg, ctx, keeper)
        self.assertIsInstance(exc, cm.Hold)
        self.assert_held_no_post('ADOPTED_START_CHANGED_BEFORE_EMERGENCY_STOP:CAP_READ_STALE', posts=[base.STOP])

    def test_conclude_db_unreadable_before_emergency_held(self):
        cfg, ctx, keeper = self.armed()
        self.cap_stale()
        self.read_fails_after_stop()
        exc = self.run_guarded(cfg, ctx, keeper)
        self.assertIsInstance(exc, cm.Hold)
        self.assert_held_no_post('ADOPTED_EXECUTION_UNCONFIRMED_BEFORE_EMERGENCY_STOP:CAP_READ_STALE', posts=[base.STOP])

    def test_conclude_same_execution_stop_and_emergency_control(self):
        cfg, ctx, keeper = self.armed()
        self.cap_stale()
        self.w.stop_effect = False                                     # 같은 실행이 정지 확인 대기 뒤에도 RUNNING
        self.run_guarded(cfg, ctx, keeper)
        self.assertEqual(self.stops(), ['POST ' + base.STOP, 'POST ' + base.EMERGENCY])   # 기존 비상 정지 유지, 재전송 0
        self.assertIsNone(self.hold())

    def test_real_loop_restart_during_confirmation_held_and_lease_not_renewed(self):
        self.launch()
        self.assertTrue(self.lease.granted)
        self.w.foreign['foreign_active'] = 1                           # 확정 외부 활동 → 기존 정책상 정지
        self.after_stop(self.restart)
        self.proceed(400)
        self.assertEqual(self.stops(), ['POST ' + base.STOP])
        self.assertTrue(self.hold()['reason'].startswith('ADOPTED_START_CHANGED_BEFORE_EMERGENCY_STOP:'), self.hold())
        t_stop = [t for t, e in self.events if e.split('?', 1)[0] == 'POST ' + base.STOP][0]
        self.assertEqual([t for t, e in self.events if e == 'LEASE_POST' and t > t_stop], [])   # 보류 뒤 갱신 0
        self.assertFalse((self.out / 'watchdog-fired.json').exists())

    # ── 감시기 예외 fallback(run_armed → pair_monitor.fallback) ──
    def test_fallback_change_after_first_check_before_stop_held(self):
        cfg, ctx, keeper = self.armed()
        self.broken_state()
        seen = self.change_after_first_check()
        exc = self.run_guarded(cfg, ctx, keeper)
        self.assertEqual(seen, [None])
        self.assertIsInstance(exc, OSError)                            # 원래 예외는 그대로 올라가고, 정지 대신 보류
        self.assert_held_no_post('ADOPTED_START_CHANGED_BEFORE_STOP:OBSERVER_FAILURE_OSError')

    def test_fallback_restart_during_stop_confirmation_no_emergency(self):
        cfg, ctx, keeper = self.armed()
        self.broken_state()
        self.after_stop(self.restart)
        exc = self.run_guarded(cfg, ctx, keeper)
        self.assertIsInstance(exc, OSError)
        self.assert_held_no_post('ADOPTED_START_CHANGED_BEFORE_EMERGENCY_STOP:OBSERVER_FAILURE_OSError', posts=[base.STOP])

    def test_fallback_db_unreadable_before_emergency_held(self):
        cfg, ctx, keeper = self.armed()
        self.broken_state()
        self.read_fails_after_stop()
        exc = self.run_guarded(cfg, ctx, keeper)
        self.assertIsInstance(exc, OSError)
        self.assert_held_no_post('ADOPTED_EXECUTION_UNCONFIRMED_BEFORE_EMERGENCY_STOP:OBSERVER_FAILURE_OSError',
                                 posts=[base.STOP])

    def test_fallback_same_execution_stop_and_emergency_control(self):
        cfg, ctx, keeper = self.armed()
        self.broken_state()
        self.w.stop_effect = False
        exc = self.run_guarded(cfg, ctx, keeper)
        self.assertIsInstance(exc, OSError)
        self.assertEqual(self.stops(), ['POST ' + base.STOP, 'POST ' + base.EMERGENCY])
        self.assertIsNone(self.hold())

    # ── 보조 감시(watchdog → stop_once) ──
    def watchdog_fire(self, before=None):
        self.launch()
        self.assertTrue(self.lease.granted)
        base.SLEEP = self.clock.sleep
        if before:
            before()
        self.clock.sleep(base.WATCHDOG_STALE_SECONDS + 5)               # 주감시 heartbeat 오래됨
        return cm.watchdog(str(self.folder / 'observer-config.json'), max_loops=1)

    def test_watchdog_change_after_first_check_before_stop_held(self):
        n = {'reads': 0}

        def on_read():
            n['reads'] += 1
            if n['reads'] == 2:                                        # 1: 보조 감시 최초 확인, 2: 상태 읽기(그 직전 변경)
                self.restart()

        def before():
            self.w.on_read = on_read
        self.assertEqual(self.watchdog_fire(before), 'HELD')
        self.assertEqual(n['reads'], 3)                                # 3: 정지 POST 직전 확인
        self.assert_held_no_post('WATCHDOG_ADOPTED_START_CHANGED_BEFORE_STOP')

    def test_watchdog_restart_during_stop_confirmation_no_emergency(self):
        self.assertEqual(self.watchdog_fire(lambda: self.after_stop(self.restart)), 'HELD')
        self.assert_held_no_post('WATCHDOG_ADOPTED_START_CHANGED_BEFORE_EMERGENCY_STOP', posts=[base.STOP])
        self.assertTrue((self.out / 'watchdog-held.json').exists())

    def test_watchdog_db_unreadable_before_emergency_held(self):
        self.assertEqual(self.watchdog_fire(self.read_fails_after_stop), 'HELD')
        self.assert_held_no_post('WATCHDOG_ADOPTED_EXECUTION_UNCONFIRMED_BEFORE_EMERGENCY_STOP', posts=[base.STOP])

    def test_watchdog_same_execution_stop_and_emergency_control(self):
        self.assertEqual(self.watchdog_fire(lambda: setattr(self.w, 'stop_effect', False)), 'FIRED')
        self.assertEqual(self.stops(), ['POST ' + base.STOP, 'POST ' + base.EMERGENCY])
        self.assertTrue((self.out / 'watchdog-fired.json').exists())
        self.assertIsNone(self.hold())

    # ── 단위: 명시 전달·기본값 불변 ──
    def test_guard_unit_explicit_and_default_unchanged(self):
        out = self.dir / 'u'
        out.mkdir()
        self.w.stop_effect = False
        with self.assertRaises(base.ControlHold) as e:                 # guard 자체 예외도 보류(POST 0)
            base.stop_once('x', out, 'RUNNING', True, guard=lambda: 1 / 0)
        self.assertEqual(str(e.exception), 'GUARD_FAILED_ZeroDivisionError_BEFORE_STOP')
        self.assertEqual(self.stops(), [])
        self.assertIsNone(base.check_guard(None, 'STOP'))
        self.assertIsNone(base.check_guard(lambda: None, 'STOP'))
        base.SLEEP = self.clock.sleep
        self.restart()                                                 # guard 를 넘기지 않으면 r2 동작 그대로(pair_monitor 자체 경로)
        self.assertEqual(base.stop_once('x', out, 'RUNNING', True), 'RUNNING')
        self.assertEqual(self.stops(), ['POST ' + base.STOP, 'POST ' + base.EMERGENCY])
        adopt = {'mode': 'adopt', 'adopted_execution': {'kind': 'DYNAMIC', 'id': 94, 'started_epoch': USER_STARTED}}
        self.assertIsNotNone(cm.execution_guard(adopt))
        self.assertIsNotNone(cm.execution_guard({'mode': 'adopt'}))    # adopt 인데 고정 실행 없음 = 확인 불가 쪽
        self.assertIsNone(cm.execution_guard({'mode': 'takeover'}))    # start/takeover 는 guard 없음(기존 정책)
        self.assertIsNone(cm.execution_guard({'mode': 'start', 'adopted_execution': None}))


# ── 6c. adopt-r2 F3: 임대 GET 형식·정책·대상 ─────────────────────────────────────

class AdoptLeaseView(AdoptBase):
    def view(self):
        return {'enabled': True, 'configValid': True, 'configProblem': None, 'productBootId': ta.BOOT, 'ttlMaxSeconds': 90,
                'holder': 'pair94-cont', 'settleGraceSeconds': 900,
                'targets': [lease_row('LIVE:203'), lease_row('LIVE:215'), lease_row('DYNAMIC:94')]}

    def refused_by_view(self, mutate):
        import lease_api
        orig = lease_api.request

        def req(method, *a, **kw):
            v = orig(method, *a, **kw)
            if method == 'GET':
                mutate(v)
            return v
        lease_api.request = req
        root = self.make_root()
        self.refuse(root, 'ADOPT_PRECONDITION_FAILED')
        c = json.loads((root / 'history.json').read_text())['checks']
        self.assertFalse(c['lease_view_contract'], c)
        self.assertFalse(c['no_valid_lease_held'], c)                  # 형식 실패면 무임대도 증명되지 않는다
        return c

    def test_real_shape_valid_false_remaining_zero_accepted(self):
        self.assertEqual(cr.lease_view_checks(self.view()), (True, True))

    def test_empty_targets_refused(self):
        self.refused_by_view(lambda v: v.update(targets=[]))

    def test_target_94_missing_refused(self):
        self.refused_by_view(lambda v: v.update(targets=[r for r in v['targets'] if r['target'] != 'DYNAMIC:94']))

    def test_duplicate_94_rows_refused(self):
        self.refused_by_view(lambda v: v['targets'].append(lease_row('DYNAMIC:94', valid=True, holder='x', remaining=5000, renew=1)))

    def test_duplicate_identical_rows_refused(self):
        self.refused_by_view(lambda v: v['targets'].append(dict(v['targets'][-1])))

    def test_old_double_remaining_none_refused(self):
        self.refused_by_view(lambda v: v['targets'][-1].update(remainingMillis=None))

    def test_invalid_row_with_remaining_refused(self):
        self.refused_by_view(lambda v: v['targets'][-1].update(remainingMillis=80000))

    def test_valid_as_string_refused(self):
        self.refused_by_view(lambda v: v['targets'][-1].update(valid='false'))

    def test_row_missing_or_extra_key_refused(self):
        self.refused_by_view(lambda v: v['targets'][-1].pop('lastFailureCode'))

    def test_view_extra_key_refused(self):
        self.refused_by_view(lambda v: v.update(extra=1))

    def test_holder_not_policy_refused(self):
        self.refused_by_view(lambda v: v.update(holder='other-holder'))

    def test_ttl_or_grace_not_policy_refused(self):
        self.refused_by_view(lambda v: v.update(settleGraceSeconds=600))
        self.assertEqual(cr.lease_view_checks(dict(self.view(), ttlMaxSeconds=120)), (False, False))
        self.assertEqual(cr.lease_view_checks(dict(self.view(), settleGraceSeconds=None)), (False, False))

    def test_config_problem_present_refused(self):
        self.refused_by_view(lambda v: v.update(configProblem='x'))

    def test_disabled_view_refused(self):
        self.lease.enabled = False                                      # 실제 비활성: targets [], holder/유예 null
        root = self.make_root()
        self.refuse(root, 'ADOPT_PRECONDITION_FAILED')
        c = json.loads((root / 'history.json').read_text())['checks']
        self.assertEqual(sorted(k for k, v in c.items() if not v), ['lease_view_contract', 'no_valid_lease_held', 'product_lease_active'])

    def test_other_member_valid_refused_only_no_valid(self):
        v = self.view()
        v['targets'][0] = lease_row('LIVE:203', valid=True, holder='pair94-cont', remaining=5000, renew=0)
        self.assertEqual(cr.lease_view_checks(v), (True, False))


# ── 7. 제어 프로세스 탐지(가짜 /proc) ───────────────────────────────────────

class ControlProcs(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp = tempfile.TemporaryDirectory()
        self.proc = pathlib.Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def add(self, pid, ppid, cmd):
        d = self.proc / str(pid)
        d.mkdir()
        (d / 'cmdline').write_bytes(cmd.replace(' ', '\0').encode() + b'\0')
        (d / 'stat').write_text('%d (py thon) S %d 1 1 0' % (pid, ppid))

    def test_wrapper_ancestors_excluded_other_monitor_found_observer_ignored(self):
        self.add(1, 0, '/sbin/init')
        self.add(100, 1, "sh -c python3 -I cont_runner.py; echo done")          # 이 러너의 실행 래퍼
        self.add(200, 100, 'python3 -I cont_runner.py')                          # 이 러너
        self.add(300, 1, 'python3 -I -u /home/x/cont_monitor.py /b/observer-config.json')   # 다른 배치 감시기
        self.add(301, 1, 'python3 -I -u /home/x/pair_monitor.py cfg')            # 12-01 형 감시기
        self.add(400, 1, 'python3 -I /home/x/dec-supervised-observe/observe.py')  # 읽기 관측
        (self.proc / 'self').mkdir()
        self.assertEqual(self.saved(200), [300, 301])

    def test_nothing_else_alive(self):
        self.add(1, 0, '/sbin/init')
        self.add(200, 1, 'python3 -I cont_runner.py')
        self.assertEqual(self.saved(200), [])

    def test_proc_unreadable_is_refusal(self):
        with self.assertRaises(RuntimeError):
            self.saved(200, proc=self.proc / 'missing')

    # adopt-r2 F2 ─ 실제 /proc 형식(명령 문자열이 argv 하나) 기준
    def add_raw(self, pid, ppid, argv):
        d = self.proc / str(pid)
        d.mkdir()
        (d / 'cmdline').write_bytes(b'\0'.join(argv) + b'\0')
        (d / 'stat').write_text('%d (py thon) S %d 1 1 0' % (pid, ppid))

    def test_real_monitor_parent_of_runner_is_counted(self):
        self.add(1, 0, '/sbin/init')
        self.add_raw(100, 1, [b'python3', b'-I', b'-u', b'/b/cont_monitor.py', b'/b/observer-config.json'])
        self.add_raw(200, 100, [b'python3', b'-I', b'cont_runner.py'])
        self.assertEqual(self.saved(200), [100])

    def test_real_format_sh_c_wrapper_excluded_control(self):
        self.add(1, 0, '/sbin/init')
        self.add_raw(90, 1, [b'sshd: u@notty'])
        self.add_raw(100, 90, [b'bash', b'-c', b'cd ~/b && python3 -I cont_runner.py; echo rc=$?'])
        self.add_raw(200, 100, [b'python3', b'-I', b'cont_runner.py'])
        self.assertEqual(self.saved(200), [])

    def test_shell_ancestor_that_runs_a_monitor_is_counted(self):
        self.add(1, 0, '/sbin/init')
        self.add_raw(100, 1, [b'/bin/sh', b'-c', b'python3 cont_monitor.py cfg & python3 -I cont_runner.py'])
        self.add_raw(200, 100, [b'python3', b'-I', b'cont_runner.py'])
        self.assertEqual(self.saved(200), [100])

    def test_non_ancestor_shell_wrapper_is_counted(self):
        self.add(1, 0, '/sbin/init')
        self.add_raw(150, 1, [b'sh', b'-c', b'python3 -I cont_runner.py'])   # 다른 배치 러너의 래퍼(내 조상 아님)
        self.add_raw(200, 1, [b'python3', b'-I', b'cont_runner.py'])
        self.assertEqual(self.saved(200), [150])

    def test_vanished_pid_is_normal_absence(self):
        self.add(1, 0, '/sbin/init')
        self.add_raw(200, 1, [b'python3', b'-I', b'cont_runner.py'])
        (self.proc / '777').mkdir()                                      # 목록 뒤 종료: cmdline 없음(FileNotFoundError)
        self.assertEqual(self.saved(200), [])

    def test_cmdline_permission_error_is_refusal(self):
        self.add(1, 0, '/sbin/init')
        self.add_raw(200, 1, [b'python3', b'-I', b'cont_runner.py'])
        self.add_raw(300, 1, [b'python3', b'cont_monitor.py'])
        orig = pathlib.Path.read_bytes
        target = self.proc / '300' / 'cmdline'

        def read_bytes(p):
            if p == target:
                raise PermissionError(13, 'denied')
            return orig(p)
        pathlib.Path.read_bytes = read_bytes
        try:
            with self.assertRaises(RuntimeError) as e:
                self.saved(200)
        finally:
            pathlib.Path.read_bytes = orig
        self.assertEqual(str(e.exception), 'PROC_CMDLINE_UNREADABLE')

    def saved(self, pid, proc=None):
        return REAL_CONTROL_PROCS(pid, proc or self.proc)     # AdoptBase 가 대역으로 바꾸기 전의 실제 함수


REAL_CONTROL_PROCS = cr.control_procs


if __name__ == '__main__':
    unittest.main(verbosity=2)
