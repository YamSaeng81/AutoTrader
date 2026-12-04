"""r9 11칸 실제 원천 연결 시험 — claude-ops-next-20261204 CLAUDE_NEXT §1.

python -I -B -X utf8 test_segments_r9.py
CAUSE_CODE_DIR=<r8 폴더> python -I -B -X utf8 test_segments_r9.py   (수정 전 r8 로 같은 입력을 돌려 잘못된 결과를 보존)
외부 호출(subprocess·소켓)은 막는다. 실제 원천은 review-r7-followup-20261204/scan-read11-result.json(해시 고정)이고,
결함 입력은 그 사본을 메모리에서 바꿔 임시 폴더에 쓴다.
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
CODE = pathlib.Path(os.environ.get('CAUSE_CODE_DIR') or HERE).resolve()
sys.path.insert(0, str(CODE))


def _forbidden(*a, **k):
    raise AssertionError('EXTERNAL_CALL_ATTEMPTED')


subprocess.run = subprocess.Popen = socket.create_connection = _forbidden
import segments as sg  # noqa: E402
import cause_summary as cs  # noqa: E402

assert pathlib.Path(sg.__file__).resolve().parent == CODE, sg.__file__
EVID = HERE.parent.parent
REAL = EVID / 'review-r7-followup-20261204' / 'scan-read11-result.json'
REAL_SHA = 'd09eff018d9b155099e76c51111092b419ab545b6ab3341e1793b48b1bd1ee7e'
PARSER_SHA = '373fc882c8bcee504a5c8e34105b811eb9acec0d1380c41bc8db40e54b817e3e'
U, C = sg.UNCOLLECTED, sg.UNCONFIRMED
F11 = ('HOLD', 'SELL', 'EMA200차단', 'RANGE차단', '블랙스완차단', 'BTC급락차단', '손실쿨다운차단', '동일코인차단',
       'WF미검증차단', '캔들부족', '캔들미갱신')
EXTRA6 = F11[3:9]
RULE = {'ttl_seconds': 90, 'renew_min_spacing_seconds': 30, 'basis': 'test'}
DAY = ['2026-12-04T00:00:00+09:00', '2026-12-05T00:00:00+09:00']


def real():
    raw = REAL.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == REAL_SHA
    return json.loads(raw)


def recount(doc):
    """행을 바꾼 뒤 수집 머리 건수를 행에 맞춘다(머리 불일치 시험 밖에서만)."""
    rows = doc['dyn94_scans']
    n = doc['scan_collection']['counts']
    for s in ('COMPLETE', 'PARTIAL_LINE', 'DEFECT'):
        n[s] = sum(1 for r in rows if isinstance(r, dict) and r.get('line_status') == s)
    n['lines_matched'] = n['COMPLETE'] + n['PARTIAL_LINE'] + n['DEFECT'] + n['other_session_lines'] + n['unparsed_scan_lines']
    return doc


def run(*docs, shapes=None, window=DAY):
    """문서들을 임시 폴더에 쓰고 원천 목록으로 build_timeline 을 돈다."""
    with tempfile.TemporaryDirectory() as d:
        base = pathlib.Path(d)
        srcs = []
        for i, doc in enumerate(docs):
            raw = json.dumps(doc, ensure_ascii=False).encode('utf-8')
            name = 'src%d.json' % i
            (base / name).write_bytes(raw)
            shape = (shapes or {}).get(i, 'scan_read11')
            item = {'path': name, 'sha256': hashlib.sha256(raw).hexdigest(), 'shape': shape, 'clock': 'server'}
            if shape == 'scan_read11':
                item['scan_parser_sha256'] = PARSER_SHA
            srcs.append(item)
        tl = {'target': 'DYNAMIC:94', 'window': window, 'renew_rule': RULE, 'sources': srcs}
        return sg.build_timeline(tl, base)


def ranges(res):
    return res['scan']['ranges']


def cont(res, i=0):
    return ranges(res)['containers'][i]['in_log_windows']


class RealSource(unittest.TestCase):
    def test_real_sums_container_and_day(self):
        res = run(real())
        c = cont(res)
        self.assertEqual(c['scans'], 33)
        self.assertEqual(c['metric_sums'], {'HOLD': 8, 'SELL': 0, 'EMA200차단': 0, 'RANGE차단': 0, '블랙스완차단': 0, 'BTC급락차단': 0,
                                            '손실쿨다운차단': 0, '동일코인차단': 0, 'WF미검증차단': 0, '캔들부족': 33, '캔들미갱신': 223})
        self.assertTrue(c['log_covers_all'])
        r = ranges(res)['containers'][0]
        self.assertEqual(r['container_started_kst'], '12-04 14:16:51')
        self.assertEqual(r['outside_log_in_container'], ['12-04 14:16:51 ~ 12-04 14:16:52 미수집', '12-04 14:51:23 ~ 12-04 14:51:44 미수집'])
        day = ranges(res)['day']
        self.assertEqual(day['log_uncollected_kst'], '12-04 00:00:00 ~ 12-04 14:16:52; 12-04 14:51:23 ~ 12-05 00:00:00')
        self.assertTrue(day['scans']['scans'].startswith(C + '(로그 회차 부분 33'))
        for k, v in day['scans']['metric_sums'].items():
            self.assertTrue(v.startswith(C + '(부분합 '), (k, v))

    def test_no_buy_zero_and_denominators_unconfirmed(self):
        res = run(real())
        self.assertNotIn('BUY', cont(res)['metric_sums'])
        d = ranges(res)['denominators']
        for k in ('all_scan_ticks', 'buy_signals', 'strategy_evaluation_denominator'):
            self.assertTrue(d[k].startswith(C), k)
        self.assertIn('BUY 진입 회차', ranges(res)['unit'])

    def test_segment_outside_log_uncollected(self):
        res = run(real())
        first = res['segments'][0]
        self.assertEqual((first['start_kst'], first['end_kst']), ('12-04 00:00:00', '12-04 14:16:51'))
        self.assertEqual(first['scans'], U)
        self.assertEqual(res['segments'][-1]['scans'], U)

    def test_residual_zero_on_real_rows(self):
        x = ranges(run(real()))['containers'][0]['coin_events_without_field']
        self.assertEqual((x['sum'], x['rows_known'], x['rows_unknown']), (0, 33, 0))

    def test_real_file_hash_enforced(self):
        doc = real()
        with tempfile.TemporaryDirectory() as d:
            raw = json.dumps(doc).encode()
            (pathlib.Path(d) / 'a.json').write_bytes(raw)
            tl = {'target': 'DYNAMIC:94', 'window': DAY, 'renew_rule': RULE,
                  'sources': [{'path': 'a.json', 'sha256': '0' * 64, 'shape': 'scan_read11', 'clock': 'server',
                               'scan_parser_sha256': PARSER_SHA}]}
            with self.assertRaises(RuntimeError) as e:
                sg.build_timeline(tl, pathlib.Path(d))
            self.assertIn('SOURCE_HASH_MISMATCH', str(e.exception))

    def test_sources_file_runs_and_history_identical(self):
        """제출 원천 목록 실행 + 과거 4개 원천에서 r8 과 r9 결과 JSON 이 같다."""
        src = json.loads((HERE / 'sources-20261204.json').read_text(encoding='utf-8'))
        out = cs.build(src, (HERE / src['base']).resolve())
        self.assertEqual(out['timeline']['scan']['ranges']['containers'][0]['in_log_windows']['scans'], 33)
        r8 = EVID / 'claude-r7-followup-20261204' / 'cause-r8'
        if CODE == r8.resolve():
            return
        for name in ('sources-20261201.json', 'sources-20261202.json', 'sources-20261203.json', 'sources-20261203-r5.json'):
            s = json.loads((HERE / name).read_text(encoding='utf-8'))
            self.assertEqual((HERE / name).read_bytes(), (r8 / name).read_bytes(), name)
            a = cs.build(s, (HERE / s['base']).resolve())
            self.assertNotIn('ranges', (a.get('timeline') or {}).get('scan', {}), name)


class CollectionHead(unittest.TestCase):
    def head(self, mutate):
        doc = real()
        mutate(doc)
        return run(doc)

    def assertUncollected(self, res, reason):
        c = ranges(res)['containers'][0]['in_log_windows']
        self.assertTrue(isinstance(c, str) and c.startswith(U) and reason in c, c)
        self.assertTrue(res['scan']['scans'].startswith(U), res['scan']['scans'])

    def test_parser_pin_mismatch(self):
        self.assertUncollected(self.head(lambda d: d.update(scan_parser_sha256='f' * 64)), 'PARSER_SHA256_UNVERIFIED')

    def test_parser_version(self):
        self.assertUncollected(self.head(lambda d: d['scan_collection'].update(parser='scan5/1')), 'PARSER_VERSION')

    def test_fields_not_original(self):
        self.assertUncollected(self.head(lambda d: d['scan_collection']['fields'].pop()), 'FIELDS_NOT_ORIGINAL_11')

    def test_session_id(self):
        self.assertUncollected(self.head(lambda d: d['scan_collection'].update(session_id=93)), 'SESSION_ID')

    def test_collection_missing(self):
        self.assertUncollected(self.head(lambda d: d.pop('scan_collection')), 'SCAN_COLLECTION_MISSING')

    def test_counts_mismatch_row_dropped(self):
        self.assertUncollected(self.head(lambda d: d['dyn94_scans'].pop(5)), 'COUNTS_MISMATCH')

    def test_counts_invalid(self):
        self.assertUncollected(self.head(lambda d: d['scan_collection']['counts'].update(DEFECT=None)), 'COUNTS_INVALID')

    def test_rows_missing_is_uncollected_not_zero(self):
        self.assertUncollected(self.head(lambda d: d.pop('dyn94_scans')), 'MISSING')

    def test_other_session_lines_not_rows(self):
        def m(d):
            d['scan_collection']['counts']['other_session_lines'] = 4
            recount(d)
        c = cont(self.head(m))
        self.assertEqual(c['scans'], 33)

    def test_unparsed_lines_make_counts_unconfirmed(self):
        def m(d):
            d['scan_collection']['counts']['unparsed_scan_lines'] = 2
            recount(d)
        c = cont(self.head(m))
        self.assertTrue(c['scans'].startswith(C) and '시각 불명 2행' in c['scans'], c['scans'])
        for k in F11:
            self.assertTrue(isinstance(c['metric_sums'][k], str) and c['metric_sums'][k].startswith(C), k)


class RowDefects(unittest.TestCase):
    def row(self, i, mutate):
        doc = real()
        mutate(doc['dyn94_scans'][i])
        return cont(run(recount(doc)))

    def test_truncated_extra_field_not_zero(self):
        def m(r):
            for k in F11[4:]:
                r['metrics'].pop(k)
            r['metric_defects'] = {k: 'TRUNCATED' for k in F11[4:]}
            r['line_status'] = 'PARTIAL_LINE'
        c = self.row(3, m)
        for k in F11[4:]:
            self.assertEqual(c['metric_sums'][k][:len(C)], C, k)
            self.assertIn('결측 1회차', c['metric_sums'][k])
        for k in F11[:4]:
            self.assertIsInstance(c['metric_sums'][k], int, k)
        self.assertEqual(c['scans'], 33)
        self.assertTrue(any('TRUNCATED' in x for x in c['scan_defects']))

    def test_header_cut_all_truncated(self):
        def m(r):
            r.update(metrics={}, metric_defects={k: 'TRUNCATED' for k in F11}, line_status='PARTIAL_LINE', watched=None,
                     watched_defect='TRUNCATED')
        c = self.row(0, m)
        for k in F11:
            self.assertTrue(str(c['metric_sums'][k]).startswith(C), k)
        self.assertTrue(str(c['scans_with_evaluation']).startswith(C))

    def test_missing_field_without_defect_mark(self):
        c = self.row(2, lambda r: r['metrics'].pop('WF미검증차단'))
        self.assertTrue(str(c['metric_sums']['WF미검증차단']).startswith(C))

    def test_null_invalid_duplicate_marks(self):
        for reason in ('NULL', 'INVALID', 'DUPLICATE', 'MISSING'):
            def m(r, reason=reason):
                r['metrics'].pop('RANGE차단')
                r['metric_defects'] = {'RANGE차단': reason}
                r['line_status'] = 'DEFECT'
            c = self.row(1, m)
            self.assertTrue(str(c['metric_sums']['RANGE차단']).startswith(C), reason)
            self.assertTrue(any('RANGE차단 ' + reason in x for x in c['scan_defects']), reason)

    def test_unknown_defect_reason_whole_row(self):
        def m(r):
            r['metric_defects'] = {'HOLD': 'ZERO'}
            r['line_status'] = 'DEFECT'
        c = self.row(1, m)
        for k in F11:
            self.assertTrue(str(c['metric_sums'][k]).startswith(C), k)

    def test_line_status_conflicts(self):
        def complete_with_defect(r):
            r['metrics'].pop('SELL')
            r['metric_defects'] = {'SELL': 'NULL'}
        def defect_without_defect(r):
            r['line_status'] = 'DEFECT'
        def unknown_status(r):
            r['line_status'] = 'OK'
        for m, tag in ((complete_with_defect, 'LINE_STATUS_CONFLICT:COMPLETE'), (defect_without_defect, 'LINE_STATUS_CONFLICT:DEFECT'),
                       (unknown_status, 'LINE_STATUS_INVALID')):
            doc = real()
            m(doc['dyn94_scans'][4])
            if tag != 'LINE_STATUS_INVALID':
                recount(doc)
            res = run(doc)
            c = cont(res)
            if tag == 'LINE_STATUS_INVALID':   # 모르는 상태는 머리 건수와도 안 맞는다 → 원천 전체 미수집
                self.assertTrue(c.startswith(U) and 'COUNTS_MISMATCH' in c, c)
                continue
            self.assertTrue(any(tag in x for x in c['scan_defects']), (tag, c['scan_defects']))
            self.assertTrue(str(c['metric_sums']['HOLD']).startswith(C), tag)

    def test_value_and_defect_both(self):
        def m(r):
            r['metric_defects'] = {'HOLD': 'DUPLICATE'}
            r['line_status'] = 'DEFECT'
        c = self.row(0, m)
        self.assertTrue(any('VALUE_AND_DEFECT:HOLD' in x for x in c['scan_defects']))

    def test_counts_exceed_watched(self):
        c = self.row(0, lambda r: r['metrics'].update(SELL=5))
        self.assertTrue(any('COUNTS_EXCEED_WATCHED' in x for x in c['scan_defects']))
        self.assertTrue(str(c['metric_sums']['SELL']).startswith(C))

    def test_unknown_field_whole_row(self):
        c = self.row(0, lambda r: r['metrics'].update(BUY=0))
        self.assertNotIn('BUY', c['metric_sums'])
        self.assertTrue(any('UNKNOWN_FIELD:BUY' in x for x in c['scan_defects']))


class Evaluation(unittest.TestCase):
    def one(self, metrics, watched=8, defects=None):
        doc = real()
        r = {'at': '2026-12-04T05:30:00Z', 'watched': watched, 'metrics': metrics, 'line_status': 'DEFECT' if defects else 'COMPLETE'}
        if defects:
            r['metric_defects'] = defects
        doc['dyn94_scans'] = [r]
        return cont(run(recount(doc)))

    def z(self, **kw):
        m = dict.fromkeys(F11, 0)
        m.update(kw)
        return m

    def test_all_skipped_is_no_evaluation(self):
        self.assertEqual(self.one(self.z(캔들부족=1, 캔들미갱신=7))['scans_with_evaluation'], 0)

    def test_buy_gate_only_is_evaluation(self):
        self.assertEqual(self.one(self.z(RANGE차단=1, 캔들미갱신=7))['scans_with_evaluation'], 1)

    def test_residual_buy_is_evaluation(self):
        c = self.one(self.z(캔들미갱신=7))
        self.assertEqual(c['scans_with_evaluation'], 1)

    def test_watched_invalid_zeros_unknown(self):
        doc = real()
        doc['dyn94_scans'] = [{'at': '2026-12-04T05:30:00Z', 'watched': None, 'metrics': self.z(캔들미갱신=7), 'line_status': 'DEFECT',
                               'watched_defect': 'NULL'}]
        c = cont(run(recount(doc)))
        self.assertTrue(str(c['scans_with_evaluation']).startswith(C))


class Mixing(unittest.TestCase):
    def legacy(self, at_list):
        """5칸 원천(scan_read) — input-sl-read 모양의 최소 문서."""
        return {'at': '2026-12-04T05:52:00Z', 'backend': {'started': '2026-12-04T05:16:51.421692006Z', 'running': True, 'image': 'x'},
                'log_window': {'first': at_list[0], 'last': at_list[-1], 'capture_scope': 'current container only'},
                'dyn94_scans': [{'at': a, 'watched': 8, 'metrics': {'HOLD': 1, 'SELL': 0, 'EMA200차단': 0, '캔들부족': 1, '캔들미갱신': 6}}
                                for a in at_list], 'guard_events': []}

    def test_mixed_span_extra_six_uncollected(self):
        res = run(real(), self.legacy(['2026-12-04T05:51:30Z', '2026-12-04T05:52:30Z']), shapes={1: 'scan_read'})
        day = ranges(res)['day']['scans']['metric_sums']
        for k in EXTRA6:
            self.assertTrue(day[k].startswith(U + '(5칸 원천 2회차'), (k, day[k]))
        self.assertIn('미확정(부분합 10', day['HOLD'])

    def test_legacy_only_span_has_no_extra_fields(self):
        res = run(real(), self.legacy(['2026-12-04T05:51:30Z', '2026-12-04T05:52:30Z']), shapes={1: 'scan_read'})
        tail = [s for s in res['segments'] if isinstance(s.get('scans'), dict) and s['start'] >= sg.ts('2026-12-04T05:51:24Z')]
        for s in tail:
            for k in EXTRA6:
                self.assertNotIn(k, s['scans']['metric_sums'])

    def test_duplicate_at_across_sources_counted_once_per_row(self):
        a, b = real(), real()
        b['at'] = '2026-12-04T05:55:00Z'
        res = run(a, b)
        c = cont(res)
        self.assertTrue(str(c['scans']).startswith(C) and '같은 시각 중복 66행' in c['scans'], c['scans'])
        self.assertIn('결측 66회차', c['metric_sums']['HOLD'])   # r8 은 같은 칸을 두 번 세어 132

    def test_gap_between_windows_partial(self):
        a = real()
        b = real()
        b['at'] = '2026-12-04T06:40:00Z'
        b['log_window'] = dict(b['log_window'], first='2026-12-04T06:00:00Z', last='2026-12-04T06:30:00Z')
        b['dyn94_scans'] = [dict(r, at='2026-12-04T06:%02d:00Z' % (i % 30)) for i, r in enumerate(b['dyn94_scans'][:20])]
        recount(b)
        res = run(a, b)
        c = cont(res)
        self.assertFalse(c['log_covers_all'])
        self.assertTrue(c['scans'].startswith(C) and '로그 창 사이 공백' in c['scans'], c['scans'])
        self.assertIn('12-04 14:51:23 ~ 12-04 15:00:00', ranges(res)['day']['log_uncollected_kst'])


if __name__ == '__main__':
    print('CODE_DIR', CODE.name)
    unittest.main(verbosity=2)
