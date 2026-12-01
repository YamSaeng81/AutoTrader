"""R4 새 경계 + 보존 12-01 원천 1건. 외부 호출 0. python -I test_r4.py

원천 폴더는 R4_SRC 환경변수(기본: 이 폴더 = 수정 사본). 수정 전 원본(../../cause-summary-20261201)에도 같은 시험을 돌려
결함 재현을 남긴다. 기존 test_cause.py 13건과 원본 파일은 바꾸지 않는다.
"""
import json
import os
import pathlib
import socket
import subprocess
import sys
import unittest
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
SRC = pathlib.Path(os.environ.get('R4_SRC') or HERE).resolve()
EVIDENCE = HERE.parent.parent
sys.path.insert(0, str(SRC))


def _forbidden(*a, **k):
    raise AssertionError('EXTERNAL_CALL_ATTEMPTED')


subprocess.run = subprocess.Popen = urllib.request.urlopen = socket.create_connection = _forbidden

import cause_summary as c  # noqa: E402

U = c.UNCONFIRMED


def row(**kw):
    o = {'id': 1, 'side': 'BUY', 'state': 'FILLED', 'pending': False, 'sell_applied': False, 'fee': '1', 'funds': '100', 'volume': '1'}
    o.update(kw)
    return o


class SummaryReproBoundaries(unittest.TestCase):
    """총괄 repro_summary.py 의 두 입력 그대로."""

    def test_missing_settlement_fields_not_zero(self):
        r = c.orders([dict(id=1, side='SELL', state='FILLED', fee='1')])
        self.assertNotEqual(r['unsettled'], 0)
        self.assertEqual(r['unsettled'], U)
        self.assertEqual(r['settlement_fields_missing_rows'], 1)

    def test_unknown_position_status_not_zero_pnl(self):
        m = c.money([dict(status='UNKNOWN', realized_pnl='1')], None)
        self.assertNotEqual(m['stored_realized_pnl'], '0')
        self.assertEqual(m['stored_realized_pnl'], U)
        self.assertEqual(m['positions_status_unknown'], 1)


class SettlementFields(unittest.TestCase):
    def test_pending_missing_on_buy_is_unconfirmed(self):
        o = row()
        del o['pending']
        self.assertEqual(c.orders([o])['unsettled'], U)

    def test_pending_non_bool_is_unconfirmed(self):
        self.assertEqual(c.orders([row(pending='false')])['unsettled'], U)

    def test_sell_applied_missing_only_matters_for_filled_sell(self):
        b = row()
        del b['sell_applied']
        self.assertEqual(c.orders([b])['unsettled'], 0)                # BUY 는 sell_applied 를 보지 않는다
        s = row(side='SELL')
        del s['sell_applied']
        self.assertEqual(c.orders([s])['unsettled'], U)

    def test_proven_unsettled_counted_alongside_unknown(self):
        r = c.orders([row(id=1, state='SUBMITTED'), dict(id=2, side='SELL', state='FILLED', pending=False)])
        self.assertEqual(r['unsettled'], U)
        self.assertEqual(r['unsettled_proven_rows'], 1)
        self.assertEqual(r['settlement_fields_missing_rows'], 1)

    def test_all_fields_present_settled_is_zero(self):
        r = c.orders([row(id=1), row(id=2, side='SELL', sell_applied=True)])
        self.assertEqual(r['unsettled'], 0)

    def test_row_shape_rejected(self):
        for bad in ([{'side': 'BUY', 'state': 'FILLED'}], [{'id': 1, 'side': None}], ['x']):
            with self.assertRaises(ValueError):
                c.orders(bad)


class PositionStatus(unittest.TestCase):
    def test_unknown_status_separates_confirmed_part(self):
        m = c.money([dict(status='CLOSED', realized_pnl='-60.5'), dict(status='UNKNOWN', realized_pnl='99')], None)
        self.assertEqual(m['stored_realized_pnl'], U)
        self.assertEqual(m['stored_realized_pnl_confirmed_part'], '-60.5')     # 불명 행의 99 를 넣지 않는다

    def test_none_status_is_unknown(self):
        m = c.money([dict(status=None, realized_pnl=None)], None)
        self.assertEqual(m['stored_realized_pnl'], U)

    def test_closed_missing_pnl_unconfirmed_with_part(self):
        m = c.money([dict(status='CLOSED', realized_pnl='5'), dict(status='CLOSED', realized_pnl=None)], None)
        self.assertEqual(m['stored_realized_pnl'], U)
        self.assertEqual(m['stored_realized_pnl_confirmed_part'], '5')

    def test_open_positions_do_not_block_closed_sum(self):
        m = c.money([dict(status='CLOSED', realized_pnl='5'), dict(status='OPEN', realized_pnl=None)], None)
        self.assertEqual(m['stored_realized_pnl'], '5')


class Submission(unittest.TestCase):
    def test_intent_ready_only_is_not_submitted(self):
        r = c.orders([row(state='INTENT_READY', pending=True, funds=None, fee=None, volume=None)])
        self.assertEqual(r['rows'], 1)
        self.assertEqual(r['external_submitted'], 0)
        self.assertEqual(r['intent_only_rows'], 1)

    def test_record_count_differs_from_submission(self):
        rs = [row(id=1), row(id=2, state='SUBMITTING', pending=True), row(id=3, state='FAILED', failure_code='RISK_REJECTED',
                                                                            funds=None, fee=None, volume=None)]
        r = c.orders(rs)
        self.assertEqual(r['rows'], 3)
        self.assertEqual(r['external_submitted'], 1)
        self.assertEqual(r['not_submitted_proven_rows'], 1)

    def test_unknown_or_unfilled_cancel_is_unconfirmed(self):
        for o in (row(state='UNKNOWN', pending=True), row(state='CANCELLED', volume='0', funds=None, fee=None),
                  row(state='FAILED', failure_code='EXCHANGE_REJECTED', funds=None, fee=None, volume=None)):
            r = c.orders([o])
            self.assertEqual(r['external_submitted'], U, o)
            self.assertEqual(r['submission_unconfirmed_rows'], 1)

    def test_partially_filled_cancel_is_submitted(self):
        self.assertEqual(c.orders([row(state='CANCELLED', volume='0.5')])['external_submitted'], 1)


class Preserved20261201(unittest.TestCase):
    """보존 12-01 원천 1건 — 기존 실제 수치는 그대로여야 한다(새 칸만 추가)."""

    def test_existing_numbers_unchanged(self):
        src = EVIDENCE / 'cause-summary-20261201' / 'sources-20261201.json'
        sources = json.loads(src.read_text(encoding='utf-8'))
        new = c.build(sources, (src.parent / sources['base']).resolve())
        old = json.loads((EVIDENCE / 'cause-summary-20261201' / 'summary-20261201.json').read_text(encoding='utf-8'))
        for ns, os_ in zip(new['sessions'], old['sessions']):
            for stage in ('orders', 'money', 'exits', 'evaluations', 'approval'):
                for k, v in os_[stage].items():
                    self.assertEqual(json.loads(json.dumps(ns[stage][k], default=str)), v, (ns['session'], stage, k))
        d94 = new['sessions'][0]
        self.assertEqual(d94['orders']['external_submitted'], 2)
        self.assertEqual(d94['orders']['settlement_fields_missing_rows'], 0)
        self.assertEqual(d94['money']['positions_status_unknown'], 0)
        self.assertEqual(new['inputs'], old['inputs'])


if __name__ == '__main__':
    print('R4_SRC=' + ('.(fixed copy)' if SRC == HERE else str(SRC.relative_to(EVIDENCE))))
    unittest.main(verbosity=2)
