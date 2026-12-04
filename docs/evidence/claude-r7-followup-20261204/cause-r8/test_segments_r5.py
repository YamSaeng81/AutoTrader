"""r5 반례·실제 원천 시험 — 임대 갱신 행 연쇄·생존 근거 절단·스캔 회차·평가 분모.

python -I -X utf8 test_segments_r5.py   (cause-r5 폴더에서)
외부 호출(subprocess·소켓)은 막는다. r4 원천의 12-03 결과는 r4 출력 파일과 바이트로 대조한다(R4Parity).
"""
import copy
import hashlib
import json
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
import segments as sg  # noqa: E402
import cause_summary as cs  # noqa: E402

U, C = sg.UNCOLLECTED, sg.UNCONFIRMED
T0 = 1796223600.0     # 2026-12-03 00:00:00 KST
BOOT_A = '0e517376-ed85-48b2-a19b-733e6a6a7372'
BOOT_B = 'faa56f35-eaa2-4078-8b7d-b069a052b366'
RULE = {'ttl_seconds': 90, 'renew_min_spacing_seconds': 30}


def tl(**k):
    d = {'target': 'DYNAMIC:94', 'renew_rule': RULE, 'window': ['2026-12-03T00:00:00+09:00', '2026-12-04T00:00:00+09:00'],
         'order_rows_retained_basis': 'synthetic', 'alive_cut': True}
    d.update(k)
    return d


def boot_pt(at, started=T0 - 3600, boot=BOOT_A):
    """기동만 알려 주는 관측점(제품 응답 boot 포함 → 생존 근거)."""
    p = sg._point('boot', at)
    p['at'], p['clock'], p['started'], p['image'], p['boot'] = at, sg.SERVER, started, 'sha256:img', boot
    return p


def rows(times, job='J', ok=True, fg_first=False, rem=90.0, first_grant_at=()):
    doc = {'lease_records': {job: {'rows': [{'at': t, 'ok': ok if not callable(ok) else ok(i), 'code': None, 'remaining_seconds': rem,
                                             'first_grant': (fg_first and i == 0) or t in first_grant_at}
                                            for i, t in enumerate(times)]}}}
    ps, _ = sg.from_lease_rows(doc, 'syn', 'DYNAMIC:94', {'job': job})
    for p in ps:
        p['clock'] = sg.SERVER
    return ps


def proven(res):
    return [(round(iv['start'] - T0, 3), round(iv['end'] - T0, 3)) for iv in res['lease_proven']]


