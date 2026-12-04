"""scan11 파서·read11 원격 코드 로컬 시험. 외부 호출 없음 — 서버·docker·DB 를 부르지 않는다.

python -I -B -X utf8 test_scan11.py
- 실제 제품 출력 줄: integration-input-20261203/affected-r1 의 JUnit XML 에 보존된 DynamicTradingService 로그(읽기만, 체크섬 고정).
- read11.CODE 는 가짜 ui_worker·가짜 docker 로그로 이 프로세스 안에서만 실행한다(subprocess·소켓 차단).
"""
import hashlib
import json
import pathlib
import re
import socket
import subprocess
import sys
import types
import unittest

HERE = pathlib.Path(__file__).resolve().parent
EVID = HERE.parent.parent
sys.path.insert(0, str(HERE))
sys.path.insert(1, str(HERE.parent / 'cause-r8'))


def _forbidden(*a, **k):
    raise AssertionError('EXTERNAL_CALL_ATTEMPTED')


subprocess.run = subprocess.Popen = socket.create_connection = _forbidden
import scan11 as sp  # noqa: E402
import segments as sg  # noqa: E402  (cause-r8: 수집 행이 기존 집계에서 0 으로 바뀌지 않는지)

XML = EVID / 'integration-input-20261203' / 'affected-r1' / 'TEST-com.cryptoautotrader.api.service.DynamicInsufficientCandleBreakdownTest.xml'
XML_SHA = 'acd77415fc79206af04b93714a398ca9958e4abc387854134da966ecc54d3b34'
TS = '2026-12-04T05:30:01.123456789Z '
ZERO = ' '.join('%s=0' % k for k in sp.FIELDS)


def line(tail=ZERO, sid=94, watched='9', ts=TS, sep='—'):
    return ('%s2026-12-04 14:30:01.123 [scheduling-1] INFO  c.c.a.service.DynamicTradingService - '
            '[Dynamic] SCANNING 완료: 진입 조건 없음 (id=%s, 감시 %s개) %s %s' % (ts, sid, watched, sep, tail))


def parse(s):
    kind, row = sp.scan11_parse_line(s, 94)
    assert kind == 'ROW', (kind, s)
    return row


def real_lines():
    raw = XML.read_bytes()
    text = raw.decode('utf-8')
    return raw, [m.group(0) for m in re.finditer(r'\d\d:\d\d:\d\d\.\d+ \[Test worker\] INFO  c\.c\.a\.service\.DynamicTradingService - '
                                                 r'\[Dynamic\] SCANNING 완료:[^\n<]*', text)]


class RealProductLines(unittest.TestCase):
    def test_checksum_and_eleven_fields(self):
        raw, ls = real_lines()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), XML_SHA)
        self.assertTrue(ls)
        for s in ls:
            kind, row = sp.scan11_parse_line('2026-12-04T05:30:01Z ' + s, int(re.search(r'id=(\d+)', s).group(1)))
            self.assertEqual(kind, 'ROW', s)
            self.assertEqual(row['line_status'], 'COMPLETE', (s, row))
            self.assertEqual(sorted(row['metrics']), sorted(sp.FIELDS))

    def test_other_session_not_collected(self):
        _, ls = real_lines()
        res = sp.scan11_collect(['2026-12-04T05:30:01Z ' + s for s in ls], 94)   # 보존 줄은 id=21·22 등
        self.assertEqual(res['dyn94_scans'], [])
        self.assertEqual(res['scan_collection']['counts']['other_session_lines'], len(ls))

    def test_legacy_regex_collects_only_five(self):
        """원본 read.py 정규식(그 파일에서 읽어 옴)은 실제 줄에서 5칸만 잡는다 → 6칸은 그 원천에서 미수집."""
        src = (EVID / 'input-sl-review-20261203' / 'read.py').read_text(encoding='utf-8')
        pat = re.search(r"re\.findall\(r'(\([^']*\)=\(\\d\+\))'", src).group(1)
        _, ls = real_lines()
        got = set(k for k, _ in re.findall(pat, ls[0]))
        self.assertEqual(got, set(sp.LEGACY5))
        self.assertEqual(set(sp.FIELDS) - got, {'RANGE차단', '블랙스완차단', 'BTC급락차단', '손실쿨다운차단', '동일코인차단', 'WF미검증차단'})


