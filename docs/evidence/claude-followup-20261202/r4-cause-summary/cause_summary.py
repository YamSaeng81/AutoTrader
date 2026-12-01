"""단계별 원인 집계기 — 보존된 파일만 읽는다(네트워크·SSH·DB 호출 없음). python -I cause_summary.py <sources.json> <out-dir>

12월 계획 §5 '원인을 구분할 공통 기록'의 단계(시세·감시 대상 → 전략 → 승인 → 주문·체결 → 보유·청산·정산)를 별도 칸으로 낸다.
원칙
- 원천이 없으면 '미수집', 원천은 있으나 확정할 수 없으면 '미확정'. 0 으로 채우지 않는다. 0 은 원천이 0 을 말할 때만 쓴다.
- 서로 다른 평가 단위(LIVE 일봉 마감 / DYNAMIC 코인별 H1)는 합치지 않는다. 세션별로만 낸다.
- 운영상 강제 청산(관측 기한·명시 중단)을 자연 전략 매도나 전략 실패로 분류하지 않는다.
- 저장 실현손익과 비용 포함 현금 변화는 다른 칸이다.
- 월초 경계 원천이 없으면 달력월 손익을 만들지 않는다.
- 현재 파일로 확정할 수 없는 코인 선정·필터 당시 입력은 '추가 원천 필요' 목록으로 낸다.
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
ACTIVE = {'PENDING', 'INTENT_READY', 'SUBMITTING', 'SUBMITTED', 'PARTIAL_FILLED'}
KNOWN = ACTIVE | {'FILLED', 'CANCELLED', 'FAILED', 'UNKNOWN'}
TOP_LIMIT = 5   # 판단 요약의 blocked_top 은 상위 5개까지만 싣는다(pair_monitor.decision_summary_sql)
POSITION_STATUSES = {'OPEN', 'CLOSING', 'CLOSED'}
# 외부 제출 분류(R4, 2026-12-02). 원천에 거래소 주문 ID 가 없어 상태로만 본다.
SUBMITTED_EVIDENCE = {'SUBMITTED', 'PARTIAL_FILLED', 'FILLED'}          # 거래소 접수·체결이 있어야 오는 상태
INTENT_ONLY = {'PENDING', 'INTENT_READY', 'SUBMITTING'}                  # 의도·제출 진행 — 제출로 세지 않는다
NOT_SUBMITTED_PROOF = {'WITHDRAWN_STOPPED', 'WITHDRAWN_OWNER_LOST', 'WITHDRAWN_DISPATCH_LOST', 'RISK_REJECTED', 'CLIENT_UNAVAILABLE'}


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


def blocks(decisions, buy_signals):
    """차단을 정상 보호 / 기타로 나눈다. blocked_top 이 잘렸을 수 있으면 '미확정'."""
    if not isinstance(decisions, dict) or 'blocked_top' not in decisions:
        return {'normal_protective': UNCOLLECTED, 'other': UNCOLLECTED, 'executed': UNCOLLECTED, 'detail': []}
    top = decisions['blocked_top'] or []
    normal = sum(b['n'] for b in top if str(b.get('reason', '')).startswith(PROTECTIVE_PREFIXES))
    other = sum(b['n'] for b in top if not str(b.get('reason', '')).startswith(PROTECTIVE_PREFIXES))
    executed = decisions.get('executed', UNCOLLECTED)
    truncated = len(top) >= TOP_LIMIT
    out = {'normal_protective': UNCONFIRMED if truncated else normal, 'other': UNCONFIRMED if truncated else other,
           'executed': executed, 'detail': [{'n': b['n'], 'reason_head': str(b.get('reason', ''))[:40],
                                             'class': 'normal_protective' if str(b.get('reason', '')).startswith(PROTECTIVE_PREFIXES) else 'other'}
                                            for b in top]}
    if isinstance(buy_signals, int) and isinstance(executed, int) and not truncated:
        out['buy_signal_accounted'] = executed + normal + other == buy_signals
    return out


def _order_row_shape(o):
    """형식 거절 — 행이 dict 이고 id·side(BUY/SELL)가 있어야 센다. 없으면 집계 전체를 거절한다(0 으로 채우지 않음)."""
    if not isinstance(o, dict) or o.get('id') is None or o.get('side') not in ('BUY', 'SELL'):
        raise ValueError('ORDER_ROW_SHAPE')


def settlement_of(o):
    """'unsettled' | 'settled' | 'unknown'. pending·sell_applied 가 bool 로 오지 않으면 정산 완료를 확정하지 않는다(R4)."""
    state, side = o.get('state'), o.get('side')
    pending, applied = o.get('pending'), o.get('sell_applied')
    if state in ACTIVE or pending is True or (side == 'SELL' and state == 'FILLED' and applied is False):
        return 'unsettled'
    if type(pending) is not bool or (side == 'SELL' and state == 'FILLED' and type(applied) is not bool):
        return 'unknown'
    return 'settled'


def submission_of(o):
    """'confirmed' | 'intent_only' | 'not_submitted' | 'unconfirmed'. 주문 기록 수와 외부 제출 확인 수를 나눈다(R4)."""
    state = o.get('state')
    if state in SUBMITTED_EVIDENCE:
        return 'confirmed'
    if state in INTENT_ONLY:
        return 'intent_only'
    if state == 'FAILED' and o.get('failure_code') in NOT_SUBMITTED_PROOF:
        return 'not_submitted'
    if state == 'CANCELLED':
        for k in ('volume', 'funds'):
            v = o.get(k)
            if v is not None and dec(v) > 0:
                return 'confirmed'      # 일부라도 체결됐으면 접수됐다
    return 'unconfirmed'                # UNKNOWN·체결 없는 취소·EXCHANGE_REJECTED 등 실패·목록 밖 상태


def orders(rows):
    """주문 행 → 기록/외부 제출/체결/불명/미정산. 같은 주문 ID 는 마지막 행만 쓴다(수수료 정정 중복 방지)."""
    if rows is None:
        return {k: UNCOLLECTED for k in ('rows', 'buy', 'sell', 'filled', 'unknown', 'unsettled', 'failed_or_cancelled', 'fees',
                                         'external_submitted')}
    for o in rows:
        _order_row_shape(o)
    last = {}
    for o in rows:
        last[o['id']] = o
    rs = list(last.values())
    fees = {}
    for o in rs:
        if o.get('fee') is not None and o.get('state') == 'FILLED':
            fees[o['side'].lower()] = str(dec(fees.get(o['side'].lower(), 0)) + dec(o['fee']))
    settle = [settlement_of(o) for o in rs]
    sub = [submission_of(o) for o in rs]
    unsettled_proven, settle_unknown = settle.count('unsettled'), settle.count('unknown')
    sub_unconfirmed = sub.count('unconfirmed')
    return {
        'rows': len(rs), 'duplicate_rows_collapsed': len(rows) - len(rs),
        'buy': sum(1 for o in rs if o.get('side') == 'BUY'), 'sell': sum(1 for o in rs if o.get('side') == 'SELL'),
        'filled': sum(1 for o in rs if o.get('state') == 'FILLED'),
        'unknown': sum(1 for o in rs if o.get('state') == 'UNKNOWN' or o.get('state') not in KNOWN),
        # 미정산: 정산 필드가 빠진 행이 하나라도 있으면 0 을 확정하지 않는다. 입증된 미정산 수는 따로 둔다.
        'unsettled': unsettled_proven if settle_unknown == 0 else UNCONFIRMED,
        'unsettled_proven_rows': unsettled_proven, 'settlement_fields_missing_rows': settle_unknown,
        'failed_or_cancelled': sum(1 for o in rs if o.get('state') in ('FAILED', 'CANCELLED')),
        'fees': fees,
        # 외부 제출: 기록 수(rows)와 다르다. INTENT_READY 등 의도만 있는 행은 제출로 세지 않는다.
        'external_submitted': sub.count('confirmed') if sub_unconfirmed == 0 else UNCONFIRMED,
        'external_submitted_confirmed_rows': sub.count('confirmed'), 'intent_only_rows': sub.count('intent_only'),
        'not_submitted_proven_rows': sub.count('not_submitted'), 'submission_unconfirmed_rows': sub_unconfirmed,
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
    """저장 실현손익(포지션 합)과 비용 포함 현금 변화(계좌 대조)를 따로 낸다. 합치거나 서로 대신하지 않는다.

    R4: 상태가 OPEN·CLOSING·CLOSED 밖(UNKNOWN·None 등)인 포지션이 있거나 CLOSED 의 realized_pnl 이 없으면 저장 실현손익을
    확정하지 않는다('미확정'). 이때 확정 가능한 부분합(CLOSED 이고 값이 있는 행)은 별도 칸에 둔다 — 0 이나 전체로 대신하지 않는다."""
    stored = UNCOLLECTED
    detail = {}
    if positions is not None:
        if not all(isinstance(p, dict) for p in positions):
            raise ValueError('POSITION_ROW_SHAPE')
        closed = [p for p in positions if p.get('status') == 'CLOSED']
        status_unknown = sum(1 for p in positions if p.get('status') not in POSITION_STATUSES)
        missing = sum(1 for p in closed if p.get('realized_pnl') is None)
        part = sum((dec(p['realized_pnl']) for p in closed if p.get('realized_pnl') is not None), D(0))
        stored = str(part) if status_unknown == 0 and missing == 0 else UNCONFIRMED
        detail = {'positions_status_unknown': status_unknown, 'closed_realized_missing': missing,
                  'stored_realized_pnl_confirmed_part': str(part)}
    cash = UNCOLLECTED
    if isinstance(reconcile_detail, dict):
        c = reconcile_detail.get('cash')
        cash = str(dec(c['actual_delta'])) if isinstance(c, dict) and dec(c.get('diff', 1)) == 0 else UNCONFIRMED
    out = {'stored_realized_pnl': stored, 'cash_delta_incl_fees': cash,
           'note': '두 값은 정의가 다르다(현금 변화에는 매수 수수료가 들어간다). 합산·대체하지 않는다.'}
    out.update(detail)
    return out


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


def from_live_points(points, label):
    """LIVE 세션 상태 시점 관측들 → 요약. 판단 원천이 없으면 평가·신호·차단은 미수집."""
    obs = [p for p in points if p.get('status') is not None]
    order_counts = {p.get('orders') for p in obs if p.get('orders') is not None}
    s = empty_session(label, 'LIVE', 'DAILY_CLOSE')
    s['interval'] = {'start_epoch': UNCOLLECTED, 'observed_running_points': [p['at'] for p in obs if p.get('status') == 'RUNNING'],
                     'effective_seconds': UNCONFIRMED, 'note': '시점 관측만 있다 — 사이 구간의 연속 운용은 확인하지 않는다'}
    s['selection'] = {'candidates': NOT_APPLICABLE, 'watchlist': NOT_APPLICABLE, 'filter_exclusions': NOT_APPLICABLE,
                      'note': 'LIVE 세션은 코인 1개 고정 — 코인 선정 단계가 없다'}
    if len(order_counts) == 1 and 0 in order_counts:
        s['orders'] = dict(orders([]), note='시점 관측의 수명 주문 수 0')
        na = NOT_APPLICABLE + '(주문 0 관측)'
        s['exits'] = {'natural': na, 'forced_operational': na, 'forced_safety': na, 'open': na, 'unclassified': na}
        s['money'] = {'stored_realized_pnl': na, 'cash_delta_incl_fees': na,
                      'note': '체결이 관측되지 않았다. 계좌 현금 변화는 측정하지 않았으므로 0 으로 쓰지 않는다.'}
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
            sessions.append(from_live_points([pick_live(d, k) for d, k in zip(docs, item['picks'])], item['label']))
        else:
            raise RuntimeError('ADAPTER_UNKNOWN')
    return {'day': sources['day'], 'inputs': inputs, 'sessions': sessions,
            'combined': {'evaluations': '합산하지 않음 — 평가 단위가 다르다(' + ', '.join(sorted({s['evaluation_unit'] for s in sessions})) + ')'},
            'calendar_month': UNCONFIRMED + ' — 월초 경계 원천 없음',
            'additional_sources_needed': additional_sources(sessions),
            'synthetic': False}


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
    raise RuntimeError('PICK_UNKNOWN')


def to_markdown(result):
    rows = []
    for s in result['sessions']:
        e, a, o, x, m = s['evaluations'], s['approval'], s['orders'], s['exits'], s['money']
        rows.append('| %s | %s | %s | %s | %s/%s/%s | %s/%s | %s/%s/%s | %s | %s | %s/%s | %s | %s |' % (
            s['session'], s['evaluation_unit'], s['interval'].get('effective_seconds'), s['input']['missing_intervals'],
            e['BUY'], e['SELL'], e['HOLD'], a['normal_protective'], a['other'], o.get('rows'), o.get('external_submitted'),
            o.get('filled'),
            o.get('unsettled'), o.get('unknown'), x['natural'], x.get('forced_operational'), m['stored_realized_pnl'],
            m['cash_delta_incl_fees']))
    head = ('| 세션 | 평가 단위 | 유효 운용(초) | 입력 누락 | BUY/SELL/HOLD | 정상차단/기타차단 | 주문기록/외부제출확인/체결 | 미정산 | 불명 | 자연/운영강제 청산 '
            '| 저장 실현손익 | 비용 포함 현금 변화 |\n|' + '---|' * 12)
    need = '\n'.join('- %s · %s · %s' % (n['session'], n['stage'], n['field']) for n in result['additional_sources_needed'])
    return ('# %s 단계별 원인 요약 (파일 전용, 실제 보존 원천)\n\n%s\n%s\n\n- 평가 합산: %s\n- 달력월: %s\n\n## 추가 원천 필요\n\n%s\n'
            % (result['day'], head, '\n'.join(rows), result['combined']['evaluations'], result['calendar_month'], need))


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
