"""scan11 — DynamicTradingService '[Dynamic] SCANNING 완료: 진입 조건 없음' 로그 줄 11칸 파서(외부 호출 없음, re 만 사용).

기준 원문: 운영 source bf2514f5a6cf79196c5ad65de667baf5ebd27497
  web-api/src/main/java/com/cryptoautotrader/api/service/DynamicTradingService.java 1366~1370행
  "[Dynamic] SCANNING 완료: 진입 조건 없음 (id={}, 감시 {}개) — HOLD={} SELL={} EMA200차단={} RANGE차단={} 블랙스완차단={}
   BTC급락차단={} 손실쿨다운차단={} 동일코인차단={} WF미검증차단={} 캔들부족={} 캔들미갱신={}"
이 파일은 read11.py 가 원격 읽기 코드 앞에 그대로 붙여 보낸다. 그래서 모듈 수준 부작용·다른 import 가 없어야 한다.

칸 값 구분(0 으로 바꾸지 않는다):
- 정상: 0 또는 앞자리 0 없는 양의 정수 → metrics
- MISSING: 칸 이름이 없음(줄 중간 결측)          - TRUNCATED: 줄이 끝에서 잘려 뒤쪽 칸이 없음(한 줄 부분수집)
- NULL: 값이 'null'                              - INVALID: 빈 값·음수·소수·글자 등
- DUPLICATE: 같은 칸이 두 번(값이 같아도 쓰지 않음)
줄 상태: COMPLETE(11칸 정상·모르는 칸 없음) / PARTIAL_LINE(앞 n칸만 순서대로 있고 끝에서 잘림) / DEFECT(그 밖 결함).
"""
import re

SCAN11_VERSION = 'scan11/1'
FIELDS = ('HOLD', 'SELL', 'EMA200차단', 'RANGE차단', '블랙스완차단', 'BTC급락차단', '손실쿨다운차단', '동일코인차단',
          'WF미검증차단', '캔들부족', '캔들미갱신')
LEGACY5 = ('HOLD', 'SELL', 'EMA200차단', '캔들부족', '캔들미갱신')   # 기존 read.py 정규식이 실제 줄에서 잡던 칸
SCAN_MARK = '[Dynamic] SCANNING 완료:'
_HEAD = re.compile(r'\[Dynamic\] SCANNING 완료: 진입 조건 없음 \(id=(\d+), 감시 ([^\s)]*)개\)')
_ID = re.compile(r'\(id=(\d+),')   # 쉼표까지 있어야 세션 번호가 확정된다('(id=9' 로 잘린 줄은 UNPARSED)
_COUNT = re.compile(r'0|[1-9][0-9]*')


def scan11_is_scan_line(line):
    return 'DynamicTradingService - ' in line and SCAN_MARK in line


def _value(v):
    if _COUNT.fullmatch(v):
        return int(v), None
    return None, ('NULL' if v == 'null' else 'INVALID')


