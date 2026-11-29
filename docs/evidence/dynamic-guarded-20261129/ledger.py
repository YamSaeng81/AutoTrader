"""단일 누적 비용 집계 — 외부 선행 비용 + 기준 시각 이후 앱의 모든 REAL 매수 행을 매번 DB에서 다시 계산한다.

세션별 메모리 합계를 쓰지 않는다. 병행 실행자·세션이 각자 5만원을 쓰는 것을 막기 위해 한도 판단은 항상
전체 REAL 매수 행(LIVE·DYNAMIC 모두)의 최악 비용으로 한다. 매도대금으로 한도를 되살리지 않는다.
미확정 주문(진행 중·회계 미반영·UNKNOWN·입증 없는 종결)은 남은 예산이 아니라 최악 비용(예약값)으로 센다.
"""
from decimal import Decimal as D, InvalidOperation

CAP = D('50000')                  # 전체 시험 누적 매수대금+매수수수료 한도 (세션마다 아님)
PRIOR = D('9954.18210375')        # 11-28 외부 직접 왕복 매수대금+수수료 (앱 장부 밖, 전략 근거 아님)
MAX_ORDER = D('5500')             # 등록된 매회 주문 상한 (LIVE maxInvestment / DYNAMIC maxOrderKrw)
RESERVE = D('5600')               # 매수 1건의 최악 비용 예약값 (5500 x (1+수수료) 이상)
UNRESOLVED_FACTOR = D('1.01')     # 요청액이 상한보다 큰 미확정 행의 최악 비용 배수
EPOCH = '2026-11-28T00:00:00+09:00'   # 승인 시험 시작일. 이 시각 이후 REAL 매수 행 전부가 집계 대상
PROOF_CODES = frozenset({'WITHDRAWN_STOPPED', 'WITHDRAWN_OWNER_LOST', 'WITHDRAWN_DISPATCH_LOST',
                         'RISK_REJECTED', 'CLIENT_UNAVAILABLE', 'EXCHANGE_REJECTED'})
ACTIVE_STATES = frozenset({'PENDING', 'INTENT_READY', 'SUBMITTING', 'UNKNOWN', 'SUBMITTED', 'PARTIAL_FILLED'})
KNOWN_STATES = ACTIVE_STATES | {'FILLED', 'CANCELLED', 'FAILED'}

# 매수 행 조회 식 — 기준 시각 이후 BUY 전부. REAL 연결 여부와 함께 읽고, 알 수 없는 소유 행은 따로 센다.
# 대상 세션 읽기와 한 SELECT 문에 넣어 같은 스냅숏으로 읽는다(monitor.py).
LEDGER_EXPR = """json_build_object(
 'rows',(SELECT COALESCE(json_agg(json_build_object('id',o.id,'kind',o.session_kind,'sid',o.session_id,'coin',o.coin_pair,
   'state',o.state,'requested',o.quantity,'funds',o.applied_executed_funds,'fee',o.applied_paid_fee,
   'pending',o.fill_accounting_pending,'failure_code',o.failure_code,'volume',o.reported_executed_volume,
   'cancel_confirmed',o.cancel_confirmed_at IS NOT NULL) ORDER BY o.id),'[]'::json)
   FROM "order" o
   LEFT JOIN live_trading_session l ON o.session_kind='LIVE' AND l.id=o.session_id
   LEFT JOIN dynamic_session d ON o.session_kind='DYNAMIC' AND d.id=o.session_id
   WHERE upper(o.side)='BUY' AND o.created_at >= TIMESTAMPTZ '%(epoch)s'
     AND (l.session_type='REAL' OR d.trading_mode='REAL')),
 'foreign_buys',(SELECT count(*) FROM "order" o
   LEFT JOIN live_trading_session l ON o.session_kind='LIVE' AND l.id=o.session_id
   LEFT JOIN dynamic_session d ON o.session_kind='DYNAMIC' AND d.id=o.session_id
   WHERE upper(o.side)='BUY' AND o.created_at >= TIMESTAMPTZ '%(epoch)s'
     AND NOT (l.session_type IS NOT NULL OR d.trading_mode IS NOT NULL OR o.session_kind='DYN_PAPER')),
 'real_running',(SELECT COALESCE(json_agg(x ORDER BY x->>'kind', (x->>'id')::bigint),'[]'::json) FROM (
   SELECT json_build_object('kind','LIVE','id',id,'status',status) AS x FROM live_trading_session WHERE session_type='REAL' AND status IN ('RUNNING','PAUSED')
   UNION ALL
   SELECT json_build_object('kind','DYNAMIC','id',id,'status',status) FROM dynamic_session WHERE trading_mode='REAL' AND status IN ('RUNNING','PAUSED')) q),
 'db_now',now())""" % {'epoch': EPOCH}
LEDGER_SQL = 'SELECT ' + LEDGER_EXPR + ';'