class Values(unittest.TestCase):
    def test_normal_zero_complete(self):
        r = parse(line())
        self.assertEqual(r['line_status'], 'COMPLETE')
        self.assertEqual(r['metrics'], {k: 0 for k in sp.FIELDS})
        self.assertNotIn('metric_defects', r)
        self.assertEqual((r['watched'], r['at']), (9, TS.strip()))

    def test_positive_and_mojibake_separator(self):
        tail = ZERO.replace('HOLD=0', 'HOLD=7').replace('캔들부족=0', '캔들부족=12')
        r = parse(line(tail, sep='?'))
        self.assertEqual((r['metrics']['HOLD'], r['metrics']['캔들부족'], r['line_status']), (7, 12, 'COMPLETE'))

    def test_missing_middle_field(self):
        r = parse(line(ZERO.replace('RANGE차단=0 ', '')))
        self.assertEqual(r['metric_defects'], {'RANGE차단': 'MISSING'})
        self.assertNotIn('RANGE차단', r['metrics'])
        self.assertEqual(r['line_status'], 'DEFECT')
        self.assertEqual(len(r['metrics']), 10)

    def test_null_and_invalid(self):
        for v, why in (('null', 'NULL'), ('', 'INVALID'), ('-1', 'INVALID'), ('1.5', 'INVALID'), ('abc', 'INVALID'), ('007', 'INVALID'),
                       ('１', 'INVALID')):
            with self.subTest(v=v):
                r = parse(line(ZERO.replace('SELL=0', 'SELL=' + v)))
                self.assertEqual(r['metric_defects'], {'SELL': why})
                self.assertNotIn('SELL', r['metrics'])
                self.assertEqual(r['line_status'], 'DEFECT')

    def test_duplicate_key(self):
        for extra in ('HOLD=0', 'HOLD=3'):
            with self.subTest(extra=extra):
                r = parse(line(ZERO + ' ' + extra))
                self.assertEqual(r['metric_defects'], {'HOLD': 'DUPLICATE'})
                self.assertNotIn('HOLD', r['metrics'])
                self.assertEqual(r['line_status'], 'DEFECT')

    def test_unknown_key_and_watched(self):
        r = parse(line(ZERO + ' BUY=1'))
        self.assertEqual((r['unknown_tokens'], r['line_status']), (['BUY'], 'DEFECT'))
        self.assertEqual(len(r['metrics']), 11)
        r = parse(line(watched='null'))
        self.assertEqual((r['watched'], r['watched_defect'], r['line_status']), (None, 'NULL', 'DEFECT'))


class PartialLine(unittest.TestCase):
    def test_cut_after_field(self):
        full = line()
        cut = full[:full.index('BTC급락차단=0') + len('BTC급락차단=0')]
        r = parse(cut)
        self.assertEqual(r['line_status'], 'PARTIAL_LINE')
        self.assertEqual(sorted(r['metrics']), sorted(sp.FIELDS[:6]))
        self.assertEqual(set(r['metric_defects']), set(sp.FIELDS[6:]))
        self.assertEqual(set(r['metric_defects'].values()), {'TRUNCATED'})

    def test_cut_inside_value_or_name(self):
        full = line()
        for cut, n_ok in ((full[:full.index('BTC급락차단=0') + len('BTC급락차단=')], 5),
                          (full[:full.index('BTC급락차단=0') + len('BTC급')], 5),
                          (full[:full.index('HOLD=0')], 0)):
            with self.subTest(cut=cut[-12:]):
                r = parse(cut)
                self.assertEqual(r['line_status'], 'PARTIAL_LINE', r)
                self.assertEqual(len(r['metrics']), n_ok)
                self.assertEqual(set(r['metric_defects'].values()), {'TRUNCATED'})

    def test_cut_inside_header(self):
        full = line()
        r = parse(full[:full.index('감시') + 3])
        self.assertEqual((r['line_status'], r['watched']), ('PARTIAL_LINE', None))
        self.assertEqual(len(r['metric_defects']), 11)
        kind, _ = sp.scan11_parse_line(full[:full.index('(id=9') + len('(id=9')], 94)
        self.assertEqual(kind, 'UNPARSED')   # 세션 번호 미확정 — 다른 세션으로 세지도, 회차로 세지도 않는다

    def test_out_of_order_tail_missing_is_missing_not_truncated(self):
        r = parse(line(ZERO.replace('SELL=0 ', '').replace(' 캔들미갱신=0', '')))
        self.assertEqual(r['metric_defects'], {'SELL': 'MISSING', '캔들미갱신': 'MISSING'})
        self.assertEqual(r['line_status'], 'DEFECT')


