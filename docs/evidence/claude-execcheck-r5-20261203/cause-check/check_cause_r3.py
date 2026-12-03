"""집계기 r3 직접 파일 경계 확인 — 입력 경보 표의 원천 범위 표시. 원본 r2·기존 JSON/표는 읽기만 한다.
사용: python -I -X utf8 check_cause_r3.py <r3 폴더> <r2 폴더> <N03 보고 원문 txt> <야간 표본 폴더>
외부 호출 0. 결과는 표준 출력 JSON 한 개.
"""
import hashlib
import json
import pathlib
import sys

mod_dir, r2_dir, report, samples_dir = (pathlib.Path(a).resolve() for a in sys.argv[1:5])
sys.path.insert(0, str(mod_dir))
import cause_summary as cs  # noqa: E402

U, SCOPE = cs.UNCOLLECTED, cs.SCOPE_NOTE
results = []


def check(name, ok, detail):
    results.append({'name': name, 'ok': bool(ok), 'detail': detail})


def raw_line(key, at, missing=3, allowed=2, closed=496, expected=499):
    """제품 CandleFreshnessGuard ERROR 로그 형식(r2 확인과 같은 모양). 값은 합성이고 대상·시각은 N03 보고의 것."""
    return ('2026-12-02T%s.000000000Z %s.000 [scheduler-3] ERROR c.c.api.service.CandleFreshnessGuard - 🔴 [캔들 최신성] '
            '%s 판정 불가 (DYNAMIC) — 이 회차의 진입·캔들 기반 청산을 하지 않는다: 결측 %d칸(허용 %d) — 완료 봉 %d개 / 기대 %d개 '
            '(2026-11-12T00:00Z ~ 2026-12-02T06:00Z)' % (at, at, key, missing, allowed, closed, expected))


N03 = [('KRW-BLEND:H1', '07:33:26'), ('KRW-WLFI:H1', '08:00:11'), ('KRW-NIL:H1', '08:00:12'),
       ('KRW-QTUM:H1', '08:31:03'), ('KRW-ANIME:H1', '12:31:07')]


def run(docs):
    """docs: [(원천 이름, 문서)]. 원천 이름이 None 이면 원천 미제공."""
    pts = [cs.pick_dynamic(d, 'candle_alert', 'DYNAMIC:94', src) for src, d in docs]
    return cs.from_dynamic_points(pts, 'DYNAMIC94 경계', 'DYNAMIC:94')


def row_of(s):
    md = cs.to_markdown({'day': 'X', 'sessions': [s], 'combined': {'evaluations': '-'}, 'calendar_month': '-',
                         'additional_sources_needed': []})
    return [ln for ln in md.splitlines() if ln.startswith('| DYNAMIC94 경계 |')][0]


# C1 — 한 원천에 5개 대상: 각 대상이 같은 원천 파일·서로 다른 줄 번호(1~5/5)·자기 로그 시각을 갖고, 칸 끝에 범위 표시 1회
s = run([('synthetic/one-source.json', {'at': '2026-12-02T13:00:00+00:00', 'db': {'dyn94': 'RUNNING'},
                                        'lines': [raw_line(k, t) for k, t in N03]})])
cg = s['input']['candle_guard_blocks']
row = row_of(s)
check('C1_one_source_five_targets_each_attributed',
      [b['key'] for b in cg] == [k for k, _ in N03]
      and [(b['source']['file'], b['source']['line'], b['source']['lines_in_source']) for b in cg]
      == [('synthetic/one-source.json', i + 1, 5) for i in range(5)]
      and [b['logged_at'] for b in cg] == ['2026-12-02T%s.000000000Z' % t for _, t in N03]
      and all(b['source']['point_at'] == '2026-12-02T13:00:00+00:00' and b['scope'] == SCOPE for b in cg)
      and all(k in row and ('2026-12-02T%s.000000000Z' % t) in row for k, t in N03) and row.count(SCOPE) == 1,
      {'cell_entries': [(b['key'], b['logged_at'], b['source']['line']) for b in cg], 'scope_in_row': row.count(SCOPE)})

