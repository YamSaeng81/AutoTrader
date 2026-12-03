"""단계별 원인 집계기 — 보존된 파일만 읽는다(네트워크·SSH·DB 호출 없음). python -I cause_summary.py <sources.json> <out-dir>

12월 계획 §5 '원인을 구분할 공통 기록'의 단계(시세·감시 대상 → 전략 → 승인 → 주문·체결 → 보유·청산·정산)를 별도 칸으로 낸다.
원칙
- 원천이 없으면 '미수집', 원천은 있으나 확정할 수 없으면 '미확정'. 0 으로 채우지 않는다. 0 은 원천이 0 을 말할 때만 쓴다.
- 서로 다른 평가 단위(LIVE 일봉 마감 / DYNAMIC 코인별 H1)는 합치지 않는다. 세션별로만 낸다.
- 운영상 강제 청산(관측 기한·명시 중단)을 자연 전략 매도나 전략 실패로 분류하지 않는다.
- 저장 실현손익과 비용 포함 현금 변화는 다른 칸이다.
- 월초 경계 원천이 없으면 달력월 손익을 만들지 않는다.
- 현재 파일로 확정할 수 없는 코인 선정·필터 당시 입력은 '추가 원천 필요' 목록으로 낸다.

r3(12-03, claude-execcheck-r5-20261203) — 입력 경보 표의 범위 표시만 바꿨다(r2 사본, 원본·기존 JSON/표 미변경).
- 각 입력 차단 항목에 원천(파일·관측 시점·원천 안의 줄 번호/줄 수)과 원래 로그 시각을 붙이고, 표 칸에 '이 원천에서 확인된 대상만'을 단다.
  한 원천에서 BLEND 한 줄만 읽었다면 그 한 줄만 보이며, 전체 입력 상태·현재 5종 상태로 읽히지 않게 한다.
- 로그 시각이 줄 첫머리 형식이 아니면, 원천 파일·관측 시점이 주어지지 않으면 각각 '미수집'이다. 로그 조회 범위(tail·since)는 현재
  보존 원천이 제공하지 않으므로 '미수집'으로 둔다. 추정하지 않으며 미수집을 0·회복으로 바꾸지 않는다. 새 원천 어댑터는 없다.

r4(12-03, claude-postlaunch-20261203) — 원천 목록에 'timeline' 이 있을 때만 실제 운용 구간 표(segments.py)를 덧붙인다.
  'timeline' 이 없으면 결과 JSON·표는 r3 와 바이트가 같다. 기존 단계 칸의 계산은 바꾸지 않았다.
"""
import hashlib
import json
import pathlib
import sys
from decimal import Decimal as D

UNCOLLECTED = '미수집'
UNCONFIRMED = '미확정'
NOT_APPLICABLE = '해당 없음'
NATURAL = {'STOP_LOSS', 'TAKE_PROFIT', 'TRAILING_STOP', 'TIME_STOP', 'STRATEGY_SIGNAL', 'BLACK_SWAN'}
OPERATIONAL_STOP_REASONS = {'OBSERVATION_DEADLINE', 'OPERATOR_CANCEL', 'CAP_NO_FURTHER_ENTRY', 'SESSION_BUDGET_EXHAUSTED',
                            'LIVE203_RESERVE_PROTECTED'}
# 정상 보호 차단으로 보는 차단 사유 접두어(제품 가드·한도). 그 밖은 '기타 차단' — 결함 여부는 원문 검토 대상.
PROTECTIVE_PREFIXES = ('BLACK_SWAN_GUARD', 'COOLDOWN', 'TRIAL_COST_CAP', 'ENTRY_PRICE_GUARD', 'MAX_POSITIONS', 'RISK_LIMIT')
# r2(12-03 야간): 감시 임대 승인 관문 — 무임대·만료·설정 무효로 신규 매수 예약이 거절된 것. 결함 후보(기타)도, 가드 보호도 아닌 별도 칸이다.
APPROVAL_GATE_PREFIXES = ('SUPERVISION_LEASE_',)
# DYNAMIC 매수 예약 거절의 제품 문자열: "공유 풀 예약 거절(" + code + "): " + message (DynamicTradingService.executeBuy).
RESERVATION_WRAP = '공유 풀 예약 거절('
ACTIVE = {'PENDING', 'INTENT_READY', 'SUBMITTING', 'SUBMITTED', 'PARTIAL_FILLED'}
KNOWN = ACTIVE | {'FILLED', 'CANCELLED', 'FAILED', 'UNKNOWN'}
TOP_LIMIT = 5   # 판단 요약의 blocked_top 은 상위 5개까지만 싣는다(pair_monitor.decision_summary_sql)