class LeaseRows(unittest.TestCase):
    def test_chain_proves_from_second_row_to_second_last_plus_ttl(self):
        # 행 100,130,...,250 (30초 간격, 6행). I_i=[at_{i+1}, at_i+90] → [130, 220+90=310]. 마지막 행(250)은 단독 입증 없음.
        r = sg.compute([boot_pt(T0 + 50)] + rows([T0 + 100 + 30 * i for i in range(6)]) + [boot_pt(T0 + 400)], [], tl())
        self.assertEqual(proven(r), [(130.0, 310.0)])
        self.assertEqual(r['lease_rows']['J']['rows_used'], 5)

    def test_single_row_or_last_row_alone_is_not_proof(self):
        r = sg.compute([boot_pt(T0 + 50)] + rows([T0 + 100]) + [boot_pt(T0 + 400)], [], tl())
        self.assertEqual(proven(r), [])

    def test_rows_further_than_ttl_apart_prove_nothing_between(self):
        r = sg.compute([boot_pt(T0 + 50)] + rows([T0 + 100, T0 + 200, T0 + 300]) + [boot_pt(T0 + 600)], [], tl())
        self.assertEqual(proven(r), [])   # at_{i+1} > at_i+90 이면 [at_{i+1}, at_i+90] 이 비어 있다

    def test_non_overlapping_pieces_are_not_joined(self):
        # 0,50,100,150 간격 50: I0=[50,90] I1=[100,140] I2=[150,190] → 90~100·140~150 은 입증 없음
        # (행 i+1 처리 시각이 행 i 만료 뒤일 수 있다)
        r = sg.compute([boot_pt(T0 - 10)] + rows([T0, T0 + 50, T0 + 100, T0 + 150]) + [boot_pt(T0 + 400)], [], tl())
        self.assertEqual(proven(r), [(50.0, 90.0), (100.0, 140.0), (150.0, 190.0)])

    def test_one_failed_row_bounded_by_neighbours(self):
        ts_ = [T0 + 100 + 30 * i for i in range(5)]
        r = sg.compute([boot_pt(T0 + 50)] + rows(ts_, ok=lambda i: i != 2) + [boot_pt(T0 + 400)], [], tl())
        # I0=[130,190] I1=[160,220](b=실패 행이어도 p_1 ≤ at_2) · 실패 행 I2 없음 · I3=[220,280] → 220 에서 맞닿아 연속
        self.assertEqual(proven(r), [(130.0, 280.0)])
        self.assertEqual(r['lease_rows']['J']['rows_used'], 3)

    def test_two_failed_rows_leave_real_gap(self):
        ts_ = [T0 + 100 + 30 * i for i in range(7)]   # 100,130,160F,190F,220,250,280
        r = sg.compute([boot_pt(T0 + 50)] + rows(ts_, ok=lambda i: i not in (2, 3)) + [boot_pt(T0 + 400)], [], tl())
        self.assertEqual(proven(r), [(130.0, 220.0), (250.0, 340.0)])

    def test_first_grant_inside_proven_span_is_contradiction(self):
        ts_ = [T0 + 100 + 30 * i for i in range(5)]   # 160 행이 최초 부여인데 앞 행이 220 까지 입증
        r = sg.compute([boot_pt(T0 + 50)] + rows(ts_, first_grant_at=(ts_[2],)) + [boot_pt(T0 + 400)], [], tl())
        self.assertEqual(proven(r), [])
        self.assertIn('모순', r['lease_rows']['J']['verdict'])

    def test_first_grant_after_real_gap_starts_new_piece(self):
        ts_ = [T0 + 100, T0 + 130, T0 + 160, T0 + 300, T0 + 330, T0 + 360]
        r = sg.compute([boot_pt(T0 + 50)] + rows(ts_, first_grant_at=(T0 + 300,)) + [boot_pt(T0 + 500)], [], tl())
        self.assertEqual(proven(r), [(130.0, 220.0), (330.0, 420.0)])

    def test_two_writers_suspected_when_gap_below_spacing(self):
        r = sg.compute([boot_pt(T0 + 50)] + rows([T0 + 100, T0 + 115, T0 + 145, T0 + 175]) + [boot_pt(T0 + 400)], [], tl())
        self.assertEqual(proven(r), [])
        self.assertTrue(r['lease_rows']['J']['verdict'].startswith(C))

    def test_ok_rows_across_two_boots_are_contradiction(self):
        pts = [boot_pt(T0 + 50), boot_pt(T0 + 160, started=T0 + 150, boot=BOOT_B)] + rows([T0 + 100 + 30 * i for i in range(4)])
        r = sg.compute(pts, [], tl())
        self.assertEqual(proven(r), [])
        self.assertIn('모순', r['lease_rows']['J']['verdict'])

    def test_next_container_start_cuts_chain(self):
        pts = [boot_pt(T0 + 50)] + rows([T0 + 100 + 30 * i for i in range(4)]) + [boot_pt(T0 + 260, started=T0 + 250, boot=BOOT_B)]
        r = sg.compute(pts, [], tl(alive_cut=False))
        self.assertEqual(proven(r), [(130.0, 250.0)])     # 190+90=280 이지만 다음 기동 250 에서 끝

    def test_alive_cut_limits_to_last_liveness_evidence(self):
        pts = [boot_pt(T0 + 50)] + rows([T0 + 100 + 30 * i for i in range(4)]) + [boot_pt(T0 + 300, started=T0 + 250, boot=BOOT_B)]
        r = sg.compute(pts, [], tl())
        self.assertEqual(proven(r), [(130.0, 190.0)])     # 이전 기동의 마지막 생존 근거 = 마지막 ok 행 at 190
        self.assertIn('ALIVE_UNTIL', ','.join(r['lease_proven'][0]['basis']))

    def test_alive_cut_off_keeps_r4_behaviour(self):
        p = boot_pt(T0 + 100)
        p['lease'] = {'valid': True, 'remaining_s': 90.0, 'renew_count': 3, 'holder': None}
        on = sg.compute([copy.deepcopy(p)], [], tl())
        off = sg.compute([copy.deepcopy(p)], [], tl(alive_cut=False))
        self.assertEqual(proven(off), [(100.0, 190.0)])   # r4: 관측 뒤 남은 시간까지
        self.assertEqual(proven(on), [])                  # r5: 그 기동의 생존 근거가 관측 시각뿐 → 길이 0, 입증 없음

    def test_remaining_not_ttl_not_used(self):
        r = sg.compute([boot_pt(T0 + 50)] + rows([T0 + 100 + 30 * i for i in range(4)], rem=60.0) + [boot_pt(T0 + 400)], [], tl())
        self.assertEqual(proven(r), [])

    def test_rows_count_as_observations_but_not_r4_anchors(self):
        r = sg.compute([boot_pt(T0 + 50)] + rows([T0 + 100 + 30 * i for i in range(4)]) + [boot_pt(T0 + 400)], [], tl())
        self.assertNotIn('POINT', ','.join(b for iv in r['lease_proven'] for b in iv['basis']))


