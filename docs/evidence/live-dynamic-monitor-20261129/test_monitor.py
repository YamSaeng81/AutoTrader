"""합성 경계 시험 — 네트워크·DB·주문 없음. 시계·DB 읽기·API 를 가짜로 바꿔 판단·종료·대조 경계만 본다.

사용: python -I test_monitor.py   → test-results.json (이미 있으면 거절)
"""
import copy
import json
import pathlib
import sys
import tempfile
from decimal import Decimal as D

ROOT = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import ledger  # noqa: E402
import monitor as mon  # noqa: E402
import safe_api  # noqa: E402
import dyn_gate_check  # noqa: E402
import gate_check  # noqa: E402
import results as res  # noqa: E402
import runner  # noqa: E402

RESULTS = []


def check(name, cond):
    RESULTS.append({'case': name, 'pass': bool(cond)})


def raises(fn, *a):
    try:
        fn(*a)
    except Exception as e:
        return type(e).__name__ + ':' + str(e)
    return None


class FakeTime:
    def __init__(self):
        self.t = 1000.0

    def sleep(self, s):
        self.t += s

    def monotonic(self):
        return self.t

    def time(self):
        return 1.8e9 + self.t


def buy(i, coin='KRW-XRP', state='FILLED', requested='5500', funds='5500', fee='2.75', pending=False, **kw):
    o = {'id': i, 'side': 'BUY', 'coin': coin, 'state': state, 'requested': requested, 'funds': funds, 'fee': fee,
         'pending': pending, 'failure_code': None, 'volume': '1', 'cancel_confirmed': False, 'sell_applied': False}
    o.update(kw)
    return o


def sell(i, coin='KRW-XRP', funds='5600', fee='2.8', state='FILLED', pending=False):
    return {'id': i, 'side': 'SELL', 'coin': coin, 'state': state, 'requested': '1', 'funds': funds, 'fee': fee,
            'pending': pending, 'failure_code': None, 'volume': '1', 'cancel_confirmed': False, 'sell_applied': True}


def ledger_value(rows, running=None, foreign=0):
    return {'rows': rows, 'foreign_buys': foreign, 'real_running': running if running is not None else [], 'db_now': 'x'}


def row_for(kind, sid, o):
    r = dict(o)
    r['kind'], r['sid'] = kind, sid
    return r


def snap(kind, status='RUNNING', orders=(), positions=(), prior_rows=(), decisions=5, running=None, foreign=0, **kw):
    sid = mon.SPEC[kind]['sid']
    t = {'id': sid, 'status': status, 'contract_ok': True, 'available_krw': '10000', 'started_epoch': 0,
         'decision_count': decisions, 'decisions': [], 'orders': list(orders), 'positions': list(positions),
         'active_orders': 0, 'open_positions': 0, 'cleanup_pending': 0, 'fill_pending': 0, 'sell_unapplied': 0}
    t.update(kw)
    rows = list(prior_rows) + [row_for(kind, sid, o) for o in orders if o['side'] == 'BUY']
    run = running if running is not None else ([{'kind': kind, 'id': sid, 'status': 'RUNNING'}] if status == 'RUNNING' else [])
    return {'target': t, 'ledger': ledger_value(rows, run, foreign)}


PRIOR_ROWS = [{'kind': 'LIVE', 'sid': 214, 'coin': 'KRW-ETH', **buy(1, 'KRW-ETH')}]
CTX = {'armed_epoch': 0, 'deadline_epoch': 10_000, 'no_decision_grace_seconds': 4200, 'session_budget': D('30000')}