def dec(v):
    return D(str(v))


# ── 단계별 순수 계산 ─────────────────────────────────────────────────

def signals(decisions):
    """판단 요약 → BUY/SELL/HOLD. 총계와 합이 맞을 때만 없는 신호를 0 으로 확정한다."""
    if not isinstance(decisions, dict) or 'total' not in decisions:
        return {'total': UNCOLLECTED, 'BUY': UNCOLLECTED, 'SELL': UNCOLLECTED, 'HOLD': UNCOLLECTED, 'coins_evaluated': UNCOLLECTED}
    by = decisions.get('by_signal') or {}
    total = decisions['total']
    complete = sum(by.values()) == total
    out = {'total': total, 'coins_evaluated': decisions.get('coins_evaluated', UNCOLLECTED)}
    for s in ('BUY', 'SELL', 'HOLD'):
        out[s] = by.get(s, 0 if complete else UNCONFIRMED)
    other = sorted(set(by) - {'BUY', 'SELL', 'HOLD'})
    if other:
        out['other_signals'] = {k: by[k] for k in other}
    return out


def block_class(reason):
    """차단 사유 → 'approval_gate'(감시 임대 관문) / 'normal_protective' / 'other'. 매수 예약 거절 문자열은 괄호 안 코드로 판정한다(r2)."""
    r = str(reason or '')
    if r.startswith(RESERVATION_WRAP) and ')' in r:
        r = r[len(RESERVATION_WRAP):r.index(')')]
    if r.startswith(APPROVAL_GATE_PREFIXES):
        return 'approval_gate'
    return 'normal_protective' if r.startswith(PROTECTIVE_PREFIXES) else 'other'


def blocks(decisions, buy_signals):
    """차단을 승인 관문(감시 임대) / 정상 보호 / 기타로 나눈다. blocked_top 이 잘렸을 수 있으면 '미확정'."""
    if not isinstance(decisions, dict) or 'blocked_top' not in decisions:
        return {'approval_gate': UNCOLLECTED, 'normal_protective': UNCOLLECTED, 'other': UNCOLLECTED, 'executed': UNCOLLECTED,
                'detail': []}
    top = decisions['blocked_top'] or []
    n = {k: sum(b['n'] for b in top if block_class(b.get('reason')) == k) for k in ('approval_gate', 'normal_protective', 'other')}
    executed = decisions.get('executed', UNCOLLECTED)
    truncated = len(top) >= TOP_LIMIT
    out = {k: UNCONFIRMED if truncated else v for k, v in n.items()}
    out.update({'executed': executed, 'detail': [{'n': b['n'], 'reason_head': str(b.get('reason', ''))[:40],
                                                  'class': block_class(b.get('reason'))} for b in top]})
    if isinstance(buy_signals, int) and isinstance(executed, int) and not truncated:
        out['buy_signal_accounted'] = executed + sum(n.values()) == buy_signals
    return out


def orders(rows):
    """주문 행 → 제출/체결/불명/미정산. 같은 주문 ID 는 마지막 행만 쓴다(수수료 정정 중복 방지)."""
    if rows is None:
        return {k: UNCOLLECTED for k in ('rows', 'buy', 'sell', 'filled', 'unknown', 'unsettled', 'failed_or_cancelled', 'fees')}
    last = {}
    for o in rows:
        last[o['id']] = o
    rs = list(last.values())
    fees = {}
    for o in rs:
        if o.get('fee') is not None and o.get('state') == 'FILLED':
            fees[o['side'].lower()] = str(dec(fees.get(o['side'].lower(), 0)) + dec(o['fee']))
    return {
        'rows': len(rs), 'duplicate_rows_collapsed': len(rows) - len(rs),
        'buy': sum(1 for o in rs if o.get('side') == 'BUY'), 'sell': sum(1 for o in rs if o.get('side') == 'SELL'),
        'filled': sum(1 for o in rs if o.get('state') == 'FILLED'),
        'unknown': sum(1 for o in rs if o.get('state') == 'UNKNOWN' or o.get('state') not in KNOWN),
        'unsettled': sum(1 for o in rs if o.get('state') in ACTIVE or o.get('pending') is True
                         or (o.get('side') == 'SELL' and o.get('state') == 'FILLED' and o.get('sell_applied') is False)),
        'failed_or_cancelled': sum(1 for o in rs if o.get('state') in ('FAILED', 'CANCELLED')),
        'fees': fees,
    }