def dec(value, allow_none=False):
    """유한한 0 이상 Decimal. 불·None(허용 안 할 때)·NaN·음수는 비용 판단 불가로 거절한다."""
    if value is None and allow_none:
        return None
    if value is None or isinstance(value, bool):
        raise ValueError('COST_INVALID')
    try:
        n = D(str(value))
    except (InvalidOperation, ValueError):
        raise ValueError('COST_INVALID')
    if not n.is_finite() or n < 0:
        raise ValueError('COST_INVALID')
    return n


def order_cost(o):
    """매수 1행 → (확정 비용, 최악 비용, 확정 여부).

    확정: 회계 반영이 끝난 FILLED / 취소 확인된 CANCELLED(부분 체결 포함) / 무체결이 입증된 FAILED.
    나머지(진행 중·부분 체결 진행·회계 대기·UNKNOWN·입증 없는 종결·형태 이상)는 최악 비용으로 센다.
    """
    state = o.get('state')
    funds, fee = dec(o.get('funds'), True), dec(o.get('fee'), True)
    applied = funds is not None and fee is not None
    pending = o.get('pending')
    if type(pending) is not bool:
        pending = True                      # 회계 표시를 읽을 수 없으면 미반영으로 본다
    volume = dec(o.get('volume'), True)
    if state == 'FILLED' and applied and not pending:
        c = funds + fee
        return c, c, True
    if state == 'CANCELLED' and o.get('cancel_confirmed') is True and not pending:
        if applied:
            c = funds + fee                 # 부분 체결 후 취소 — 실제 체결분만 비용
            return c, c, True
        if volume is not None and volume == 0:
            return D(0), D(0), True
    if state == 'FAILED' and o.get('failure_code') in PROOF_CODES and not pending and (volume is None or volume == 0) and not applied:
        return D(0), D(0), True
    # 미확정 — 이미 반영된 부분 체결이 있으면 그 이상, 요청액 기준 최악값, 예약값 중 큰 값
    partial = funds + fee if applied else D(0)
    requested = dec(o.get('requested'), True)
    worst = RESERVE
    if requested is not None and requested > MAX_ORDER:
        worst = max(worst, requested * UNRESOLVED_FACTOR)
    return partial, max(worst, partial), False


def summarize(rows, prior=PRIOR):
    confirmed, worst, unresolved, by_session = prior, prior, 0, {}
    for o in rows:
        if o.get('state') not in KNOWN_STATES:
            c, w, ok = order_cost(dict(o, state='__UNKNOWN__'))
        else:
            c, w, ok = order_cost(o)
        confirmed += c
        worst += w
        unresolved += 0 if ok else 1
        key = '%s#%s' % (o.get('kind'), o.get('sid'))
        s = by_session.setdefault(key, {'buys': 0, 'confirmed': D(0), 'worst': D(0), 'unresolved': 0})
        s['buys'] += 1
        s['confirmed'] += c
        s['worst'] += w
        s['unresolved'] += 0 if ok else 1
    return {'confirmed_total': confirmed, 'worst_total': worst, 'unresolved': unresolved, 'by_session': by_session}


def headroom_ok(worst_total, reserve=RESERVE, cap=CAP):
    """다음 매수 1건이 최악으로 체결돼도 한도 안인가. 감시 주기 사이 최대 1건(근거: README §3)."""
    return worst_total + reserve <= cap


def handoff_check(pred_final, pred_error_exists, pred_pid_alive, ledger_value):
    """기존 ETH 순차 시험에서 비용 집계 권한을 넘겨받을 수 있는가 → (허용, 사유, 인계 합계)."""
    if pred_pid_alive:
        return False, 'PREDECESSOR_PROCESS_ALIVE', None
    if pred_error_exists:
        return False, 'PREDECESSOR_ERROR_RECORDED', None
    if not isinstance(pred_final, dict) or pred_final.get('status') != 'COMPLETE':
        return False, 'PREDECESSOR_NOT_COMPLETE', None
    try:
        total = dec(pred_final.get('confirmed_total'))
        cases = pred_final.get('cases')
        if not isinstance(cases,list) or len(cases)!=1 or any(x.get('kind')!='LIVE' or x.get('sid')!=215 or x.get('status')!='COMPLETE' or x.get('gate')!='PASS' or not isinstance(x.get('checks'),dict) or x['checks'].get('cash_order_match') is not True for x in cases):
            return False, 'PREDECESSOR_LIVE_CASE_UNCONFIRMED', None
        cap = dec(pred_final.get('cap'))
    except ValueError:
        return False, 'PREDECESSOR_TOTAL_INVALID', None
    if cap != CAP or total > CAP:
        return False, 'PREDECESSOR_CAP_MISMATCH', None
    if ledger_value.get('foreign_buys') != 0:
        return False, 'FOREIGN_BUY_ROWS', None
    if ledger_value.get('real_running') != []:
        return False, 'REAL_SESSION_RUNNING', None
    s = summarize(ledger_value['rows'])
    if s['unresolved']:
        return False, 'UNRESOLVED_BUY_AT_HANDOFF', None
    if s['confirmed_total'] != total:
        return False, 'HANDOFF_LEDGER_MISMATCH', None
    return True, 'OK', total