# ── 집계 ───────────────────────────────────────────────────────────────
c = ledger.order_cost
check('filled_cost_is_funds_plus_fee', c(buy(1)) == (D('5502.75'), D('5502.75'), True))
check('partial_fill_cancel_confirmed_counts_actual', c(buy(1, state='CANCELLED', funds='3000', fee='1.5', cancel_confirmed=True)) == (D('3001.5'), D('3001.5'), True))
check('partial_fill_in_progress_reserves_worst', c(buy(1, state='PARTIAL_FILLED', funds='3000', fee='1.5'))[1:] == (D('5600'), False))
check('filled_accounting_pending_unresolved', c(buy(1, pending=True))[1:] == (D('5600'), False))
check('pending_flag_unreadable_unresolved', c(buy(1, pending=None))[2] is False)
check('failed_with_proof_zero', c(buy(1, state='FAILED', funds=None, fee=None, failure_code='WITHDRAWN_STOPPED', volume=None)) == (D(0), D(0), True))
check('failed_without_proof_unresolved', c(buy(1, state='FAILED', funds=None, fee=None, failure_code=None, volume=None))[2] is False)
check('cancel_unconfirmed_unresolved', c(buy(1, state='CANCELLED', funds=None, fee=None, volume='0'))[2] is False)
check('unknown_state_unresolved', c(buy(1, state='UNKNOWN', funds=None, fee=None))[1:] == (D('5600'), False))
check('nan_cost_rejected', raises(c, buy(1, funds='NaN')) is not None)
check('bool_cost_rejected', raises(c, buy(1, funds=True)) is not None)
check('negative_cost_rejected', raises(c, buy(1, fee='-1')) is not None)
check('large_unresolved_request_scaled', c(buy(1, state='SUBMITTED', requested='9950', funds=None, fee=None))[1] == D('9950') * ledger.UNRESOLVED_FACTOR)
s = ledger.summarize([row_for('DYNAMIC', 94, buy(1)), row_for('DYNAMIC', 94, buy(2, state='SUBMITTED', funds=None, fee=None)), row_for('LIVE', 215, buy(3))])
check('repeated_buys_summed_one_ledger', s['confirmed_total'] == ledger.PRIOR + D('11005.5') and s['worst_total'] == ledger.PRIOR + D('16605.5')
      and s['unresolved'] == 1 and s['by_session']['DYNAMIC#94']['buys'] == 2)
s2 = ledger.summarize([dict(row_for('LIVE', 1, buy(1)), state='WEIRD')])
check('unlisted_state_treated_unresolved', s2['unresolved'] == 1)
check('headroom_boundary_exact', ledger.headroom_ok(D('44400')) and not ledger.headroom_ok(D('44400.01')))
check('sell_proceeds_never_restore_budget', 'sell' not in json.dumps(ledger.summarize([row_for('LIVE', 1, buy(1))]), default=str).lower())

# ── 인계 ───────────────────────────────────────────────────────────────
pred = {'status': 'COMPLETE', 'total_gross_buy_cost_including_prior': str(ledger.PRIOR + D('5502.75')), 'cap': '50000'}
lvh = ledger_value([row_for('LIVE', 214, buy(1, 'KRW-ETH'))])
check('handoff_ok_when_complete_and_db_matches', ledger.handoff_check(pred, False, False, lvh)[:2] == (True, 'OK'))
check('handoff_refuses_alive_predecessor', ledger.handoff_check(pred, False, True, lvh)[1] == 'PREDECESSOR_PROCESS_ALIVE')
check('handoff_refuses_error', ledger.handoff_check(pred, True, False, lvh)[1] == 'PREDECESSOR_ERROR_RECORDED')
check('handoff_refuses_incomplete', ledger.handoff_check(None, False, False, lvh)[1] == 'PREDECESSOR_NOT_COMPLETE')
check('handoff_refuses_mismatch', ledger.handoff_check(dict(pred, total_gross_buy_cost_including_prior='9954.18210375'), False, False, lvh)[1] == 'HANDOFF_LEDGER_MISMATCH')
check('handoff_refuses_unresolved', ledger.handoff_check(pred, False, False, ledger_value([row_for('LIVE', 214, buy(1, pending=True))]))[1] == 'UNRESOLVED_BUY_AT_HANDOFF')
check('handoff_refuses_foreign_rows', ledger.handoff_check(pred, False, False, dict(lvh, foreign_buys=1))[1] == 'FOREIGN_BUY_ROWS')
check('handoff_refuses_running_real', ledger.handoff_check(pred, False, False, dict(lvh, real_running=[{'kind': 'LIVE', 'id': 214, 'status': 'RUNNING'}]))[1] == 'REAL_SESSION_RUNNING')
check('handoff_refuses_other_cap', ledger.handoff_check(dict(pred, cap='100000'), False, False, lvh)[1] == 'PREDECESSOR_CAP_MISMATCH')

