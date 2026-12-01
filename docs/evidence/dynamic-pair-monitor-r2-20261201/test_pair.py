"""합성 입력 직접 검증 — 외부 호출 0(SSH·HTTP·docker·DB 없음). python -I test_pair.py

가짜 세계(World)가 DB 스냅숏·제품 한도 GET·계좌 GET·#94 시작/정지 응답·시계를 대신한다. 실제 subprocess/urlopen 은
시험 시작 시 예외를 내도록 막아 두어, 경로가 새면 시험이 실패한다.
"""
import copy
import json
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
import pair_monitor as mon  # noqa: E402
import pair_runner as rn  # noqa: E402
import launch_pair  # noqa: E402
import safe_api  # noqa: E402

FEE = D('0.0025')
BASE_STARTED = 1795947825.173954     # 11-29 19:23:45 KST 이전 가동 시작(configuration.json started 값)


def buy(oid, coin, requested, funds=None, fee=None, state='FILLED', pending=False, volume=None, **kw):
    o = {'id': oid, 'side': 'BUY', 'coin': coin, 'state': state, 'order_type': 'MARKET', 'price': None, 'requested': D(requested),
         'reserved': None, 'funds': None if funds is None else D(funds), 'fee': None if fee is None else D(fee), 'pending': pending,
         'failure_code': None, 'volume': None if volume is None else D(volume), 'cancel_confirmed': False, 'sell_applied': False,
         'created_at': 'x'}
    o.update(kw)
    return o


def sell(oid, coin, funds, fee, volume, state='FILLED', pending=False, sell_applied=True):
    return {'id': oid, 'side': 'SELL', 'coin': coin, 'state': state, 'order_type': 'MARKET', 'price': None, 'requested': D(volume),
            'reserved': None, 'funds': D(funds), 'fee': D(fee), 'pending': pending, 'failure_code': None, 'volume': D(volume),
            'cancel_confirmed': False, 'sell_applied': sell_applied, 'created_at': 'x'}


class Clock:
    def __init__(self, t=1796100000.0):
        self.t = t

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s