def exits(positions, stop_reason):
    """청산 분류 — 강제 정지(FORCED_STOP)는 정지 사유로 운영/안전을 구분하고, 자연 청산으로 세지 않는다."""
    if positions is None:
        return {'natural': UNCOLLECTED, 'forced_operational': UNCOLLECTED, 'forced_safety': UNCOLLECTED, 'open': UNCOLLECTED,
                'unclassified': UNCOLLECTED}
    out = {'natural': 0, 'forced_operational': 0, 'forced_safety': 0, 'forced_unknown_reason': 0, 'open': 0, 'unclassified': 0,
           'entry_rejected': 0}
    for p in positions:
        r = p.get('exit_reason')
        if p.get('status') in ('OPEN', 'CLOSING'):
            out['open'] += 1
        elif p.get('status') != 'CLOSED':
            out['unclassified'] += 1
        elif r in NATURAL:
            out['natural'] += 1
        elif r == 'FORCED_STOP':
            if stop_reason in OPERATIONAL_STOP_REASONS:
                out['forced_operational'] += 1
            elif stop_reason:
                out['forced_safety'] += 1
            else:
                out['forced_unknown_reason'] += 1
        elif r == 'ENTRY_REJECTED':
            out['entry_rejected'] += 1
        else:
            out['unclassified'] += 1
    out['stop_reason'] = stop_reason if stop_reason else UNCOLLECTED
    return out


def money(positions, reconcile_detail):
    """저장 실현손익(포지션 합)과 비용 포함 현금 변화(계좌 대조)를 따로 낸다. 합치거나 서로 대신하지 않는다."""
    stored = UNCOLLECTED
    if positions is not None:
        closed = [p for p in positions if p.get('status') == 'CLOSED']
        stored = str(sum((dec(p['realized_pnl']) for p in closed if p.get('realized_pnl') is not None), D(0))) \
            if all(p.get('realized_pnl') is not None for p in closed) else UNCONFIRMED
    cash = UNCOLLECTED
    if isinstance(reconcile_detail, dict):
        c = reconcile_detail.get('cash')
        cash = str(dec(c['actual_delta'])) if isinstance(c, dict) and dec(c.get('diff', 1)) == 0 else UNCONFIRMED
    return {'stored_realized_pnl': stored, 'cash_delta_incl_fees': cash,
            'note': '두 값은 정의가 다르다(현금 변화에는 매수 수수료가 들어간다). 합산·대체하지 않는다.'}


# ── 원천 어댑터 ───────────────────────────────────────────────────────

def from_pair_server_status(doc, label):
    """pair94 서버 상태 읽기(observer_final 포함) → DYNAMIC 세션 요약."""
    of = doc.get('observer_final')
    if not isinstance(of, dict):
        return empty_session(label, 'DYNAMIC', 'COIN_H1_DECISION')
    d94 = doc.get('dyn94') or {}
    sig = signals(of.get('decisions'))
    started = d94.get('started_epoch')
    od = of.get('orders')
    sells = [o for o in od or [] if o.get('side') == 'SELL']
    return {
        'session': label, 'kind': 'DYNAMIC', 'evaluation_unit': 'COIN_H1_DECISION',
        'strategy': of.get('strategy', UNCOLLECTED), 'timeframe': of.get('timeframe', UNCOLLECTED),
        'interval': {
            'start_epoch': started if started is not None else UNCOLLECTED,
            'stop_request_at': UNCOLLECTED,           # sent-stop 표지 시각은 이 파일에 없다
            'liquidation_order_created_at': sells[-1]['created_at'] if sells else UNCOLLECTED,
            'final_at': of.get('at', UNCOLLECTED),
            'effective_seconds': UNCONFIRMED,         # 입력 공백·판단 공백 원천이 없다
            'monitor_coverage': 'heartbeat·final COMPLETE 기록 있음(연속성은 감시기 계약), 시장 입력 공백은 미수집',
        },
        'input': {'missing_intervals': UNCOLLECTED, 'last_candle_times': UNCOLLECTED, 'ws_rest_state': UNCOLLECTED},
        'selection': {'candidates': UNCOLLECTED, 'watchlist': UNCOLLECTED, 'filter_exclusions': UNCOLLECTED,
                      'coins_evaluated': sig.get('coins_evaluated'),
                      'ruleset_hashes': (of.get('decisions') or {}).get('ruleset_hashes', UNCOLLECTED)},
        'evaluations': sig,
        'approval': blocks(of.get('decisions'), sig.get('BUY')),
        'orders': orders(od),
        'exits': exits(of.get('positions'), of.get('reason')),
        'money': money(of.get('positions'), of.get('reconcile_detail')),
        'final_status': of.get('status', UNCOLLECTED), 'gate': of.get('gate', UNCOLLECTED),
    }