# C2 — 대상별로 다른 원천: 각 항목이 자기 원천(파일·관측 시점·줄1/1)을 유지한다
s = run([('synthetic/p%d.json' % i, {'at': 'p%d-at' % i, 'db': {'dyn94': 'RUNNING'}, 'lines': [raw_line(k, t)]})
         for i, (k, t) in enumerate(N03)])
cg = s['input']['candle_guard_blocks']
row = row_of(s)
check('C2_five_sources_each_keep_own_scope',
      [(b['key'], b['source']['file'], b['source']['point_at'], b['source']['line'], b['source']['lines_in_source']) for b in cg]
      == [(k, 'synthetic/p%d.json' % i, 'p%d-at' % i, 1, 1) for i, (k, _) in enumerate(N03)]
      and all('synthetic/p%d.json' % i in row for i in range(5)),
      [(b['key'], b['source']['file']) for b in cg])

# C3 — '판정 재개' 줄은 회복으로 쓰지 않는다(r2 와 같음)
resume = raw_line('KRW-WLFI:H1', '09:00:00').replace('ERROR', 'WARN').replace('판정 불가', '판정 재개')
s = run([('synthetic/resume.json', {'at': 'x', 'db': {'dyn94': 'RUNNING'}, 'lines': [raw_line(k, t) for k, t in N03] + [resume]})])
cg = s['input']['candle_guard_blocks']
check('C3_resume_line_not_recovery', len(cg) == 5 and all(b['state'].startswith('OPEN') for b in cg)
      and all(b['source']['lines_in_source'] == 6 for b in cg), [(b['key'], b['state'][:4]) for b in cg])

# C4 — 로그 tail 제한 UNKNOWN 표본만: 표 칸도 '미수집'(0·빈칸·회복 아님)
unk = json.loads((samples_dir / 'sample-0184.json').read_text(encoding='utf-8'))
s = run([('sample-0184.json', {'at': unk['at'], 'db': unk['db'], 'lines': []})])
row = row_of(s)
check('C4_tail_unknown_only_uncollected_in_table', s['input']['candle_guard_blocks'] == U
      and row.split(' | ')[4] == U and SCOPE not in row, {'cell': row.split(' | ')[4], 'sample_input_guard': unk.get('input_guard')})

# C5 — 앞 시점 OPEN + 뒤 시점 줄 없음: 앞 항목이 자기 원천과 함께 남는다
s = run([('synthetic/a.json', {'at': 'a', 'db': {'dyn94': 'RUNNING'}, 'lines': [raw_line('KRW-BLEND:H1', '07:33:26')]}),
         ('synthetic/b.json', {'at': 'b', 'db': {'dyn94': 'RUNNING'}, 'lines': []})])
cg = s['input']['candle_guard_blocks']
check('C5_later_empty_point_does_not_clear', isinstance(cg, list) and len(cg) == 1 and cg[0]['state'].startswith('OPEN')
      and cg[0]['source']['file'] == 'synthetic/a.json', [(b['key'], b['source']['file']) for b in cg] if isinstance(cg, list) else cg)

# C6 — 보존 N03 보고 원문(요약 형식): 읽지 못해 미수집. BLEND 한 종·0·회복으로 바꾸지 않는다(어댑터 없음)
raw = report.read_bytes()
lines = raw.decode('utf-8').splitlines()
s = run([(report.name, {'at': '2026-12-02T13:00:07+00:00', 'db': {'dyn94': 'RUNNING'}, 'lines': lines})])
present = [k.split(':')[0] for k, _ in N03 if any(k.split(':')[0] in ln for ln in lines)]
check('C6_n03_summary_not_parsed_uncollected', s['input']['candle_guard_blocks'] == U and len(present) == 5
      and row_of(s).split(' | ')[4] == U,
      {'report_sha256': hashlib.sha256(raw).hexdigest(), 'targets_in_report': present})