class World:
    def __init__(self, clock):
        self.clock = clock
        self.t = {'id': 94, 'status': 'STOPPED', 'contract_ok': True, 'available_krw': D('10000'), 'started_epoch': BASE_STARTED,
                  'stopped_epoch': BASE_STARTED + 14000, 'scan_state': None, 'current_coin': None, 'decision_count': 0,
                  'decisions': [], 'orders': [], 'positions': [], 'open_positions': 0, 'active_orders': 0, 'fill_pending': 0,
                  'sell_unapplied': 0, 'cleanup_pending': 0}
        self.l = {'id': 203, 'status': 'RUNNING', 'session_type': 'REAL', 'available_krw': D('20200'), 'orders': [], 'open_positions': [], 'active_orders': 0,
                  'fill_pending': 0, 'sell_unapplied': 0, 'cleanup_pending': 0}
        self.other_running = []
        self.foreign = {'foreign_buys': 0, 'foreign_active': 0, 'foreign_open_positions': 0, 'foreign_cleanup': 0}
        self.krw = {'balance': D('55843.27272433'), 'locked': D(0)}
        self.coins = {'APENFT': D('1.5')}
        self.calls = []
        self.cap_fail = self.read_fail = self.start_raises = False
        self.start_effect = True
        self.stop_effect = True
        self.cap_override = None

    # ── DB ──
    def snap(self):
        running = [x for x in ([{'kind': 'DYNAMIC', 'id': 94, 'status': 'RUNNING'}] if self.t['status'] == 'RUNNING' else [])]
        if self.l['status'] in ('RUNNING', 'PAUSED'):
            running.append({'kind': 'LIVE', 'id': 203, 'status': self.l['status']})
        running += self.other_running
        s = {'target': copy.deepcopy(self.t), 'live203': copy.deepcopy(self.l), 'real_running': running, 'db_now': self.clock.now()}
        s.update(self.foreign)
        return s

    def read(self, since):
        if self.read_fail:
            raise RuntimeError('READ_FAILED')
        return self.snap()

    # ── 제품 한도 GET (같은 행 정의로 계산한 가짜 제품 응답) ──
    def cap_view(self):
        if self.cap_override is not None:
            return copy.deepcopy(self.cap_override)
        bound, unconf = pl.PRIOR, 0
        for o in self.t['orders'] + self.l['orders']:
            if o['side'] == 'BUY':
                b, c, z = pl.row_bound(o, FEE)
                bound += b
                unconf += 0 if (z or c is not None) else 1
        return {'enabled': True, 'configProblem': None, 'blockingProblem': None, 'nonMembers': 'REJECT', 'capKrw': D('50000'),
                'priorKrw': pl.PRIOR, 'feeRate': FEE, 'epoch': '2026-10-30T04:16:58Z',
                'members': [{'kind': 'LIVE', 'id': 203, 'memberValid': True, 'problems': []},
                            {'kind': 'LIVE', 'id': 215, 'memberValid': True, 'problems': []},
                            {'kind': 'DYNAMIC', 'id': 94, 'memberValid': True, 'problems': []}],
                'rowProblem': None, 'usage': {'includesPriorKrw': True, 'boundKrw': bound, 'confirmedKrw': None,
                                              'memberRowsBoundKrw': bound - pl.PRIOR, 'rows': 0, 'confirmedRows': 0,
                                              'unconfirmedRows': unconf, 'provenZeroRows': 0,
                                              'remainingBoundKrw': D('50000') - bound, 'exceeded': bound > D('50000')}}

    def api(self, method, path):
        self.calls.append((method, path))
        if not safe_api.allowed(method, path):
            raise ValueError('PATH_OR_METHOD_REJECTED')
        if path == mon.CAP_GET:
            if self.cap_fail:
                raise ValueError('HTTP_NON_SUCCESS')
            return self.cap_view()
        if path.startswith('/api/v1/settings/upbit/order-chance'):
            return {'market': {'id': 'KRW-BTC', 'state': 'active', 'bid_types': ['price'], 'ask_types': ['market'],
                               'bid': {'min_total': D('5000')}, 'ask': {'min_total': D('5000')}},
                    'bid_account': {'currency': 'KRW', 'balance': self.krw['balance'], 'locked': self.krw['locked']},
                    'ask_account': {'currency': 'BTC', 'balance': self.coins.get('BTC', D(0)), 'locked': D(0)}, 'bid_fee': D('0.0005')}
        if path == '/api/v1/account/summary':
            hs = [{'currency': 'KRW', 'balance': self.krw['balance'], 'locked': self.krw['locked']}]
            hs += [{'currency': c, 'balance': q, 'locked': D(0)} for c, q in sorted(self.coins.items())]
            return {'apiKeyConfigured': True, 'holdings': hs}
        if path == mon.START:
            if self.start_raises:
                raise TimeoutError('timed out')
            if self.start_effect:
                self.t['status'], self.t['started_epoch'] = 'RUNNING', self.clock.now()
            return {'id': 94, 'status': self.t['status']}
        if path in (mon.STOP, mon.EMERGENCY):
            if self.stop_effect:
                self.t['status'], self.t['stopped_epoch'] = 'STOPPED', self.clock.now()
                self.dyn_liquidate()
            return {'id': 94, 'status': self.t['status']}
        raise AssertionError('unexpected path ' + path)

    # ── 시장 사건 ──
    def live203_buy(self, oid, funds, fee, vol):
        self.l['orders'].append(buy(oid, 'KRW-BTC', '20000', funds, fee, volume=vol))
        self.krw['balance'] -= D(funds) + D(fee)
        self.coins['BTC'] = self.coins.get('BTC', D(0)) + D(vol)
        self.l['open_positions'] = [{'id': 900, 'coin': 'KRW-BTC', 'status': 'OPEN', 'size': self.coins['BTC']}]

    def live203_sell(self, oid, funds, fee):
        vol = self.coins['BTC']
        self.l['orders'].append(sell(oid, 'KRW-BTC', funds, fee, vol))
        self.krw['balance'] += D(funds) - D(fee)
        self.coins['BTC'] = D(0)
        self.l['open_positions'] = []

    def dyn_buy(self, oid, coin, funds, fee, vol):
        self.t['orders'].append(buy(oid, coin, '5500', funds, fee, volume=vol))
        self.krw['balance'] -= D(funds) + D(fee)
        asset = coin.split('-')[1]
        self.coins[asset] = self.coins.get(asset, D(0)) + D(vol)
        self.t['positions'].append({'id': 800 + oid, 'coin': coin, 'status': 'OPEN', 'exit_reason': None, 'size': D(vol)})
        self.t['open_positions'] = sum(1 for p in self.t['positions'] if p['status'] == 'OPEN')

    def dyn_liquidate(self, price_ratio=D('1.01')):
        for p in self.t['positions']:
            if p['status'] == 'OPEN':
                asset = p['coin'].split('-')[1]
                b = next(o for o in self.t['orders'] if o['side'] == 'BUY' and o['coin'] == p['coin'])
                funds = (b['funds'] * price_ratio).quantize(D('0.00000001'))
                fee = (funds * D('0.0005')).quantize(D('0.00000001'))
                self.t['orders'].append(sell(len(self.t['orders']) + 5000, p['coin'], funds, fee, p['size']))
                self.krw['balance'] += funds - fee
                self.coins[asset] -= p['size']
                if self.coins[asset] == 0:
                    del self.coins[asset]
                p['status'], p['exit_reason'] = 'CLOSED', 'FORCED_STOP'
        self.t['open_positions'] = 0


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = pathlib.Path(self.tmp.name)
        self.clock = Clock()
        self.w = World(self.clock)
        self.saved = {k: getattr(mon, k) for k in ('read', 'api', 'read_cap', 'SLEEP', 'MONO', 'WALL', 'run_gate', 'sql_query', 'record', 'check_pins', 'arm')}
        mon.read = self.w.read
        mon.api = self.w.api
        mon.read_cap = lambda: self.w.api('GET', mon.CAP_GET)
        mon.SLEEP, mon.MONO, mon.WALL = self.clock.sleep, self.clock.now, self.clock.now
        mon.run_gate = lambda out: (True, 'PASS')
        mon.sql_query = lambda sql, sid=None, tabular=False: b'{"total":3}'
        self.out = self.dir / 'observer-output'
        self.out.mkdir()
        self.block = self.dir / 'blocks'
        self.block.mkdir()
        self.cfg = {'kind': 'DYNAMIC', 'sid': 94, 'observe_seconds': 21600, 'no_decision_grace_seconds': 4200,
                    'session_budget': '16541.25', 'live203_reserve': '20050', 'not_after_epoch': self.clock.now() + 30000,
                    'baseline_started_epoch': BASE_STARTED, 'output': str(self.out), 'block_dir': str(self.block),
                    'allow_emergency_escalation': True}

    def tearDown(self):
        for k, v in self.saved.items():
            setattr(mon, k, v)
        self.tmp.cleanup()

    def arm(self):
        return mon.arm(self.cfg, D(self.cfg['session_budget']), D(self.cfg['live203_reserve']), self.out)

    def start(self):
        self.clock.sleep(2)
        self.w.api('POST', mon.START)

    def posts(self):
        return [p for m, p in self.w.calls if m == 'POST']

    def blocked(self):
        return sorted(x.name for x in self.block.glob('BLOCKED-*'))


