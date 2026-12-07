"""연속 운용 후보 대역 시험 — 외부 호출 0(SSH·HTTP·docker·DB 없음). python -I test_cont.py

가짜 세계가 DB 스냅숏·제품 한도 GET·계좌 GET·#95 시작/정지 응답·핀·시계를 대신한다. subprocess/urlopen 은 시험 시작 때
예외로 막아 경로가 새면 시험이 실패한다. 파일 mtime 은 가짜 시계로 맞춘다(heartbeat 판정이 실제 시계에 의존하지 않게).
"""
import copy
import datetime
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest
import urllib.request
from decimal import Decimal as D

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


def _forbidden(*a, **k):
    raise AssertionError('EXTERNAL_CALL_ATTEMPTED')


subprocess.run = _forbidden
subprocess.Popen = _forbidden
urllib.request.urlopen = _forbidden

import pair_ledger as pl  # noqa: E402
import pair_monitor as base  # noqa: E402
import cont_monitor as cm  # noqa: E402
import cont_runner as cr  # noqa: E402
import safe_api  # noqa: E402
import lease_api  # noqa: E402
import lease_keeper  # noqa: E402

FEE = D('0.0025')
PREV_STARTED = 1796088784.369889          # 12-01 10:33:04 KST 시작(pair95-complete server-status started_epoch)
KST = datetime.timezone(datetime.timedelta(hours=9))
NEAR_MIDNIGHT = datetime.datetime(2026, 12, 2, 23, 59, 30, tzinfo=KST).timestamp()   # 12-03 00:00 KST 30초 전
BE_AT = '2026-12-01T08:04:03.280601123Z'   # 합성 나노초 자리(실제 값은 Codex 가 docker 에서 읽어 넣는다)
FE_AT = '2026-12-01T08:04:22.937081456Z'
# 12-02 r2: 배포 값·임대 설정은 실행 설정 필수 키다(합성 값). 임대 API 는 아래 GrantingLease 대역이 부여한다.
BE_IMAGE = 'sha256:1c25538fc21c418a1a9127676ee5dd07dd93449daa56e7146bfc47803d432277'
FE_IMAGE = 'sha256:caadedb6ece7ff54baacb2618df8c1c65e36fe88befed5296f51e5714669499e'
LEASE_BOOT = '11111111-2222-4333-8444-555555555555'
LEASE_KBOOT = 'aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee'
LEASE_CFG = {'holder': 'pair95-cont', 'review_pin': 'f' * 64, 'accepted_product_boot_id': LEASE_BOOT,
             'accepted_kernel_boot_id': LEASE_KBOOT}


class GrantingLease:
    """제품 임대 최소 대역 — 항상 부여. 임대 규칙 자체는 test_lease_keeper·test_admission 이 본다."""

    def __init__(self):
        self.posts = 0

    def request(self, method, path, token, body=None, opener=None, parse_float=None):
        if not lease_api.allowed(method, path, body):
            raise ValueError('PATH_METHOD_OR_BODY_REJECTED')
        if method == 'GET':
            return {'enabled': True, 'configValid': True, 'productBootId': LEASE_BOOT, 'targets': []}
        self.posts += 1
        return {'target': 'DYNAMIC:95', 'firstGrant': self.posts == 1, 'remainingMillis': 90000, 'productBootId': LEASE_BOOT}


def order(oid, side, coin, funds, fee, volume, state='FILLED', pending=False, requested=None, **kw):
    o = {'id': oid, 'side': side, 'coin': coin, 'state': state, 'order_type': 'MARKET', 'price': None,
         'requested': D(requested if requested is not None else ('5500' if side == 'BUY' else volume)), 'reserved': None,
         'funds': None if funds is None else D(funds), 'fee': None if fee is None else D(fee), 'pending': pending,
         'failure_code': None, 'volume': None if volume is None else D(volume), 'cancel_confirmed': False,
         'sell_applied': side == 'SELL' and state == 'FILLED', 'created_at': 'x'}
    o.update(kw)
    return o


# 12-01 실제 종료 요약의 두 주문 금액(pair95-complete README). 합성 세계의 '과거 행'으로만 쓴다.
PAST = [order(1, 'BUY', 'KRW-SOL', '5499.99922500', '2.74999961', '0.05547150'),
        order(2, 'SELL', 'KRW-SOL', '5441.75415000', '2.72087708', '0.05547150')]


class Clock:
    def __init__(self, t):
        self.t = t
        self.drift = 0.0       # WALL 만 더하는 시계 변화(시험용)

    def mono(self):
        return self.t

    def wall(self):
        return self.t + self.drift

    def sleep(self, s):
        self.t += s


