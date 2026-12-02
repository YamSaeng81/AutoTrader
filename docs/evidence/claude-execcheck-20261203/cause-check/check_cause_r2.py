"""집계기 r2 직접 파일 경계 확인(원본 미변경) — 여러 입력 경보 대상·재개 미관측·로그 tail 제한 UNKNOWN.
사용: python -I -X utf8 check_cause_r2.py <cause_summary.py 가 있는 폴더> <N03 보고 원문 txt> <야간 표본 폴더>
외부 호출 0. 결과는 표준 출력 JSON 한 개.
"""
import hashlib
import json
import pathlib
import sys

mod_dir, report, samples_dir = (pathlib.Path(a).resolve() for a in sys.argv[1:4])
sys.path.insert(0, str(mod_dir))
import cause_summary as cs  # noqa: E402

U = cs.UNCOLLECTED
results = []


def check(name, ok, detail):
    results.append({'name': name, 'ok': bool(ok), 'detail': detail})


def raw_line(key, at, missing=3, allowed=2, closed=496, expected=499):
    """제품 CandleFreshnessGuard ERROR 로그 형식(test_cause.BLEND_LINE 과 같은 모양). 값은 합성이고 시각은 N03 보고의 대상·시각."""
    return ('2026-12-02T%s.000000000Z %s.000 [scheduler-3] ERROR c.c.api.service.CandleFreshnessGuard - 🔴 [캔들 최신성] '
            '%s 판정 불가 (DYNAMIC) — 이 회차의 진입·캔들 기반 청산을 하지 않는다: 결측 %d칸(허용 %d) — 완료 봉 %d개 / 기대 %d개 '
            '(2026-11-12T00:00Z ~ 2026-12-02T06:00Z)' % (at, at, key, missing, allowed, closed, expected))


N03 = [('KRW-BLEND:H1', '07:33:26'), ('KRW-WLFI:H1', '08:00:11'), ('KRW-NIL:H1', '08:00:12'),
       ('KRW-QTUM:H1', '08:31:03'), ('KRW-ANIME:H1', '12:31:07')]


def run(docs):
    pts = [cs.pick_dynamic(d, 'candle_alert', 'DYNAMIC:94') for d in docs]
    return cs.from_dynamic_points(pts, 'DYNAMIC94 경계', 'DYNAMIC:94')


# B1 — 같은 원천에 5개 대상(제품 로그 형식): 5개가 따로, 모두 OPEN(로그 시점), 회복으로 바뀌지 않는다
s = run([{'at': '2026-12-02T13:00:00+00:00', 'db': {'dyn94': 'RUNNING'}, 'lines': [raw_line(k, t) for k, t in N03]}])
cg = s['input']['candle_guard_blocks']
check('B1_five_targets_kept_separate', isinstance(cg, list) and [b['key'] for b in cg] == [k for k, _ in N03]
      and all(b['state'].startswith('OPEN') and b['class'] == cs.INPUT_BLOCK for b in cg),
      [(b['key'], b['logged_at'][11:19], b['state']) for b in cg] if isinstance(cg, list) else cg)
md = cs.to_markdown({'day': 'B1', 'sessions': [s], 'combined': {'evaluations': '-'}, 'calendar_month': '-',
                     'additional_sources_needed': []})
check('B1_markdown_lists_all_five', all(k in md for k, _ in N03), [k for k, _ in N03 if k not in md])

# B2 — 대상별로 다른 시점 원천에 흩어진 경우도 합쳐진다(한 대상만 남지 않는다)
s = run([{'at': 'p%d' % i, 'db': {'dyn94': 'RUNNING'}, 'lines': [raw_line(k, t)]} for i, (k, t) in enumerate(N03)])
cg = s['input']['candle_guard_blocks']
check('B2_points_merge_not_single', isinstance(cg, list) and len(cg) == 5, [b['key'] for b in cg] if isinstance(cg, list) else cg)

