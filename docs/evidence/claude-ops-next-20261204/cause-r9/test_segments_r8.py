"""r8 로그 창 합집합 시험 — review-cause-r7 반례1(창 사이 20분 공백에서 '일치').

python -I -X utf8 test_segments_r8.py                 (cause-r8 폴더에서, r8 코드 대상)
CAUSE_CODE_DIR=<r7 폴더> python -I -X utf8 test_segments_r8.py   (수정 전 r7 코드로 같은 반례를 돌려 잘못된 결과를 보존)
외부 호출(subprocess·소켓)은 막는다. 모든 입력은 합성이다.
"""
import os
import pathlib
import socket
import subprocess
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
CODE = pathlib.Path(os.environ.get('CAUSE_CODE_DIR') or HERE).resolve()
sys.path.insert(0, str(CODE))
sys.path.insert(1, str(HERE))


def _forbidden(*a, **k):
    raise AssertionError('EXTERNAL_CALL_ATTEMPTED')


subprocess.run = subprocess.Popen = socket.create_connection = _forbidden
import segments as sg  # noqa: E402
import cause_summary as cs  # noqa: E402
import test_segments_r7 as r7  # noqa: E402  (도우미만 쓴다: counts·SPEC·xscans·m5·doc·tl)

assert pathlib.Path(sg.__file__).resolve().parent == CODE, sg.__file__
U, C, T, m5 = sg.UNCOLLECTED, sg.UNCONFIRMED, sg.ts, r7.m5


def W(first, last, src='s', **extra):
    """로그 창 사건. first/last 는 ISO 문자열 또는 None."""
    f, l_ = (T(first) if first else None), (T(last) if last else None)
    return dict({'kind': 'SCAN_LOG_WINDOW', 'at': f, 'first': f, 'last': l_, 'src': src}, **extra)


def lvd(scans, windows):
    return r7.xdecide(scans, windows)['log_vs_db_after_split']


ALL3 = r7.xscans(m5())          # 04:30:12(HOLD1)·04:40:00(0)·05:01:04(HOLD7) — DB HOLD 8·SELL 0
RANGE = ('2026-12-03T04:20:14.359592Z', '2026-12-03T05:16:54Z')