# ── 판단: DYNAMIC ───────────────────────────────────────────────────────
d = lambda sn, now=100, ctx=CTX: mon.decide('DYNAMIC', sn, ctx, now)
three = [buy(1), sell(2), buy(3, 'KRW-SOL'), sell(4, 'KRW-SOL'), buy(5, 'KRW-ADA')]
check('dynamic_repeated_buys_allowed_with_headroom', d(snap('DYNAMIC', orders=three, prior_rows=PRIOR_ROWS)) is None)
big6 = [{'kind': 'LIVE', 'sid': 214, **buy(1, 'KRW-ETH', funds='5500', fee='0')}] * 6   # 42,954.18 (+매수1건 48,456.93)
big7 = big6 + big6[:1]                                                                   # 48,454.18
check('dynamic_global_headroom_stop', d(snap('DYNAMIC', orders=[buy(9)], prior_rows=big6)) == 'BUDGET_HEADROOM_EXHAUSTED')
check('dynamic_session_budget_stop', d(snap('DYNAMIC', orders=three), ctx=dict(CTX, session_budget=D('16000'))) == 'SESSION_BUDGET_EXHAUSTED')
check('dynamic_unresolved_counts_against_budget', d(snap('DYNAMIC', orders=[buy(1, state='SUBMITTED', funds=None, fee=None)]), ctx=dict(CTX, session_budget=D('11199'))) == 'SESSION_BUDGET_EXHAUSTED')
check('dynamic_excluded_coin_violation', d(snap('DYNAMIC', orders=[buy(1, 'KRW-ETH')])) == 'EXCLUDED_COIN_VIOLATION')
check('dynamic_cost_above_reserve_violation', d(snap('DYNAMIC', orders=[buy(1, funds='5600', fee='3')])) == 'COST_LIMIT_VIOLATION')
check('dynamic_request_above_max_violation', d(snap('DYNAMIC', orders=[buy(1, state='SUBMITTED', requested='5501', funds=None, fee=None)])) == 'COST_LIMIT_VIOLATION')
check('dynamic_unknown_order_stops', d(snap('DYNAMIC', orders=[buy(1, state='UNKNOWN', funds=None, fee=None)])) == 'ORDER_UNKNOWN')
check('dynamic_unknown_sell_stops', d(snap('DYNAMIC', orders=[buy(1), sell(2, state='UNKNOWN', funds=None, fee=None)])) == 'ORDER_UNKNOWN')
check('dynamic_buy_terminal_unproven_stops', d(snap('DYNAMIC', orders=[buy(1, state='FAILED', funds=None, fee=None)])) == 'BUY_TERMINAL_UNPROVEN')
check('dynamic_foreign_running_stops', d(snap('DYNAMIC', running=[{'kind': 'DYNAMIC', 'id': 94, 'status': 'RUNNING'}, {'kind': 'LIVE', 'id': 215, 'status': 'RUNNING'}])) == 'FOREIGN_REAL_RUNNING')
check('dynamic_foreign_spending_stops', d(snap('DYNAMIC', foreign=1)) == 'FOREIGN_SPENDING')
check('dynamic_cap_breach', d(snap('DYNAMIC', orders=[buy(1)], prior_rows=big7 * 2)) == 'CAP_BREACH')
check('dynamic_created_waits_then_rejects', d(snap('DYNAMIC', status='CREATED'), now=30) is None and d(snap('DYNAMIC', status='CREATED'), now=61) == 'START_NOT_CONFIRMED')
check('dynamic_paused_is_not_running', d(snap('DYNAMIC', status='PAUSED')) == 'NOT_RUNNING')
check('dynamic_deadline', d(snap('DYNAMIC'), now=10_000) == 'OBSERVATION_DEADLINE')
check('dynamic_no_decision_finite', d(snap('DYNAMIC', decisions=0), now=4199) is None and d(snap('DYNAMIC', decisions=0), now=4200) == 'NO_DECISION_WITHIN_REGISTERED_GRACE')
check('dynamic_already_stopped', d(snap('DYNAMIC', status='EMERGENCY_STOPPED')) == 'ALREADY_STOPPED')
bad = snap('DYNAMIC')
bad['target']['contract_ok'] = False
check('dynamic_contract_mismatch', d(bad) == 'CONTRACT_MISMATCH')
check('dynamic_bad_cost_raises_not_ignored', raises(d, snap('DYNAMIC', orders=[buy(1, funds='NaN')])) is not None)

# ── 판단: LIVE ─────────────────────────────────────────────────────────
lv = lambda sn, now=100: mon.decide('LIVE', sn, dict(CTX, session_budget=ledger.RESERVE), now)
lb = lambda i, **k: buy(i, 'KRW-BTC', **k)
check('live_two_buys_violation', lv(snap('LIVE', orders=[lb(1), lb(2)])) == 'BUY_LIMIT_VIOLATION')
check('live_natural_exit_settled', lv(snap('LIVE', orders=[lb(1), sell(2, 'KRW-BTC')])) == 'NATURAL_EXIT_SETTLED')
check('live_holding_continues', lv(snap('LIVE', orders=[lb(1)], open_positions=1)) is None)
check('live_headroom_only_before_buy', lv(snap('LIVE', orders=[lb(1)], prior_rows=big6, open_positions=1)) is None
      and lv(snap('LIVE', prior_rows=big7)) == 'BUDGET_HEADROOM_EXHAUSTED')