def from_live_points(points, label, target=None):
    """LIVE 세션 상태 시점 관측들 → 요약. 판단 원천이 없으면 평가·신호·차단은 미수집."""
    obs = [p for p in points if p.get('status') is not None]
    order_counts = {p.get('orders') for p in obs if p.get('orders') is not None}
    s = empty_session(label, 'LIVE', 'DAILY_CLOSE')
    s['interval'] = {'start_epoch': UNCOLLECTED, 'observed_running_points': [p['at'] for p in obs if p.get('status') == 'RUNNING'],
                     'effective_seconds': UNCONFIRMED, 'note': '시점 관측만 있다 — 사이 구간의 연속 운용은 확인하지 않는다'}
    with_targets = [p for p in obs if 'lease_targets' in p]
    if target and with_targets:   # r2: 감시 임대 대상인지(임대 목록 원천이 있을 때만)
        s['interval']['new_buy_gate'] = (NOT_APPLICABLE + '(감시 임대 대상 아님)' if all(target not in p['lease_targets'] for p in with_targets)
                                         else UNCONFIRMED + ' — 임대 대상이지만 이 어댑터는 임대 상태를 읽지 않는다')
    s['selection'] = {'candidates': NOT_APPLICABLE, 'watchlist': NOT_APPLICABLE, 'filter_exclusions': NOT_APPLICABLE,
                      'note': 'LIVE 세션은 코인 1개 고정 — 코인 선정 단계가 없다'}
    if len(order_counts) == 1 and 0 in order_counts:
        s['orders'] = dict(orders([]), note='시점 관측의 수명 주문 수 0')
        na = NOT_APPLICABLE + '(주문 0 관측)'
        s['exits'] = {'natural': na, 'forced_operational': na, 'forced_safety': na, 'open': na, 'unclassified': na}
        s['money'] = {'stored_realized_pnl': na, 'cash_delta_incl_fees': na,
                      'note': '체결이 관측되지 않았다. 계좌 현금 변화는 측정하지 않았으므로 0 으로 쓰지 않는다.'}
    return s


NO_LEASE_GATE = 'APPROVAL_GATE_NO_LEASE'
INPUT_BLOCK = 'INPUT_BLOCK_COIN_EXCLUDED'


SCOPE_NOTE = '이 원천에서 확인된 대상만'
_LOG_TS = None


def _log_ts(ln):
    """줄 첫머리의 ISO UTC 시각(제품 로그 형식). 아니면 미수집 — 다른 토큰을 시각으로 쓰지 않는다."""
    import re
    global _LOG_TS
    if _LOG_TS is None:
        _LOG_TS = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{1,9})?Z')
    tok = ln.split(' ', 1)[0]
    return tok if _LOG_TS.fullmatch(tok) else UNCOLLECTED


