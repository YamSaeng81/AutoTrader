"""r7 스캔 지표 결측 경계 시험.

python -I -X utf8 test_segments_r7.py                 (cause-r7 폴더에서, r7 코드 대상)
CAUSE_CODE_DIR=<r6 폴더> python -I -X utf8 test_segments_r7.py   (수정 전 r6 코드로 같은 반례를 돌려 잘못된 결과를 보존)
외부 호출(subprocess·소켓)은 막는다. 실제 sealed 원천은 읽기만 하고 메모리에서만 변형한다.
"""
import copy
import hashlib
import json
import os
import pathlib
import socket
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
EVID = HERE.parent.parent
CODE = pathlib.Path(os.environ.get('CAUSE_CODE_DIR') or HERE).resolve()
sys.path.insert(0, str(CODE))


def _forbidden(*a, **k):
    raise AssertionError('EXTERNAL_CALL_ATTEMPTED')


subprocess.run = subprocess.Popen = socket.create_connection = _forbidden
import segments as sg  # noqa: E402
import cause_summary as cs  # noqa: E402

U, C = sg.UNCOLLECTED, sg.UNCONFIRMED
T = sg.ts


def sha(b):
    return hashlib.sha256(b).hexdigest()


def m5(hold=0, sell=0, ema=0, short=0, stale=0):
    return {'HOLD': hold, 'SELL': sell, 'EMA200차단': ema, '캔들부족': short, '캔들미갱신': stale}


def doc(scans, window=True):
    d = {'at': '2026-12-03T05:22:05+00:00', 'backend': {'image': 'sha256:img', 'started': '2026-12-03T04:10:17Z', 'running': True},
         'health': {'status': 'UP'}, 'db': {'session': {'id': 94, 'status': 'RUNNING', 'watchlist_json': '["KRW-BTC"]'}},
         'guard_events': []}
    if window:
        d['log_window'] = {'first': '2026-12-03T04:10:18Z', 'last': '2026-12-03T05:21:34Z', 'capture_scope': 'x'}
    if scans is not KEEP_OUT:
        d['dyn94_scans'] = scans
    return d


KEEP_OUT = object()


def tl():
    return {'target': 'DYNAMIC:94', 'renew_rule': {'ttl_seconds': 90, 'renew_min_spacing_seconds': 30},
            'window': ['2026-12-03T00:00:00+09:00', '2026-12-04T00:00:00+09:00'], 'order_rows_retained_basis': 'synthetic', 'alive_cut': True}


def base_scans():
    return [{'at': '2026-12-03T04:11:33Z', 'watched': 9, 'metrics': m5(hold=6, short=3)},
            {'at': '2026-12-03T05:01:04Z', 'watched': 8, 'metrics': m5(hold=7, short=1)},
            {'at': '2026-12-03T05:02:04Z', 'watched': 8, 'metrics': m5(short=1, stale=7)}]


def run(d):
    ps, es = sg.from_scan_read(d, 's', 'DYNAMIC:94', {})
    for p in ps:
        p['clock'] = sg.SERVER
    return sg.compute(ps, es, tl()), es


def inside(r):
    return [s for s in r['segments'] if s.get('scans') != U]


def counts():
    c = {'snapshot_at': '2026-12-03T05:15:26+00:00',
         'decisions': [{'session_type': 'DYNAMIC', 'session_id': 94, 'signal': 'HOLD', 'rows': 122, 'first_at': '2026-12-02T15:00:19+00:00',
                        'last_at': '2026-12-03T05:01:04+00:00', 'marked_executed': 0, 'has_block_reason': 0}],
         'new_orders': []}
    d = {'at': '2026-12-03T05:16:54+00:00', 'blocks': [],
         'after_user_grant': [{'signal': 'HOLD', 'rows': 8, 'first_at': '2026-12-03T04:30:11+00:00', 'last_at': '2026-12-03T05:01:04+00:00'}]}
    return c, d


SPEC = {'sessions': ['DYNAMIC:94'], 'day_start': '2026-12-03T00:00:00+09:00', 'signals': ['BUY', 'SELL', 'HOLD'],
        'split': {'at': '2026-12-03T13:20:14.359592+09:00', 'label': 'x', 'session': 'DYNAMIC:94'}, 'retention_basis': 'syn'}


def xscans(third):
    """인수 뒤(04:20:14Z~05:16:54Z) 회차. DB HOLD 8 = 7 + 1. third 는 세 번째 회차의 지표."""
    return [{'at': T('2026-12-03T05:01:04Z'), 'metrics': m5(hold=7)},
            {'at': T('2026-12-03T04:30:12Z'), 'metrics': m5(hold=1)},
            {'at': T('2026-12-03T04:40:00Z'), 'metrics': third}]


