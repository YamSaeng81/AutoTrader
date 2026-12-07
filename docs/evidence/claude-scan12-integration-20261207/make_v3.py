"""codex v2(watched-defect-review-20261204/segments_checked_v2.py)를 바꾸지 않고 v3 새 사본을 만든다. 각 치환은 정확히 1회여야 한다.
python -I -B -X utf8 make_v3.py"""
import hashlib, pathlib
R = pathlib.Path(__file__).resolve().parent
SRC = R.parent / 'watched-defect-review-20261204' / 'segments_checked_v2.py'
V2_SHA = hashlib.sha256(SRC.read_bytes()).hexdigest()
s = SRC.read_bytes().decode('utf-8')


def rep(a, b):
    global s
    assert s.count(a) == 1, (s.count(a), a[:80])
    s = s.replace(a, b)


rep('''  기동~첫 줄·마지막 줄~읽기는 '미수집'이다. 하루 창 전체는 로그 창이 다 덮지 않으면 회차·합을 '미확정(부분합 …, 미수집 …)'으로 쓴다.
"""''', '''  기동~첫 줄·마지막 줄~읽기는 '미수집'이다. 하루 창 전체는 로그 창이 다 덮지 않으면 회차·합을 '미확정(부분합 …, 미수집 …)'으로 쓴다.

v3(12-07, claude-scan12-integration-20261207) — 12칸(평가원장차단) 원천 연결. codex v2 의 다른 규칙·칸은 그대로(새 사본).
- 새 원천 모양 scan_read12: read12 결과. 원천의 product_sha(전체 40자 소문자 16진)를 PRODUCT_CONTRACTS 에서 정확히 찾아
  파서 판·칸 목록·파서 해시를 정한다. 줄 모양·접두사로 11/12칸을 추측하지 않는다. 모르는 SHA·원천 목록 핀 불일치·
  계약과 다른 파서 해시는 그 원천의 스캔 전체가 '미수집(사유)'다.
- 12칸 행은 r9 11칸 행과 같은 엄격 검증(scan_rows11 을 칸 목록 인자로)을 쓴다. scan12.classify 는 검증기로 쓰지 않는다.
- 평가원장차단은 건너뜀 칸이다(전략 평가 안 함). HOLD·BUY 관문·DB 오류 건수로 세지 않는다. 칸 없는 코인 사건 = 감시 − 12칸 합.
- 11/12칸 혼합 구간: 평가원장차단 합은 '미수집(11칸 이하 원천 N회차, 12칸 부분합 M)'. 11칸 회차를 0 으로 채우지 않는다.
- 12칸 원천이 없으면 출력은 v2 와 바이트 동일.
"""''')
rep('''    return points, events + scans


# ── r7''', '''    return points, events + scans


# ── v3: 12칸 원천(scan-read12) ───────────────────────────────────────
def product_contract(doc, item):
    """→ (계약 또는 None, 사유). 전체 SHA 정확 일치만 신뢰한다. 원천 목록(item)의 product_sha 핀과 파서 해시 핀도 계약과 같아야 한다."""
    sha = doc.get('product_sha')
    if not isinstance(sha, str) or not PRODUCT_SHA_RE.fullmatch(sha):
        return None, 'PRODUCT_SHA_INVALID:%s' % (sha if isinstance(sha, str) else type(sha).__name__)
    k = PRODUCT_CONTRACTS.get(sha)
    if k is None:
        return None, 'PRODUCT_SHA_UNTRUSTED:' + sha
    if item.get('product_sha') != sha:
        return None, 'PRODUCT_SHA_PIN_MISMATCH'
    if item.get('scan_parser_sha256') != k['parser_sha256']:
        return None, 'PARSER_SHA256_NOT_CONTRACT'
    return k, None


def from_scan_read12(doc, src, target, item):
    """v3: read12 결과. 관측점·입력 경보는 scan_read 와 같다. 회차는 제품 SHA 계약의 칸 목록으로 r9 와 같은 엄격 검증을 한다."""
    points, events = from_scan_read(dict(doc, dyn94_scans=[]), src, target, item)
    win = events[0]
    events = [win] + [e for e in events[1:] if e['kind'] != 'SCAN']
    win.pop('scan_section', None)
    win.pop('unplaced', None)
    win['container_started'] = ts((doc.get('backend') or {}).get('started')) if isinstance(doc.get('backend'), dict) else None
    win['read_at'] = ts(doc.get('at'))
    k, why = product_contract(doc, item)
    if k is None:
        win['parser'] = 'UNTRUSTED'
        win['scan_section'] = why
        return points, events
    win['parser'] = k['parser']
    win['fields'] = k['fields']
    win['product_sha'] = doc['product_sha']
    section, unparsed, counts = collection_defect(doc, item, k)
    if counts is not None:
        win['collection_counts'] = counts
    scans = []
    if section is None:
        scans, section, unplaced = scan_rows11(doc, src, k['fields'])
        unparsed = unparsed + unplaced
    if section:
        win['scan_section'] = section
    if unparsed:
        win['unplaced'] = unparsed
    return points, events + scans


# ── r7''')
rep('''COUNT_KEYS = ('lines_matched', 'COMPLETE', 'PARTIAL_LINE', 'DEFECT', 'other_session_lines', 'unparsed_scan_lines')
''', '''COUNT_KEYS = ('lines_matched', 'COMPLETE', 'PARTIAL_LINE', 'DEFECT', 'other_session_lines', 'unparsed_scan_lines')
# v3: 신뢰 계약. 로그 원문(DynamicTradingService '진입 조건 없음' 줄)을 git show 로 대조한 전체 SHA 만 넣는다.
LEDGER = '평가원장차단'
SCAN12_FIELDS = SCAN11_FIELDS + (LEDGER,)
SCAN11_PARSER_SHA256 = '373fc882c8bcee504a5c8e34105b811eb9acec0d1380c41bc8db40e54b817e3e'   # scan-read11/scan11.py
SCAN12_PARSER_SHA256 = 'fe7549447c6d6ee31451b62c7f64f066a8086ce97f7080795e520a556d88b94a'   # claude-eval-ledger-column/scan12.py
_K11 = {'parser': SCAN11_PARSER, 'fields': SCAN11_FIELDS, 'parser_sha256': SCAN11_PARSER_SHA256}
_K12 = {'parser': 'scan12/1', 'fields': SCAN12_FIELDS, 'parser_sha256': SCAN12_PARSER_SHA256}
PRODUCT_CONTRACTS = {'bf2514f5a6cf79196c5ad65de667baf5ebd27497': _K11,   # 1366~1370행 11칸
                     '709cfd4d4e0401deca62a7560057cf828eecdab3': _K12,   # 1371~1375행 12칸
                     '14c8d600b062aac5471a4932e2b7951a9dd33894': _K12}   # 1371~1375행 12칸(709 와 같은 줄)
import re as _re   # noqa: E402
PRODUCT_SHA_RE = _re.compile(r'[0-9a-f]{40}')
''')
rep('def collection_defect(doc, item):', 'def collection_defect(doc, item, k=None):')
rep('''    c = doc.get('scan_collection')
    if not isinstance(c, dict):''', '''    k = k or _K11   # v3: 계약 인자(없으면 r9 11칸 그대로)
    c = doc.get('scan_collection')
    if not isinstance(c, dict):''')
