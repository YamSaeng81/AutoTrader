"""R1 새 경계 — 조용하지 않은 자정 대조. 외부 호출 0. python -I test_r1_quiescent.py

원천 폴더는 R1_SRC 환경변수로 고른다(기본: 이 폴더 = 수정 사본). 같은 시험을 수정 전 후보
(../../dynamic94-continuous-20261201)에 돌려 결함 재현을, 이 폴더에 돌려 수정 확인을 남긴다.
하네스(World·Clock·Base)는 그 원천 폴더의 test_cont.py 를 그대로 import 한다(subprocess/urlopen 차단 포함).
"""
import json
import os
import pathlib
import socket
import sys
import tempfile
import unittest
from decimal import Decimal as D

HERE = pathlib.Path(__file__).resolve().parent
SRC = pathlib.Path(os.environ.get('R1_SRC') or HERE).resolve()
sys.path.insert(0, str(SRC))

import test_cont as h  # noqa: E402   (import 시 subprocess.run/Popen·urlopen 을 예외로 막는다)
import cont_monitor as cm  # noqa: E402
import pair_ledger as pl  # noqa: E402
import pair_monitor as base  # noqa: E402

socket.create_connection = h._forbidden


def verdict_of(rec):
    vals = [rec[k] for k in ('cash', 'krw_locked', 'btc_vs_live203', 'other_holdings')]
    return pl.MISMATCH if pl.MISMATCH in vals else (pl.DEFERRED if pl.DEFERRED in vals else pl.MATCH)


class RotationRepro(unittest.TestCase):
    """총괄 repro_rotation.py 와 같은 입력(계좌 SOL 도착, DB 포지션·주문 미반영, quiescent=false)."""

    def run_case(self, after):
        before = dict(krw=dict(balance='10000', locked='0'), holdings={}, orders=[], quiescent=True)
        saved = cm.capture_once
        cm.capture_once = lambda since: after
        try:
            with tempfile.TemporaryDirectory() as tmp:
                p = pathlib.Path(tmp)
                (p / 'baseline.json').write_text(json.dumps(before))
                return cm.reconcile_now(p, {'since_iso': '2026-12-02T00:00:00Z'})
        finally:
            cm.capture_once = saved

    def after(self, **kw):
        a = dict(krw=dict(balance='4500', locked='0'), holdings={'SOL': dict(balance='1', locked='0')}, orders=[],
                 quiescent=False, live203_open_btc=D(0), snapshot={'target': {'positions': []}})
        a.update(kw)
        return a

    def test_sol_arrived_db_not_settled_is_full_deferred(self):
        rec = self.run_case(self.after())
        self.assertEqual(verdict_of(rec), pl.DEFERRED, rec)
        self.assertEqual(rec['other_holdings'], pl.DEFERRED)

    def test_quiescent_missing_is_not_treated_as_quiet(self):
        a = self.after()
        del a['quiescent']
        rec = self.run_case(a)
        self.assertEqual(verdict_of(rec), pl.DEFERRED, rec)

    def test_quiescent_truthy_non_bool_is_not_quiet(self):
        rec = self.run_case(self.after(quiescent='true'))
        self.assertEqual(verdict_of(rec), pl.DEFERRED, rec)

    def test_quiet_unledgered_sol_is_mismatch(self):
        rec = self.run_case(self.after(quiescent=True, krw=dict(balance='10000', locked='0')))
        self.assertEqual(rec['other_holdings'], pl.MISMATCH, rec)