# ── 1. #203 만 거래·보유 ──────────────────────────────────────────────

class Live203Only(Base):
    def test_203_buy_and_hold_is_not_foreign_or_94_residual(self):
        self.w.live203_buy(1, '19900', '9.95', '0.00015')       # 시작 전부터 203 이 BTC 보유
        ctx, view = self.arm()
        self.start()
        self.clock.sleep(10)
        self.assertIsNone(mon.decide(self.w.snap(), self.w.cap_view(), ctx, self.clock.now()))   # 203 보유 중
        self.w.live203_sell(2, '20100', '10.05')                 # 구간 중 203 정상 매도(한도 복원 없음 — 재매수 몫 없음)
        self.clock.sleep(10)
        self.assertIsNone(mon.decide(self.w.snap(), self.w.cap_view(), ctx, self.clock.now()))
        status = mon.finish(self.out, self.cfg, ctx, 'OBSERVATION_DEADLINE')
        final = json.loads((self.out / 'final.json').read_text())
        self.assertEqual(status, 'COMPLETE', final['checks'])
        self.assertEqual(final['checks']['btc_vs_live203_ledger'], 'MATCH')
        self.assertEqual(final['checks']['cash_vs_applied_orders_203_94'], 'MATCH')
        self.assertEqual(self.posts(), [mon.START, mon.STOP])     # 203 경로 POST 0
        self.assertEqual(self.w.l['status'], 'RUNNING')

    def test_arm_accepts_203_btc_equal_to_ledger_and_rejects_mismatch(self):
        self.w.live203_buy(1, '19900', '9.95', '0.00015')
        self.w.coins['BTC'] += D('0.00001')                       # 장부 밖 BTC
        with self.assertRaisesRegex(RuntimeError, 'BASELINE_BTC_NOT_LIVE203_LEDGER'):
            self.arm()
        self.assertFalse((self.out / 'armed.json').exists())


# ── 2. 두 세션 동시 거래 ──────────────────────────────────────────────

class BothTrading(Base):
    def test_simultaneous_buys_share_cap_and_cash_reconciles(self):
        ctx, _ = self.arm()
        self.start()
        self.w.live203_buy(1, '19900', '9.95', '0.00015')
        self.w.dyn_buy(2, 'KRW-SOL', '5490', '2.745', '0.02')
        view = self.w.cap_view()
        self.assertEqual(view['usage']['remainingBoundKrw'], D('50000') - pl.PRIOR - D('20050') - D('5513.75'))
        self.assertIsNone(mon.decide(self.w.snap(), view, ctx, self.clock.now()))
        status = mon.finish(self.out, self.cfg, ctx, 'OBSERVATION_DEADLINE')
        final = json.loads((self.out / 'final.json').read_text())
        self.assertEqual(status, 'COMPLETE', final['checks'])
        self.assertEqual(final['residual'], {'KRW-SOL': '0'})
        self.assertEqual(final['buy_count'], 1)
        self.assertEqual(final['sell_count'], 1)

    def test_conservative_bound_not_used_as_cash(self):
        # 제품 상한(5,513.75)과 실제 지출(5,492.745)이 다르다 — 현금 대조는 실제 반영값으로만 맞는다.
        before = {'krw': {'balance': D('10000'), 'locked': 0}, 'holdings': {}, 'orders': [], 'quiescent': True}
        o = buy(2, 'KRW-SOL', '5500', '5490', '2.745')
        after = {'krw': {'balance': D('10000') - D('5492.745'), 'locked': 0}, 'holdings': {}, 'orders': [o], 'quiescent': True}
        self.assertEqual(pl.reconcile(before, after, D(0))['cash'], 'MATCH')
        after['krw']['balance'] = D('10000') - D('5513.75')
        self.assertEqual(pl.reconcile(before, after, D(0))['cash'], 'MISMATCH')

    def test_fee_correction_and_repeated_rows_counted_once(self):
        o1 = buy(1, 'KRW-BTC', '20000', '19900', '9.95')
        before = {'krw': {'balance': D('1000'), 'locked': 0}, 'holdings': {}, 'orders': [o1], 'quiescent': True}
        o1c = dict(o1, fee=D('9.90'))                          # 늦은 수수료 정정 — 같은 주문 ID
        after = {'krw': {'balance': D('1000.05'), 'locked': 0}, 'holdings': {}, 'orders': [o1c], 'quiescent': True}
        self.assertEqual(pl.reconcile(before, after, D(0))['cash'], 'MATCH')
        dup = dict(after, orders=[o1c, o1c])
        r = pl.reconcile(before, dup, D(0))
        self.assertEqual(r['cash'], 'DEFERRED')
        self.assertEqual(r['detail']['cash'], 'DUPLICATE_ORDER_ROW')

    def test_partial_fill_cancelled_counts_actual_only(self):
        o = buy(4, 'KRW-SOL', '5500', '2000', '1', state='CANCELLED', cancel_confirmed=True, volume='0.01')
        self.assertEqual(pl.order_cashflow(o), D('-2001'))
        b, c, z = pl.row_bound(o, FEE)
        self.assertEqual(b, D('5513.75'))                      # 제품 상한은 약정액 기준 그대로
        self.assertIsNone(c)