def xdecide(scans, windows=None):
    if windows is None:
        return sg.decide(*counts(), SPEC, scans)
    return sg.decide(*counts(), SPEC, scans, scan_windows=windows)


class LogVsDbCounterexamples(unittest.TestCase):
    """r6 는 회차 지표의 누락·null 을 0 으로 더해 '일치'를 냈다(metrics.get(k) or 0)."""

    def assert_not_decided(self, third):
        x = xdecide(xscans(third))['log_vs_db_after_split']
        self.assertIsInstance(x, dict)
        self.assertIsInstance(x['log_HOLD'], str)
        self.assertTrue(x['log_HOLD'].startswith(C + '(부분합 8'), x['log_HOLD'])
        self.assertTrue(x['verdict'].startswith(C), x['verdict'])   # '일치'도 '불일치'도 아니다
        self.assertEqual(x['log_SELL'], 0)                          # 다른 정상 지표는 부분 결과 유지

    def test_hold_missing(self):
        third = m5()
        del third['HOLD']
        self.assert_not_decided(third)

    def test_hold_null(self):
        self.assert_not_decided(dict(m5(), HOLD=None))

    def test_hold_wrong_type(self):
        for bad in ('3', 3.0, True, -1, [], {}):
            with self.subTest(bad=bad):
                self.assert_not_decided(dict(m5(), HOLD=bad))

    def test_metrics_not_object(self):
        for bad in (None, [], 'HOLD=0'):
            with self.subTest(bad=bad):
                scans = xscans(m5())
                scans[2]['metrics'] = bad
                x = xdecide(scans)['log_vs_db_after_split']
                self.assertTrue(x['verdict'].startswith(C), x)
                self.assertIsInstance(x['log_SELL'], str)   # 행 전체 결측 → 모든 지표 미확정

    def test_normal_zero_still_decides(self):
        x = xdecide(xscans(m5()))['log_vs_db_after_split']
        self.assertEqual((x['log_HOLD'], x['log_SELL'], x['verdict']), (8, 0, '일치'))
        x = xdecide(xscans(m5(hold=1)))['log_vs_db_after_split']
        self.assertEqual((x['log_HOLD'], x['verdict']), (9, '불일치 — 원인 미확정'))

    def test_duplicate_scan_time_not_summed_twice(self):
        scans = xscans(m5()) + [{'at': T('2026-12-03T04:30:12Z'), 'metrics': m5(hold=1)}]
        x = xdecide(scans)['log_vs_db_after_split']
        self.assertIsInstance(x['log_HOLD'], str)   # r6: 9 → '불일치'(중복을 두 번 셈)
        self.assertTrue(x['verdict'].startswith(C))
        self.assertIsInstance(x['log_scans'], str)

    def test_partial_log_window_not_compared(self):
        win = [{'kind': 'SCAN_LOG_WINDOW', 'at': T('2026-12-03T04:50:00Z'), 'first': T('2026-12-03T04:50:00Z'),
                'last': T('2026-12-03T05:21:34Z'), 'src': 's'}]
        x = xdecide(xscans(m5())[:1], win)['log_vs_db_after_split']   # 창 밖 04:20~04:50 회차는 원천 없음
        self.assertIsInstance(x['log_HOLD'], str)
        self.assertTrue(x['verdict'].startswith(C))

    def test_section_error_not_compared(self):
        win = [{'kind': 'SCAN_LOG_WINDOW', 'at': T('2026-12-03T04:10:18Z'), 'first': T('2026-12-03T04:10:18Z'),
                'last': T('2026-12-03T05:21:34Z'), 'src': 's', 'scan_section': 'MISSING'}]
        x = xdecide([], win)['log_vs_db_after_split']
        self.assertEqual(x, U + '(로그 쪽 s dyn94_scans MISSING)')