class LogVsDbWindowUnion(unittest.TestCase):
    """인수 뒤 로그 대 DB: 유효 창의 실제 합집합이 [분할, 상세 읽기] 를 연속으로 덮을 때만 판정한다."""

    def assert_gap_undecided(self, x, gap_text=None):
        self.assertIsInstance(x, dict, x)
        self.assertIsInstance(x['log_HOLD'], str, x)
        self.assertTrue(x['log_HOLD'].startswith(C + '(부분합 '), x['log_HOLD'])     # 부분합은 남긴다
        self.assertIsInstance(x['log_SELL'], str, x)
        self.assertTrue(x['verdict'].startswith(C), x['verdict'])                   # 일치도 불일치도 아니다
        if gap_text:
            self.assertIn(gap_text, x['log_HOLD'])
            self.assertIn(gap_text, x['log_scans'])

    def test_disjoint_windows_20min_gap_probe(self):
        """총괄 probe.py 그대로: 13:20~13:35 + 13:55~14:16 두 창, 회차 2개 → r7 은 '일치'."""
        ws = [W('2026-12-03T04:20:14Z', '2026-12-03T04:35:00Z', 'part1'),
              W('2026-12-03T04:55:00Z', '2026-12-03T05:16:54Z', 'part2')]
        x = lvd(r7.xscans(m5())[:2], ws)
        self.assert_gap_undecided(x, '로그 창 사이 공백 12-03 13:35:00~12-03 13:55:00')
        self.assertTrue(x['log_HOLD'].startswith(C + '(부분합 8'), x['log_HOLD'])

    def test_disjoint_windows_input_order_irrelevant(self):
        ws = [W('2026-12-03T04:55:00Z', '2026-12-03T05:16:54Z', 'part2'),
              W('2026-12-03T04:20:14Z', '2026-12-03T04:35:00Z', 'part1')]
        self.assert_gap_undecided(lvd(ALL3, ws), '13:35:00~12-03 13:55:00')

    def test_one_second_gap_is_gap(self):
        ws = [W('2026-12-03T04:10:00Z', '2026-12-03T04:35:00Z'), W('2026-12-03T04:35:01Z', '2026-12-03T05:21:34Z', 't')]
        self.assert_gap_undecided(lvd(ALL3, ws), '13:35:00~12-03 13:35:01')

    def test_boundary_touch_is_continuous(self):
        ws = [W('2026-12-03T04:10:00Z', '2026-12-03T04:35:00Z'), W('2026-12-03T04:35:00Z', '2026-12-03T05:21:34Z', 't')]
        x = lvd(ALL3, ws)
        self.assertEqual((x['log_HOLD'], x['log_SELL'], x['log_scans'], x['verdict']), (8, 0, 3, '일치'))
        self.assertNotIn('scan_defects', x)

    def test_overlap_is_continuous(self):
        ws = [W('2026-12-03T04:10:00Z', '2026-12-03T04:45:00Z'), W('2026-12-03T04:40:00Z', '2026-12-03T05:21:34Z', 't'),
              W('2026-12-03T04:41:00Z', '2026-12-03T04:42:00Z', 'u')]                     # 안에 포함된 창
        x = lvd(ALL3, ws)
        self.assertEqual((x['log_HOLD'], x['verdict']), (8, '일치'))

    def test_overlap_still_detects_mismatch(self):
        ws = [W('2026-12-03T04:10:00Z', '2026-12-03T04:45:00Z'), W('2026-12-03T04:40:00Z', '2026-12-03T05:21:34Z', 't')]
        x = lvd(r7.xscans(m5(hold=1)), ws)
        self.assertEqual((x['log_HOLD'], x['verdict']), (9, '불일치 — 원인 미확정'))

    def test_edge_partial_still_reported_as_before(self):
        ws = [W('2026-12-03T04:50:00Z', '2026-12-03T05:21:34Z')]
        x = lvd(r7.xscans(m5())[:1], ws)
        self.assert_gap_undecided(x)
        self.assertIn('로그 창이 범위 일부만 덮음', x['log_HOLD'])

    def test_reversed_window_alone_not_coverage(self):
        ws = [W('2026-12-03T05:21:34Z', '2026-12-03T04:10:00Z')]      # first > last
        x = lvd(ALL3, ws)
        self.assert_gap_undecided(x)
        self.assertIn('s 로그 창 REVERSED', x['log_HOLD'])

    def test_reversed_window_with_valid_cover_decides_but_reported(self):
        ws = [W('2026-12-03T04:10:00Z', '2026-12-03T05:21:34Z'), W('2026-12-03T05:00:00Z', '2026-12-03T04:00:00Z', 'bad')]
        x = lvd(ALL3, ws)
        self.assertEqual((x['log_HOLD'], x['verdict']), (8, '일치'))
        self.assertIn('bad 로그 창 REVERSED(제외)', x['scan_defects'])

    def test_missing_or_invalid_window_time(self):
        for raw, why in (({'last': '2026-12-03T05:21:34Z'}, 'FIRST_MISSING'), ({'first': '2026-12-03T04:10:00Z'}, 'LAST_MISSING'),
                         ({'first': 'yesterday', 'last': '2026-12-03T05:21:34Z'}, 'FIRST_INVALID'),
                         ({'first': '2026-12-03T04:10:00', 'last': '2026-12-03T05:21:34Z'}, 'FIRST_INVALID'),   # 시간대 없음
                         ({'first': '2026-12-03T04:10:00Z', 'last': None}, 'LAST_NULL'),
                         (None, 'FIRST_MISSING')):
            with self.subTest(raw=raw):
                d = r7.doc([], window=False)
                if raw is not None:
                    d['log_window'] = dict(raw, capture_scope='x')
                _, es = sg.from_scan_read(d, 'w', 'DYNAMIC:94', {})
                win = [e for e in es if e['kind'] == 'SCAN_LOG_WINDOW'][0]
                x = lvd(ALL3, [win])
                self.assert_gap_undecided(x)
                self.assertIn('w 로그 창 ' + why, x['log_HOLD'])
                good = W('2026-12-03T04:10:00Z', '2026-12-03T05:21:34Z', 'g')       # 다른 유효 창이 덮으면 판정, 결함은 남긴다
                y = lvd(ALL3, [win, good])
                self.assertEqual(y['verdict'], '일치')
                self.assertTrue(any(s.startswith('w 로그 창 ' + why) for s in y['scan_defects']), y)

    def test_gap_with_no_scans_in_range(self):
        ws = [W('2026-12-03T04:20:14Z', '2026-12-03T04:35:00Z'), W('2026-12-03T04:55:00Z', '2026-12-03T05:16:54Z', 't')]
        x = lvd([], ws)
        self.assertIsInstance(x, str)
        self.assertTrue(x.startswith(U + '(로그 쪽 '), x)
        self.assertIn('공백', x)


def two_source_run(w1, w2, s1, s2):
    """원천 두 개(scan_read)를 한 시간선에 넣는다."""
    ps, es = [], []
    for i, (w, s) in enumerate(((w1, s1), (w2, s2))):
        d = r7.doc(s, window=False)
        d['log_window'] = {'first': w[0], 'last': w[1], 'capture_scope': 'x'}
        p, e = sg.from_scan_read(d, 'src%d' % i, 'DYNAMIC:94', {})
        for q in p:
            q['clock'] = sg.SERVER
        ps += p
        es += e
    return sg.compute(ps, es, r7.tl())