# ── 3. #94 만 정상 종료, #203 계속 ───────────────────────────────────

class Dyn94EndsLive203Continues(Base):
    def test_94_settles_while_203_running_and_holding(self):
        ctx, _ = self.arm()
        self.start()
        self.w.dyn_buy(2, 'KRW-XRP', '5480', '2.74', '3.1')
        self.w.live203_buy(3, '19900', '9.95', '0.00015')
        status = mon.finish(self.out, self.cfg, ctx, 'OBSERVATION_DEADLINE')
        final = json.loads((self.out / 'final.json').read_text())
        self.assertEqual(status, 'COMPLETE', final['checks'])
        self.assertEqual(final['live203_status_after'], 'RUNNING')
        self.assertFalse(final['live203_controlled'])
        self.assertEqual(self.w.coins['BTC'], D('0.00015'))
        self.assertNotIn('XRP', self.w.coins)
        self.assertEqual(self.blocked(), [])

    def test_203_unsettled_at_end_defers_not_complete(self):
        ctx, _ = self.arm()
        self.start()
        self.w.l['active_orders'] = 1                          # 203 진행 중 주문 — 대조 시점 불명
        status = mon.finish(self.out, self.cfg, ctx, 'OBSERVATION_DEADLINE')
        final = json.loads((self.out / 'final.json').read_text())
        self.assertEqual(status, 'SETTLED_RECONCILE_DEFERRED')
        self.assertEqual(final['checks']['cash_vs_applied_orders_203_94'], 'DEFERRED')
        self.assertEqual(len(self.blocked()), 1)               # 다음 #94 가동은 검토 전 차단

    def test_94_external_stop_detected(self):
        ctx, _ = self.arm()
        self.start()
        self.clock.sleep(30)
        self.w.t['status'] = 'STOPPED'
        self.assertEqual(mon.decide(self.w.snap(), self.w.cap_view(), ctx, self.clock.now()), 'STOPPED_EXTERNALLY')


# ── 4. 한도·조회 실패·미정산·기록 실패 ─────────────────────────────────