check('live_wrong_coin_violation', lv(snap('LIVE', orders=[buy(1, 'KRW-XRP')])) == 'EXCLUDED_COIN_VIOLATION')

# ── 종료·대조 (가짜 DB/API) ─────────────────────────────────────────────
GATE_DYN = dict(found='t', target_sid='94', status='STOPPED', trading_mode='REAL', strategy_type=mon.STRATEGY, timeframe='H1',
                initial_capital='10000.00', invest_ratio='0.5500', max_order_type='number', max_order_text='5500',
                exclude_coins_text='["KRW-BTC", "KRW-ETH"]', started='t', stopped_at_set='t', end_mark='END')
for k in dyn_gate_check.COUNTS:
    GATE_DYN[k] = '0'


def gate_text(cols, values):
    return ('|'.join(cols) + '\n' + '|'.join(str(values[k]) for k in cols) + '\n').encode()


class World:
    """가짜 서버. stop_effect: 'ok' | 'ignore' (정지 POST 실패·상태 유지) ; emergency_effect 같은 뜻."""

    def __init__(self, tmp, orders, positions, krw_after='50081.455', residual=None, holdings_after=None,
                 stop_effect='ok', emergency_effect='ok', gate=None):
        self.tmp = tmp
        self.status = 'RUNNING'
        self.orders, self.positions = orders, positions
        self.krw_after, self.residual = D(krw_after), residual or {}
        self.holdings_after = holdings_after if holdings_after is not None else [{'currency': 'APENFT', 'balance': '100', 'locked': '0', 'evalValue': 1}]
        self.stop_effect, self.emergency_effect = stop_effect, emergency_effect
        self.calls = []
        self.gate = gate or GATE_DYN

    def read(self, kind):
        return snap(kind, status=self.status, orders=self.orders, positions=self.positions,
                    running=[{'kind': kind, 'id': mon.SPEC[kind]['sid'], 'status': self.status}] if self.status == 'RUNNING' else [])

    def api(self, method, path):
        self.calls.append((method, path))
        if not safe_api.allowed(method, path):
            raise ValueError('PATH_OR_METHOD_REJECTED')
        if path.endswith('/stop'):
            if self.stop_effect != 'ok':
                raise ValueError('HTTP_NON_SUCCESS')
            self.status = 'STOPPED'
            return {'id': 94, 'status': 'STOPPED'}
        if path.endswith('/emergency-stop'):
            if self.emergency_effect != 'ok':
                raise ValueError('HTTP_NON_SUCCESS')
            self.status = 'EMERGENCY_STOPPED'
            return {'id': 94, 'status': 'EMERGENCY_STOPPED'}
        if 'order-chance' in path:
            coin = path.split('=', 1)[1]
            r = self.residual.get(coin, '0')
            return {'market': {'id': coin}, 'ask_account': {'currency': coin.split('-')[1], 'balance': r, 'locked': '0'},
                    'bid_account': {'currency': 'KRW', 'balance': self.krw_after, 'locked': D(0)}}
        if path.endswith('account/summary'):
            return {'apiKeyConfigured': True, 'holdings': self.holdings_after}
        raise AssertionError(path)

    def sql(self, sql, sid=None, tabular=False):
        if 'end_mark' in sql:
            g = dict(self.gate, status=self.status)
            return gate_text(dyn_gate_check.COLS, g)
        if "'by_signal'" in sql:
            return json.dumps({'total': 7, 'by_signal': {'HOLD': 5, 'BUY': 2}, 'executed': 2, 'blocked_top': [],
                               'coins_evaluated': 10, 'ruleset_hashes': ['abc123'], 'first_at': 'x', 'last_at': 'y'}).encode()
        raise AssertionError('unexpected sql')


def run_finish(world, reason='OBSERVATION_DEADLINE', allow=True, pre_sent=False):
    out = pathlib.Path(world.tmp) / 'out'
    led = pathlib.Path(world.tmp) / 'ledger'
    out.mkdir()
    led.mkdir()
    mon.record(out / 'broker-before.json', {'krw': {'balance': '50000', 'locked': '0'},
                                            'holdings': {'APENFT': {'balance': '100', 'locked': '0', 'eval_krw': '1'}}})
    if pre_sent:
        mon.mark_once(out / 'sent-stop', 'earlier')
    mon.read, mon.api, mon.sql_query, mon.time = world.read, world.api, world.sql, FakeTime()
    err = raises(mon.finish, 'DYNAMIC', out, {'allow_emergency_escalation': allow, 'ledger_dir': str(led)}, reason)
    final = json.loads((out / 'final.json').read_text()) if (out / 'final.json').exists() else None
    return err, final, out, led


