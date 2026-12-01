"""원인 집계기 직접 경계 시험 — 파일·합성 입력만. python -I test_cause.py

합성 입력(Synthetic*)과 보존된 실제 12-01 종료 요약(RealFiles)을 구분한다. 네트워크·SSH·DB 호출은 막는다.
"""
import copy
import json
import pathlib
import socket
import subprocess
import sys
import tempfile
import unittest
from decimal import Decimal as D

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


def _forbidden(*a, **k):
    raise AssertionError('EXTERNAL_CALL_ATTEMPTED')


subprocess.run = subprocess.Popen = socket.create_connection = _forbidden
import cause_summary as cs  # noqa: E402

U, C, NA = cs.UNCOLLECTED, cs.UNCONFIRMED, cs.NOT_APPLICABLE


def o(oid, side, state='FILLED', fee='2.5', funds='5000', pending=False, sell_applied=None):
    return {'id': oid, 'side': side, 'state': state, 'fee': fee, 'funds': funds, 'pending': pending, 'coin': 'KRW-XRP',
            'sell_applied': (side == 'SELL') if sell_applied is None else sell_applied, 'created_at': '2026-12-01T00:00:00+00:00'}


def doc(decisions=None, orders=None, positions=None, reason='OBSERVATION_DEADLINE', cash=None):
    of = {'strategy': 'S', 'timeframe': 'H1', 'status': 'COMPLETE', 'gate': 'PASS', 'reason': reason,
          'decisions': decisions, 'orders': orders, 'positions': positions,
          'reconcile_detail': {'cash': cash} if cash else None, 'at': 'x'}
    return {'observer_final': of, 'dyn94': {'started_epoch': '1796088784.369889'}}