class CapAndFailures(Base):
    def test_cap_exhausted_without_position_ends_normally(self):
        ctx, _ = self.arm()
        self.start()
        view = self.w.cap_view()
        view['usage']['remainingBoundKrw'] = D('5000')
        view['usage']['boundKrw'] = D('45000')
        self.assertEqual(mon.decide(self.w.snap(), view, dict(ctx, live203_reserve=D(0)), self.clock.now()), 'CAP_NO_FURTHER_ENTRY')

    def test_cap_exhausted_with_position_keeps_observing(self):
        ctx, _ = self.arm()
        self.start()
        self.w.dyn_buy(2, 'KRW-SOL', '5490', '2.745', '0.02')
        view = self.w.cap_view()
        view['usage']['remainingBoundKrw'] = D('5000')
        view['usage']['boundKrw'] = D('45000')
        self.assertIsNone(mon.decide(self.w.snap(), view, dict(ctx, live203_reserve=D(0)), self.clock.now()))

    def test_session_budget_exhausted_after_three_buys(self):
        ctx, _ = self.arm()
        self.start()
        for i, c in enumerate(['KRW-SOL', 'KRW-XRP'], 2):
            self.w.dyn_buy(i, c, '5490', '2.745', '1')
        self.assertIsNone(mon.decide(self.w.snap(), self.w.cap_view(), ctx, self.clock.now()))
        self.w.dyn_buy(4, 'KRW-ADA', '5490', '2.745', '1')
        self.assertEqual(mon.decide(self.w.snap(), self.w.cap_view(), ctx, self.clock.now()), 'SESSION_BUDGET_EXHAUSTED')

    def test_live203_first_buy_reserve_protected(self):
        ctx, _ = self.arm()
        self.start()
        view = self.w.cap_view()
        view['usage']['remainingBoundKrw'] = D('25000')
        view['usage']['boundKrw'] = D('25000')
        self.assertEqual(mon.decide(self.w.snap(), view, ctx, self.clock.now()), 'LIVE203_RESERVE_PROTECTED')
        self.w.live203_buy(1, '19900', '9.95', '0.00015')       # 203 이 이미 첫 매수를 했으면 보호 대상 아님
        self.assertIsNone(mon.decide(self.w.snap(), view, ctx, self.clock.now()))

    def test_cap_view_problems(self):
        good = self.w.cap_view()
        self.assertIsNone(pl.check_cap_view(good)[0])
        for mutate, code in [
            (lambda v: v.update(blockingProblem='TRIAL_COST_CAP_ROW_INVALID'), 'CAP_BLOCKING_TRIAL_COST_CAP_ROW_INVALID'),
            (lambda v: v.update(nonMembers='ALLOW'), 'CAP_NONMEMBERS_NOT_REJECT'),
            (lambda v: v.update(priorKrw=D('0')), 'CAP_AMOUNT_CHANGED'),
            (lambda v: v.update(epoch='2026-11-27T15:00:00Z'), 'CAP_EPOCH_CHANGED'),
            (lambda v: v['members'].pop(), 'CAP_MEMBERS_CHANGED'),
            (lambda v: v['members'][0].update(memberValid=False), 'CAP_MEMBERS_CHANGED'),
            (lambda v: v.update(usage=None, rowProblem='TRIAL_COST_CAP_ROW_INVALID'), 'CAP_ROW_PROBLEM'),
            (lambda v: v['usage'].update(remainingBoundKrw=D('1')), 'CAP_EXCEEDED_OR_INCONSISTENT'),
            (lambda v: v.update(enabled=False), 'CAP_DISABLED'),
        ]:
            v = copy.deepcopy(good)
            mutate(v)
            self.assertEqual(pl.check_cap_view(v)[0], code)

    def test_cap_read_failure_stops_after_stale_window(self):
        ctx, view = self.arm()
        self.start()
        self.w.cap_fail = True
        status = mon.loop(self.cfg, ctx, self.out, view)
        final = json.loads((self.out / 'final.json').read_text())
        self.assertEqual(final['reason'], 'CAP_READ_STALE')
        self.assertEqual(status, 'REVIEW_REQUIRED')
        self.assertEqual(self.posts(), [mon.START, mon.STOP])

    def test_cap_read_single_blip_tolerated(self):
        ctx, view = self.arm()
        self.start()
        n = {'i': 0}
        real = mon.read_cap

        def flaky():
            n['i'] += 1
            if n['i'] == 1:
                raise ValueError('HTTP_NON_SUCCESS')
            if n['i'] == 4:
                (self.out.parent / 'CANCEL').touch()
            return real()
        mon.read_cap = flaky
        status = mon.loop(self.cfg, ctx, self.out, view)
        self.assertEqual(json.loads((self.out / 'final.json').read_text())['reason'], 'OPERATOR_CANCEL')
        self.assertEqual(status, 'COMPLETE')          # GET 1회 실패는 직전 응답으로 버티고, 운영자 취소는 위반이 아니다
        final = json.loads((self.out / 'final.json').read_text())
        self.assertTrue(final['checks']['reason_not_violation'])

    def test_db_read_failure_falls_back_to_single_stop(self):
        cfgp = self.dir / 'cfg.json'
        cfgp.write_text(json.dumps(self.cfg))
        mon.check_pins = lambda: None
        self.out.rmdir()
        self.w.read_fail = False
        real_read = self.w.read
        n = {'i': 0}

        def failing(since):
            n['i'] += 1
            if n['i'] > 6:
                raise RuntimeError('READ_FAILED')
            return real_read(since)
        mon.read = failing
        orig_arm = mon.arm

        def arm_and_start(*a):
            r = orig_arm(*a)
            self.start()
            return r
        mon.arm = arm_and_start
        try:
            with self.assertRaises(RuntimeError):
                mon.main(str(cfgp))
        finally:
            mon.arm = orig_arm
        err = json.loads((self.out / 'error.json').read_text())
        self.assertEqual(err['reason'], 'READ_FAILED')
        self.assertTrue(err['armed'])
        self.assertEqual(self.posts().count(mon.STOP), 1)
        self.assertEqual(len(self.blocked()), 1)

    def test_record_failure_triggers_fallback_stop(self):
        ctx, view = self.arm()
        self.start()
        real = mon.record

        def broken(path, value):
            if path.name == 'state.json':
                raise OSError('disk full')
            return real(path, value)
        mon.record = broken
        with self.assertRaises(OSError):
            mon.loop(self.cfg, ctx, self.out, view)
        mon.fallback(self.cfg, ctx, self.out, 'OBSERVER_FAILURE:OSError', OSError('disk full'))
        self.assertEqual(self.posts(), [mon.START, mon.STOP])
        self.assertEqual(self.w.t['status'], 'STOPPED')
        self.assertEqual(json.loads((self.out / 'error.json').read_text())['reason'], 'DETAIL_WITHHELD')

    def test_94_not_settled_raises_closing_unconfirmed(self):
        ctx, _ = self.arm()
        self.start()
        self.w.dyn_buy(2, 'KRW-SOL', '5490', '2.745', '0.02')
        self.w.stop_effect = False
        self.w.api = self.w.api
        orig = self.w.api

        def stop_but_unsettled(method, path):
            r = orig(method, path)
            if path == mon.STOP:
                self.w.t['status'] = 'STOPPED'
                self.w.t['cleanup_pending'] = 1
            return r
        mon.api = stop_but_unsettled
        with self.assertRaisesRegex(RuntimeError, 'CLOSING_UNCONFIRMED'):
            mon.finish(self.out, self.cfg, ctx, 'OBSERVATION_DEADLINE')
        self.assertFalse((self.out / 'final.json').exists())

    def test_foreign_session_running_or_spending_stops(self):
        ctx, _ = self.arm()
        self.start()
        self.w.other_running = [{'kind': 'LIVE', 'id': 216, 'status': 'RUNNING'}]
        self.assertEqual(mon.decide(self.w.snap(), self.w.cap_view(), ctx, self.clock.now()), 'FOREIGN_REAL_RUNNING')
        self.w.other_running = []
        self.w.foreign['foreign_buys'] = 1
        self.assertEqual(mon.decide(self.w.snap(), self.w.cap_view(), ctx, self.clock.now()), 'FOREIGN_SPENDING')

    def test_94_rule_violations(self):
        ctx, _ = self.arm()
        self.start()
        self.w.t['orders'] = [buy(2, 'KRW-ETH', '5500', '5490', '2.7')]
        self.assertEqual(mon.decide(self.w.snap(), self.w.cap_view(), ctx, self.clock.now()), 'EXCLUDED_COIN_VIOLATION')
        self.w.t['orders'] = [buy(2, 'KRW-SOL', '6000', None, None, state='SUBMITTED', pending=True)]
        self.assertEqual(mon.decide(self.w.snap(), self.w.cap_view(), ctx, self.clock.now()), 'COST_LIMIT_VIOLATION')
        self.w.t['orders'] = [buy(2, 'KRW-SOL', '5500', None, None, state='UNKNOWN', pending=True)]
        self.assertEqual(mon.decide(self.w.snap(), self.w.cap_view(), ctx, self.clock.now()), 'ORDER_UNKNOWN')
        self.w.t['orders'] = [buy(2, 'KRW-SOL', '5500', None, None, state='FAILED', failure_code='X')]
        self.assertEqual(mon.decide(self.w.snap(), self.w.cap_view(), ctx, self.clock.now()), 'BUY_TERMINAL_UNPROVEN')