ORIG = (mon.read, mon.api, mon.sql_query, mon.time)
DYN_ORDERS = [buy(1, 'KRW-XRP'), sell(2, 'KRW-XRP'),
              buy(3, 'KRW-SOL', state='CANCELLED', funds='3000', fee='1.5', cancel_confirmed=True), sell(4, 'KRW-SOL', funds='2990', fee='1.495')]
DYN_POS = [{'id': 1, 'coin': 'KRW-XRP', 'status': 'CLOSED', 'exit_reason': 'TAKE_PROFIT'},
           {'id': 2, 'coin': 'KRW-SOL', 'status': 'CLOSED', 'exit_reason': 'FORCED_STOP'}]
with tempfile.TemporaryDirectory() as tmp:
    w = World(tmp, DYN_ORDERS, DYN_POS)
    err, f, out, led = run_finish(w)
    check('dynamic_finish_complete_multi_coin', err is None and f and f['status'] == 'COMPLETE' and f['traded_coins'] == ['KRW-SOL', 'KRW-XRP'])
    check('dynamic_cash_matches_order_source', f and f['checks']['cash_order_match'] and D(f['totals']['order_net_pnl']) == D('81.455'))
    check('dynamic_exit_classes', f and f['exit_classes'] == {'natural': 1, 'forced': 1, 'entry_rejected': 0, 'open_or_unknown': 0})
    check('dynamic_stop_sent_once_no_emergency', w.calls.count(('POST', '/api/v1/dynamic-sessions/94/stop')) == 1
          and ('POST', '/api/v1/dynamic-sessions/94/emergency-stop') not in w.calls)
    check('dynamic_every_traded_coin_residual_read', {p for _, p in w.calls if 'order-chance' in p} == {
        '/api/v1/settings/upbit/order-chance?market=KRW-SOL', '/api/v1/settings/upbit/order-chance?market=KRW-XRP'})
    check('complete_leaves_no_block', not list(led.glob('BLOCKED-*')))
with tempfile.TemporaryDirectory() as tmp:
    w = World(tmp, DYN_ORDERS, DYN_POS, stop_effect='ignore')
    err, f, out, led = run_finish(w)
    check('stop_failure_escalates_emergency_once', w.calls.count(('POST', '/api/v1/dynamic-sessions/94/emergency-stop')) == 1
          and w.calls.count(('POST', '/api/v1/dynamic-sessions/94/stop')) == 1 and (out / 'stop-error.json').exists())
    check('emergency_stop_result_needs_review', f and f['status'] == 'REVIEW_REQUIRED' and f['gate'] == 'HOLD' and list(led.glob('BLOCKED-*')))
with tempfile.TemporaryDirectory() as tmp:
    w = World(tmp, DYN_ORDERS, DYN_POS, stop_effect='ignore', emergency_effect='ignore')
    err, f, out, led = run_finish(w)
    check('stop_and_emergency_failure_raises_unconfirmed', err == 'RuntimeError:STOP_UNCONFIRMED' and f is None)
with tempfile.TemporaryDirectory() as tmp:
    w = World(tmp, DYN_ORDERS, DYN_POS, stop_effect='ignore')
    err, f, out, led = run_finish(w, allow=False)
    check('escalation_disabled_no_emergency', err == 'RuntimeError:STOP_UNCONFIRMED'
          and ('POST', '/api/v1/dynamic-sessions/94/emergency-stop') not in w.calls)
with tempfile.TemporaryDirectory() as tmp:
    w = World(tmp, DYN_ORDERS, DYN_POS)
    err, f, out, led = run_finish(w, pre_sent=True)
    check('sent_stop_marker_prevents_resend', ('POST', '/api/v1/dynamic-sessions/94/stop') not in w.calls)
with tempfile.TemporaryDirectory() as tmp:
    w = World(tmp, DYN_ORDERS, DYN_POS, residual={'KRW-SOL': '0.0001'})
    err, f, out, led = run_finish(w)
    check('residual_coin_needs_review_and_blocks', f and f['status'] == 'REVIEW_REQUIRED' and not f['checks']['traded_residual_zero'] and list(led.glob('BLOCKED-*')))