class SyntheticBoundaries(unittest.TestCase):
    def test_no_input_is_uncollected_not_zero(self):
        s = cs.from_pair_server_status({}, 'X')
        for stage in ('evaluations', 'approval', 'orders', 'exits'):
            vals = [v for k, v in s[stage].items() if k not in ('detail',)]
            self.assertNotIn(0, vals, stage)
            self.assertTrue(all(v == U for v in vals), (stage, vals))
        self.assertEqual(s['money']['stored_realized_pnl'], U)
        self.assertEqual(s['money']['cash_delta_incl_fees'], U)

    def test_normal_no_trade_counts_zero_only_from_source(self):
        s = cs.from_pair_server_status(doc({'total': 10, 'by_signal': {'HOLD': 10}, 'executed': 0, 'blocked_top': [],
                                            'coins_evaluated': 4}, [], []), 'X')
        self.assertEqual((s['evaluations']['BUY'], s['evaluations']['SELL'], s['evaluations']['HOLD']), (0, 0, 10))
        self.assertEqual(s['orders']['rows'], 0)
        self.assertEqual(s['exits']['natural'], 0)
        self.assertEqual(s['approval']['normal_protective'], 0)
        self.assertTrue(s['approval']['buy_signal_accounted'])

    def test_incomplete_signal_breakdown_is_unconfirmed(self):
        sig = cs.signals({'total': 10, 'by_signal': {'HOLD': 7}})
        self.assertEqual(sig['BUY'], C)
        self.assertEqual(sig['SELL'], C)

    def test_candidates_uncollected_listed_as_additional_source(self):
        s = cs.from_pair_server_status(doc({'total': 1, 'by_signal': {'HOLD': 1}, 'blocked_top': [], 'executed': 0}, [], []), 'X')
        need = cs.additional_sources([s])
        self.assertIn({'session': 'X', 'stage': 'selection', 'field': 'candidates'}, need)
        self.assertIn({'session': 'X', 'stage': 'input', 'field': 'missing_intervals'}, need)

    def test_protective_vs_other_blocks_and_truncation(self):
        d = {'total': 5, 'by_signal': {'BUY': 4, 'HOLD': 1}, 'executed': 1,
             'blocked_top': [{'n': 2, 'reason': 'BLACK_SWAN_GUARD 발동 — x'}, {'n': 1, 'reason': 'INSUFFICIENT_KRW y'}]}
        b = cs.blocks(d, 4)
        self.assertEqual((b['normal_protective'], b['other']), (2, 1))
        self.assertTrue(b['buy_signal_accounted'])
        d['blocked_top'] = [{'n': 1, 'reason': 'R%d' % i} for i in range(5)]
        b = cs.blocks(d, 4)
        self.assertEqual((b['normal_protective'], b['other']), (C, C))      # 상위 5개로 잘렸을 수 있다

    def test_unknown_and_unsettled_orders(self):
        r = cs.orders([o(1, 'BUY', 'UNKNOWN', fee=None), o(2, 'BUY', pending=True), o(3, 'SELL', sell_applied=False),
                       o(4, 'BUY', 'SUBMITTED', fee=None), o(5, 'BUY', 'WEIRD')])
        self.assertEqual(r['unknown'], 2)
        self.assertEqual(r['unsettled'], 3)

    def test_forced_vs_natural_exit(self):
        ps = [{'status': 'CLOSED', 'exit_reason': 'FORCED_STOP'}, {'status': 'CLOSED', 'exit_reason': 'STOP_LOSS'},
              {'status': 'OPEN', 'exit_reason': None}]
        e = cs.exits(ps, 'OBSERVATION_DEADLINE')
        self.assertEqual((e['natural'], e['forced_operational'], e['forced_safety'], e['open']), (1, 1, 0, 1))
        e = cs.exits(ps, 'WATCHDOG_LOST')
        self.assertEqual((e['forced_operational'], e['forced_safety']), (0, 1))
        e = cs.exits(ps, None)
        self.assertEqual(e['forced_unknown_reason'], 1)
        self.assertEqual(e['natural'], 1)        # 강제 청산을 자연으로 옮기지 않는다

    def test_fee_correction_not_double_counted(self):
        r = cs.orders([o(1, 'BUY', fee='2.75'), o(1, 'BUY', fee='2.74999961'), o(2, 'SELL', fee='2.72087708')])
        self.assertEqual(r['rows'], 2)
        self.assertEqual(r['duplicate_rows_collapsed'], 1)
        self.assertEqual(r['fees'], {'buy': '2.74999961', 'sell': '2.72087708'})

    def test_different_denominators_not_combined(self):
        a = cs.from_pair_server_status(doc({'total': 25, 'by_signal': {'BUY': 3, 'HOLD': 22}, 'blocked_top': [], 'executed': 3}, [], []), 'D')
        b = cs.from_live_points([{'at': 't', 'status': 'RUNNING', 'orders': 0}], 'L')
        res = {'sessions': [a, b]}
        self.assertNotEqual(a['evaluation_unit'], b['evaluation_unit'])
        with tempfile.TemporaryDirectory() as t:
            p = pathlib.Path(t)
            (p / 'a.json').write_text(json.dumps(doc({'total': 1, 'by_signal': {'HOLD': 1}, 'blocked_top': [], 'executed': 0}, [], [])))
            import hashlib
            h = hashlib.sha256((p / 'a.json').read_bytes()).hexdigest()
            (p / 'b.json').write_text(json.dumps({'at': 't', 'db': {'live203': 'RUNNING', 'live203_orders': 0}}))
            hb = hashlib.sha256((p / 'b.json').read_bytes()).hexdigest()
            r = cs.build({'day': 'x', 'inputs': [{'label': 'D', 'adapter': 'pair_server_status', 'path': 'a.json', 'sha256': h},
                                                 {'label': 'L', 'adapter': 'live_points', 'picks': ['deploy_sample'],
                                                  'paths': ['b.json'], 'sha256': [hb]}]}, p)
        self.assertIsInstance(r['combined']['evaluations'], str)
        self.assertIn('합산하지 않음', r['combined']['evaluations'])
        self.assertTrue(r['calendar_month'].startswith(C))
        self.assertEqual(len(res['sessions']), 2)

    def test_stored_pnl_and_cash_delta_kept_separate(self):
        ps = [{'status': 'CLOSED', 'exit_reason': 'FORCED_STOP', 'realized_pnl': '-60.96595208'}]
        m = cs.money(ps, {'cash': {'actual_delta': '-63.71595169', 'diff': '0E-8'}})
        self.assertEqual((m['stored_realized_pnl'], m['cash_delta_incl_fees']), ('-60.96595208', '-63.71595169'))
        m = cs.money(ps, {'cash': {'actual_delta': '-63.71595169', 'diff': '1'}})
        self.assertEqual(m['cash_delta_incl_fees'], C)                     # 대조 불일치면 확정하지 않는다
        m = cs.money([{'status': 'CLOSED', 'realized_pnl': None}], None)
        self.assertEqual((m['stored_realized_pnl'], m['cash_delta_incl_fees']), (C, U))

    def test_live_points_no_trade_not_written_as_zero_cash(self):
        s = cs.from_live_points([{'at': 't1', 'status': 'RUNNING', 'orders': 0}, {'at': 't2', 'status': 'RUNNING', 'orders': 0}], 'L')
        self.assertTrue(s['money']['cash_delta_incl_fees'].startswith(NA))
        self.assertEqual(s['evaluations']['total'], U)
        self.assertEqual(s['interval']['effective_seconds'], C)
        s = cs.from_live_points([{'at': 't1', 'status': 'RUNNING', 'orders': None}], 'L')
        self.assertEqual(s['orders']['rows'], U)                           # 주문 수가 없으면 0 으로 쓰지 않는다

    def test_hash_mismatch_refused(self):
        with tempfile.TemporaryDirectory() as t:
            p = pathlib.Path(t)
            (p / 'a.json').write_text('{}')
            with self.assertRaises(RuntimeError):
                cs.build({'day': 'x', 'inputs': [{'label': 'D', 'adapter': 'pair_server_status', 'path': 'a.json', 'sha256': '0' * 64}]}, p)


