"""Codex 집계 보완(segments_checked.py)의 독립 반례 검토 — 파일 시험만(외부 호출 없음).

python -I -B -X utf8 test_review.py
- A: 실제 파서(scan11/1)가 만드는 행 모양을 수정본에 넣어, 정상 행은 그대로·결함 행은 결측으로 남고
     새 거절(METRIC_DEFECTS_INVALID·UNKNOWN_TOKENS_INVALID)이 실제 출력에 걸리지 않는지 확인한다.
- B: 손상 입력의 metric_defects × unknown_tokens × line_status 조합 전체에서 '정상 평가/확정 잔여'가 되는 경우가
     파서 출력과 같은 의미(결함 없음 표기)일 때뿐인지 확인한다.
- C: 범위 밖 관찰(watched_defect 가 거짓 값으로 존재) — 원문 r9 부터 같은 동작, 현재 기대값으로 고정해 둔다.
"""
import itertools
import pathlib
import runpy
import socket
import subprocess
import unittest

HERE = pathlib.Path(__file__).resolve().parent
EVID = HERE.parent


def _forbidden(*a, **k):
    raise AssertionError('EXTERNAL_CALL_ATTEMPTED')


subprocess.run = subprocess.Popen = socket.create_connection = _forbidden
SP = runpy.run_path(str(EVID / 'claude-r7-followup-20261204/scan-read11/scan11.py'))
NEW = runpy.run_path(str(EVID / 'review-ops-next-20261204/segments_checked.py'))
OLD = runpy.run_path(str(EVID / 'claude-ops-next-20261204/cause-r9/segments.py'))
F = NEW['SCAN11_FIELDS']
ALL = NEW['ALL']
TS = '2026-12-04T05:30:01.123456789Z '


def line(tail, watched='9'):
    return ('%s2026-12-04 14:30:01.123 [scheduling-1] INFO  c.c.a.service.DynamicTradingService - '
            '[Dynamic] SCANNING 완료: 진입 조건 없음 (id=94, 감시 %s개) — %s' % (TS, watched, tail))


def vals(**over):
    d = {k: '0' for k in F}
    d.update(over)
    return ' '.join('%s=%s' % (k, v) for k, v in d.items())


def ev(m, row):
    return m['scan_rows11']({'dyn94_scans': [row]}, 'review')[0][0]


def outcome(m, e):
    iss = e.get('bad') or {}
    return m['eval_state'](e, iss), m['residual'](e, iss)


class A_ParserShapes(unittest.TestCase):
    LINES = {
        'complete_hold1': (line(vals(HOLD='1')), True),
        'complete_zero_skip': (line(vals(캔들부족='9')), True),
        'null_value': (line(vals(SELL='null')), False),
        'invalid_value': (line(vals(SELL='-1')), False),
        'unknown_token_kv': (line(vals() + ' 새칸=3'), False),
        'unknown_token_bare': (line('HOLD=0 x ' + vals()[len('HOLD=0 '):]), False),
        'duplicate': (line(vals() + ' HOLD=0'), False),
        'missing_mid': (line(' '.join('%s=0' % k for k in F if k != 'RANGE차단')), False),
        'truncated_tail': (line(' '.join('%s=0' % k for k in F[:4]) + ' 블랙'), False),
        'watched_null': (line(vals(), watched='null'), False),
        'head_cut': ('%s2026-12-04 14:30:01.123 [s] INFO  c.c.a.service.DynamicTradingService - '
                     '[Dynamic] SCANNING 완료: 진입 조건 없음 (id=94, 감' % TS, False),
    }

    def test_parser_rows(self):
        for name, (ln, clean) in self.LINES.items():
            with self.subTest(name):
                kind, row = SP['scan11_parse_line'](ln, 94)
                self.assertEqual(kind, 'ROW')
                row['at'] = '2026-12-04T14:30:01+09:00'
                e = ev(NEW, row)
                bad = e.get('bad') or {}
                self.assertNotIn(bad.get(ALL), ('METRIC_DEFECTS_INVALID', 'UNKNOWN_TOKENS_INVALID'))
                if clean:
                    self.assertEqual(bad, {})
                    self.assertEqual(e, ev(OLD, row))   # 정상 실제 행은 원문 r9 와 같은 사건
                else:
                    self.assertTrue(bad or e.get('watched_invalid'))
                    self.assertIsNone(NEW['residual'](e, bad))
                if 'unknown_tokens' in row:
                    self.assertEqual(bad, {ALL: 'UNKNOWN_TOKENS'})
                    self.assertIsNone(outcome(NEW, e)[0])