def candle_guard_blocks(lines, source=None, point_at=None):
    """CandleFreshnessGuard 판정 불가 로그 → 입력 차단 칸. 그 코인은 그 회차 평가에서 빠진다(strategy_log 행 없음) — 전략 HOLD·체결 실패가 아니다.

    로그는 판정 불가가 <b>시작될 때 한 번</b>(ERROR)만 남고, 회복은 '판정 재개'(WARN)로 남는다. 재개 로그가 이 원천에 없으면 상태는 '관측 시점 OPEN'
    까지만 말한다 — 그 뒤를 회복·지속으로 쓰지 않는다."""
    import re
    pat = re.compile(r'\[캔들 최신성\] (\S+) 판정 불가 \((\w+)\).*?결측 (\d+)칸\(허용 (\d+)\) — 완료 봉 (\d+)개 / 기대 (\d+)개 \((\S+) ~ (\S+)\)')
    out = []
    lines = lines or []
    for i, ln in enumerate(lines):
        m = pat.search(ln)
        if m:
            out.append({'key': m.group(1), 'engine': m.group(2), 'missing': int(m.group(3)), 'allowed': int(m.group(4)),
                        'closed': int(m.group(5)), 'expected': int(m.group(6)), 'window': [m.group(7), m.group(8)],
                        'logged_at': _log_ts(ln), 'class': INPUT_BLOCK,
                        'source': {'file': source if isinstance(source, str) and source else UNCOLLECTED,
                                   'point_at': point_at if isinstance(point_at, str) and point_at else UNCOLLECTED,
                                   'line': i + 1, 'lines_in_source': len(lines), 'log_range': UNCOLLECTED},
                        'scope': SCOPE_NOTE,
                        'state': 'OPEN(로그 시점) — 이후 회복/지속은 이 원천으로 모름',
                        'cause': UNCONFIRMED + ' — 거래소 무체결인지 수집 실패인지 이 로그로 구분 불가'})
    return out


def from_dynamic_points(points, label, target):
    """DYNAMIC 상태 시점 관측(감시 final 없음) → 요약. 무임대 RUNNING 은 '승인 관문 신규 매수 차단'으로 따로 낸다(r2).

    - 판단(strategy_log)·주문 행 원천이 없으면 미수집이다. 세션 수명 주문 수(db.dyn_orders)는 이전 실행을 포함하므로 이 실행에 넣지 않는다.
    - 무임대 구간을 전략 무신호·수익성 실패로 분류하지 않는다. 관측 시점 사이를 연속 관측했다고 쓰지 않는다."""
    s = empty_session(label, 'DYNAMIC', 'COIN_H1_DECISION')
    obs = [p for p in points if p.get('status') is not None]
    starts = {p.get('started_epoch') for p in obs if p.get('started_epoch') is not None}
    running = [p for p in obs if p.get('status') == 'RUNNING']
    leased = [p for p in running if p.get('lease_valid') is not None]   # 임대 상태가 없는 시점은 판정에 넣지 않는다(0/False 아님)
    lease_states = {p.get('lease_valid') for p in leased}
    if not leased:
        gate = UNCOLLECTED
    elif lease_states == {False}:
        gate = {'class': NO_LEASE_GATE, 'label': '승인 관문(감시 임대 없음)에 따른 신규 매수 차단',
                'observed_points': [p['at'] for p in leased],
                'note': '전략 무신호·수익성 실패로 분류하지 않는다. 시점 관측 사이 구간은 확인하지 않았다'}
    elif lease_states == {True}:
        gate = {'class': 'LEASE_VALID_AT_POINTS', 'observed_points': [p['at'] for p in leased]}
    else:
        gate = UNCONFIRMED + ' — 시점마다 임대 상태가 다르다'
    s['interval'] = {'start_epoch': starts.pop() if len(starts) == 1 else (UNCONFIRMED if starts else UNCOLLECTED),
                     'observed_running_points': [p['at'] for p in running], 'effective_seconds': UNCONFIRMED,
                     'new_buy_gate': gate, 'lease_target': target}
    alerts = [b for p in points for b in p.get('candle_guard') or []]
    s['input']['candle_guard_blocks'] = alerts if alerts else UNCOLLECTED
    s['orders'] = dict(orders(None), note='이 실행 범위의 주문 행 원천 없음. db.dyn_orders 는 세션 수명 누계(이전 실행 포함)라 넣지 않는다')
    s['final_status'] = obs[-1]['status'] if obs else UNCOLLECTED
    return s


def empty_session(label, kind, unit):
    return {'session': label, 'kind': kind, 'evaluation_unit': unit, 'strategy': UNCOLLECTED, 'timeframe': UNCOLLECTED,
            'interval': {'start_epoch': UNCOLLECTED, 'effective_seconds': UNCONFIRMED},
            'input': {'missing_intervals': UNCOLLECTED, 'last_candle_times': UNCOLLECTED, 'ws_rest_state': UNCOLLECTED},
            'selection': {'candidates': UNCOLLECTED, 'watchlist': UNCOLLECTED, 'filter_exclusions': UNCOLLECTED},
            'evaluations': signals(None), 'approval': blocks(None, None), 'orders': orders(None), 'exits': exits(None, None),
            'money': money(None, None), 'final_status': UNCOLLECTED}