S_A = [{'at': '2026-12-03T04:11:33Z', 'watched': 9, 'metrics': m5(hold=6, short=3)}]
S_B = [{'at': '2026-12-03T05:01:04Z', 'watched': 8, 'metrics': m5(hold=7, short=1)}]


def inside(r):
    return [s for s in r['segments'] if isinstance(s.get('scans'), dict)]


class ScanSpanAndOverview(unittest.TestCase):
    def test_gap_between_sources_counts_only_union(self):
        r = two_source_run(('2026-12-03T04:10:18Z', '2026-12-03T04:40:00Z'), ('2026-12-03T05:00:00Z', '2026-12-03T05:21:34Z'), S_A, S_B)
        segs = inside(r)
        self.assertTrue(segs)
        covered = sum(s['scans']['log_covered_seconds'] for s in segs)
        self.assertAlmostEqual(covered, (29 * 60 + 42) + (21 * 60 + 34), places=3)   # 합집합 길이 04:10:18~04:40:00 + 05:00:00~05:21:34(공백 20분 제외)
        gapped = [s for s in segs if 'log_gaps_kst' in s['scans']]
        self.assertTrue(gapped, segs)
        self.assertIn('12-03 13:40:00 ~ 12-03 14:00:00', gapped[0]['scans']['log_gaps_kst'])
        self.assertFalse(gapped[0]['scans']['log_covers_all'])
        self.assertEqual(sum(s['scans']['scans'] for s in segs), 2)                  # 수집한 회차 수는 그대로
        self.assertEqual(r['scan']['log_window_gaps_kst'], ['12-03 13:40:00 ~ 12-03 14:00:00'])

    def test_touching_sources_no_gap_field(self):
        r = two_source_run(('2026-12-03T04:10:18Z', '2026-12-03T04:40:00Z'), ('2026-12-03T04:40:00Z', '2026-12-03T05:21:34Z'), S_A, S_B)
        for s in inside(r):
            self.assertNotIn('log_gaps_kst', s['scans'])
        self.assertNotIn('log_window_gaps_kst', r['scan'])

    def test_segment_entirely_in_gap_is_uncollected(self):
        quiet = [W('2026-12-03T04:10:18Z', '2026-12-03T04:12:00Z', 'a'), W('2026-12-03T05:20:00Z', '2026-12-03T05:21:34Z', 'b')]
        seg = {'start': T('2026-12-03T04:15:00Z'), 'end': T('2026-12-03T04:35:00Z')}
        self.assertEqual(sg.scans_span(seg, quiet), U)   # r7: 두 창의 min~max 로 20분 '전체 덮음, 회차 0'

    def test_segment_partly_in_gap(self):
        quiet = [W('2026-12-03T04:10:18Z', '2026-12-03T04:20:00Z', 'a'), W('2026-12-03T04:30:00Z', '2026-12-03T05:21:34Z', 'b')]
        seg = {'start': T('2026-12-03T04:15:00Z'), 'end': T('2026-12-03T04:35:00Z')}
        x = sg.scans_span(seg, quiet)
        self.assertEqual(x['log_covered_seconds'], 600.0)
        self.assertFalse(x['log_covers_all'])
        self.assertEqual(x['log_gaps_kst'], ['12-03 13:20:00 ~ 12-03 13:30:00'])

    def test_bad_window_listed_in_overview(self):
        ps, es = [], []
        for i, lw in enumerate(({'first': '2026-12-03T04:10:18Z', 'last': '2026-12-03T05:21:34Z'},
                                {'first': '2026-12-03T05:21:34Z', 'last': '2026-12-03T04:10:18Z'})):
            d = r7.doc(S_A if i == 0 else [], window=False)
            d['log_window'] = dict(lw, capture_scope='x')
            p, e = sg.from_scan_read(d, 'src%d' % i, 'DYNAMIC:94', {})
            for q in p:
                q['clock'] = sg.SERVER
            ps += p
            es += e
        r = sg.compute(ps, es, r7.tl())
        self.assertIn('src1 로그 창 REVERSED(제외)', r['scan']['scan_defects'])
        self.assertEqual(r['scan']['log_window_kst'], [sg.kst(T('2026-12-03T04:10:18Z')), sg.kst(T('2026-12-03T05:21:34Z'))])


class Markdown(unittest.TestCase):
    def test_gap_shown(self):
        r = two_source_run(('2026-12-03T04:10:18Z', '2026-12-03T04:40:00Z'), ('2026-12-03T05:00:00Z', '2026-12-03T05:21:34Z'), S_A, S_B)
        md = '\n'.join(sg._md_r5(r))
        self.assertIn('창 사이 공백 12-03 13:40:00 ~ 12-03 14:00:00', md)


if __name__ == '__main__':
    print('CODE_DIR', CODE.name)
    unittest.main(verbosity=2)