class World:
    def __init__(self, clock, mode='start'):
        self.clock = clock
        running = mode == 'takeover'
        self.t = {'id': 95, 'status': 'RUNNING' if running else 'STOPPED', 'contract_ok': True, 'available_krw': D('10000'),
                  'started_epoch': PREV_STARTED, 'stopped_epoch': None if running else PREV_STARTED + 21700,
                  'scan_state': None, 'current_coin': None, 'decision_count': 25, 'decisions': [], 'orders': copy.deepcopy(PAST),
                  'positions': [{'id': 4330, 'coin': 'KRW-SOL', 'status': 'CLOSED', 'exit_reason': 'FORCED_STOP', 'size': D('0.05547150')}],
                  'open_positions': 0, 'active_orders': 0, 'fill_pending': 0, 'sell_unapplied': 0, 'cleanup_pending': 0}
        self.l = {'id': 203, 'status': 'RUNNING', 'session_type': 'REAL', 'available_krw': D('20200'), 'orders': [],
                  'open_positions': [], 'active_orders': 0, 'fill_pending': 0, 'sell_unapplied': 0, 'cleanup_pending': 0}
        self.foreign = {'foreign_buys': 0, 'foreign_active': 0, 'foreign_open_positions': 0, 'foreign_cleanup': 0}
        self.krw = {'balance': D('55779.55677264'), 'locked': D(0)}
        self.coins = {'APENFT': D('1.5')}
        self.calls = []
        self.cap_fail = self.read_fail = self.start_raises = False
        self.start_effect = self.stop_effect = True
        self.control_reject = {}     # adopt-r4: {STOP|EMERGENCY: 예외 생성 함수} — 서버 거절·응답 불명 대역
        self.cap_override = None
        self.on_read = None
        self.next_oid = 100

    def snap(self):
        running = [{'kind': 'DYNAMIC', 'id': 95, 'status': 'RUNNING'}] if self.t['status'] == 'RUNNING' else []
        if self.l['status'] in ('RUNNING', 'PAUSED'):
            running.append({'kind': 'LIVE', 'id': 203, 'status': self.l['status']})
        s = {'target': copy.deepcopy(self.t), 'live203': copy.deepcopy(self.l), 'real_running': running, 'db_now': self.clock.wall()}
        s.update(self.foreign)
        return s

    def read(self, since):
        if self.on_read:
            self.on_read()
        if self.read_fail:
            raise RuntimeError('READ_FAILED')
        return self.snap()

    def cap_view(self):
        if self.cap_override is not None:
            return copy.deepcopy(self.cap_override)
        bound = pl.PRIOR + D('5502.75')    # 12-01 이전 확정분을 단순화(형식 시험용, 실제 값 아님)
        for o in self.t['orders'] + self.l['orders']:
            if o['side'] == 'BUY' and o['id'] >= 100:
                b, c, z = pl.row_bound(o, FEE)
                bound += b
        return {'enabled': True, 'configProblem': None, 'blockingProblem': None, 'nonMembers': 'REJECT', 'capKrw': D('50000'),
                'priorKrw': pl.PRIOR, 'feeRate': FEE, 'epoch': '2026-10-30T04:16:58Z',
                'members': [{'kind': 'LIVE', 'id': 203, 'memberValid': True, 'problems': []},
                            {'kind': 'LIVE', 'id': 215, 'memberValid': True, 'problems': []},
                            {'kind': 'DYNAMIC', 'id': 94, 'memberValid': True, 'problems': []}, {'kind': 'DYNAMIC', 'id': 95, 'memberValid': True, 'problems': []}],
                'rowProblem': None, 'usage': {'includesPriorKrw': True, 'boundKrw': bound, 'unconfirmedRows': 0,
                                              'remainingBoundKrw': D('50000') - bound, 'exceeded': bound > D('50000')}}

    def api(self, method, path):
        self.calls.append((method, path))
        if not safe_api.allowed(method, path):
            raise ValueError('PATH_OR_METHOD_REJECTED')
        if path == base.CAP_GET:
            if self.cap_fail:
                raise ValueError('HTTP_NON_SUCCESS')
            return self.cap_view()
        if path.startswith('/api/v1/settings/upbit/order-chance'):
            return {'market': {'id': 'KRW-BTC', 'state': 'active', 'bid_types': ['price'], 'ask_types': ['market'],
                               'bid': {'min_total': D('5000')}, 'ask': {'min_total': D('5000')}},
                    'bid_account': {'currency': 'KRW', 'balance': self.krw['balance'], 'locked': self.krw['locked']},
                    'ask_account': {'currency': 'BTC', 'balance': D(0), 'locked': D(0)}, 'bid_fee': D('0.0005')}
        if path == '/api/v1/account/summary':
            hs = [{'currency': 'KRW', 'balance': self.krw['balance'], 'locked': self.krw['locked']}]
            hs += [{'currency': c, 'balance': q, 'locked': D(0)} for c, q in sorted(self.coins.items())]
            return {'apiKeyConfigured': True, 'holdings': hs}
        bare = path.split('?', 1)[0]     # adopt-r4 대역: 기대값 쿼리는 safe_api.allowed 가 위에서 이미 검사했다
        if bare in (base.STOP, base.EMERGENCY) and self.control_reject.get(bare) is not None:
            raise self.control_reject[bare]()      # 서버 거절·응답 불명 대역(변경 0)
        if path == base.START:
            if self.start_raises:
                raise TimeoutError('timed out')
            if self.start_effect:
                self.t['status'], self.t['started_epoch'] = 'RUNNING', self.clock.wall()
                self.t['decision_count'] = 0
            return {'id': 95, 'status': self.t['status']}
        if bare in (base.STOP, base.EMERGENCY):
            if self.stop_effect:
                self.t['status'], self.t['stopped_epoch'] = 'STOPPED', self.clock.wall()
                self.liquidate()
            return {'id': 95, 'status': self.t['status']}
        raise AssertionError('unexpected path ' + path)

    def dyn_buy(self, coin='KRW-XRP', funds='5499.00000000', fee='2.74950000', vol='1.25000000'):
        oid = self.next_oid
        self.next_oid += 1
        self.t['orders'].append(order(oid, 'BUY', coin, funds, fee, vol))
        self.krw['balance'] -= D(funds) + D(fee)
        a = coin.split('-')[1]
        self.coins[a] = self.coins.get(a, D(0)) + D(vol)
        self.t['positions'].append({'id': 5000 + oid, 'coin': coin, 'status': 'OPEN', 'exit_reason': None, 'size': D(vol)})
        self.t['open_positions'] = 1

    def liquidate(self):
        for p in self.t['positions']:
            if p['status'] == 'OPEN':
                b = [o for o in self.t['orders'] if o['side'] == 'BUY' and o['coin'] == p['coin']][-1]
                funds = (b['funds'] * D('0.99')).quantize(D('0.00000001'))
                fee = (funds * D('0.0005')).quantize(D('0.00000001'))
                oid = self.next_oid
                self.next_oid += 1
                self.t['orders'].append(order(oid, 'SELL', p['coin'], funds, fee, str(p['size'])))
                self.krw['balance'] += funds - fee
                a = p['coin'].split('-')[1]
                self.coins[a] -= p['size']
                if self.coins[a] == 0:
                    del self.coins[a]
                p['status'], p['exit_reason'] = 'CLOSED', 'FORCED_STOP'
        self.t['open_positions'] = 0

    def decide_now(self):
        self.t['decision_count'] = (self.t['decision_count'] or 0) + 1
        self.t['decisions'] = [{'created_at': datetime.datetime.fromtimestamp(self.clock.wall(), datetime.timezone.utc).isoformat(),
                                'coin_pair': 'KRW-XRP', 'signal': 'HOLD'}]