def additional_sources(sessions):
    """미수집 칸 → 추가 원천 필요 목록."""
    need = []
    for s in sessions:
        for stage, fields in (('selection', ('candidates', 'watchlist', 'filter_exclusions')),
                              ('input', ('missing_intervals', 'last_candle_times', 'ws_rest_state'))):
            for f in fields:
                if s[stage].get(f) == UNCOLLECTED:
                    need.append({'session': s['session'], 'stage': stage, 'field': f})
        if s['evaluations'].get('total') == UNCOLLECTED:
            need.append({'session': s['session'], 'stage': 'strategy', 'field': 'decisions(strategy_log)'})
        if s['interval'].get('start_epoch') == UNCOLLECTED:
            need.append({'session': s['session'], 'stage': 'interval', 'field': 'started_at'})
    return need


def build(sources, base_dir):
    """sources: {'day', 'inputs': [{'label','adapter','path' 또는 'paths','sha256'}]} — 해시가 다르면 읽지 않는다."""
    sessions, inputs = [], []
    for item in sources['inputs']:
        paths = item.get('paths') or [item['path']]
        hashes = item.get('sha256') if isinstance(item.get('sha256'), list) else [item.get('sha256')]
        docs = []
        for p, h in zip(paths, hashes):
            raw = (base_dir / p).read_bytes()
            got = hashlib.sha256(raw).hexdigest()
            if got != h:
                raise RuntimeError('SOURCE_HASH_MISMATCH:' + p)
            docs.append(json.loads(raw, parse_float=D))
            inputs.append({'path': p, 'sha256': got})
        if item['adapter'] == 'pair_server_status':
            sessions.append(from_pair_server_status(docs[0], item['label']))
        elif item['adapter'] == 'live_points':
            sessions.append(from_live_points([pick_live(d, k) for d, k in zip(docs, item['picks'])], item['label'], item.get('target')))
        elif item['adapter'] == 'dynamic_points':
            sessions.append(from_dynamic_points([pick_dynamic(d, k, item['target'], p) for d, k, p in zip(docs, item['picks'], paths)],
                                                item['label'], item['target']))
        else:
            raise RuntimeError('ADAPTER_UNKNOWN')
    result = {'day': sources['day'], 'inputs': inputs, 'sessions': sessions,
            'combined': {'evaluations': '합산하지 않음 — 평가 단위가 다르다(' + ', '.join(sorted({s['evaluation_unit'] for s in sessions})) + ')'},
            'calendar_month': UNCONFIRMED + ' — 월초 경계 원천 없음',
            'additional_sources_needed': additional_sources(sessions),
            'synthetic': False}
    if 'timeline' in sources:   # r4
        result['timeline'] = _segments().build_timeline(sources['timeline'], base_dir)
    return result


def pick_live(doc, pick):
    """보존 파일 모양별로 LIVE 상태 시점을 꺼낸다. 없는 값은 None(0 아님)."""
    if pick == 'pair_prestart':
        l = doc.get('live203') or {}
        return {'at': doc.get('at') or (doc.get('history') or {}).get('at'), 'status': l.get('status'), 'orders': l.get('orders')}
    if pick == 'pair_status':
        l = doc.get('live203') or {}
        return {'at': doc.get('at'), 'status': l.get('status'), 'orders': l.get('orders')}
    if pick == 'deploy_sample':
        db = doc.get('db') or {}
        return {'at': doc.get('at'), 'status': db.get('live203'), 'orders': db.get('live203_orders')}
    if pick == 'current_status':   # r2: ui-adopt-rollout read_current 결과(db.live_orders 는 #203 수명 주문 수)
        db = doc.get('db') or {}
        return {'at': doc.get('at'), 'status': db.get('live203'), 'orders': db.get('live_orders'),
                'lease_targets': [t.get('target') for t in ((doc.get('lease') or {}).get('targets') or [])]}
    raise RuntimeError('PICK_UNKNOWN')