with tempfile.TemporaryDirectory() as tmp:
    w = World(tmp, DYN_ORDERS, DYN_POS, krw_after='50081.454')
    err, f, out, led = run_finish(w)
    check('cash_mismatch_needs_review', f and f['status'] == 'REVIEW_REQUIRED' and not f['checks']['cash_order_match'])
with tempfile.TemporaryDirectory() as tmp:
    w = World(tmp, DYN_ORDERS, DYN_POS, holdings_after=[{'currency': 'APENFT', 'balance': '99', 'locked': '0'}])
    err, f, out, led = run_finish(w)
    check('baseline_holding_change_needs_review', f and not f['checks']['holdings_unchanged'])
with tempfile.TemporaryDirectory() as tmp:
    w = World(tmp, DYN_ORDERS, DYN_POS, holdings_after=[{'currency': 'APENFT', 'balance': '100.000', 'locked': '0'}])
    err, f, out, led = run_finish(w)
    check('holding_scale_difference_is_same_quantity', f and f['checks']['holdings_unchanged'])
with tempfile.TemporaryDirectory() as tmp:
    w = World(tmp, DYN_ORDERS, DYN_POS)
    err, f, out, led = run_finish(w, reason='ORDER_UNKNOWN')
    check('violation_reason_never_complete', f and f['status'] == 'REVIEW_REQUIRED' and not f['checks']['reason_not_violation'])
with tempfile.TemporaryDirectory() as tmp:
    w = World(tmp, [buy(1, 'KRW-XRP'), sell(2, 'KRW-XRP', pending=True)], DYN_POS[:1], krw_after='50097.25')
    err, f, out, led = run_finish(w)
    check('unsettled_sell_never_counted_as_pnl', f is None and err == 'RuntimeError:CLOSING_UNCONFIRMED' or (f and not f['checks']['cash_order_match']))
with tempfile.TemporaryDirectory() as tmp:
    w = World(tmp, DYN_ORDERS, DYN_POS, gate=dict(GATE_DYN, excluded_coin_buys='1'))
    err, f, out, led = run_finish(w)
    check('gate_fail_needs_review', f and f['gate'] == 'FAIL' and f['status'] == 'REVIEW_REQUIRED')

# 감시기 실패 경로 — armed 뒤 읽기 실패 → 정지 1회·차단·미완료
with tempfile.TemporaryDirectory() as tmp:
    w = World(tmp, [], [])
    w.status = 'CREATED'
    calls = {'n': 0}

    def flaky(kind):
        calls['n'] += 1
        if calls['n'] == 3:
            raise RuntimeError('READ_FAILED')
        if calls['n'] == 2:
            w.status = 'RUNNING'
        return World.read(w, kind)
    cfgp = pathlib.Path(tmp) / 'cfg.json'
    led = pathlib.Path(tmp) / 'ledger'
    led.mkdir()
    cfgp.write_text(json.dumps({'kind': 'DYNAMIC', 'sid': 94, 'observe_seconds': 3600, 'session_budget': '30000',
                                'no_decision_grace_seconds': 4200, 'output': str(pathlib.Path(tmp) / 'o'), 'ledger_dir': str(led),
                                'allow_emergency_escalation': True}))
    w.holdings_after = [{'currency': 'APENFT', 'balance': '100', 'locked': '0'}]
    mon.check_pins = lambda: None
    mon.read, mon.api, mon.sql_query, mon.time = flaky, w.api, w.sql, FakeTime()
    err = raises(mon.main, str(cfgp))
    o = pathlib.Path(tmp) / 'o'
    check('read_failure_after_arm_stops_once_and_blocks', err == 'RuntimeError:READ_FAILED' and w.calls.count(('POST', '/api/v1/dynamic-sessions/94/stop')) == 1
          and json.loads((o / 'error.json').read_text())['status'] == 'INCOMPLETE' and list(led.glob('BLOCKED-*')))