# B3 — '판정 재개' 로그가 섞여도 r2 는 재개를 회복으로 쓰지 않는다(불가 행만 OPEN(로그 시점)으로 남김 — 그 시점 이후는 모름)
resume = raw_line('KRW-WLFI:H1', '09:00:00').replace('ERROR', 'WARN').replace('판정 불가', '판정 재개')
s = run([{'at': 'x', 'db': {'dyn94': 'RUNNING'}, 'lines': [raw_line(k, t) for k, t in N03] + [resume]}])
cg = s['input']['candle_guard_blocks']
check('B3_resume_line_not_counted_as_recovery', len(cg) == 5 and not any('회복' == b['state'] or 'RECOVER' in b['state'] for b in cg)
      and all(b['state'].startswith('OPEN') for b in cg), [(b['key'], b['state']) for b in cg])

# B4 — 로그 tail 제한으로 결과가 없는 시점(야간 표본 UNKNOWN 모양)만 있으면 미수집 — 0·회복이 아니다
unk = json.loads((samples_dir / 'sample-0184.json').read_text(encoding='utf-8'))
s = run([{'at': unk['at'], 'db': unk['db'], 'lines': []}])
check('B4_tail_unknown_only_is_uncollected', s['input']['candle_guard_blocks'] == U,
      {'sample_input_guard': unk.get('input_guard'), 'result': s['input']['candle_guard_blocks']})

# B5 — 앞 시점 OPEN + 뒤 시점 tail UNKNOWN(줄 없음): 앞 경보가 그대로 남고 회복으로 지워지지 않는다
s = run([{'at': 'a', 'db': {'dyn94': 'RUNNING'}, 'lines': [raw_line('KRW-BLEND:H1', '07:33:26')]},
         {'at': 'b', 'db': {'dyn94': 'RUNNING'}, 'lines': []}])
cg = s['input']['candle_guard_blocks']
check('B5_later_unknown_does_not_clear_open', isinstance(cg, list) and len(cg) == 1 and cg[0]['state'].startswith('OPEN'),
      [(b['key'], b['state']) for b in cg] if isinstance(cg, list) else cg)

# B6 — 실제 보존 N03 보고 원문(요약 형식) 그대로: r2 정규식은 제품 로그 형식만 읽는다 → 5종을 읽지 못하고 미수집.
#      BLEND 한 종으로 줄이지도, 0/회복으로 쓰지도 않는다. (보고 형식 어댑터가 없다는 사실의 확인)
raw = report.read_bytes()
lines = raw.decode('utf-8').splitlines()
s = run([{'at': '2026-12-02T13:00:07+00:00', 'db': {'dyn94': 'RUNNING'}, 'lines': lines}])
present = [k.split(':')[0] for k, _ in N03 if any(k.split(':')[0] in ln for ln in lines)]
check('B6_n03_summary_text_not_parsed_is_uncollected', s['input']['candle_guard_blocks'] == U and len(present) == 5,
      {'report_sha256': hashlib.sha256(raw).hexdigest(), 'targets_in_report': present,
       'result': s['input']['candle_guard_blocks']})

# B7 — 12-02 실제 원천(07:36 한 줄)의 표: BLEND 한 종만 표시되며 로그 시각·원천 범위가 표에 없다(관찰 기록, 통과/실패 아님)
src = json.loads((mod_dir / 'summary-20261202.json').read_text(encoding='utf-8'))
row = [x for x in src['sessions'] if x['session'].startswith('DYNAMIC94 12-02')][0]
cg = row['input']['candle_guard_blocks']
md = (mod_dir / 'summary-20261202.md').read_text(encoding='utf-8')
observed = {'json_entries': [(b['key'], b['logged_at'], b['state']) for b in cg],
            'markdown_cell_has_logged_at': any(b['logged_at'][:19] in md for b in cg),
            'markdown_mentions_source_scope': '원천 로그' in md or '로그 시점' in md}
results.append({'name': 'B7_observation_20261202_table', 'ok': None, 'detail': observed})

print(json.dumps({'module_sha256': hashlib.sha256((mod_dir / 'cause_summary.py').read_bytes()).hexdigest(),
                  'checks': results,
                  'pass': sum(1 for r in results if r['ok'] is True),
                  'fail': sum(1 for r in results if r['ok'] is False)}, ensure_ascii=False, indent=1))