class Scans(unittest.TestCase):
    DOC = {'at': '2026-12-03T05:22:05+00:00', 'backend': {'image': 'sha256:img', 'started': '2026-12-03T04:10:17Z', 'running': True},
           'health': {'status': 'UP'}, 'log_window': {'first': '2026-12-03T04:10:18Z', 'last': '2026-12-03T05:21:34Z', 'capture_scope': 'x'},
           'db': {'session': {'id': 94, 'status': 'RUNNING', 'watchlist_json': '["KRW-WLFI","KRW-BTC"]'}},
           'dyn94_scans': [{'at': '2026-12-03T04:11:33Z', 'watched': 9, 'metrics': {'HOLD': 6, 'SELL': 0, '캔들부족': 3, '캔들미갱신': 0}},
                           {'at': '2026-12-03T05:01:04Z', 'watched': 8, 'metrics': {'HOLD': 7, 'SELL': 0, '캔들부족': 1, '캔들미갱신': 0}},
                           {'at': '2026-12-03T05:02:04Z', 'watched': 8, 'metrics': {'HOLD': 0, 'SELL': 0, '캔들부족': 1, '캔들미갱신': 7}}],
           'guard_events': [{'at': '2026-12-03T04:11:31Z', 'key': 'KRW-WLFI:H1', 'state': 'OPEN_AT_LAST_LOG', 'missing': 4, 'allowed': 2},
                            {'at': '2026-12-03T04:11:32Z', 'key': 'KRW-ANIME:H1', 'state': 'OPEN_AT_LAST_LOG', 'missing': 6, 'allowed': 2}]}

    def run_(self):
        ps, es = sg.from_scan_read(self.DOC, 's', 'DYNAMIC:94', {})
        for p in ps:
            p['clock'] = sg.SERVER
        return sg.compute(ps, es, tl())

    def test_outside_log_window_is_uncollected_and_skip_is_not_evaluation(self):
        r = self.run_()
        first = [s for s in r['segments'] if s['end'] <= sg.ts('2026-12-03T04:10:17Z')]
        self.assertTrue(first and all(s['scans'] == U for s in first))
        inside = [s for s in r['segments'] if isinstance(s.get('scans'), dict)]
        self.assertEqual(sum(s['scans']['scans'] for s in inside), 3)
        self.assertEqual(sum(s['scans']['scans_with_evaluation'] for s in inside), 2)   # 캔들미갱신만 있는 회차는 평가 아님

    def test_guard_in_or_out_of_watchlist_at_read_and_not_recovery(self):
        g = {x['key']: x['in_watchlist_at_read'] for x in self.run_()['scan']['input_guard_last_logs']}
        self.assertEqual(g, {'KRW-WLFI:H1': True, 'KRW-ANIME:H1': False})

    def test_scan_events_do_not_cut_segments(self):
        r = self.run_()
        self.assertNotIn('SCAN', {e['kind'] for e in r['events']})