# ── 5. 시작 응답 불명·중복 실행·감시 프로세스 종료 ───────────────────────

class FakeChild:
    def __init__(self, on_wait=None, rc=None):
        self.pid, self.rc, self.on_wait = 4242, rc, on_wait

    def poll(self):
        return self.rc

    def wait(self, timeout=None):
        if self.on_wait:
            self.on_wait()
        return 0


class StartAndProcess(Base):
    def setUp(self):
        super().setUp()
        self.folder = self.dir / '01-DYNAMIC-94'
        self.folder.mkdir()
        self.rcfg = {'batch_name': 'pair94-20261201-r1', 'observe_seconds': 21600, 'no_decision_grace_seconds': 4200,
                     'session_budget': '16541.25', 'live203_reserve': '20050', 'not_after_epoch': 9999999999,
                     'allow_emergency_escalation': True}
        self.saved_spawn = rn.SPAWN
        self.saved_root = rn.ROOT
        rn.ROOT = self.dir

    def tearDown(self):
        rn.SPAWN = self.saved_spawn
        rn.ROOT = self.saved_root
        super().tearDown()

    def fake_spawn(self, observer_arms=True, dog_ready=True, after_wait=None):
        out = self.folder / 'observer-output'

        def spawn(args, **kw):
            if '--watchdog' in args:
                if dog_ready:
                    (self.folder / 'observer-output.watchdog-ready.json').write_text('{}')
                return FakeChild(rc=None if dog_ready else 1)
            out.mkdir(exist_ok=True)
            if observer_arms:
                cfg = dict(self.cfg, output=str(out))
                self.ctx = mon.arm(cfg, D('16541.25'), D('20050'), out)[0]
            return FakeChild(on_wait=after_wait, rc=None if observer_arms else 1)
        rn.SPAWN = spawn

    def test_start_response_unknown_no_resend_and_monitor_stops_running(self):
        self.w.start_raises = True       # 응답 유실 — 실제로는 반영 안 됨
        self.fake_spawn()
        with self.assertRaises(TimeoutError):
            rn.run(self.rcfg, self.folder, self.block, BASE_STARTED)
        out = self.folder / 'observer-output'
        self.assertTrue((out / 'cancel-start.flag').exists())
        self.assertEqual(self.posts(), [mon.START])
        # 감시기 다음 반복: 시작 안 됨 → NOT_STARTED, 정지 POST 없음
        st = mon.loop(dict(self.cfg, output=str(out)), self.ctx, out, self.w.cap_view())
        self.assertEqual(st, 'NOT_STARTED')
        self.assertEqual(self.posts(), [mon.START])

    def test_start_response_unknown_but_actually_running_is_stopped_once(self):
        orig = self.w.api

        def lost(method, path):
            r = orig(method, path)
            if path == mon.START:
                raise TimeoutError('response lost after effect')
            return r
        mon.api = lost
        self.fake_spawn()
        self.clock.sleep(2)
        with self.assertRaises(TimeoutError):
            rn.run(self.rcfg, self.folder, self.block, BASE_STARTED)
        out = self.folder / 'observer-output'
        st = mon.loop(dict(self.cfg, output=str(out)), self.ctx, out, self.w.cap_view())
        self.assertIn(st, ('REVIEW_REQUIRED',))      # START_NOT_CONFIRMED 는 위반 사유 — 정지·대조 후 검토
        self.assertEqual(self.posts(), [mon.START, mon.STOP])
        self.assertEqual(self.w.t['status'], 'STOPPED')

    def test_observer_not_armed_no_start(self):
        self.fake_spawn(observer_arms=False)
        with self.assertRaisesRegex(RuntimeError, 'OBSERVER_NOT_ARMED_NO_START'):
            rn.run(self.rcfg, self.folder, self.block, BASE_STARTED)
        self.assertEqual(self.posts(), [])

    def test_watchdog_not_ready_no_start(self):
        self.fake_spawn(dog_ready=False)
        with self.assertRaisesRegex(RuntimeError, 'WATCHDOG_NOT_READY_NO_START'):
            rn.run(self.rcfg, self.folder, self.block, BASE_STARTED)
        self.assertEqual(self.posts(), [])
        self.assertTrue((self.folder / 'observer-output' / 'cancel-start.flag').exists())

    def test_blocked_marker_withholds_start(self):
        (self.block / 'BLOCKED-x.json').write_text('{}')
        self.fake_spawn()
        with self.assertRaisesRegex(RuntimeError, 'START_WITHHELD'):
            rn.run(self.rcfg, self.folder, self.block, BASE_STARTED)
        self.assertEqual(self.posts(), [])

    def test_sent_start_marker_prevents_second_post(self):
        self.fake_spawn()
        (self.folder / 'sent-start').write_text('earlier\n')
        with self.assertRaisesRegex(RuntimeError, 'START_ALREADY_SENT'):
            rn.run(self.rcfg, self.folder, self.block, BASE_STARTED)
        self.assertEqual(self.posts(), [])

    def test_watchdog_fires_once_on_stale_heartbeat(self):
        ctx, _ = self.arm()
        self.start()
        cfgp = self.dir / 'cfg.json'
        cfgp.write_text(json.dumps(self.cfg))
        import os
        old = self.clock.now() - 200
        os.utime(self.out / 'armed.json', (old, old))
        self.assertEqual(mon.watchdog(str(cfgp), max_loops=3), 'FIRED')
        self.assertEqual(self.posts(), [mon.START, mon.STOP])
        self.assertTrue((self.out / 'watchdog-fired.json').exists())
        self.assertEqual(len(self.blocked()), 1)
        # 같은 출력 폴더에서 다시 불려도 정지 재전송 없음
        (self.out / 'watchdog-fired.json').unlink()
        self.w.t['status'] = 'RUNNING'
        mon.watchdog(str(cfgp), max_loops=3)
        self.assertEqual(self.posts().count(mon.STOP), 1)

    def test_watchdog_quiet_while_heartbeat_fresh(self):
        self.arm()
        cfgp = self.dir / 'cfg.json'
        cfgp.write_text(json.dumps(self.cfg))
        import os
        os.utime(self.out / 'armed.json', (self.clock.now(), self.clock.now()))
        self.assertEqual(mon.watchdog(str(cfgp), max_loops=2), 'LOOP_LIMIT')
        self.assertEqual(self.posts(), [])

    def test_runner_main_duplicate_and_lock(self):
        root = self.dir / 'batch'
        root.mkdir()
        import time as _t
        (root / 'run-config.json').write_text(json.dumps(dict(self.rcfg, not_after_epoch=_t.time() + 3600)))
        (root / 'manifest.json').write_text('{}')
        (root / 'run-once').write_text('1\n')
        with self.assertRaisesRegex(RuntimeError, 'ALREADY_RAN'):
            rn.main(root, self.block)
        (root / 'run-once').unlink()
        (self.block / 'RUN-LOCK').write_text('{}')
        rn.STATE['lock_owned'] = False
        with self.assertRaisesRegex(RuntimeError, 'ANOTHER_PAIR94_BATCH_HOLDS_LOCK'):
            rn.main(root, self.block)
        self.assertFalse(rn.STATE['lock_owned'])               # 잠금 미획득 실패는 차단 표지를 남기지 않는다
        self.assertEqual(self.blocked(), [])
        self.assertEqual(self.posts(), [])