# 보조 감시 — heartbeat 정지 시 1회 정지, final 이 있으면 아무것도 보내지 않는다
for name, with_final in (('watchdog_fires_on_stale_heartbeat', False), ('watchdog_silent_after_final', True)):
    with tempfile.TemporaryDirectory() as tmp:
        w = World(tmp, [], [])
        o = pathlib.Path(tmp) / 'o'
        o.mkdir()
        led = pathlib.Path(tmp) / 'ledger'
        led.mkdir()
        mon.record(o / 'armed.json', {})
        mon.record(o / 'heartbeat.json', {})
        if with_final:
            mon.record(o / 'final.json', {'status': 'COMPLETE'})
        cfgp = pathlib.Path(tmp) / 'cfg.json'
        cfgp.write_text(json.dumps({'kind': 'DYNAMIC', 'sid': 94, 'observe_seconds': 3600, 'session_budget': '30000',
                                    'no_decision_grace_seconds': 4200, 'output': str(o), 'ledger_dir': str(led), 'allow_emergency_escalation': True}))
        ft = FakeTime()
        ft.t = (o / 'heartbeat.json').stat().st_mtime - 1.8e9 + 200
        mon.read, mon.api, mon.sql_query, mon.time = w.read, w.api, w.sql, ft
        mon.watchdog(str(cfgp))
        sent = w.calls.count(('POST', '/api/v1/dynamic-sessions/94/stop'))
        check(name, (sent == 0 and not list(led.glob('BLOCKED-*'))) if with_final else (sent == 1 and list(led.glob('BLOCKED-*'))))
mon.read, mon.api, mon.sql_query, mon.time = ORIG

# ── API 허용 범위 ───────────────────────────────────────────────────────
A = safe_api.allowed
check('api_allows_registered_start_stop', A('POST', '/api/v1/trading/sessions/215/start') and A('POST', '/api/v1/dynamic-sessions/94/stop')
      and A('POST', '/api/v1/dynamic-sessions/94/emergency-stop'))
check('api_rejects_create_and_other_ids', not A('POST', '/api/v1/trading/sessions') and not A('POST', '/api/v1/dynamic-sessions')
      and not A('POST', '/api/v1/trading/sessions/203/start') and not A('POST', '/api/v1/dynamic-sessions/95/start')
      and not A('POST', '/api/v1/trading/sessions/215/emergency-stop'))
check('api_rejects_direct_order_and_injection', not A('POST', '/api/v1/settings/upbit/test-order')
      and not A('GET', '/api/v1/settings/upbit/order-chance?market=KRW-BTC&x=1') and not A('GET', '/api/v1/settings/upbit/order-chance?market=krw-btc'))
check('api_allows_any_coin_residual_read', A('GET', '/api/v1/settings/upbit/order-chance?market=KRW-XRP') and A('GET', '/api/v1/account/summary'))


class Resp:
    status = 200

    def __init__(self, body):
        self.body = body

    def read(self):
        return json.dumps(self.body).encode()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


check('api_summary_error_in_success_envelope_rejected', raises(safe_api.request, 'GET', '/api/v1/account/summary', 'tok',
      lambda req, timeout: Resp({'success': True, 'data': {'apiKeyConfigured': True, 'error': 'x'}})) is not None)
check('api_application_error_rejected', raises(safe_api.request, 'POST', '/api/v1/dynamic-sessions/94/stop', 'tok',
      lambda req, timeout: Resp({'success': False, 'data': None})) is not None)

# ── 게이트 판정기 ───────────────────────────────────────────────────────
with tempfile.TemporaryDirectory() as tmp:
    t = pathlib.Path(tmp)
    (t / 'rc').write_text('0\n')
    (t / 'reg').write_text(mon.REGISTRATION['DYNAMIC'])

    def jd(values):
        (t / 'g').write_bytes(gate_text(dyn_gate_check.COLS, values))
        return dyn_gate_check.judge(str(t / 'g'), str(t / 'rc'), str(t / 'reg'))[0]
    check('dyn_gate_pass', jd(GATE_DYN) == 'PASS')
    check('dyn_gate_many_buys_still_pass', jd(dict(GATE_DYN, buy_rows='7', sell_rows='7')) == 'PASS')
    check('dyn_gate_emergency_hold', jd(dict(GATE_DYN, status='EMERGENCY_STOPPED')) == 'HOLD')
    check('dyn_gate_unproven_hold', jd(dict(GATE_DYN, unproven_terminal='1')) == 'HOLD')
    check('dyn_gate_excluded_buy_fail', jd(dict(GATE_DYN, excluded_coin_buys='1')) == 'FAIL')
    check('dyn_gate_open_position_fail', jd(dict(GATE_DYN, open_or_residual_positions='1')) == 'FAIL')
    check('dyn_gate_changed_params_fail', jd(dict(GATE_DYN, exclude_coins_text='["KRW-BTC"]')) == 'FAIL' and jd(dict(GATE_DYN, max_order_text='9950')) == 'FAIL')
    check('dyn_gate_running_fail', jd(dict(GATE_DYN, status='RUNNING')) == 'FAIL')
    (t / 'g').write_bytes(gate_text(dyn_gate_check.COLS, GATE_DYN)[:-20])
    check('dyn_gate_partial_output_fail', dyn_gate_check.judge(str(t / 'g'), str(t / 'rc'), str(t / 'reg'))[0] == 'FAIL')
    live = {k: '0' for k in gate_check.COUNTS}
    live.update(found='t', target_sid='215', status='STOPPED', session_type='REAL', strategy_type=mon.STRATEGY, coin_pair='KRW-BTC',
                timeframe='H1', initial_capital='10000', invest_ratio='0.55', max_investment='5500', max_entries_type='number',
                max_entries_text='1', started='t', stopped_at_set='t', buy_rows='1', end_mark='END')
    (t / 'g').write_bytes(gate_text(gate_check.COLS, live))
    (t / 'reg').write_text(mon.REGISTRATION['LIVE'])
    check('live_gate_v4_unchanged_accepts_btc_registration', gate_check.judge(str(t / 'g'), str(t / 'rc'), str(t / 'reg'))[0] == 'PASS')
    (t / 'g').write_bytes(gate_text(gate_check.COLS, dict(live, coin_pair='KRW-ETH')))
    check('live_gate_rejects_eth_for_215', gate_check.judge(str(t / 'g'), str(t / 'rc'), str(t / 'reg'))[0] == 'FAIL')