def counts(after_last='2026-12-03T05:01:04+00:00', blocks_rows=1):
    c = {'snapshot_at': '2026-12-03T05:15:26+00:00',
         'decisions': [{'session_type': 'DYNAMIC', 'session_id': 94, 'signal': 'HOLD', 'rows': 122, 'first_at': '2026-12-02T15:00:19+00:00',
                        'last_at': '2026-12-03T05:01:04+00:00', 'marked_executed': 0, 'has_block_reason': 0},
                       {'session_type': 'DYNAMIC', 'session_id': 94, 'signal': 'SELL', 'rows': 1, 'first_at': '2026-12-02T19:00:57+00:00',
                        'last_at': '2026-12-02T19:00:57+00:00', 'marked_executed': 0, 'has_block_reason': 1},
                       {'session_type': 'LIVE', 'session_id': 203, 'signal': 'HOLD', 'rows': 16, 'first_at': '2026-12-02T15:00:19+00:00',
                        'last_at': '2026-12-03T05:00:19+00:00', 'marked_executed': 0, 'has_block_reason': 0}],
         'new_orders': []}
    d = {'at': '2026-12-03T05:16:54+00:00',
         'blocks': [{'session_type': 'DYNAMIC', 'session_id': 94, 'reason_code': 'SCANNING_NO_POSITION_TO_SELL', 'rows': blocks_rows}],
         'after_user_grant': [{'signal': 'HOLD', 'rows': 8, 'first_at': '2026-12-03T04:30:11+00:00', 'last_at': after_last}]}
    return c, d


SPEC = {'sessions': ['DYNAMIC:94', 'LIVE:203'], 'day_start': '2026-12-03T00:00:00+09:00', 'signals': ['BUY', 'SELL', 'HOLD'],
        'split': {'at': '2026-12-03T13:20:14.359592+09:00', 'label': 'x', 'session': 'DYNAMIC:94'}, 'retention_basis': 'syn'}


class Decisions(unittest.TestCase):
    def test_absent_signal_is_zero_and_after_split_separated(self):
        d = sg.decide(*counts(), SPEC)
        self.assertEqual(d['day']['DYNAMIC:94']['signals'], {'BUY': 0, 'SELL': 1, 'HOLD': 122})
        self.assertEqual(d['after_split']['signals'], {'BUY': 0, 'SELL': 0, 'HOLD': 8})
        self.assertEqual(d['before_split_derived']['signals'], {'BUY': 0, 'SELL': 1, 'HOLD': 114})

    def test_subtraction_refused_when_after_rows_beyond_first_snapshot(self):
        d = sg.decide(*counts(after_last='2026-12-03T05:16:00+00:00'), SPEC)
        self.assertEqual(d['before_split_derived']['signals'], C)

    def test_subtraction_refused_without_retention_basis(self):
        d = sg.decide(*counts(), dict(SPEC, retention_basis=''))
        self.assertEqual(d['before_split_derived']['signals'], C)

    def test_block_count_mismatch_is_reported_not_hidden(self):
        d = sg.decide(*counts(blocks_rows=2), SPEC)
        self.assertTrue(d['blocks_check']['DYNAMIC:94'].startswith('차이 1'))

    def test_log_db_cross_check(self):
        scans = [{'at': sg.ts('2026-12-03T05:01:04+00:00'), 'metrics': {'HOLD': 7, 'SELL': 0}},
                 {'at': sg.ts('2026-12-03T04:30:12+00:00'), 'metrics': {'HOLD': 1, 'SELL': 0}},
                 {'at': sg.ts('2026-12-03T04:11:33+00:00'), 'metrics': {'HOLD': 6, 'SELL': 0}}]   # 인수 전 회차는 대조에서 뺀다
        self.assertEqual(sg.decide(*counts(), SPEC, scans)['log_vs_db_after_split']['verdict'], '일치')
        self.assertTrue(sg.decide(*counts(), SPEC, scans[:1])['log_vs_db_after_split']['verdict'].startswith('불일치'))

    def test_new_orders_direct_not_lifetime_and_no_combined_denominator(self):
        d = sg.decide(*counts(), SPEC)
        self.assertEqual(d['new_order_rows']['DYNAMIC:94']['rows'], 0)
        self.assertEqual(d['stages']['DYNAMIC:94']['정산'], sg.NOT_APPLICABLE + '(주문 0)')
        self.assertNotIn('combined', d)
        self.assertEqual(d['per_coin'][:3], U)