class RealFiles(unittest.TestCase):
    """보존된 실제 12-01 종료 요약(합성 아님). 원문 파일 해시는 sources-20261201.json 에 고정."""

    def test_20261201_preserved_sources(self):
        src = HERE / 'sources-20261201.json'
        s = json.loads(src.read_text(encoding='utf-8'))
        r = cs.build(s, (src.parent / s['base']).resolve())
        d94 = next(x for x in r['sessions'] if x['session'] == 'DYNAMIC94')
        l203 = next(x for x in r['sessions'] if x['session'] == 'LIVE203')
        self.assertFalse(r['synthetic'])
        self.assertEqual((d94['evaluations']['total'], d94['evaluations']['BUY'], d94['evaluations']['HOLD']), (25, 3, 22))
        self.assertEqual((d94['approval']['normal_protective'], d94['approval']['other'], d94['approval']['executed']), (2, 0, 1))
        self.assertEqual((d94['orders']['buy'], d94['orders']['sell'], d94['orders']['unknown'], d94['orders']['unsettled']), (1, 1, 0, 0))
        self.assertEqual((d94['exits']['natural'], d94['exits']['forced_operational']), (0, 1))
        self.assertEqual(d94['exits']['stop_reason'], 'OBSERVATION_DEADLINE')
        self.assertEqual(d94['money']['stored_realized_pnl'], '-60.96595208')
        self.assertEqual(d94['money']['cash_delta_incl_fees'], '-63.71595169')
        self.assertEqual(l203['evaluations']['total'], U)
        self.assertEqual(len(l203['interval']['observed_running_points']), 3)
        self.assertEqual(l203['selection']['candidates'], NA)


if __name__ == '__main__':
    unittest.main(verbosity=2)