def scan11_parse_line(line, sid):
    """→ (구분, 행). 구분: 'ROW' | 'OTHER_SESSION' | 'UNPARSED' | None(스캔 줄 아님)."""
    if not scan11_is_scan_line(line):
        return None, None
    at = line.split()[0] if line.split() else None
    m = _HEAD.search(line)
    if not m:
        im = _ID.search(line)
        if im and im.group(1) != str(sid):
            return 'OTHER_SESSION', None
        if not im:
            return 'UNPARSED', None
        # 세션은 맞지만 머리(감시 수·닫는 괄호)까지 오기 전에 잘린 줄: 회차는 있으나 모든 칸 잘림
        return 'ROW', {'at': at, 'watched': None, 'metrics': {}, 'metric_defects': {k: 'TRUNCATED' for k in FIELDS},
                       'line_status': 'PARTIAL_LINE', 'watched_defect': 'TRUNCATED'}
    if m.group(1) != str(sid):
        return 'OTHER_SESSION', None
    row = {'at': at, 'watched': None, 'metrics': {}, 'line_status': 'COMPLETE'}
    w = m.group(2)
    if _COUNT.fullmatch(w):
        row['watched'] = int(w)
    else:
        row['watched_defect'] = 'NULL' if w == 'null' else 'INVALID'
    seen, defects, extra = [], {}, []
    vals = {}
    toks = line[m.end():].split()
    last_partial = None
    for i, t in enumerate(toks):
        if '=' not in t:
            if i == len(toks) - 1 and seen and len(seen) < len(FIELDS) and FIELDS[len(seen)].startswith(t) and t:
                last_partial = t           # 마지막 토큰이 다음 칸 이름의 앞부분 → 잘림
            elif seen or extra:
                extra.append(t)            # 칸 사이에 '=' 없는 토큰
            continue                       # 머리 뒤 구분자(— 또는 인코딩 깨진 ?)
        k, v = t.split('=', 1)
        if k not in FIELDS:
            extra.append(k)
            continue
        if k in vals:
            defects[k] = 'DUPLICATE'
        vals.setdefault(k, []).append(v)
        seen.append(k)
    n = len(seen)
    # 앞 n칸이 원문 순서 그대로(중복·모르는 토큰 없음)이고 뒤가 없으면 끝에서 잘린 줄로 본다.
    # 마지막 토큰이 다음 칸 이름의 앞부분(last_partial)이어도 같다. 끝 칸 값이 비었으면 그 칸도 잘림.
    trunc = n < len(FIELDS) and tuple(seen) == FIELDS[:n] and not extra and 'DUPLICATE' not in defects.values()
    for k, vs in vals.items():
        if defects.get(k) == 'DUPLICATE':
            continue
        if trunc and k == seen[-1] and vs[0] == '':
            defects[k] = 'TRUNCATED'
            continue
        iv, bad = _value(vs[0])
        if bad:
            defects[k] = bad
        else:
            row['metrics'][k] = iv
    for k in FIELDS:
        if k not in vals:
            defects[k] = 'TRUNCATED' if trunc else 'MISSING'
    if defects:
        row['metric_defects'] = {k: defects[k] for k in FIELDS if k in defects}
    if extra:
        row['unknown_tokens'] = extra
    if trunc and n < len(FIELDS):
        row['line_status'] = 'PARTIAL_LINE'
    elif defects or extra or 'watched_defect' in row:
        row['line_status'] = 'DEFECT'
    return 'ROW', row


def scan11_collect(lines, sid):
    """→ {'dyn94_scans': 행 목록, 'scan_collection': 수집 범위·건수}. 행 순서는 입력 줄 순서."""
    rows, c = [], {'lines_matched': 0, 'COMPLETE': 0, 'PARTIAL_LINE': 0, 'DEFECT': 0, 'other_session_lines': 0, 'unparsed_scan_lines': 0}
    for line in lines:
        kind, row = scan11_parse_line(line, sid)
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
    return {'dyn94_scans': rows, 'scan_collection': {
        'parser': SCAN11_VERSION, 'session_id': sid, 'fields': list(FIELDS), 'legacy_fields': list(LEGACY5),
        'counts': c,
        'scope': ('이 읽기 log_window 안의 "SCANNING 완료: 진입 조건 없음" 줄만 회차로 센다. BUY 진입 회차는 이 줄을 찍지 않으므로 '
                  '여기 없다. 로그 창 밖·창 사이 공백은 미수집이다.'),
        'history': ('이전 원천(read.py)은 이 줄에서 HOLD·SELL·EMA200차단·캔들부족·캔들미갱신 5칸만 수집했다. '
                    'RANGE차단·블랙스완차단·BTC급락차단·손실쿨다운차단·동일코인차단·WF미검증차단 6칸은 그 원천에서 미수집이며 0 이 아니다.')}}
