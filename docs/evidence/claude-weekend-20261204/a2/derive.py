"""A2 — 고정 파일만으로 #94 단계 원인을 하루/컨테이너/감시 인수 뒤 구간으로 나눈다.

네트워크·하위 프로세스·운영 호출 없음. 입력은 아래 INPUTS 의 해시가 맞을 때만 읽는다.
원문 사실(bf2514f5a, 이 폴더 README 의 확인 명령):
  - DynamicTradingService.tick(): @Scheduled(fixedDelay=60_000, initialDelay=50_000), 세션별 예외는 잡고 다음 세션으로.
  - processScanningTick: 후보가 비면 'SCANNING 완료: 진입 조건 없음' 1줄, 후보가 있으면 이 줄 없이 'BUY 신호 진입'.
  - 같은 H1 판정: lastEvaluatedClosedCandle(메모리 Map, 키 sid:coin) — 기동 때 비어 있다.
  - "order" 행 삭제 경로: b2da889c·bf2514f5a 제품 코드 0 (실전 초기화 비활성, OrderRepository 삭제 호출 0).
"""
import datetime as D
import hashlib
import json
import pathlib
import sys

E = pathlib.Path(__file__).resolve().parents[2]
INPUTS = {
    'review-r7-followup-20261204/scan-read11-result.json': 'd09eff018d9b155099e76c51111092b419ab545b6ab3341e1793b48b1bd1ee7e',
    'handover-user-execution-20261203/user-handover-read-070207958422Z.json': 'e805f472c2164b509f42692d0b78ad6ae508fb54f01009b8a11941a79e79f219',
    'input-integrity-deploy-20261204/user-handover-read-051838019953Z.json': '7c99faac90f03623f4835bb86145084a17b0ad2689be69964ed7b939ad85b1fc',
    'review-cause-r7-20261204/runtime-1426.json': '636f0b8100ee787dea81de15894206f792106e60121590087b91512b816cde77',
    'review-cause-r7-20261204/runtime-1428.json': '790340c616c46a8f03cca0717ece9661399ce8fc95befbd9c7b5795b9b59955f',
    'review-r7-followup-20261204/runtime-1450.json': '8fc497b3e9d8dfb895884553e1ccd997b0fd017bff07267144410d8cb29b1a40',
    'ops-next-20261204/runtime-phase-055849400066Z.json': 'e8884ad453f2f644278bb2e6a66157ef46ed6b98d175adbd773d8afbbe55441a',
    'review-ops-next-20261204/runtime-review-065440473795Z.json': '756f5135bb2a64c2f9aba1f1cbe44c4708447f17c19601f30c79b9b475460bf6',
    'weekend-20261204/weekend-status-072343155397Z.json': '2ebe6c6707ec559524f8f815a249bb41a4f213bfdbebd3bd9a10a2ca51a9197a',
}
SCAN = 'review-r7-followup-20261204/scan-read11-result.json'
GRANT_READ = 'review-r7-followup-20261204/runtime-1450.json'
FIXED_DELAY = 60.0
INITIAL_DELAY = 50.0
GATES = ['EMA200차단', 'RANGE차단', '블랙스완차단', 'BTC급락차단', '손실쿨다운차단', '동일코인차단', 'WF미검증차단']
FIELDS = ['HOLD', 'SELL'] + GATES + ['캔들부족', '캔들미갱신']
KST = D.timezone(D.timedelta(hours=9))


def ts(s):
    if isinstance(s, (int, float)):
        return D.datetime.fromtimestamp(s, D.timezone.utc)
    s = s.replace('Z', '+00:00')
    head, _, tz = s.partition('+')
    if '.' in head:
        a, b = head.split('.')
        head = a + '.' + b[:6]
    return D.datetime.fromisoformat(head + '+' + tz)


def k(t):
    return t.astimezone(KST).strftime('%m-%d %H:%M:%S')


def load(base, rel, want):
    b = (base / rel).read_bytes()
    got = hashlib.sha256(b).hexdigest()
    if got != want:
        raise SystemExit(f'INPUT_HASH_MISMATCH:{rel}:{got}')
    return json.loads(b)