class Base(unittest.TestCase):
    mode = 'start'

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = pathlib.Path(self.tmp.name)
        self.clock = Clock(NEAR_MIDNIGHT - 3600)
        self.w = World(self.clock, self.mode)
        self.saved = {k: getattr(base, k) for k in ('read', 'api', 'read_cap', 'SLEEP', 'MONO', 'WALL', 'run_gate', 'sql_query', 'record')}
        self.saved_cm = {k: getattr(cm, k) for k in ('read_pins',)}
        self.saved_lease = (lease_api.request, lease_keeper.read_kernel_boot_id, base.token)
        self.lease = GrantingLease()
        lease_api.request = self.lease.request
        lease_keeper.read_kernel_boot_id = lambda: LEASE_KBOOT
        base.token = lambda: 'tok'
        orig_record = base.record
        clock = self.clock

        def record(path, value):
            orig_record(path, value)
            os.utime(path, (clock.wall(), clock.wall()))
        base.record = record
        base.read = self.w.read
        base.api = self.w.api
        base.read_cap = lambda: self.w.api('GET', base.CAP_GET)
        base.SLEEP, base.MONO, base.WALL = self.clock.sleep, self.clock.mono, self.clock.wall
        base.run_gate = lambda out: (True, 'PASS')
        base.sql_query = lambda sql, sid=None, tabular=False: b'{"total":3}'
        self.cfg_obj = {'kind': 'DYNAMIC', 'sid': 95, 'mode': self.mode, 'interval_budget': '11027.50', 'live203_reserve': '20050',
                        'no_decision_grace_seconds': 4200, 'baseline_started_epoch': PREV_STARTED if self.mode == 'start' else None,
                        'backend_started_at': BE_AT, 'frontend_started_at': FE_AT, 'output': str(self.dir / 'observer-output'),
                        'block_dir': str(self.dir / 'blocks'), 'allow_emergency_escalation': True,
                        'backend_image': BE_IMAGE, 'frontend_image': FE_IMAGE, 'lease': dict(LEASE_CFG),
                        'adopt_expected_started_at': None}
        (self.dir / 'blocks').mkdir()
        self.pins = cm.expected_pins(self.cfg_obj)
        cm.read_pins = lambda: copy.deepcopy(self.pins)
        self.out = self.dir / 'observer-output'
        self.cfg_path = self.dir / 'observer-config.json'
        self.cfg_path.write_text(json.dumps(self.cfg_obj))
        self.watchdog_alive = True
        self.w.on_read = self.watchdog_tick

    def tearDown(self):
        for k, v in self.saved.items():
            setattr(base, k, v)
        for k, v in self.saved_cm.items():
            setattr(cm, k, v)
        lease_api.request, lease_keeper.read_kernel_boot_id, base.token = self.saved_lease
        self.tmp.cleanup()

    def watchdog_tick(self):
        """보조 감시가 살아 있는 것처럼 heartbeat 를 쓴다(실제 보조 감시 루프는 별도 시험)."""
        if self.watchdog_alive and self.out.exists():
            base.record(pathlib.Path(str(self.out) + '.watchdog-ready.json'), {'pid': 1})
            base.record(self.out / 'watchdog-heartbeat.json', {'at': self.clock.wall()})

    def arm(self):
        cfg, budget, reserve = cm.load_config(self.cfg_path)
        self.out.mkdir(exist_ok=True)
        return cfg, cm.arm(cfg, budget, reserve, self.out)

    def run_loop(self, loops, cfg=None, ctxview=None):
        if ctxview is None:
            cfg, ctxview = self.arm()
        if self.mode == 'start' and base.START not in self.posts() and not (self.out / 'cancel-start.flag').exists():
            self.clock.sleep(2)
            self.w.api('POST', base.START)
        ctx, view = ctxview
        return cm.loop(cfg, ctx, self.out, view, max_loops=loops)

    def posts(self):
        return [p for m, p in self.w.calls if m == 'POST']

    def blocked(self):
        return sorted(x.name for x in (self.dir / 'blocks').glob('BLOCKED-*'))

    def final(self):
        return json.loads((self.out / 'final.json').read_text())