class ScanSpanCounterexamples(unittest.TestCase):
    """구간 회차 표: 결측 지표·잘못된 형식·시각 불명 행·중복·구역 결측을 0 으로 그리지 않는다."""

    def test_complete_unchanged(self):
        r, _ = run(doc(base_scans()))
        x = [s['scans'] for s in inside(r)]
        self.assertEqual(sum(v['scans'] for v in x), 3)
        self.assertEqual(sum(v['scans_with_evaluation'] for v in x), 2)
        self.assertFalse(any('scan_defects' in v for v in x))
        self.assertEqual(r['scan']['scans'], 3)
        self.assertNotIn('scan_defects', r['scan'])

    def test_normal_all_zero_is_confirmed_zero(self):
        r, _ = run(doc([{'at': '2026-12-03T05:02:04Z', 'watched': 8, 'metrics': m5()}]))
        v = inside(r)[0]['scans']
        self.assertEqual((v['scans'], v['scans_with_evaluation']), (1, 0))
        self.assertEqual(v['metric_sums'], m5())

    def test_eval_metric_missing_is_unknown_not_zero(self):
        s = base_scans()
        del s[2]['metrics']['HOLD']   # 남은 평가 지표 SELL0·EMA0 — r6 는 '평가 없음'으로 셌다
        r, _ = run(doc(s))
        allv = [x['scans'] for x in inside(r)]
        tgt = [v for v in allv if isinstance(v['scans_with_evaluation'], str)]
        self.assertEqual(len(tgt), 1, allv)
        self.assertTrue(tgt[0]['scans_with_evaluation'].startswith(C), tgt[0])
        self.assertIsInstance(tgt[0]['metric_sums']['HOLD'], str)
        self.assertEqual(tgt[0]['metric_sums']['캔들미갱신'], 7)   # 다른 지표의 부분합은 유지
        self.assertTrue(any('HOLD' in d and 'MISSING' in d for d in tgt[0]['scan_defects']))

    def test_positive_eval_with_other_missing_is_known(self):
        s = base_scans()
        del s[1]['metrics']['SELL']   # HOLD7 은 그대로 평가 회차
        r, _ = run(doc(s))
        allv = [x['scans'] for x in inside(r)]
        self.assertEqual(sum(v['scans_with_evaluation'] for v in allv if isinstance(v['scans_with_evaluation'], int)), 2)
        self.assertTrue(any(isinstance(v['metric_sums'].get('SELL'), str) for v in allv))

    def test_invalid_values_not_dropped_silently(self):
        for bad in (None, '6', 6.0, True, -2):
            with self.subTest(bad=bad):
                s = base_scans()
                s[0]['metrics']['캔들부족'] = bad
                r, _ = run(doc(s))
                allv = [x['scans'] for x in inside(r)]
                self.assertTrue(any(isinstance(v['metric_sums'].get('캔들부족'), str) for v in allv), allv)

    def test_unplaced_rows(self):
        for bad in (None, 'x', {'at': None, 'metrics': m5(hold=3)}, {'at': '2026-12-03T04:40:00', 'metrics': m5()}, {'metrics': m5()}):
            with self.subTest(bad=bad):
                s = base_scans() + [bad]
                r, _ = run(doc(s))   # r6: 행 비객체는 AttributeError, 시각 불명 행은 조용히 빠짐
                allv = [x['scans'] for x in inside(r)]
                self.assertTrue(allv and all(isinstance(v['scans'], str) and v['scans'].startswith(C) for v in allv), allv)
                self.assertTrue(all(isinstance(v['scans_with_evaluation'], str) for v in allv))
                self.assertTrue(isinstance(r['scan']['scans'], str) and r['scan']['scans'].startswith(C))

    def test_metrics_missing_row_placed_but_unknown(self):
        s = base_scans()
        del s[2]['metrics']
        r, _ = run(doc(s))   # r6: 회차가 조용히 빠져 회차 2·지표 합에서 사라짐
        allv = [x['scans'] for x in inside(r)]
        self.assertEqual(sum(v['scans'] for v in allv), 3)
        self.assertTrue(any(isinstance(v['scans_with_evaluation'], str) for v in allv))
        self.assertTrue(any(isinstance(v['metric_sums'].get('캔들미갱신'), str) for v in allv))

    def test_duplicate_rows(self):
        s = base_scans() + [copy.deepcopy(base_scans()[1])]
        r, _ = run(doc(s))   # r6: 회차 4, HOLD 13 으로 두 번 셈
        allv = [x['scans'] for x in inside(r)]
        self.assertTrue(any(isinstance(v['scans'], str) for v in allv), allv)
        self.assertTrue(any(isinstance(v['metric_sums'].get('HOLD'), str) for v in allv))
        self.assertTrue(isinstance(r['scan']['scans'], str))

    def test_section_missing_null_not_list(self):
        for scans, why in ((KEEP_OUT, 'MISSING'), (None, 'NULL'), ({}, 'NOT_LIST:dict'), ('[]', 'NOT_LIST:str')):
            with self.subTest(why=why):
                r, _ = run(doc(scans))   # r6: 로그 창이 덮으므로 '회차 0, 평가 0'
                allv = [x['scans'] for x in r['segments']]
                self.assertTrue(all(isinstance(v, str) for v in allv), allv)
                self.assertTrue(any(v.startswith(U + '(') and why in v for v in allv), allv)
                self.assertTrue(isinstance(r['scan']['scans'], str) and why in r['scan']['scans'])

    def test_empty_list_is_zero(self):
        r, _ = run(doc([]))
        allv = [x['scans'] for x in inside(r)]
        self.assertTrue(allv and all(v['scans'] == 0 and v['scans_with_evaluation'] == 0 for v in allv))
        self.assertEqual(r['scan']['scans'], 0)

    def test_watched_invalid_reported(self):
        s = base_scans()
        s[1]['watched'] = None
        r, _ = run(doc(s))
        allv = [x['scans'] for x in inside(r)]
        self.assertEqual(sum(v['scans_with_evaluation'] for v in allv), 2)   # 지표는 정상
        self.assertTrue(any('대상' + U in e for v in allv for e in v['evaluation_scans_kst']))
        self.assertTrue(any('watched' in d for v in allv for d in v.get('scan_defects', [])))

    def test_markdown_shows_not_zero(self):
        s = base_scans()
        del s[2]['metrics']['HOLD']
        s.append(None)
        r, _ = run(doc(s))
        md = '\n'.join(sg._md_r5(r))
        self.assertIn('스캔 지표 결측', md)
        self.assertIn(C + '(', md)