def coverage(rows, boot, read_at):
    """'진입 조건 없음' 줄 없이 지나간 틱이 있을 수 있는지. 없을 수 없으면 사유 목록, 비면 없음."""
    why = []
    if not rows:
        return ['NO_LINES'], None, None, None
    t = [ts(r['at']) for r in rows]
    if any(b <= a for a, b in zip(t, t[1:])):
        why.append('NOT_INCREASING')
    if (t[0] - boot).total_seconds() >= INITIAL_DELAY + FIXED_DELAY:
        # 첫 틱 시작 ≥ boot+50, 다음 틱 시작 ≥ 앞 틱 끝+60 → 첫 줄 앞 무음 틱은 첫 줄이 boot+110 이상일 때만 가능
        why.append('HEAD_ROOM')
    gaps = [(b - a).total_seconds() for a, b in zip(t, t[1:])]
    if any(g >= 2 * FIXED_DELAY for g in gaps):
        why.append('GAP_GE_2X')
    if (read_at - t[-1]).total_seconds() >= FIXED_DELAY:
        why.append('TAIL_ROOM')
    if any(r.get('line_status') != 'COMPLETE' or set(r.get('metrics', {})) != set(FIELDS)
           or 'metric_defects' in r or 'unknown_tokens' in r or 'watched_defect' in r
           or type(r.get('watched')) is not int for r in rows):
        why.append('ROW_NOT_COMPLETE')
    return why, (max(gaps) if gaps else None), (t[0] - boot).total_seconds(), (read_at - t[-1]).total_seconds()


def scan_range(rows, start, end, boot, read_at, label):
    inside = [r for r in rows if start <= ts(r['at']) < end]
    lo, hi = max(start, boot), min(end, read_at)
    out = {'range': label, 'window': [k(start), k(end)], 'scan_covered': [k(lo), k(hi)] if lo < hi else None}
    out['uncovered'] = []
    if start < boot:
        out['uncovered'].append([k(start), k(boot)])
    if end > read_at:
        out['uncovered'].append([k(read_at), k(end)])
    why, max_gap, head, tail = coverage(rows, boot, read_at)
    out['silent_tick_check'] = {'reasons': why, 'max_gap_s': max_gap, 'first_line_after_boot_s': head,
                                'read_after_last_line_s': tail}
    s = {f: sum(r['metrics'][f] for r in inside) for f in FIELDS}
    free = sum(r['watched'] - sum(r['metrics'].values()) for r in inside)
    evals = [{'at': k(ts(r['at'])), 'HOLD': r['metrics']['HOLD'], 'SELL': r['metrics']['SELL'],
              'gates': sum(r['metrics'][g] for g in GATES)}
             for r in inside if r['metrics']['HOLD'] or r['metrics']['SELL'] or any(r['metrics'][g] for g in GATES)]
    part = '' if not out['uncovered'] else '미확정(부분 '
    def show(v):
        return f'{part}{v})' if part else v
    out['rounds'] = show(len(inside))
    out['metrics'] = {f: show(v) for f, v in s.items()}
    out['free_events'] = show(free)
    out['evaluations'] = evals
    buy_zero = not why and all(v == 0 for v in [s[g] for g in GATES]) and free == 0
    if why:
        out['buy_signal'] = f'미확정({",".join(why)})'
    elif not buy_zero:
        out['buy_signal'] = f'있음(관문 {sum(s[g] for g in GATES)}, 칸 없는 사건 {free})'
    else:
        out['buy_signal'] = show(0)
    out['buy_entry_rounds'] = show(0) if not why else f'미확정({",".join(why)})'
    out['input_block'] = {'캔들부족_coin_events': show(s['캔들부족']),
                          'cause_split': '미수집 — "캔들부족 내역" 줄(원문 1352행)이 scan11 수집 범위 밖'}
    out['same_h1_skip'] = show(s['캔들미갱신'])
    return out


def order_span(reads):
    """읽기 전체에서 행 수가 변하지 않은 [첫 읽기, 마지막 읽기]. 변했거나 실행이 바뀌면 None 과 사유."""
    pts = sorted((ts(d['at']), d['db']['dyn_orders'], d['db'].get('started_epoch'), d['db']['live_orders'], rel)
                 for rel, d in reads)
    why = []
    if len({p[2] for p in pts}) != 1:
        why.append('STARTED_EPOCH_CHANGED')
    if len({p[1] for p in pts}) != 1:
        why.append(f'DYN94_COUNT_CHANGED:{min(p[1] for p in pts)}→{max(p[1] for p in pts)}')
    if len({p[3] for p in pts}) != 1:
        why.append(f'LIVE203_COUNT_CHANGED:{min(p[3] for p in pts)}→{max(p[3] for p in pts)}')
    return pts, why


