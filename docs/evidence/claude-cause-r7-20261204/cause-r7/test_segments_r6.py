"""r6 필수 구역 결측 경계·영향 시험.

python -I -X utf8 test_segments_r6.py   (cause-r6 폴더에서)
외부 호출(subprocess·소켓)은 막는다. 실제 sealed 원천은 읽기만 하고 메모리에서만 변형한다.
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
EVID = HERE.parent.parent
sys.path.insert(0, str(HERE))


def _forbidden(*a, **k):
    raise AssertionError('EXTERNAL_CALL_ATTEMPTED')


subprocess.run = subprocess.Popen = socket.create_connection = _forbidden
import segments as sg  # noqa: E402
import cause_summary as cs  # noqa: E402

U, C = sg.UNCOLLECTED, sg.UNCONFIRMED
ZERO3 = {'BUY': 0, 'SELL': 0, 'HOLD': 0}


def sha(b):
    return hashlib.sha256(b).hexdigest()


def render(result):
    j = (json.dumps(result, ensure_ascii=False, indent=1, default=str) + '\n').encode('utf-8')
    m = cs.to_markdown(result).encode('utf-8')
    return j, m


def real():
    """실제 sealed 원천(r5 목록의 decisions 항목, 해시 검사 포함)."""
    spec = json.loads((HERE / 'sources-20261203-r5.json').read_bytes())['timeline']['decisions']
    c = sg._read_checked(EVID, spec['counts'])['db']
    d = sg._read_checked(EVID, spec['details'])['db']
    return c, d, spec


def syn(new_orders=None):
    c = {'snapshot_at': '2026-12-03T05:15:26+00:00',
         'decisions': [{'session_type': 'DYNAMIC', 'session_id': 94, 'signal': 'HOLD', 'rows': 122, 'first_at': '2026-12-02T15:00:19+00:00',
                        'last_at': '2026-12-03T05:01:04+00:00', 'marked_executed': 0, 'has_block_reason': 0},
                       {'session_type': 'DYNAMIC', 'session_id': 94, 'signal': 'SELL', 'rows': 1, 'first_at': '2026-12-02T19:00:57+00:00',
                        'last_at': '2026-12-02T19:00:57+00:00', 'marked_executed': 0, 'has_block_reason': 1},
                       {'session_type': 'LIVE', 'session_id': 203, 'signal': 'HOLD', 'rows': 16, 'first_at': '2026-12-02T15:00:19+00:00',
                        'last_at': '2026-12-03T05:00:19+00:00', 'marked_executed': 0, 'has_block_reason': 0}],
         'new_orders': [] if new_orders is None else new_orders}
    d = {'at': '2026-12-03T05:16:54+00:00',
         'blocks': [{'session_type': 'DYNAMIC', 'session_id': 94, 'reason_code': 'SCANNING_NO_POSITION_TO_SELL', 'rows': 1}],
         'after_user_grant': [{'signal': 'HOLD', 'rows': 8, 'first_at': '2026-12-03T04:30:11+00:00', 'last_at': '2026-12-03T05:01:04+00:00'}]}
    return c, d


SPEC = {'sessions': ['DYNAMIC:94', 'LIVE:203'], 'day_start': '2026-12-03T00:00:00+09:00', 'signals': ['BUY', 'SELL', 'HOLD'],
        'split': {'at': '2026-12-03T13:20:14.359592+09:00', 'label': 'x', 'session': 'DYNAMIC:94'}, 'retention_basis': 'syn'}
SECTIONS = [('counts', 'decisions'), ('counts', 'new_orders'), ('details', 'blocks'), ('details', 'after_user_grant')]
ORDER = {'session_kind': 'DYNAMIC', 'session_id': 94, 'side': 'BID', 'state': 'DONE', 'rows': 1}


def mutate(doc_name, key, how, base=None):
    c, d = base or syn()
    obj = c if doc_name == 'counts' else d
    how(obj, key)
    return c, d


def set_(v):
    return lambda o, k: o.__setitem__(k, v)


def row(i, field, v):
    def f(o, k):
        o[k][i][field] = v
    return f


def drop(i, field):
    def f(o, k):
        del o[k][i][field]
    return f


class ProbeCounterexamples(unittest.TestCase):
    """review-cause-r5 probe_missing.py 의 반례3을 같은 실제 원천·같은 변형으로 고정한다."""

    def run_case(self, which, key, null):
        c, d, spec = real()
        obj = copy.deepcopy(c if which == 'counts' else d)
        if null:
            obj[key] = None
        else:
            obj.pop(key)
        c2, d2 = (obj, d) if which == 'counts' else (c, obj)
        return sg.decide(c2, d2, spec)

    def test_missing_decisions_not_zero(self):
        v = self.run_case('counts', 'decisions', False)
        self.assertNotEqual(v['day']['DYNAMIC:94']['signals'], ZERO3)
        self.assertTrue(v['day']['DYNAMIC:94']['signals'].startswith(U + '(counts.decisions MISSING'))
        self.assertEqual(v['before_split_derived']['signals'], C)
        self.assertEqual(v['required_sections_uncollected'], {'counts.decisions': 'MISSING'})

    def test_null_after_user_grant_not_zero(self):
        v = self.run_case('details', 'after_user_grant', True)
        self.assertNotEqual(v['after_split']['signals'], ZERO3)
        self.assertTrue(v['after_split']['signals'].startswith(U + '(details.after_user_grant NULL'))
        self.assertEqual(v['before_split_derived']['signals'], C)

    def test_missing_new_orders_not_zero(self):
        v = self.run_case('counts', 'new_orders', False)
        o = v['new_order_rows']['DYNAMIC:94']
        self.assertIsInstance(o, str)
        self.assertTrue(o.startswith(U + '(counts.new_orders MISSING'))
        st = v['stages']['DYNAMIC:94']
        self.assertEqual((st['외부 제출·체결·청산'], st['정산']), (U, U))   # '0'·'해당 없음(주문 0)'으로 바꾸지 않음


class SectionBoundary(unittest.TestCase):
    """네 필수 구역 × (누락·null·배열 아님·빈 객체·행 결함·중복) — 모두 미수집이며 0 이 아니다."""

    def assert_uncollected(self, doc, key, how, reason_prefix, base=None):
        r = sg.decide(*mutate(doc, key, how, base), SPEC)
        got = r.get('required_sections_uncollected', {}).get('%s.%s' % (doc, key), '')
        self.assertTrue(got.startswith(reason_prefix), (doc, key, got))
        return r

    def test_container_level(self):
        for doc, key in SECTIONS:
            with self.subTest(doc=doc, key=key):
                self.assert_uncollected(doc, key, lambda o, k: o.pop(k), 'MISSING')
                self.assert_uncollected(doc, key, set_(None), 'NULL')
                self.assert_uncollected(doc, key, set_({}), 'NOT_LIST:dict')
                self.assert_uncollected(doc, key, set_('[]'), 'NOT_LIST:str')
                self.assert_uncollected(doc, key, set_(0), 'NOT_LIST:int')
                self.assert_uncollected(doc, key, set_([None]), 'ROW_NOT_OBJECT:0')

    def test_row_fields(self):
        cases = [  # (구역, 필드, 잘못된 값)
            ('decisions', 'session_id', True), ('decisions', 'session_id', '94'), ('decisions', 'rows', -1),
            ('decisions', 'rows', 1.0), ('decisions', 'rows', None), ('decisions', 'signal', ''), ('decisions', 'session_type', None),
            ('decisions', 'first_at', '2026-12-02T15:00:19'), ('decisions', 'last_at', 'x'), ('decisions', 'first_at', 1796223600),
            ('decisions', 'marked_executed', None), ('decisions', 'has_block_reason', '1'),
            ('blocks', 'reason_code', None), ('blocks', 'rows', '1'), ('blocks', 'session_id', 94.0),
            ('after_user_grant', 'rows', None), ('after_user_grant', 'signal', 7), ('after_user_grant', 'first_at', None),
        ]
        for key, field, bad in cases:
            doc = 'counts' if key == 'decisions' else 'details'
            with self.subTest(key=key, field=field, bad=bad):
                self.assert_uncollected(doc, key, row(0, field, bad), 'ROW_FIELD_INVALID:0:' + field)
        for key, field in [('decisions', 'rows'), ('decisions', 'marked_executed'), ('blocks', 'session_type'), ('after_user_grant', 'last_at')]:
            doc = 'counts' if key == 'decisions' else 'details'
            with self.subTest(key=key, missing=field):
                self.assert_uncollected(doc, key, drop(0, field), 'ROW_FIELD_MISSING:0:' + field)

    def test_new_orders_rows(self):
        base = syn([dict(ORDER)])
        self.assertEqual(sg.decide(*base, SPEC)['new_order_rows']['DYNAMIC:94']['rows'], 1)   # 정상 행은 그대로
        for field, bad in [('rows', None), ('side', ''), ('session_id', '94'), ('state', None)]:
            with self.subTest(field=field):
                self.assert_uncollected('counts', 'new_orders', row(0, field, bad), 'ROW_FIELD_INVALID:0:' + field, syn([dict(ORDER)]))
        self.assert_uncollected('counts', 'new_orders', drop(0, 'session_kind'), 'ROW_FIELD_MISSING:0:session_kind', syn([dict(ORDER)]))
        self.assert_uncollected('counts', 'new_orders', lambda o, k: None, 'DUPLICATE_KEY:1:DYNAMIC/94/BID/DONE', syn([dict(ORDER), dict(ORDER)]))

    def test_time_order_and_duplicates(self):
        self.assert_uncollected('counts', 'decisions', row(1, 'first_at', '2026-12-03T00:00:00+00:00'), 'ROW_TIME_ORDER:1')
        self.assert_uncollected('details', 'after_user_grant', row(0, 'last_at', '2026-12-03T04:00:00+00:00'), 'ROW_TIME_ORDER:0')
        dup = lambda o, k: o[k].append(dict(o[k][0], rows=1))   # noqa: E731  같은 집계키의 다른 건수 — 덮어쓰지 않는다
        self.assert_uncollected('counts', 'decisions', dup, 'DUPLICATE_KEY:3:DYNAMIC/94/HOLD')
        self.assert_uncollected('details', 'blocks', dup, 'DUPLICATE_KEY:1:DYNAMIC/94/SCANNING_NO_POSITION_TO_SELL')
        self.assert_uncollected('details', 'after_user_grant', dup, 'DUPLICATE_KEY:1:HOLD')


class NormalEmptyIsZero(unittest.TestCase):
    def test_empty_lists_are_confirmed_zero(self):
        c, d = syn()
        d['blocks'] = []
        d['after_user_grant'] = []
        r = sg.decide(c, d, SPEC)
        self.assertNotIn('required_sections_uncollected', r)
        self.assertEqual(r['new_order_rows']['DYNAMIC:94'], {'rows': 0, 'by_side_state': {}})
        self.assertEqual(r['stages']['DYNAMIC:94']['정산'], sg.NOT_APPLICABLE + '(주문 0)')
        self.assertEqual(r['after_split']['signals'], ZERO3)
        self.assertEqual(r['blocks']['DYNAMIC:94'], {})
        self.assertEqual(r['before_split_derived']['signals'], {'BUY': 0, 'SELL': 1, 'HOLD': 122})

    def test_empty_decisions_is_zero(self):
        c, d = syn()
        c['decisions'] = []
        d['blocks'] = []
        r = sg.decide(c, d, SPEC)
        self.assertEqual(r['day']['LIVE:203']['signals'], ZERO3)
        self.assertEqual(r['blocks_check']['LIVE:203'], '일치')


class PartialImpact(unittest.TestCase):
    """한 구역 결측 → 그 구역에 의존하는 칸만 미확정, 다른 정상 구역은 부분 결과로 유지."""

    def test_decisions_missing(self):
        c, d = syn()
        del c['decisions']
        r = sg.decide(c, d, SPEC)
        self.assertEqual(r['blocks']['DYNAMIC:94'], {'SCANNING_NO_POSITION_TO_SELL': 1})   # 유지
        self.assertEqual(r['after_split']['signals'], {'BUY': 0, 'SELL': 0, 'HOLD': 8})    # 유지
        self.assertEqual(r['before_split_derived']['signals'], C)
        self.assertFalse(r['before_split_derived']['conditions']['decisions_collected'])
        self.assertTrue(r['blocks_check']['DYNAMIC:94'].startswith(C))
        self.assertTrue(r['stages']['DYNAMIC:94']['임대·한도 차단'].startswith(C))
        self.assertTrue(r['stages']['DYNAMIC:94']['평가'].startswith(U))

    def test_blocks_missing(self):
        c, d = syn()
        d['blocks'] = None
        r = sg.decide(c, d, SPEC)
        self.assertEqual(r['day']['DYNAMIC:94']['signals'], {'BUY': 0, 'SELL': 1, 'HOLD': 122})
        self.assertEqual(r['before_split_derived']['signals'], {'BUY': 0, 'SELL': 1, 'HOLD': 114})   # 차감은 blocks 와 무관
        self.assertTrue(r['blocks_check']['DYNAMIC:94'].startswith(C))
        st = r['stages']['DYNAMIC:94']
        self.assertTrue(st['보호·실행 차단(사유)'].startswith(U))
        self.assertTrue(st['임대·한도 차단'].startswith(C))

    def test_after_missing_with_scans(self):
        c, d = syn()
        del d['after_user_grant']
        scans = [{'at': sg.ts('2026-12-03T05:01:04+00:00'), 'metrics': {'HOLD': 7, 'SELL': 0}}]
        r = sg.decide(c, d, SPEC, scans)
        self.assertEqual(r['before_split_derived']['signals'], C)
        self.assertEqual(r['before_split_derived']['conditions'], {'after_user_grant_collected': False})
        self.assertIsInstance(r['log_vs_db_after_split'], str)
        self.assertTrue(r['log_vs_db_after_split'].startswith(C))   # '불일치'로도, '일치'로도 판정하지 않음
        self.assertEqual(r['day']['DYNAMIC:94']['signals'], {'BUY': 0, 'SELL': 1, 'HOLD': 122})

    def test_required_times_fail_explicitly(self):
        for doc, key, v in [('counts', 'snapshot_at', None), ('details', 'at', None), ('counts', 'snapshot_at', 'x'),
                            ('details', 'at', '2026-12-03T05:16:54'), ('counts', 'snapshot_at', 1796269926)]:
            with self.subTest(doc=doc, key=key, v=v):
                c, d = syn()
                (c if doc == 'counts' else d)[key] = v
                with self.assertRaisesRegex(RuntimeError, 'REQUIRED_TIME_INVALID'):
                    sg.decide(c, d, SPEC)
        c, d = syn()
        del c['snapshot_at']
        with self.assertRaisesRegex(RuntimeError, 'REQUIRED_TIME_INVALID'):
            sg.decide(c, d, SPEC)

    def test_markdown_shows_uncollected_not_zero(self):
        c, d, spec = real()
        c = copy.deepcopy(c)
        del c['new_orders']
        c['decisions'] = None
        lines = sg._md_r5({'decisions': sg.decide(c, d, spec)})
        txt = '\n'.join(lines)
        self.assertIn('DYNAMIC:94 ' + U + '(counts.new_orders MISSING)', txt)
        self.assertIn('필수 구역 미수집', txt)
        day_rows = [x for x in lines if x.startswith('| 12-03 00:00:00 ~')]
        self.assertTrue(day_rows and all(U + '(counts.decisions NULL)' in x for x in day_rows), day_rows)
        self.assertFalse(any('| 0 | 0 | 0 |' in x for x in day_rows))


class CompleteSourceParity(unittest.TestCase):
    """현재 완전한 원천: r6 출력 = 기존 제출 출력(바이트). 분모·집계 불변."""

    def check(self, sources, base, out_dir):
        j, m = render(cs.build(sources, base))
        self.assertEqual(sha(j), sha((out_dir / 'summary-20261203.json').read_bytes()), 'json')
        self.assertEqual(sha(m), sha((out_dir / 'summary-20261203.md').read_bytes()), 'md')

    def test_r5_sources(self):
        # r5 out 은 cs.main(텍스트 모드, Windows 줄끝)으로 썼고 그 바이트가 SHA256SUMS 에 고정돼 있다 → 같은 방식으로 쓴다.
        src = HERE / 'sources-20261203-r5.json'
        out = EVID / 'claude-cause-r5-20261203' / 'out'
        with tempfile.TemporaryDirectory() as d:
            cs.main(['x', str(src), d])
            for name in ('summary-20261203.json', 'summary-20261203.md'):
                self.assertEqual(sha(pathlib.Path(d, name).read_bytes()), sha((out / name).read_bytes()), name)

    def test_extended_sources(self):
        s = json.loads((EVID / 'review-cause-r5-20261203' / 'sources-extended.json').read_bytes())
        self.check(s, EVID, EVID / 'review-cause-r5-20261203' / 'extended-output')


if __name__ == '__main__':
    unittest.main(verbosity=2)