# ── 1. 날짜·파일 전환 중 OPEN 보유 유지 ───────────────────────────────

class Rotation(Base):
    def test_start_mode_holding_across_kst_midnight_not_liquidated(self):
        cfg, cv = self.arm()
        self.clock.t = NEAR_MIDNIGHT - 60          # 23:57 KST 에 시작
        self.w.api('POST', base.START)
        self.w.decide_now()
        self.w.dyn_buy()
        ctx, view = cv
        ctx['armed_wall'] = self.clock.wall()
        r = cm.loop(cfg, ctx, self.out, view, max_loops=60)   # 5초×60 = 5분, 자정을 넘긴다
        self.assertEqual(r, 'LOOP_LIMIT')
        self.assertEqual(self.posts(), [base.START])           # 정지 0
        self.assertEqual(self.w.t['status'], 'RUNNING')
        self.assertEqual(self.w.t['open_positions'], 1)
        s = json.loads((self.out / 'segments' / '20261202' / 'summary.json').read_text())
        self.assertFalse(s['session_controlled'])
        self.assertEqual(s['reconcile']['cash'], 'MATCH')      # 매수 1건 반영 현금 변화와 계좌 일치
        self.assertTrue((self.out / 'segments' / '20261203' / 'samples.jsonl').is_file())
        self.assertFalse((self.out / 'final.json').exists())
        self.assertEqual(self.blocked(), [])

    def test_rotation_deferred_when_not_quiescent_is_recorded_not_stopped(self):
        cfg, cv = self.arm()
        self.clock.t = NEAR_MIDNIGHT - 30
        self.w.api('POST', base.START)
        self.w.decide_now()
        ctx, view = cv
        self.w.l['active_orders'] = 1                          # #203 주문 진행 중 — 대조 보류
        r = cm.loop(cfg, ctx, self.out, view, max_loops=20)
        self.assertEqual(r, 'LOOP_LIMIT')
        s = json.loads((self.out / 'segments' / '20261202' / 'summary.json').read_text())
        self.assertEqual(s['reconcile']['cash'], 'DEFERRED')
        self.assertEqual(self.posts(), [base.START])

    def test_deferred_rotation_rechecked_later_without_gap(self):
        cfg, cv = self.arm()
        self.clock.t = NEAR_MIDNIGHT - 30
        self.w.api('POST', base.START)
        self.w.decide_now()
        ctx, view = cv
        self.w.l['active_orders'] = 1                          # 자정에 #203 주문 진행 중
        self.assertEqual(cm.loop(cfg, ctx, self.out, view, max_loops=10), 'LOOP_LIMIT')
        self.w.l['active_orders'] = 0                          # 이후 #203 정리 완료
        self.assertEqual(cm.loop(cfg, ctx, self.out, view, max_loops=1), 'LOOP_LIMIT')   # 새 loop 는 전날 보류를 모른다 —
        # 같은 loop 안 재시도를 보려면 한 번에 돌린다
        self.w.l['active_orders'] = 1
        n = {'i': 0}

        def on_read():
            self.watchdog_tick()
            n['i'] += 1
            if n['i'] > 40:
                self.w.l['active_orders'] = 0
        self.w.on_read = on_read
        self.clock.t = NEAR_MIDNIGHT + 86400 - 30              # 다음 자정
        ctx['armed_wall'] = self.clock.wall()
        self.assertEqual(cm.loop(cfg, ctx, self.out, view, max_loops=60), 'LOOP_LIMIT')
        s = json.loads((self.out / 'segments' / '20261203' / 'summary.json').read_text())
        self.assertEqual(s['reconcile']['cash'], 'MATCH')
        self.assertGreater(s['reconcile_attempts'], 1)
        self.assertEqual(self.posts(), [base.START])
        self.assertFalse((self.out / 'final.json').exists())

    def test_external_cash_change_at_rotation_is_mismatch_stop(self):
        cfg, cv = self.arm()
        self.clock.t = NEAR_MIDNIGHT - 30
        self.w.api('POST', base.START)
        self.w.decide_now()
        self.w.krw['balance'] -= D('1000')                     # 장부에 없는 계좌 현금 변화
        ctx, view = cv
        r = cm.loop(cfg, ctx, self.out, view, max_loops=20)
        self.assertEqual(self.final()['reason'], 'RECONCILE_MISMATCH')
        self.assertEqual(self.posts(), [base.START, base.STOP])
        self.assertEqual(r, 'REVIEW_REQUIRED')
        self.assertTrue(self.blocked())