# ── 6. 준비·설정·발사 경계 ──────────────────────────────────────────

class PrestartAndConfig(Base):
    def test_arm_rejections(self):
        cases = [
            (lambda: self.w.t.update(status='RUNNING'), 'INITIAL_TARGET_NOT_STOPPED'),
            (lambda: self.w.t.update(started_epoch=BASE_STARTED + 1), 'BASELINE_STARTED_CHANGED'),
            (lambda: setattr(self.w, 'other_running', [{'kind': 'DYNAMIC', 'id': 95, 'status': 'RUNNING'}]), 'FOREIGN_REAL_RUNNING_BEFORE_START'),
            (lambda: setattr(self.w, 'cap_override', dict(self.w.cap_view(), nonMembers='ALLOW')), 'CAP_NOT_READY_CAP_NONMEMBERS_NOT_REJECT'),
            (lambda: self.w.l.update(active_orders=1), 'BASELINE_NOT_QUIESCENT_NO_START'),
            (lambda: self.w.krw.update(locked=D('1')), 'KRW_LOCKED_BEFORE_START'),
        ]
        for mutate, code in cases:
            self.setUp()
            mutate()
            with self.assertRaisesRegex(RuntimeError, code):
                self.arm()
            self.assertFalse((self.out / 'armed.json').exists())
            self.tearDown()
        self.setUp()

    def test_arm_rejects_when_remaining_cannot_hold_203_reserve_plus_one(self):
        v = self.w.cap_view()
        v['usage']['boundKrw'] = D('25000')
        v['usage']['remainingBoundKrw'] = D('25000')
        self.w.cap_override = v
        with self.assertRaisesRegex(RuntimeError, 'CAP_REMAINING_BELOW_FIRST_ORDER'):
            self.arm()

    def test_validate_config(self):
        good = {'batch_name': 'pair94-20261201-r1', 'observe_seconds': 21600, 'no_decision_grace_seconds': 4200,
                'session_budget': '16541.25', 'live203_reserve': '20050', 'not_after_epoch': self.clock.now() + 3600,
                'allow_emergency_escalation': True}
        rn.validate_config(good, self.clock.now())
        for patch, code in [({'not_after_epoch': 'FILL_BEFORE_LAUNCH'}, 'CONFIG_PLACEHOLDER_UNFILLED'),
                            ({'session_budget': '20000'}, 'SESSION_BUDGET_REJECTED'),
                            ({'observe_seconds': 50000}, 'OBSERVE_SECONDS_REJECTED'),
                            ({'not_after_epoch': self.clock.now() + 20 * 3600}, 'NOT_AFTER_REJECTED'),
                            ({'extra': 1}, 'CONFIG_KEYS_REJECTED')]:
            with self.assertRaisesRegex(RuntimeError, code):
                rn.validate_config(dict(good, **patch), self.clock.now())

    def test_launch_rejects_unfilled_config_before_any_ssh(self):
        root = self.dir / 'pkg'
        root.mkdir()
        for n in launch_pair.NAMES:
            (root / n).write_bytes((HERE / n).read_bytes())
        (root / 'run-config.json').write_text((HERE / 'run-config.template.json').read_text())
        calls = []
        saved = launch_pair.RUN
        launch_pair.RUN = lambda *a, **k: calls.append(a) or _forbidden()
        try:
            with self.assertRaises(SystemExit) as cm:
                launch_pair.main(['--send'], root)
            self.assertIn('CONFIG_REJECTED_CONFIG_PLACEHOLDER_UNFILLED', str(cm.exception))
            self.assertEqual(launch_pair.main([], root), 'DRY_RUN')
        finally:
            launch_pair.RUN = saved
        self.assertEqual(calls, [])

    def test_safe_api_scope(self):
        self.assertTrue(safe_api.allowed('POST', '/api/v1/dynamic-sessions/94/stop'))
        self.assertTrue(safe_api.allowed('GET', '/api/v1/trading/trial-cost-cap'))
        for m, p in [('POST', '/api/v1/trading/sessions/203/start'), ('POST', '/api/v1/trading/sessions/203/stop'),
                     ('POST', '/api/v1/trading/sessions/215/start'), ('POST', '/api/v1/dynamic-sessions/95/start'),
                     ('GET', '/api/v1/trading/sessions/203/stop'), ('POST', '/api/v1/trading/trial-cost-cap'),
                     ('DELETE', '/api/v1/dynamic-sessions/94')]:
            self.assertFalse(safe_api.allowed(m, p), p)

    def test_product_row_bound_mirror(self):
        self.assertEqual(pl.row_bound(buy(1, 'KRW-SOL', '5500', '5490', '2.745'), FEE)[0], D('5513.75'))
        self.assertEqual(pl.row_bound(buy(1, 'KRW-SOL', '5500', state='FAILED', failure_code='RISK_REJECTED'), FEE), (0, 0, True))
        self.assertEqual(pl.row_bound(buy(1, 'KRW-SOL', '5500', state='FAILED', failure_code='OTHER'), FEE)[0], D('5513.75'))
        self.assertEqual(pl.row_bound(buy(1, 'KRW-SOL', '5500', state='CANCELLED', cancel_confirmed=True, volume='0'), FEE)[2], True)
        self.assertEqual(pl.row_bound(buy(1, 'KRW-SOL', '5500', state='CANCELLED', cancel_confirmed=True), FEE)[2], False)
        self.assertEqual(pl.row_bound(buy(1, 'KRW-SOL', '2', order_type='LIMIT', price=D('2000')), FEE)[0], D('4010'))
        self.assertEqual(pl.row_bound(buy(1, 'KRW-SOL', '5000', reserved=D('5500')), FEE)[0], D('5513.75'))
        self.assertEqual(pl.row_bound(buy(1, 'KRW-SOL', '5500', '5600', '20'), FEE)[0], D('5620'))
        with self.assertRaises(ValueError):
            pl.row_bound(buy(1, 'KRW-SOL', '0'), FEE)

    def test_preflight_pass_krw_short_and_203_not_quiescent(self):
        self.w.live203_buy(1, '19900', '9.95', '0.00015')
        ok, v = rn.preflight(BASE_STARTED)
        self.assertTrue(ok, v['checks'])
        self.w.krw['balance'] = D('29000')                     # 94 가용 10,000 + 203 장부 20,200 미달
        ok, v = rn.preflight(BASE_STARTED)
        self.assertFalse(v['checks']['krw_covers_dyn94_and_live203_ledgers'])
        self.w.krw['balance'] = D('55843.27272433')
        self.w.l['fill_pending'] = 1                            # 203 회계 대기 — 최대 600초 기다린 뒤 거절
        t0 = self.clock.now()
        ok, v = rn.preflight(BASE_STARTED)
        self.assertFalse(v['checks']['live203_and_dyn94_quiescent'])
        self.assertGreaterEqual(self.clock.now() - t0, rn.LIVE203_QUIESCE_WAIT)
        self.assertEqual(self.posts(), [])

    def test_history_requires_closed_predecessor(self):
        pred, old = self.dir / 'pred', self.dir / 'old'
        pred.mkdir()
        old.mkdir()
        (pred / 'pid.txt').write_text('999999\n')
        (pred / 'final.json').write_text(json.dumps({'status': 'COMPLETE', 'cases': [
            {'kind': 'DYNAMIC', 'sid': 94, 'status': 'COMPLETE', 'gate': 'PASS', 'buy_count': 0, 'sell_count': 0}]}))
        db = {'dyn94': {'status': 'STOPPED', 'mode': 'REAL', 'started_epoch': BASE_STARTED, 'stopped_epoch': BASE_STARTED + 1,
                        'orders': 0, 'open_positions': 0, 'cleanup_pending': 0},
              'live215': {'status': 'STOPPED', 'mode': 'REAL'}, 'live203': {'status': 'RUNNING', 'mode': 'REAL'}}
        mon.sql_query = lambda sql, sid=None, tabular=False: json.dumps(db).encode()
        ok, v = rn.history(pred, old)
        self.assertTrue(ok, v['checks'])
        self.assertEqual(float(v['previous_interval']['started_epoch']), BASE_STARTED)
        (pred / 'error.json').write_text('{}')
        self.assertFalse(rn.history(pred, old)[0])
        (pred / 'error.json').unlink()
        (old / 'BLOCKED-LIVE-215-x.json').write_text('{}')
        self.assertFalse(rn.history(pred, old)[0])


if __name__ == '__main__':
    unittest.main(verbosity=2)