class B_DamagedMatrix(unittest.TestCase):
    MD = {'absent': None, 'empty': {}, 'null': 'NULL_VALUE', 'list': [], 'str': 'INVALID',
          'valid_hold_null': {'HOLD': 'NULL'}, 'unknown_key': {'X': 'INVALID'}, 'unknown_reason': {'HOLD': 'WHAT'},
          'lower_reason': {'HOLD': 'null'}, 'num_reason': {'HOLD': 1}, 'list_reason': {'HOLD': []}}
    UT = {'absent': None, 'empty': [], 'null': 'NULL_VALUE', 'zero': 0, 'false': False, 'str': 'x', 'emptystr': '',
          'dict': {}, 'nonstr': [1], 'tok': ['x'], 'emptytok': ['']}
    LS = ('COMPLETE', 'DEFECT', 'PARTIAL_LINE')

    def build(self, md, ut, ls):
        row = {'at': '2026-12-04T14:30:00+09:00', 'watched': 3, 'line_status': ls,
               'metrics': {k: (1 if k == 'SELL' else 0) for k in F}}
        for key, v in (('metric_defects', md), ('unknown_tokens', ut)):
            if v is not None:
                row[key] = None if v == 'NULL_VALUE' else v
        if isinstance(md, dict) and isinstance(md.get('HOLD'), str) and md['HOLD'] in NEW['DEFECT_REASONS']:
            del row['metrics']['HOLD']   # 실제 파서처럼 결함 칸은 값이 없다
        return row

    def test_only_clean_meaning_is_confirmed(self):
        leaks = []
        for (mn, md), (un, ut), ls in itertools.product(self.MD.items(), self.UT.items(), self.LS):
            e = ev(NEW, self.build(md, ut, ls))
            bad = e.get('bad') or {}
            ev_state, res = outcome(NEW, e)
            confirmed_all = not bad and res is not None
            clean_meaning = mn in ('absent', 'empty') and un in ('absent', 'empty') and ls == 'COMPLETE'
            # PARTIAL_LINE 인데 TRUNCATED 가 아닌 결함만 있는 행은 파서가 만들지 않지만, 결과는 DEFECT 와 같은 칸 단위 결측이다.
            per_field_ok = mn == 'valid_hold_null' and un in ('absent', 'empty') and ls in ('DEFECT', 'PARTIAL_LINE')
            if confirmed_all and not clean_meaning:
                leaks.append((mn, un, ls, 'CONFIRMED_ROW'))
            if per_field_ok:
                # 칸 결함만: HOLD 만 결측, 잔여·HOLD 는 미확정, SELL=1 로 평가는 참
                self.assertEqual(bad, {'HOLD': 'NULL'})
                self.assertIsNone(res)
                self.assertIs(ev_state, True)
            elif not clean_meaning:
                self.assertIn(ALL, bad, (mn, un, ls))
                self.assertIsNone(ev_state, (mn, un, ls))
                self.assertIsNone(res, (mn, un, ls))
        self.assertEqual(leaks, [])

    def test_zero_row_not_confirmed_zero_when_unknown(self):
        """모든 칸 0·감시 수 = 0 행: 해석 못한 자료가 있으면 '평가 없음(False)'·잔여 0 으로 확정되지 않는다."""
        for ut in (['x'], 0, '', {}, [1]):
            for md in ({'X': 'INVALID'}, {'HOLD': 'x'}, None):
                row = {'at': '2026-12-04T14:30:00+09:00', 'watched': 0, 'line_status': 'DEFECT',
                       'metrics': {k: 0 for k in F}, 'unknown_tokens': ut}
                if md is not None:
                    row['metric_defects'] = md
                e = ev(NEW, row)
                self.assertEqual(outcome(NEW, e), (None, None), (ut, md))


class C_OutOfScopeWatchedDefect(unittest.TestCase):
    """범위 밖: watched_defect 가 존재하나 거짓 값이면 무시된다(원문 r9 와 같음). 실제 파서는 이 모양을 만들지 않는다."""

    def test_falsy_watched_defect_is_ignored(self):
        for wd in (None, '', 0, False, [], {}):
            row = {'at': '2026-12-04T14:30:00+09:00', 'watched': 3, 'line_status': 'COMPLETE',
                   'metrics': {k: (1 if k == 'SELL' else 0) for k in F}, 'watched_defect': wd}
            for m in (OLD, NEW):
                e = ev(m, row)
                self.assertNotIn('bad', e)
                self.assertNotIn('watched_invalid', e)
                self.assertEqual(outcome(m, e), (True, 2))   # 현재 동작: 확정 잔여 2

    def test_truthy_unknown_watched_defect_is_conservative(self):
        row = {'at': '2026-12-04T14:30:00+09:00', 'watched': 3, 'line_status': 'DEFECT',
               'metrics': {k: 0 for k in F}, 'watched_defect': 'WHAT'}
        e = ev(NEW, row)
        self.assertTrue(e.get('watched_invalid'))
        self.assertEqual(outcome(NEW, e), (None, None))


if __name__ == '__main__':
    unittest.main(verbosity=2)