class TakeoverRotation(Base):
    mode = 'takeover'

    def test_takeover_running_with_open_holding_sends_nothing_and_rotates(self):
        self.w.dyn_buy()
        self.w.decide_now()
        cfg, (ctx, view) = self.arm()
        self.clock.t = NEAR_MIDNIGHT - 30
        self.w.decide_now()
        r = cm.loop(cfg, ctx, self.out, view, max_loops=20)
        self.assertEqual(r, 'LOOP_LIMIT')
        self.assertEqual(self.posts(), [])                     # start·stop 모두 0
        self.assertEqual(self.w.t['open_positions'], 1)
        s = json.loads((self.out / 'segments' / '20261202' / 'summary.json').read_text())
        self.assertEqual(s['reconcile']['cash'], 'MATCH')

    def test_takeover_refused_on_unresolved_intent_holds_without_stop_and_blocks(self):
        # 12-02 r2 정책 변경(review-lease-integration §2): 인수 실패는 정지(보유 청산) 대신 무임대 보류·차단·미완료.
        self.w.t['orders'].append(order(150, 'BUY', 'KRW-XRP', None, None, None, state='SUBMITTED'))
        self.w.t['active_orders'] = 1
        with self.assertRaises(RuntimeError):
            cm.main(str(self.cfg_path))
        self.assertEqual(self.posts(), [])
        self.assertEqual(self.lease.posts, 0)
        self.assertTrue(any('TAKEOVER_REFUSED' in (self.dir / 'blocks' / b).read_text() for b in self.blocked()))
        self.assertEqual(json.loads((self.out / 'error.json').read_text())['status'], 'TAKEOVER_REFUSED_HOLD_NO_LEASE')

    def test_takeover_pin_mismatch_no_control(self):
        self.pins['backend']['started_at'] = '2026-12-03T00:00:00.000000000Z'     # 재부팅 뒤 기동 시각이 바뀜
        with self.assertRaises(RuntimeError):
            cm.main(str(self.cfg_path))
        self.assertEqual(self.posts(), [])
        self.assertEqual(self.blocked(), [])


# ── 2. 명시 중단과 감시 소실 ───────────────────────────────────────────

class StopAndLoss(Base):
    def test_operator_cancel_stops_once_with_liquidation_effect(self):
        cfg, cv = self.arm()
        self.w.api('POST', base.START)
        self.w.decide_now()
        self.w.dyn_buy()
        (self.dir / 'CANCEL').write_text('x')
        r = self.run_loop(10, cfg, cv)
        f = self.final()
        self.assertEqual(f['reason'], 'OPERATOR_CANCEL')
        self.assertEqual(r, 'COMPLETE')
        self.assertEqual(self.posts(), [base.START, base.STOP])
        self.assertEqual(f['exit_classes']['forced'], 2)        # 12-01 과거 1 + 이번 명시 중단 청산 1 (자연 청산으로 세지 않음)
        self.assertEqual(self.blocked(), [])

    def test_watchdog_lost_stops_and_blocks(self):
        cfg, cv = self.arm()
        self.w.api('POST', base.START)
        self.w.decide_now()
        self.watchdog_tick()
        self.watchdog_alive = False                             # 보조 감시가 죽음
        self.run_loop(40, cfg, cv)
        self.assertEqual(self.final()['reason'], 'WATCHDOG_LOST')
        self.assertEqual(self.final()['status'], 'REVIEW_REQUIRED')
        self.assertEqual(self.posts(), [base.START, base.STOP])
        self.assertTrue(self.blocked())

    def test_monitor_heartbeat_stale_watchdog_stops_once_never_resends(self):
        cfg, cv = self.arm()
        self.w.api('POST', base.START)
        base.beat(self.out)
        # adopt-r1 시험기 정정: monitor-r2 부터 보조 감시는 최초 임대 부여 표지가 있을 때만 정지한다(부여 전은 보류).
        # 이 시험은 '부여 뒤 감시기 정지 → 보조 감시 정지 1회'를 보므로 부여 표지를 둔다.
        base.record(self.out / lease_keeper.GRANTED_FILE, {'at': self.clock.wall()})
        self.clock.sleep(base.WATCHDOG_STALE_SECONDS + 5)       # 감시기 heartbeat 멈춤
        self.assertEqual(cm.watchdog(str(self.cfg_path), max_loops=3), 'FIRED')
        self.assertEqual(self.posts(), [base.START, base.STOP])
        self.assertTrue((self.out / 'watchdog-fired.json').exists())
        self.assertTrue(self.blocked())
        self.w.t['status'] = 'RUNNING'                          # 가정: 상태가 다시 RUNNING 으로 읽혀도
        (self.out / 'watchdog-fired.json').unlink()
        cm.watchdog(str(self.cfg_path), max_loops=3)
        self.assertEqual(self.posts().count(base.STOP), 1)      # sent-stop 표지 — 재전송 0
        self.assertEqual(self.posts().count(base.EMERGENCY), 1)  # 확인 실패 시 비상 1회만(그 뒤도 재전송 0)

    def test_watchdog_has_no_deadline_and_ends_on_final(self):
        cfg, cv = self.arm()
        self.w.api('POST', base.START)
        for _ in range(5):
            base.beat(self.out)
            self.assertEqual(cm.watchdog(str(self.cfg_path), max_loops=1), 'LOOP_LIMIT')
            self.clock.sleep(3600 * 30)                         # 30시간씩 — 자체 기한으로 정지하지 않는다
            base.beat(self.out)
        self.assertEqual(self.posts(), [base.START])
        base.record(self.out / 'final.json', {'status': 'COMPLETE'})
        self.assertEqual(cm.watchdog(str(self.cfg_path), max_loops=1), 'OBSERVER_DONE')

    def test_external_stop_detected_no_post(self):
        cfg, cv = self.arm()
        self.w.api('POST', base.START)
        self.w.decide_now()
        self.w.t['status'] = 'STOPPED'
        self.run_loop(5, cfg, cv)
        self.assertEqual(self.final()['reason'], 'STOPPED_EXTERNALLY')
        self.assertEqual(self.posts(), [base.START])


