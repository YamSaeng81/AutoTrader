"""scan12 — 709cfd4d DynamicTradingService SCANNING 요약 줄 12칸 파서·분류(외부 호출 없음, re 만 사용).

기준 원문: 후보 709cfd4d web-api/.../DynamicTradingService.java 1371~1375행. 11칸 뒤에 '평가원장차단={}'(attemptBlocked) 추가.
scan11(scan11/1)은 고치지 않는다. 원천의 제품 SHA로 파서를 고르며, 줄 모양으로 11/12칸을 추측하지 않는다.
- 12칸 원천에서 평가원장차단이 없으면 결측(MISSING/TRUNCATED)이지 0 이 아니다.
- 11칸 과거 원천 행에는 평가원장차단을 채우지 않는다: classify 가 NOT_COLLECTED 로 돌려준다.
"""
import re

SCAN12_VERSION = 'scan12/1'
FIELDS11 = ('HOLD', 'SELL', 'EMA200차단', 'RANGE차단', '블랙스완차단', 'BTC급락차단', '손실쿨다운차단', '동일코인차단',
            'WF미검증차단', '캔들부족', '캔들미갱신')
LEDGER = '평가원장차단'
FIELDS12 = FIELDS11 + (LEDGER,)
BUY_GATES = ('EMA200차단', 'RANGE차단', '블랙스완차단', 'BTC급락차단', '손실쿨다운차단', '동일코인차단', 'WF미검증차단')
SKIPS12 = ('캔들부족', '캔들미갱신', LEDGER)   # 평가원장차단 = 전략 평가 자체를 하지 않은 코인(HOLD 신호 아님)
SCAN_MARK = '[Dynamic] SCANNING 완료:'
_HEAD = re.compile(r'\[Dynamic\] SCANNING 완료: 진입 조건 없음 \(id=(\d+), 감시 ([^\s)]*)개\)')
_ID = re.compile(r'\(id=(\d+),')
_COUNT = re.compile(r'0|[1-9][0-9]*')


def scan12_parse_line(line, sid, fields=FIELDS12):
    """scan11_parse_line 과 같은 규칙, 칸 목록만 인자로 받는다."""
    if not ('DynamicTradingService - ' in line and SCAN_MARK in line):
        return None, None
    at = line.split()[0] if line.split() else None
    m = _HEAD.search(line)
    if not m:
        im = _ID.search(line)
        if im and im.group(1) != str(sid):
            return 'OTHER_SESSION', None
        if not im:
            return 'UNPARSED', None
        return 'ROW', {'at': at, 'watched': None, 'metrics': {}, 'metric_defects': {k: 'TRUNCATED' for k in fields},
                       'line_status': 'PARTIAL_LINE', 'watched_defect': 'TRUNCATED'}
    if m.group(1) != str(sid):
        return 'OTHER_SESSION', None
    row = {'at': at, 'watched': None, 'metrics': {}, 'line_status': 'COMPLETE'}
    w = m.group(2)
    if _COUNT.fullmatch(w):
        row['watched'] = int(w)
    else:
        row['watched_defect'] = 'NULL' if w == 'null' else 'INVALID'
    seen, defects, extra, vals = [], {}, [], {}
    toks = line[m.end():].split()
    for i, t in enumerate(toks):
        if '=' not in t:
            if i == len(toks) - 1 and seen and len(seen) < len(fields) and t and fields[len(seen)].startswith(t):
                pass
            elif seen or extra:
                extra.append(t)
            continue
        k, v = t.split('=', 1)
        if k not in fields:
            extra.append(k)
            continue
        if k in vals:
            defects[k] = 'DUPLICATE'
        vals.setdefault(k, []).append(v)
        seen.append(k)
    n = len(seen)
    trunc = n < len(fields) and tuple(seen) == fields[:n] and not extra and 'DUPLICATE' not in defects.values()
    for k, vs in vals.items():
        if defects.get(k) == 'DUPLICATE':
            continue
        if trunc and k == seen[-1] and vs[0] == '':
            defects[k] = 'TRUNCATED'
            continue
        if _COUNT.fullmatch(vs[0]):
            row['metrics'][k] = int(vs[0])
        else:
            defects[k] = 'NULL' if vs[0] == 'null' else 'INVALID'
    for k in fields:
        if k not in vals:
            defects[k] = 'TRUNCATED' if trunc else 'MISSING'
    if defects:
        row['metric_defects'] = {k: defects[k] for k in fields if k in defects}
    if extra:
        row['unknown_tokens'] = extra
    if trunc:
        row['line_status'] = 'PARTIAL_LINE'
    elif defects or extra or 'watched_defect' in row:
        row['line_status'] = 'DEFECT'
    return 'ROW', row


def scan12_collect(lines, sid):
    rows, c = [], {'lines_matched': 0, 'COMPLETE': 0, 'PARTIAL_LINE': 0, 'DEFECT': 0, 'other_session_lines': 0, 'unparsed_scan_lines': 0}
    for line in lines:
        kind, row = scan12_parse_line(line, sid)
        if kind is None:
            continue
        c['lines_matched'] += 1
        if kind == 'OTHER_SESSION':
            c['other_session_lines'] += 1
        elif kind == 'UNPARSED':
            c['unparsed_scan_lines'] += 1
        else:
            c[row['line_status']] += 1
            rows.append(row)
    return {'dyn94_scans': rows, 'scan_collection': {'parser': SCAN12_VERSION, 'session_id': sid, 'fields': list(FIELDS12), 'counts': c}}


def classify(row, parser):
    """한 회차를 원장거절·HOLD·BUY잔여·결측으로 나눈다. 모르는 값은 None/사유로 남기고 0 으로 만들지 않는다.
    parser: 'scan11/1'(과거 11칸) 또는 'scan12/1'."""
    fields = {'scan11/1': FIELDS11, 'scan12/1': FIELDS12}[parser]
    m, md = row.get('metrics') or {}, row.get('metric_defects') or {}
    out = {'hold': m.get('HOLD'), 'sell': m.get('SELL'),
           'buy_gate_blocked': None if any(k not in m for k in BUY_GATES) else sum(m[k] for k in BUY_GATES),
           'ledger_blocked': 'NOT_COLLECTED' if parser == 'scan11/1' else m.get(LEDGER, md.get(LEDGER, 'MISSING')),
           'defects': dict(md), 'buy_residual': None}
    complete = row.get('line_status') == 'COMPLETE' and all(k in m for k in fields) and isinstance(row.get('watched'), int) \
        and not row.get('unknown_tokens') and 'watched_defect' not in row
    if complete:
        r = row['watched'] - sum(m[k] for k in fields)
        out['buy_residual'] = r if r >= 0 else None
        if r < 0:
            out['defects']['*'] = 'COUNTS_EXCEED_WATCHED'
    return out