# ── 결과표 ─────────────────────────────────────────────────────────────
base = {'kind': 'DYNAMIC', 'sid': 94, 'strategy': mon.STRATEGY, 'timeframe': 'H1', 'product': mon.PRODUCT, 'status': 'COMPLETE',
        'reason': 'OBSERVATION_DEADLINE', 'buy_count': 0, 'sell_count': 0, 'totals': {'order_net_pnl': '0'}, 'checks': {'cash_order_match': True},
        'decisions': {'total': 40, 'ruleset_hashes': ['abc']}, 'traded_coins': []}
check('results_no_trade_distinct_from_no_data', res.outcome(base) == '거래 없음(판단 있음·매수 0)'
      and res.outcome(dict(base, reason='NO_DECISION_WITHIN_REGISTERED_GRACE', decisions={'total': 0})) == '데이터 미확정(판단 기록 없음)')
check('results_review_pnl_unconfirmed', res.row(dict(base, status='REVIEW_REQUIRED', buy_count=1))['realized_pnl'] == '미확정')
md = res.render([res.row(base)])
check('results_external_row_separate', '합산 제외' in md and '확정 손익 합계(앱 전략 1건)' in md)

# ── 실행 설정 경계 ──────────────────────────────────────────────────────
good = {'cases': [{'kind': 'LIVE', 'sid': 215, 'observe_seconds': 7200, 'no_decision_grace_seconds': 480, 'session_budget': '5600'},
                  {'kind': 'DYNAMIC', 'sid': 94, 'observe_seconds': 21600, 'no_decision_grace_seconds': 4200, 'session_budget': '22400'}],
        'not_after_epoch': 2000.0, 'backend_started_at': '2026-11-28T03:10:38.948790758Z', 'allow_emergency_escalation': True}
check('config_good_accepted', raises(runner.validate_config, good, 1000.0) is None)
for name, mut in [('config_rejects_other_sid', lambda g: g['cases'][1].update(sid=95)),
                  ('config_rejects_duplicate_kind', lambda g: g['cases'].append(copy.deepcopy(g['cases'][0]))),
                  ('config_rejects_live_budget_not_one_reserve', lambda g: g['cases'][0].update(session_budget='11200')),
                  ('config_rejects_dynamic_budget_above_cap', lambda g: g['cases'][1].update(session_budget='50001')),
                  ('config_rejects_long_observation', lambda g: g['cases'][1].update(observe_seconds=50000)),
                  ('config_rejects_stale_not_after', lambda g: g.update(not_after_epoch=999.0)),
                  ('config_rejects_missing_escalation_flag', lambda g: g.pop('allow_emergency_escalation'))]:
    g = copy.deepcopy(good)
    mut(g)
    check(name, raises(runner.validate_config, g, 1000.0) is not None)

out = ROOT / 'test-results.json'
if out.exists():
    raise SystemExit('EXISTING_RESULT')
out.write_text(json.dumps(RESULTS, indent=1) + '\n', encoding='utf-8')
failed = [r['case'] for r in RESULTS if not r['pass']]
print(sum(r['pass'] for r in RESULTS), '/', len(RESULTS), 'boundaries; no network, DB or orders')
if failed:
    print('FAILED:', failed)
raise SystemExit(1 if failed else 0)