# ── 3. 시계 ──────────────────────────────────────────────────────────

class Clocks(Base):
    def test_slow_cumulative_drift_does_not_stop(self):
        cfg, cv = self.arm()
        self.w.api('POST', base.START)
        self.w.decide_now()
        orig = self.clock.sleep

        def sleep(s):
            orig(s)
            self.clock.drift += 0.5                            # 반복마다 0.5초 — 누적 5초 이상
        base.SLEEP = sleep
        self.assertEqual(self.run_loop(12, cfg, cv), 'LOOP_LIMIT')
        self.assertEqual(self.posts(), [base.START])

    def test_single_step_jump_is_clock_moved(self):
        cfg, cv = self.arm()
        self.w.api('POST', base.START)
        self.w.decide_now()
        n = {'i': 0}
        orig = self.clock.sleep

        def sleep(s):
            orig(s)
            n['i'] += 1
            if n['i'] == 3:
                self.clock.drift += 10
        base.SLEEP = sleep
        self.run_loop(10, cfg, cv)
        self.assertEqual(self.final()['reason'], 'CLOCK_MOVED')

    def test_no_recent_decision_is_alert_only(self):
        cfg, cv = self.arm()
        self.w.api('POST', base.START)
        self.w.decide_now()
        self.clock.sleep(4300)                                  # 마지막 판단 뒤 유예 초과
        self.w.t['decision_count'] = 1
        ctx, view = cv
        self.assertEqual(cm.loop(cfg, ctx, self.out, view, max_loops=3), 'LOOP_LIMIT')
        alerts = list((self.out / 'segments').glob('*/alerts.jsonl'))
        self.assertTrue(alerts and 'NO_RECENT_DECISION' in alerts[0].read_text())
        self.assertEqual(self.posts(), [base.START])


# ── 4. 불명 시작 응답 ─────────────────────────────────────────────────

class UnknownStart(Base):
    def test_unknown_start_but_actually_running_stops_once(self):
        cfg, cv = self.arm()
        self.w.api('POST', base.START)               # 실제 반영됨, 응답은 불명으로 가정
        (self.out / 'cancel-start.flag').write_text('')
        self.run_loop(3, cfg, cv)
        self.assertEqual(self.final()['reason'], 'START_NOT_CONFIRMED')
        self.assertEqual(self.posts(), [base.START, base.STOP])

    def test_unknown_start_not_applied_closes_not_started_without_stop(self):
        cfg, cv = self.arm()
        self.w.start_effect = False
        self.w.api('POST', base.START)
        (self.out / 'cancel-start.flag').write_text('')
        self.run_loop(3, cfg, cv)
        self.assertEqual(self.final()['status'], 'NOT_STARTED')
        self.assertEqual(self.posts(), [base.START])


# ── 5. 핀 변경 ────────────────────────────────────────────────────────