class Collect(unittest.TestCase):
    def test_counts_and_scope(self):
        ls = [line(), line(ZERO.replace('HOLD=0', 'HOLD=null')), line()[:-20], line(sid=21), 'unrelated', line(ts='2026-12-04T05:31:01Z ')]
        res = sp.scan11_collect(ls, 94)
        c = res['scan_collection']
        self.assertEqual(c['counts'], {'lines_matched': 5, 'COMPLETE': 2, 'PARTIAL_LINE': 1, 'DEFECT': 1, 'other_session_lines': 1,
                                       'unparsed_scan_lines': 0})
        self.assertEqual(len(res['dyn94_scans']), 4)
        self.assertEqual(c['fields'], list(sp.FIELDS))
        self.assertIn('미수집이며 0 이 아니다', c['history'])
        self.assertIn('BUY 진입 회차', c['scope'])

    def test_rows_feed_r8_without_zero_fill(self):
        """새 행을 기존 집계(cause-r8 scan_rows)에 넣어도 잘린 칸·null 이 0 이 되지 않는다."""
        ls = [line(), line(ZERO.replace('HOLD=0', 'HOLD=null')), line()[:line().index('EMA200차단')]]
        rows = sp.scan11_collect(ls, 94)['dyn94_scans']
        doc = json.loads(json.dumps({'dyn94_scans': rows}))     # JSON 왕복(원격 출력과 같은 모양)
        evs, section, unplaced = sg.scan_rows(doc, 'r11')
        self.assertEqual((section, unplaced), (None, []))
        self.assertNotIn('bad', evs[0])
        self.assertEqual(evs[1]['bad'], {'HOLD': 'MISSING'})
        self.assertEqual(set(evs[2]['bad']), {'EMA200차단', '캔들부족', '캔들미갱신'})
        self.assertEqual(evs[2]['metrics'], {'HOLD': 0, 'SELL': 0})


class Read11Remote(unittest.TestCase):
    """read11.CODE 를 가짜 ui_worker·docker 출력으로 이 프로세스에서 실행한다. 서버 실행은 Codex 몫."""

    def load(self):
        fake_control = types.ModuleType('control')
        fake_control.call = _forbidden
        saved = sys.modules.get('control')
        sys.modules['control'] = fake_control
        try:
            ns = {'__name__': 'read11_under_test', '__file__': str(HERE / 'read11.py')}
            exec(compile((HERE / 'read11.py').read_bytes().decode('utf-8'), str(HERE / 'read11.py'), 'exec'), ns)
        finally:
            if saved is None:
                sys.modules.pop('control', None)
            else:
                sys.modules['control'] = saved
        return ns

    def test_code_shape(self):
        ns = self.load()
        code = ns['CODE']
        self.assertTrue(code.startswith(ns['SCAN11']))
        self.assertEqual(ns['SCAN11'].encode('utf-8'), (HERE / 'scan11.py').read_bytes())
        self.assertIn("EXPECTED_HEAD='bf2514f5a6cf79196c5ad65de667baf5ebd27497'", code)
        self.assertNotIn('BTC게이트', code)
        compile(code, 'readonly-input-sl', 'exec')

    def test_remote_code_with_fake_server(self):
        ns = self.load()
        logs = '\n'.join([line(), line(ZERO.replace('SELL=0', 'SELL=null'), ts='2026-12-04T05:31:01Z '), line(sid=21),
                          '2026-12-04T05:29:00Z x INFO c.c.a.service.Other - hello']).encode('utf-8')
        w = types.ModuleType('ui_worker')
        w.run = lambda cmd: b'bf2514f5a6cf79196c5ad65de667baf5ebd27497\n'
        w.info = lambda name: {'started': '2026-12-04T05:16:51Z'}
        w.now = lambda: '2026-12-04T05:40:00Z'
        w.get = lambda p: {'status': 'UP'}
        w.m = types.SimpleNamespace(sql_query=lambda q: '{"session": null, "open_positions": 0}')
        calls = []

        def fake_run(cmd, **k):
            calls.append(cmd)
            assert cmd[:2] == ['docker', 'logs'], cmd
            return types.SimpleNamespace(returncode=0, stdout=logs, stderr=b'')
        out = []
        saved = sys.modules.get('ui_worker')
        sys.modules['ui_worker'] = w
        subprocess.run = fake_run
        try:
            exec(compile(ns['CODE'], 'readonly-input-sl', 'exec'), {'__name__': '__main__', 'print': out.append})
        finally:
            subprocess.run = _forbidden
            if saved is None:
                sys.modules.pop('ui_worker', None)
        self.assertEqual(len(calls), 1)
        v = json.loads(out[0])
        self.assertEqual(len(v['dyn94_scans']), 2)
        self.assertEqual(v['dyn94_scans'][0]['metrics'], {k: 0 for k in sp.FIELDS})
        self.assertEqual(v['dyn94_scans'][1]['metric_defects'], {'SELL': 'NULL'})
        self.assertEqual(v['scan_collection']['counts']['other_session_lines'], 1)
        self.assertEqual(v['log_window']['first'], '2026-12-04T05:29:00Z')

    def test_head_pin_enforced(self):
        ns = self.load()
        w = types.ModuleType('ui_worker')
        w.run = lambda cmd: b'b2da889cdabef3cc068e87b8db08f6eb3745f2dd\n'
        sys.modules['ui_worker'] = w
        try:
            with self.assertRaisesRegex(RuntimeError, 'SOURCE_CHANGED'):
                exec(compile(ns['CODE'], 'readonly-input-sl', 'exec'), {'__name__': '__main__'})
        finally:
            sys.modules.pop('ui_worker', None)


if __name__ == '__main__':
    unittest.main(verbosity=2)