# C7 — 시각·원천 미제공: 각각 미수집(추정 0). 줄 첫머리가 시각 형식이 아니면 다른 토큰을 시각으로 쓰지 않는다
no_ts = raw_line('KRW-BLEND:H1', '07:33:26').split(' ', 1)[1]           # 첫 토큰 '07:33:26.000' — 날짜 없는 시각
s = run([(None, {'db': {'dyn94': 'RUNNING'}, 'lines': [no_ts]})])
[b] = s['input']['candle_guard_blocks']
row = row_of(s)
check('C7_missing_time_or_source_is_uncollected',
      b['logged_at'] == U and b['source']['file'] == U and b['source']['point_at'] == U and b['source']['log_range'] == U
      and ('로그 %s' % U) in row and ('원천 %s' % U) in row and ('관측 %s' % U) in row,
      {'logged_at': b['logged_at'], 'source': b['source']})

# C8 — 실제 보존 12-02 원천(build 경유): 07:36 원천 한 줄이 그 파일·줄1/1·원래 로그 시각과 함께, 범위 표시로 나온다.
#      나머지 4종은 이 원천에 없으므로 표에 없다(현재 5종 상태처럼 보이지 않는다). 로그 조회 범위는 원천이 주지 않아 미수집.
src = mod_dir / 'sources-20261202.json'
sj = json.loads(src.read_text(encoding='utf-8'))
r = cs.build(sj, (src.parent / sj['base']).resolve())
new = [x for x in r['sessions'] if x['session'].startswith('DYNAMIC94 12-02')][0]
[b] = new['input']['candle_guard_blocks']
md = cs.to_markdown(r)
row = [ln for ln in md.splitlines() if ln.startswith('| DYNAMIC94 12-02')][0]
check('C8_real_20261202_row_scoped',
      (b['key'], b['logged_at'], b['source']['file'], b['source']['line'], b['source']['lines_in_source'], b['source']['point_at'],
       b['source']['log_range'])
      == ('KRW-BLEND:H1', '2026-12-02T07:33:26.160421063Z', 'ui-adopt-rollout-20261202/candle-alert-073624932379Z.json', 1, 1,
          '2026-12-02T07:36:24.790277+00:00', U)
      and row.endswith(' — ' + SCOPE + ' | 미수집/미수집/미수집 | 미수집/미수집/미수집 | 미수집/미수집 | 미수집 | 미수집 | 미수집/미수집 | 미수집 | 미수집 |')
      and not any(k.split(':')[0] in row for k, _ in N03[1:]),
      {'cell': row.split(' | ')[4]})

# C9 — 원본 r2 집계기·기존 JSON/표·원천 목록은 바뀌지 않았다(claude-night-20261203/SHA256SUMS 의 값)
preserved = {'cause_summary.py': '63baf9b46de6ef0833a282645c0cbb276b8a402df7450e6a783b099ae54715e7',
             'summary-20261202.json': 'fbf8018150c836845f61fe5e0a061dd0915536ef0d2e7c9998e278a64236cd87',
             'summary-20261202.md': 'd6971beb9097b539f5069f9748fbee9bf8df19e13567430c3d736c7adfeb5afb',
             'sources-20261202.json': 'dc69535b5594bdb799490123f64a781923fe6243f973713f2003d430bb6ba3f6',
             'sources-20261201.json': 'ead3f05d37684025bc4c91188b9e3fba86a679aac70aa060a71eb3263abe283a'}
got = {n: hashlib.sha256((r2_dir / n).read_bytes()).hexdigest() for n in preserved}
same_lists = all((mod_dir / n).read_bytes() == (r2_dir / n).read_bytes() for n in ('sources-20261201.json', 'sources-20261202.json'))
check('C9_r2_originals_unchanged_and_source_lists_copied_verbatim', got == preserved and same_lists,
      {n: got[n] == h for n, h in preserved.items()})

print(json.dumps({'module_sha256': hashlib.sha256((mod_dir / 'cause_summary.py').read_bytes()).hexdigest(),
                  'checks': results,
                  'pass': sum(1 for x in results if x['ok'] is True),
                  'fail': sum(1 for x in results if x['ok'] is False)}, ensure_ascii=False, indent=1))