class Pins(Base):
    def test_pin_change_while_running_holds_without_stop_and_blocks(self):
        # 12-02 r2 정책 변경: 기동·핀 변경은 정지(보유 청산) 대신 무임대 보류·차단·사람 확인.
        cfg, cv = self.arm()
        self.w.api('POST', base.START)
        self.w.decide_now()
        self.w.dyn_buy()
        self.pins['backend']['restarts'] = 1
        with self.assertRaises(cm.Hold):
            self.run_loop(5, cfg, cv)
        self.assertEqual(self.posts(), [base.START])
        self.assertFalse((self.out / 'final.json').exists())
        self.assertEqual(json.loads((self.out / 'hold.json').read_text())['reason'], 'PIN_CHANGED')
        self.assertTrue(self.blocked())

    def test_pin_read_failure_is_not_ok(self):
        def boom():
            raise RuntimeError('PIN_READ_FAILED')
        cm.read_pins = boom
        self.assertFalse(cm.pins_ok(self.cfg_obj))

    def test_start_pin_mismatch_before_arm_no_control(self):
        self.pins['git'] = '0' * 40
        with self.assertRaises(RuntimeError):
            cm.main(str(self.cfg_path))
        self.assertEqual(self.posts(), [])
        self.assertEqual(self.blocked(), [])

    def test_started_at_and_images_must_be_deploy_record_format(self):
        # 12-02 r2: 배포 값은 소스 상수(접두) 대신 배포 인수 기록에서 옮긴 실행 설정 — 형식만 보고 일치는 pins_ok 가 본다.
        for bad in (dict(self.cfg_obj, backend_started_at='2026-12-01T08:04:03.280601Z'),
                    dict(self.cfg_obj, frontend_started_at=None),
                    dict(self.cfg_obj, backend_image='sha256:' + 'F' * 64), dict(self.cfg_obj, frontend_image='caadedb6')):
            self.cfg_path.write_text(json.dumps(bad))
            with self.assertRaises(RuntimeError):
                cm.load_config(self.cfg_path)


# ── 6. 한도·정산 불명 ─────────────────────────────────────────────────

class CapSettlement(Base):
    def test_cap_get_stale_stops(self):
        cfg, cv = self.arm()
        self.w.api('POST', base.START)
        self.w.decide_now()
        self.w.cap_fail = True
        self.run_loop(20, cfg, cv)
        self.assertEqual(self.final()['reason'], 'CAP_READ_STALE')

    def test_cap_members_changed_stops(self):
        cfg, cv = self.arm()
        self.w.api('POST', base.START)
        self.w.decide_now()
        v = self.w.cap_view()
        v['members'] = v['members'][:2]
        self.w.cap_override = v
        self.run_loop(3, cfg, cv)
        self.assertEqual(self.final()['reason'], 'CAP_MEMBERS_CHANGED')

    def test_settlement_pending_beyond_grace_stops_and_blocks(self):
        cfg, cv = self.arm()
        self.w.api('POST', base.START)
        self.w.decide_now()
        self.w.dyn_buy()
        self.w.t['fill_pending'] = 1
        self.w.t['orders'][-1]['pending'] = True
        self.w.stop_effect = True
        orig = self.w.liquidate

        def liq():
            self.w.t['fill_pending'] = 0
            self.w.t['orders'][-1]['pending'] = False
            orig()
        self.w.liquidate = liq
        self.run_loop(200, cfg, cv)
        self.assertEqual(self.final()['reason'], 'SETTLEMENT_UNRESOLVED')
        self.assertTrue(self.blocked())

    def test_settlement_pending_within_grace_continues(self):
        cfg, cv = self.arm()
        self.w.api('POST', base.START)
        self.w.decide_now()
        self.w.t['fill_pending'] = 1
        self.assertEqual(self.run_loop(100, cfg, cv), 'LOOP_LIMIT')    # 500초 < 900초
        self.assertEqual(self.posts(), [base.START])

    def test_live203_reserve_and_interval_budget_kept(self):
        cfg, (ctx, view) = self.arm()
        self.assertEqual(ctx['existing_bound'] + D('11027.50'), ctx['session_budget'])
        self.w.api('POST', base.START)
        self.w.decide_now()
        self.w.dyn_buy()
        self.w.liquidate()
        self.w.t['positions'][-1]['status'] = 'CLOSED'
        self.w.dyn_buy()           # 이번 구간 2번째 매수 — 다음 1건은 구간 예산을 넘는다
        self.run_loop(3, cfg, (ctx, view))
        self.assertIn(self.final()['reason'], ('SESSION_BUDGET_EXHAUSTED', 'LIVE203_RESERVE_PROTECTED'))


# ── 7. 러너: 중복 실행·잠금·인수 조건 ─────────────────────────────────