rep("    if c.get('parser') != SCAN11_PARSER:", "    if c.get('parser') != k['parser']:")
rep('''    if c.get('fields') != list(SCAN11_FIELDS):
        return 'FIELDS_NOT_ORIGINAL_11', [], None''', '''    if c.get('fields') != list(k['fields']):
        return 'FIELDS_NOT_ORIGINAL_%d' % len(k['fields']), [], None''')
head = 'def scan_rows11(doc, src, fields=SCAN11_FIELDS):'
rep('def scan_rows11(doc, src):', head)
a, b = s.index(head) + len(head), s.index('def residual(e, iss):')
s = s[:a] + s[a:b].replace('SCAN11_FIELDS', 'fields') + s[b:]
rep("    return e['watched'] - sum(e['metrics'][k] for k in SCAN11_FIELDS)",
    "    return e['watched'] - sum(e['metrics'][k] for k in e['fields'])   # v3: 12칸 행은 12칸 합")
rep("""        for k in SCAN_METRICS + tuple(tot) + (SCAN11_FIELDS if any(w.get('parser') for w in ws if _touches(w, s['start'], s['end'])) else ()):""",
    """        for k in SCAN_METRICS + tuple(tot) + tuple(dict.fromkeys(f for w in ws if w.get('parser') and _touches(w, s['start'], s['end'])
                                                                for f in w.get('fields', SCAN11_FIELDS))):   # v3: 12칸 창이면 평가원장차단도""")
rep("""                tot[k] = UNCOLLECTED + '(5칸 원천 %d회차, 11칸 부분합 %s)' % (n5, part)""",
    """                tot[k] = UNCOLLECTED + '(5칸 원천 %d회차, %s 부분합 %s)' % (
                    n5, '11·12칸' if any(LEDGER in e.get('fields', ()) for e in sc) else '11칸', part)
    if any(LEDGER in e.get('fields', ()) for e in sc):   # v3: 11칸 이하 회차의 평가원장차단은 미수집(0 으로 채우지 않음)
        n11 = sum(1 for e in sc if LEDGER not in e.get('fields', ()))
        if n11:
            tot[LEDGER] = UNCOLLECTED + '(11칸 이하 원천 %d회차, 12칸 부분합 %s)' % (n11, tot.get(LEDGER, 0))""")
rep("""           'containers': []}
    for c in sorted""", """           'containers': []}
    if any(LEDGER in w.get('fields', ()) for w in ws):   # v3
        out['ledger_blocked_meaning'] = ('평가원장차단은 평가 시도 원장 청구가 막혀 전략 평가를 하지 않은 코인 사건 수다. 전략 HOLD 가 아니고 '
                                         'DB 오류 건수도 아니다(대기시간 초과·작업자 경합 포함). 11칸 원천 회차에는 미수집이다. '
                                         '12칸 행의 칸 없는 코인 사건은 감시 − 12칸 합이다.')
    for c in sorted""")
rep("""'scan_read': from_scan_read, 'scan_read11': from_scan_read11}
ITEM_SHAPES = {'lease_rows', 'scan_read', 'scan_read11'}""", """'scan_read': from_scan_read, 'scan_read11': from_scan_read11,
          'scan_read12': from_scan_read12}   # v3
ITEM_SHAPES = {'lease_rows', 'scan_read', 'scan_read11', 'scan_read12'}""")
(R / 'segments_checked_v3.py').write_bytes(s.encode('utf-8'))
print('v2', V2_SHA, 'v3', hashlib.sha256(s.encode('utf-8')).hexdigest())