def real_build(mutate):
    """실제 sealed 원천(r5 목록) 그대로 해시 검사 → scan_read 문서만 메모리에서 변형해 전체 집계."""
    src = json.loads((HERE / 'sources-20261203-r5.json').read_bytes())
    orig = sg.SHAPES['scan_read']

    def wrapped(d, *a, **k):
        d = copy.deepcopy(d)
        mutate(d)
        return orig(d, *a, **k)
    sg.SHAPES['scan_read'] = wrapped
    try:
        return cs.build(src, (HERE / src['base']).resolve())
    finally:
        sg.SHAPES['scan_read'] = orig


class RealSourceProbe(unittest.TestCase):
    def test_hold_dropped_in_one_after_split_scan(self):
        base = real_build(lambda d: None)['timeline']
        self.assertIsInstance(base['decisions']['log_vs_db_after_split']['log_HOLD'], int)

        def drop_hold(d):
            for s in d['dyn94_scans']:
                if s['metrics']['HOLD'] > 0 and sg.ts(s['at']) > sg.ts('2026-12-03T04:20:14.359592Z'):
                    del s['metrics']['HOLD']
                    return
            raise AssertionError('no positive HOLD scan after split')
        r = real_build(drop_hold)['timeline']
        x = r['decisions']['log_vs_db_after_split']
        self.assertIsInstance(x['log_HOLD'], str)
        self.assertTrue(x['verdict'].startswith(C))
        self.assertEqual(r['decisions']['day'], base['decisions']['day'])           # DB 쪽 부분 결과 불변
        self.assertEqual(r['decisions']['after_split'], base['decisions']['after_split'])
        md = cs.to_markdown(real_build(drop_hold))
        self.assertIn('스캔 지표 결측', md)

    def test_section_dropped(self):
        r = real_build(lambda d: d.pop('dyn94_scans'))['timeline']
        self.assertTrue(r['decisions']['log_vs_db_after_split'].startswith(U + '(로그 쪽'))
        self.assertTrue(isinstance(r['scan']['scans'], str) and 'MISSING' in r['scan']['scans'])


class CompleteSourceParity(unittest.TestCase):
    """완전한 원천: r7 출력 = r5 제출 출력·review-cause-r5 확장 출력(바이트)."""

    def test_r5_sources(self):
        src = HERE / 'sources-20261203-r5.json'
        out = EVID / 'claude-cause-r5-20261203' / 'out'
        with tempfile.TemporaryDirectory() as d:
            cs.main(['x', str(src), d])
            for name in ('summary-20261203.json', 'summary-20261203.md'):
                self.assertEqual(sha(pathlib.Path(d, name).read_bytes()), sha((out / name).read_bytes()), name)

    def test_extended_sources(self):
        s = json.loads((EVID / 'review-cause-r5-20261203' / 'sources-extended.json').read_bytes())
        res = cs.build(s, EVID)
        j = (json.dumps(res, ensure_ascii=False, indent=1, default=str) + '\n').encode('utf-8')
        m = cs.to_markdown(res).encode('utf-8')
        out = EVID / 'review-cause-r5-20261203' / 'extended-output'
        self.assertEqual(sha(j), sha((out / 'summary-20261203.json').read_bytes()), 'json')
        self.assertEqual(sha(m), sha((out / 'summary-20261203.md').read_bytes()), 'md')


if __name__ == '__main__':
    print('CODE_DIR', CODE.name)
    unittest.main(verbosity=2)