def pick_dynamic(doc, pick, target, source=None):
    """r2: DYNAMIC 상태 시점. 임대 상태는 lease.targets 의 해당 대상 valid 만 쓴다(없으면 None — False 로 바꾸지 않는다)."""
    db = doc.get('db') or {}
    if pick == 'current_status':
        t = [x for x in ((doc.get('lease') or {}).get('targets') or []) if x.get('target') == target]
        return {'at': doc.get('at'), 'status': db.get('dyn94'), 'started_epoch': db.get('started_epoch'),
                'lease_valid': t[0].get('valid') if t and isinstance(t[0].get('valid'), bool) else None}
    if pick == 'candle_alert':
        return {'at': doc.get('at'), 'status': db.get('dyn94'), 'started_epoch': db.get('started_epoch'),
                'lease_valid': None, 'candle_guard': candle_guard_blocks(doc.get('lines'), source, doc.get('at'))}
    raise RuntimeError('PICK_UNKNOWN')


def guard_cell(cg):
    """r3: 입력 차단 칸 — 대상·원래 로그 시각·원천 파일/줄/관측 시점·로그 범위, 끝에 '이 원천에서 확인된 대상만'. 목록이 아니면(미수집) 그대로."""
    if not isinstance(cg, list):
        return cg
    def one(b):
        src = b.get('source') or {}
        return '%s %s(결측%d/허용%d) 로그 %s · 원천 %s 줄%s/%s(관측 %s) · 로그 범위 %s' % (
            b['key'], b['class'], b['missing'], b['allowed'], b.get('logged_at', UNCOLLECTED), src.get('file', UNCOLLECTED),
            src.get('line', UNCOLLECTED), src.get('lines_in_source', UNCOLLECTED), src.get('point_at', UNCOLLECTED),
            src.get('log_range', UNCOLLECTED))
    return '; '.join(one(b) for b in cg) + ' — ' + SCOPE_NOTE


def to_markdown(result):
    rows = []
    for s in result['sessions']:
        e, a, o, x, m = s['evaluations'], s['approval'], s['orders'], s['exits'], s['money']
        g = s['interval'].get('new_buy_gate', UNCOLLECTED)
        cg = s['input'].get('candle_guard_blocks', UNCOLLECTED)
        rows.append('| %s | %s | %s | %s | %s | %s/%s/%s | %s/%s/%s | %s/%s | %s | %s | %s/%s | %s | %s |' % (
            s['session'], s['evaluation_unit'], s['interval'].get('effective_seconds'),
            g['class'] if isinstance(g, dict) else g,
            guard_cell(cg),
            e['BUY'], e['SELL'], e['HOLD'], a.get('approval_gate'), a['normal_protective'], a['other'], o.get('rows'), o.get('filled'),
            o.get('unsettled'), o.get('unknown'), x['natural'], x.get('forced_operational'), m['stored_realized_pnl'],
            m['cash_delta_incl_fees']))
    head = ('| 세션 | 평가 단위 | 유효 운용(초) | 신규 매수 관문 | 입력 차단(원천 범위 한정) | BUY/SELL/HOLD | 관문차단/정상차단/기타차단 | 제출/체결 | 미정산 | 불명 '
            '| 자연/운영강제 청산 | 저장 실현손익 | 비용 포함 현금 변화 |\n|' + '---|' * 13)
    need = '\n'.join('- %s · %s · %s' % (n['session'], n['stage'], n['field']) for n in result['additional_sources_needed'])
    return ('# %s 단계별 원인 요약 (파일 전용, 실제 보존 원천)\n\n%s\n%s\n\n- 평가 합산: %s\n- 달력월: %s\n\n## 추가 원천 필요\n\n%s\n'
            % (result['day'], head, '\n'.join(rows), result['combined']['evaluations'], result['calendar_month'], need)) \
        + (('\n' + _segments().to_markdown(result['timeline'])) if 'timeline' in result else '')   # r4


def _segments():
    """r4: 같은 폴더의 segments.py(python -I 에서도 찾도록 경로를 명시한다)."""
    here = str(pathlib.Path(__file__).resolve().parent)
    if here not in sys.path:
        sys.path.insert(0, here)
    import segments
    return segments


def main(argv):
    src = pathlib.Path(argv[1])
    out = pathlib.Path(argv[2])
    sources = json.loads(src.read_text(encoding='utf-8'))
    result = build(sources, (src.parent / sources['base']).resolve())
    out.mkdir(parents=True, exist_ok=True)
    (out / ('summary-%s.json' % sources['day'])).write_text(json.dumps(result, ensure_ascii=False, indent=1, default=str) + '\n',
                                                          encoding='utf-8')
    (out / ('summary-%s.md' % sources['day'])).write_text(to_markdown(result), encoding='utf-8')
    return result


if __name__ == '__main__':
    main(sys.argv)