class Runner(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = pathlib.Path(self.tmp.name)
        self.blocks = self.d / 'blocks'
        self.alive = set()
        self.saved = cr.pid_alive
        cr.pid_alive = lambda pid, marker: str(pid) in self.alive

    def tearDown(self):
        cr.pid_alive = self.saved
        self.tmp.cleanup()

    def cfg(self, mode='start', pred='pair95-20261201-r1', name='pair95-cont-20261202-r1'):
        return {'batch_name': name, 'mode': mode, 'predecessor': pred, 'interval_budget': '11027.50', 'live203_reserve': '20050',
                'no_decision_grace_seconds': 4200, 'backend_started_at': BE_AT, 'frontend_started_at': FE_AT,
                'allow_emergency_escalation': True, 'backend_image': BE_IMAGE, 'frontend_image': FE_IMAGE, 'lease': dict(LEASE_CFG)}

    def test_start_lock_single(self):
        cr.acquire(self.cfg(), self.d / 'a', self.blocks)
        with self.assertRaises(RuntimeError) as e:
            cr.acquire(self.cfg(name='pair95-cont-20261202-r2'), self.d / 'b', self.blocks)
        self.assertEqual(str(e.exception), 'ANOTHER_PAIR94_BATCH_HOLDS_LOCK')

    def test_blocked_marker_refuses(self):
        self.blocks.mkdir()
        (self.blocks / 'BLOCKED-X.json').write_text('{}')
        with self.assertRaises(RuntimeError):
            cr.acquire(self.cfg(), self.d / 'a', self.blocks)

    def test_takeover_requires_dead_holder_and_only_once(self):
        root1 = self.d / 'pair95-cont-20261202-r1'
        cr.acquire(self.cfg(), root1, self.blocks)
        holder = json.loads((self.blocks / 'RUN-LOCK').read_text())
        self.alive.add(str(holder['pid']))
        tk = self.cfg('takeover', 'pair95-cont-20261202-r1', 'pair95-cont-20261202-r2')
        with self.assertRaises(RuntimeError) as e:
            cr.acquire(tk, self.d / 'pair95-cont-20261202-r2', self.blocks)
        self.assertEqual(str(e.exception), 'LOCK_HOLDER_ALIVE')
        self.alive.clear()
        cr.acquire(tk, self.d / 'pair95-cont-20261202-r2', self.blocks)
        self.assertIn('r2', json.loads((self.blocks / 'RUN-LOCK').read_text())['batch'])
        tk3 = self.cfg('takeover', 'pair95-cont-20261202-r1', 'pair95-cont-20261202-r3')
        with self.assertRaises(RuntimeError) as e:
            cr.acquire(tk3, self.d / 'pair95-cont-20261202-r3', self.blocks)
        self.assertEqual(str(e.exception), 'LOCK_NOT_HELD_BY_PREDECESSOR')   # 잠금이 이미 r2 로 넘어감
        (self.blocks / 'RUN-LOCK').write_text(json.dumps({'batch': str(self.d / 'pair95-cont-20261202-r1'), 'pid': 1}))
        with self.assertRaises(RuntimeError) as e:
            cr.acquire(tk3, self.d / 'pair95-cont-20261202-r3', self.blocks)
        self.assertEqual(str(e.exception), 'PREDECESSOR_ALREADY_TAKEN_OVER')

    def _pred(self, name='pair95-cont-20261202-r1', **files):
        p = self.d / name
        out = p / '01-DYNAMIC-95' / 'observer-output'
        out.mkdir(parents=True)
        (p / 'pid.txt').write_text('111\n')
        (p / '01-DYNAMIC-95' / 'phase.json').write_text(json.dumps({'observer_pid': 222, 'watchdog_pid': 333}))
        (out / 'armed.json').write_text('{}')
        for n in files:
            (out / n.replace('_', '-')).write_text('x')
        return p

    def test_takeover_history_ok_when_all_dead_no_markers(self):
        ok, v = cr.check_takeover_history(self._pred())
        self.assertTrue(ok, v)

    def test_takeover_history_refuses_alive_or_markers_or_final(self):
        p = self._pred()
        self.alive.add('222')
        self.assertFalse(cr.check_takeover_history(p)[0])
        self.alive.clear()
        for i, marker in enumerate(('sent-stop', 'cancel-start.flag', 'final.json', 'watchdog-fired.json')):
            p2 = self._pred('pair95-cont-20261202-r%d' % (i + 2))
            (p2 / '01-DYNAMIC-95' / 'observer-output' / marker).write_text('x')
            self.assertFalse(cr.check_takeover_history(p2)[0], marker)

    def test_takeover_history_refuses_missing_pid_record(self):
        p = self._pred()
        (p / 'pid.txt').unlink()
        self.assertFalse(cr.check_takeover_history(p)[0])

    def test_run_config_validation(self):
        cr.validate_run_config(self.cfg())
        with self.assertRaises(RuntimeError):
            cr.validate_run_config(self.cfg('takeover', 'pair95-cont-20261202-r1', 'pair95-cont-20261202-r2'))
        for bad in (dict(self.cfg(), interval_budget='FILL'), dict(self.cfg(), extra=1),
                    self.cfg('takeover', 'pair95-20261201-r1'), self.cfg(name='pair95-20261201-r1'),
                    dict(self.cfg(), frontend_started_at='2026-12-01T08:04:22.000000Z')):
            with self.assertRaises(RuntimeError):
                cr.validate_run_config(bad)

    def test_safe_api_scope_unchanged(self):
        self.assertFalse(safe_api.allowed('POST', '/api/v1/trading/sessions/203/stop'))
        self.assertFalse(safe_api.allowed('POST', '/api/v1/dynamic-sessions/94/stop'))
        self.assertTrue(safe_api.allowed('POST', '/api/v1/dynamic-sessions/95/stop'))


if __name__ == '__main__':
    unittest.main(verbosity=2)