class MidnightLoop(h.Base):
    """감시 반복 안에서: 일시 진행 구간은 정지 POST 0, 정적 확정 불일치는 정지 1회."""

    def start_near_midnight(self, before_midnight=30):
        cfg, cv = self.arm()
        self.clock.t = h.NEAR_MIDNIGHT - before_midnight
        self.w.api('POST', base.START)
        self.w.decide_now()
        ctx, view = cv
        ctx['armed_wall'] = self.clock.wall()
        return cfg, ctx, view

    def sol_buy_phases(self):
        """#95 SOL 매수: 거래소 반영(DB 미반영) → 부분 체결 → 정산 완료. 세 단계 모두 같은 현금·잔량 경로."""
        w = self.w
        oid = w.next_oid
        w.next_oid += 1
        total_funds, total_fee, total_vol = D('5499.00000000'), D('2.74950000'), D('0.02500000')
        half_funds, half_fee, half_vol = D('2749.50000000'), D('1.37475000'), D('0.01250000')

        def phase_submitted():          # 총괄 repro 경계: 계좌에 SOL 일부 도착, DB 주문은 SUBMITTED·체결 필드 없음
            w.t['orders'].append(h.order(oid, 'BUY', 'KRW-SOL', None, None, None, state='SUBMITTED', pending=True))
            w.t['active_orders'] = 1
            w.krw['balance'] -= half_funds + half_fee
            w.coins['SOL'] = half_vol

        def phase_partial():            # 부분 체결 반영, 회계 대기
            o = [x for x in w.t['orders'] if x['id'] == oid][0]
            o.update(state='PARTIAL_FILLED', funds=half_funds, fee=half_fee, volume=half_vol, pending=True)
            w.t['fill_pending'] = 1

        def phase_settled():            # 전량 체결·정산·포지션 OPEN
            o = [x for x in w.t['orders'] if x['id'] == oid][0]
            o.update(state='FILLED', funds=total_funds, fee=total_fee, volume=total_vol, pending=False)
            w.krw['balance'] -= (total_funds - half_funds) + (total_fee - half_fee)
            w.coins['SOL'] = total_vol
            w.t['positions'].append({'id': 5000 + oid, 'coin': 'KRW-SOL', 'status': 'OPEN', 'exit_reason': None, 'size': total_vol})
            w.t['open_positions'] = 1
            w.t['active_orders'] = w.t['fill_pending'] = 0
        return phase_submitted, phase_partial, phase_settled

    def test_transient_sol_arrival_across_midnight_defers_then_recovers_match_no_stop(self):
        cfg, ctx, view = self.start_near_midnight(30)
        sub, part, settled = self.sol_buy_phases()
        sub()
        n = {'i': 0}

        def on_read():
            self.watchdog_tick()
            n['i'] += 1
            if n['i'] == 20:
                part()
            if n['i'] == 45:            # 자정 후 약 2~3분, 정산 유예 900초 안
                settled()
        self.w.on_read = on_read
        r = cm.loop(cfg, ctx, self.out, view, max_loops=80)
        s = json.loads((self.out / 'segments' / '20261202' / 'summary.json').read_text())
        self.assertEqual(self.posts(), [base.START], s)                   # 정지 POST 0
        self.assertEqual(r, 'LOOP_LIMIT')
        self.assertEqual(s['reconcile'], {k: pl.MATCH for k in ('cash', 'krw_locked', 'btc_vs_live203', 'other_holdings')}, s)
        self.assertGreater(s['reconcile_attempts'], 1)                     # 처음은 보류, 재시도에서 회복
        self.assertEqual(self.w.t['status'], 'RUNNING')
        self.assertEqual(self.w.t['open_positions'], 1)
        self.assertFalse((self.out / 'final.json').exists())
        self.assertEqual(self.blocked(), [])

    def test_never_quiet_within_window_stays_deferred_not_match(self):
        """정산이 오지 않으면 대조는 보류로 남는다(일치로 채우지 않음). 장기 미정산은 별도 SETTLEMENT_UNRESOLVED 가 맡는다."""
        cfg, ctx, view = self.start_near_midnight(30)
        sub, _, _ = self.sol_buy_phases()
        sub()
        r = cm.loop(cfg, ctx, self.out, view, max_loops=60)               # 약 5분 — 정산 유예 900초 안
        s = json.loads((self.out / 'segments' / '20261202' / 'summary.json').read_text())
        self.assertEqual(r, 'LOOP_LIMIT')
        self.assertEqual(self.posts(), [base.START])
        self.assertEqual(s['reconcile']['other_holdings'], pl.DEFERRED, s)
        self.assertNotIn(pl.MATCH, s['reconcile'].values())

    def test_quiet_external_sol_residue_is_mismatch_stop_once(self):
        cfg, ctx, view = self.start_near_midnight(30)
        self.w.coins['SOL'] = D('0.01')                                    # DB 어디에도 없는 조용한 실제 잔량
        r = cm.loop(cfg, ctx, self.out, view, max_loops=20)
        f = self.final()
        self.assertEqual(f['reason'], 'RECONCILE_MISMATCH')
        self.assertEqual(self.posts(), [base.START, base.STOP])            # 정지 1회
        self.assertEqual(r, 'REVIEW_REQUIRED')
        self.assertTrue(self.blocked())
        s = json.loads((self.out / 'segments' / '20261202' / 'summary.json').read_text())
        self.assertEqual(s['reconcile']['other_holdings'], pl.MISMATCH)


if __name__ == '__main__':
    print('R1_SRC=' + str(SRC.relative_to(HERE.parent.parent)) if SRC != HERE else 'R1_SRC=.(fixed copy)')
    unittest.main(verbosity=2)