class RealFiles(unittest.TestCase):
    """보존된 실제 원천(sources-20261203-r5.json)."""

    @classmethod
    def setUpClass(cls):
        src = HERE / 'sources-20261203-r5.json'
        cls.sources = json.loads(src.read_text(encoding='utf-8'))
        cls.base = (src.parent / cls.sources['base']).resolve()
        cls.r = cs.build(cls.sources, cls.base)
        cls.t = cls.r['timeline']

    def test_proven_intervals(self):
        self.assertEqual([(iv['start_kst'], iv['end_kst']) for iv in self.t['lease_proven']],
                         [('12-03 08:19:05', '12-03 10:49:02'), ('12-03 12:48:57', '12-03 13:00:37'), ('12-03 13:20:14', '12-03 14:16:23')])

    def test_r2_gap_before_rows_stays_unproven(self):
        s = [x for x in self.t['segments'] if x['start_kst'] == '12-03 10:49:02'][0]
        self.assertEqual((s['end_kst'], s['lease'], s['lease_proven_seconds']), ('12-03 12:48:57', 'LEASE_STATE_NOT_IN_POINTS', 0.0))
        self.assertIn('LEASE_STATE_NOT_IN_POINTS', {n['lease'] for n in self.t['needed']})

    def test_lease_rows_report(self):
        lr = self.t['lease_rows']
        self.assertEqual((lr['pair94-cont-20261202-r2']['rows'], lr['pair94-cont-20261202-r2']['ok']), (24, 24))
        self.assertEqual(lr['pair94-cont-20261203-r1']['first_grant_rows'], ['12-03 13:20:14'])

    def test_decisions_and_cross_check(self):
        d = self.t['decisions']
        self.assertEqual(d['day']['DYNAMIC:94']['signals'], {'BUY': 0, 'SELL': 1, 'HOLD': 122})
        self.assertEqual(d['day']['LIVE:203']['signals'], {'BUY': 0, 'SELL': 1, 'HOLD': 16})
        self.assertEqual(d['after_split']['signals'], {'BUY': 0, 'SELL': 0, 'HOLD': 8})
        self.assertEqual(d['before_split_derived']['signals']['HOLD'], 114)
        self.assertEqual(d['log_vs_db_after_split']['verdict'], '일치')
        self.assertEqual({k: v['rows'] for k, v in d['new_order_rows'].items() if isinstance(v, dict)}, {'DYNAMIC:94': 0, 'LIVE:203': 0})
        self.assertEqual(d['blocks'], {'DYNAMIC:94': {'SCANNING_NO_POSITION_TO_SELL': 1}, 'LIVE:203': {'NO_POSITION_TO_SELL': 1}})

    def test_execution_and_lifetime_orders_unchanged(self):
        tt = self.t['totals']
        self.assertTrue(tt['dyn94_execution']['class'].startswith('SAME_EXECUTION_ACROSS_MONITORS'))
        self.assertEqual(tt['dyn94_new_order_rows']['count'], 0)

    def test_guards_split_by_watchlist(self):
        g = {x['key']: x['in_watchlist_at_read'] for x in self.t['scan']['input_guard_last_logs']}
        self.assertEqual(g, {'KRW-WLFI:H1': True, 'KRW-ANIME:H1': False, 'KRW-BREV:H1': False})
        self.assertNotIn('KRW-BLEND:H1', g)   # 안 보인 것을 회복으로 바꾸지 않는다(칸 자체가 없음)

    def test_hash_mismatch_refused(self):
        bad = copy.deepcopy(self.sources)
        bad['timeline']['decisions']['counts']['sha256'] = '0' * 64
        with self.assertRaisesRegex(RuntimeError, 'SOURCE_HASH_MISMATCH'):
            cs.build(bad, self.base)


class R4Parity(unittest.TestCase):
    """r4 원천(sources-20261203.json)을 r5 코드로 돌린 결과 = r4 제출 출력 파일(바이트)."""

    def test_r4_sources_identical_to_r4_output(self):
        src = HERE / 'sources-20261203.json'
        sources = json.loads(src.read_text(encoding='utf-8'))
        r = cs.build(sources, (src.parent / sources['base']).resolve())
        out = HERE.parent.parent / 'claude-postlaunch-20261203' / 'cause-r4-out'
        with tempfile.TemporaryDirectory() as d:
            cs.main(['x', str(src), d])
            for name in ('summary-20261203.json', 'summary-20261203.md'):
                self.assertEqual(hashlib.sha256(pathlib.Path(d, name).read_bytes()).hexdigest(),
                                 hashlib.sha256((out / name).read_bytes()).hexdigest(), name)
        self.assertNotIn('lease_rows', r['timeline'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