def orders(pts, why, start, end, label):
    r = {'range': label, 'window': [k(start), k(end)]}
    lo, hi = max(start, pts[0][0]), min(end, pts[-1][0])
    r['covered'] = [k(lo), k(hi)] if lo < hi else None
    r['uncovered'] = []
    if start < pts[0][0]:
        r['uncovered'].append([k(start), k(min(end, pts[0][0]))])
    if end > pts[-1][0]:
        r['uncovered'].append([k(max(start, pts[-1][0])), k(end)])
    if why:
        r['dyn94_new_order_rows'] = r['live203_new_order_rows'] = f'미확정({",".join(why)})'
    else:
        v = 0 if not r['uncovered'] else '미확정(부분 0)'
        r['dyn94_new_order_rows'] = r['live203_new_order_rows'] = v
    return r


ORDER_CONDITION = ('제품 코드(b2da889c·bf2514f5a)에 "order" 행 삭제 경로 없음 — 수동 DB 삭제는 배제하지 못함. '
                   '세션별 행 수 불변 = 그 사이 행 생성 0. 주문 행이 생기지 않는 BUY 거절(승인 관문·임대·한도)은 이 값으로 알 수 없다')


def main(base=E):
    data = {rel: load(base, rel, h) for rel, h in INPUTS.items()}
    scan = data[SCAN]
    rows = [r for r in scan['dyn94_scans']]
    boot = ts(scan['backend']['started'])
    read_at = ts(scan['at'])
    grant = ts(data[GRANT_READ]['lease_granted']['at'])
    day0 = D.datetime(2026, 12, 4, tzinfo=KST)
    day1 = D.datetime(2026, 12, 5, tzinfo=KST)
    refreshed = ts(scan['db']['session']['watchlist_refreshed_at'])
    res = {'inputs': INPUTS, 'boot': k(boot), 'scan_read_at': k(read_at), 'lease_first_grant': k(grant),
           'scan': [scan_range(rows, day0, day1, boot, read_at, 'day'),
                    scan_range(rows, boot, read_at, boot, read_at, 'container'),
                    scan_range(rows, grant, read_at, boot, read_at, 'after_grant')]}
    reads = [(rel, d) for rel, d in data.items() if rel != SCAN]
    pts, why = order_span(reads)
    res['order_reads'] = [[k(p[0]), p[1], p[3], p[4]] for p in pts]
    res['order_condition'] = ORDER_CONDITION
    res['orders'] = [orders(pts, why, day0, day1, 'day'),
                     orders(pts, why, boot, day1, 'container'),
                     orders(pts, why, grant, day1, 'after_grant')]
    ev = [r for r in rows if r['metrics']['HOLD'] or r['metrics']['SELL']]
    hours = {ts(r['at']).astimezone(KST).replace(minute=0, second=0, microsecond=0) for r in rows}
    res['h1'] = {
        'closed_bar_hours_in_scan_window': sorted(h.strftime('%H:00') for h in hours),
        'h1_boundary_inside_window': len(hours) > 1,
        'first_eval_after_boot': {'at': k(ts(ev[0]['at'])), 'evaluated': ev[0]['metrics']['HOLD'] + ev[0]['metrics']['SELL'],
                                  'note': '기동으로 메모리 중복표가 비어 첫 회차가 모든 코인을 다시 평가한다. 이전 컨테이너가 같은 닫힌 봉을 이미 평가했는지는 미수집'},
        'later_evals': [{'at': k(ts(r['at'])), 'evaluated': r['metrics']['HOLD'] + r['metrics']['SELL'],
                         'watchlist_refreshed_before_s': round((ts(r['at']) - refreshed).total_seconds(), 3)}
                        for r in ev[1:]],
        'watchlist_refreshed_at': k(refreshed),
    }
    return res


if __name__ == '__main__':
    out = main()
    p = pathlib.Path(__file__).resolve().parent / 'result.json'
    p.write_text(json.dumps(out, ensure_ascii=False, indent=1) + '\n', encoding='utf-8', newline='\n')
    json.dump(out, sys.stdout, ensure_ascii=False, indent=1)
