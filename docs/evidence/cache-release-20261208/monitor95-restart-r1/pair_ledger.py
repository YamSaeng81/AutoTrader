"""LIVE#203 + DYNAMIC#95 병행 운용의 순수 계산 — 외부 호출 없음(test_pair.py 가 직접 부른다).

- 누적 한도의 기준은 제품 GET /api/v1/trading/trial-cost-cap 이다. 여기서는 그 응답을 검사(check_cap_view)할 뿐
  감시기가 따로 매수를 승인하지 않는다. 매도 후 한도를 복원하지 않는다.
- #95 세션 몫(session_bound)만 제품 TrialCostLedger.cost 와 같은 정의로 다시 센다(제품 GET 은 회원별 금액을 싣지 않는다).
- 현금·코인 대조는 실제 반영된 203+95 주문 값(applied 체결대금·수수료)의 구간 변화로 한다. 보수적 상한(bound)을
  현금 지출·손익으로 쓰지 않는다. 시점/원천이 불명하면 DEFERRED 로 보류하고 0 이나 일치로 채우지 않는다.
"""
import datetime
from decimal import Decimal as D, InvalidOperation

CAP = D('50000')
PRIOR = D('9954.18210375')
EPOCH = datetime.datetime(2026, 10, 30, 4, 16, 58, tzinfo=datetime.timezone.utc)
MEMBERS = [('LIVE', 203), ('LIVE', 215), ('DYNAMIC', 94), ('DYNAMIC', 95)]
FEE_RATE_MAX = D('0.0025')
DYN_SID = 95
LIVE_SID = 203
DYN_MAX_ORDER = D('5500')          # #95 저장값 maxOrderKrw
LIVE203_MAX_INVEST = D('20000')    # #203 저장값 max_investment (제품 보수 차감 20,050원)
NO_EXECUTION_PROOF = frozenset({'WITHDRAWN_STOPPED', 'WITHDRAWN_OWNER_LOST', 'WITHDRAWN_DISPATCH_LOST',
                                'RISK_REJECTED', 'CLIENT_UNAVAILABLE', 'EXCHANGE_REJECTED'})
ACTIVE_STATES = frozenset({'PENDING', 'INTENT_READY', 'SUBMITTING', 'UNKNOWN', 'SUBMITTED', 'PARTIAL_FILLED'})
KNOWN_STATES = ACTIVE_STATES | {'FILLED', 'CANCELLED', 'FAILED'}
MATCH, MISMATCH, DEFERRED = 'MATCH', 'MISMATCH', 'DEFERRED'


class Unsettled(Exception):
    """시점·원천이 확정되지 않아 대조를 보류해야 한다."""


def dec(value, allow_none=False):
    if value is None and allow_none:
        return None
    if value is None or isinstance(value, bool):
        raise ValueError('AMOUNT_INVALID')
    try:
        n = D(str(value))
    except (InvalidOperation, ValueError):
        raise ValueError('AMOUNT_INVALID')
    if not n.is_finite() or n < 0:
        raise ValueError('AMOUNT_INVALID')
    return n


def next_bound(fee_rate, max_order=DYN_MAX_ORDER):
    return max_order * (1 + fee_rate)


def live203_reserve(fee_rate):
    return LIVE203_MAX_INVEST * (1 + fee_rate)


# ── 제품 행 상한(TrialCostLedger.cost)과 같은 정의 ──────────────────────────

def row_bound(o, fee_rate):
    """매수 1행 → (상한, 확정원가 또는 None, 무체결입증). 판단 불가는 ValueError(제품도 승인하지 않는다)."""
    if fee_rate is None or fee_rate < 0:
        raise ValueError('FEE_RATE_INVALID')
    pending = o.get('pending')
    pending = True if type(pending) is not bool else pending
    funds, fee = dec(o.get('funds'), True), dec(o.get('fee'), True)
    volume, reserved = dec(o.get('volume'), True), dec(o.get('reserved'), True)
    zero = lambda v: v is None or v == 0  # noqa: E731
    if not pending and zero(funds) and zero(fee):
        if o.get('state') == 'FAILED' and o.get('failure_code') in NO_EXECUTION_PROOF and zero(volume):
            return D(0), D(0), True
        if o.get('state') == 'CANCELLED' and o.get('cancel_confirmed') is True and volume is not None and volume == 0:
            return D(0), D(0), True
    q = dec(o.get('requested'), True)
    if q is None or q <= 0:
        raise ValueError('ROW_COMMITMENT_UNKNOWN')
    if str(o.get('order_type') or '').upper() == 'MARKET':
        c = q
    else:
        price = dec(o.get('price'), True)
        if price is None or price <= 0:
            raise ValueError('ROW_COMMITMENT_UNKNOWN')
        c = price * q
    if reserved is not None and reserved > c:
        c = reserved
    bound = c * (1 + fee_rate)
    applied = (funds or D(0)) + (fee or D(0))
    if applied > bound:
        bound = applied
    confirmed = applied if (o.get('state') == 'FILLED' and not pending and funds is not None and fee is not None) else None
    return bound, confirmed, False


def session_bound(orders, fee_rate):
    total, unconfirmed = D(0), 0
    for o in orders:
        if o.get('side') != 'BUY':
            continue
        b, c, z = row_bound(o, fee_rate)
        total += b
        unconfirmed += 0 if (z or c is not None) else 1
    return total, unconfirmed


# ── 제품 한도 GET 검사 ─────────────────────────────────────────────────

def _instant(text):
    if not isinstance(text, str):
        return None
    try:
        return datetime.datetime.fromisoformat(text.replace('Z', '+00:00'))
    except ValueError:
        return None


def check_cap_view(view):
    """제품 GET data → (문제코드 또는 None, 사용량 dict). 숫자를 추정하거나 0 으로 채우지 않는다."""
    if not isinstance(view, dict):
        return 'CAP_VIEW_SHAPE', None
    if view.get('enabled') is not True:
        return 'CAP_DISABLED', None
    if view.get('configProblem'):
        return 'CAP_CONFIG_PROBLEM', None
    if view.get('blockingProblem'):
        return 'CAP_BLOCKING_' + str(view['blockingProblem'])[:60], None
    if view.get('nonMembers') != 'REJECT':
        return 'CAP_NONMEMBERS_NOT_REJECT', None
    try:
        if dec(view.get('capKrw')) != CAP or dec(view.get('priorKrw')) != PRIOR:
            return 'CAP_AMOUNT_CHANGED', None
        fee = dec(view.get('feeRate'))
    except ValueError:
        return 'CAP_VIEW_SHAPE', None
    if fee > FEE_RATE_MAX:
        return 'CAP_FEE_RATE_CHANGED', None
    if _instant(view.get('epoch')) != EPOCH:
        return 'CAP_EPOCH_CHANGED', None
    members = view.get('members')
    if (not isinstance(members, list) or [(m.get('kind'), m.get('id')) for m in members] != MEMBERS
            or not all(m.get('memberValid') is True for m in members)):
        return 'CAP_MEMBERS_CHANGED', None
    u = view.get('usage')
    if view.get('rowProblem') or not isinstance(u, dict):
        return 'CAP_ROW_PROBLEM', None
    if u.get('includesPriorKrw') is not True:
        return 'CAP_VIEW_SHAPE', None
    try:
        bound = dec(u.get('boundKrw'))
        remaining = D(str(u.get('remainingBoundKrw')))   # 음수 허용(초과 표시)
        if not remaining.is_finite():
            raise ValueError
    except (ValueError, InvalidOperation):
        return 'CAP_VIEW_SHAPE', None
    if u.get('exceeded') is True or remaining < 0 or bound > CAP or CAP - bound != remaining:
        return 'CAP_EXCEEDED_OR_INCONSISTENT', None
    if type(u.get('unconfirmedRows')) is not int:
        return 'CAP_VIEW_SHAPE', None
    return None, {'bound': bound, 'remaining': remaining, 'fee_rate': fee, 'unconfirmed_rows': u['unconfirmedRows']}


# ── 현금·코인 대조 ─────────────────────────────────────────────────────

def order_cashflow(o):
    """반영된 계좌 현금 효과. BUY −(대금+수수료), SELL +(대금−수수료). 진행 중·회계 대기·입증 없는 종결은 Unsettled."""
    state, side = o.get('state'), o.get('side')
    if side not in ('BUY', 'SELL'):
        raise Unsettled('ORDER_SIDE_UNKNOWN')
    if state not in KNOWN_STATES or state in ACTIVE_STATES or o.get('pending') is not False:
        raise Unsettled('ORDER_NOT_SETTLED')
    funds, fee = dec(o.get('funds'), True), dec(o.get('fee'), True)
    if funds is None and fee is None:
        if state == 'FAILED' and o.get('failure_code') in NO_EXECUTION_PROOF:
            return D(0)
        if state == 'CANCELLED' and o.get('cancel_confirmed') is True:
            v = dec(o.get('volume'), True)
            if v is not None and v == 0:
                return D(0)
        raise Unsettled('ORDER_TERMINAL_UNPROVEN')
    if funds is None or fee is None:
        raise Unsettled('ORDER_APPLIED_PARTIAL_FIELDS')
    if side == 'SELL':
        if state == 'FILLED' and o.get('sell_applied') is not True:
            raise Unsettled('SELL_NOT_APPLIED')
        return funds - fee
    return -(funds + fee)


def cash_effects(orders):
    """주문 ID → 현금 효과. 같은 주문의 응답 반복·수수료 정정은 ID당 최신 반영값 하나로만 센다."""
    out = {}
    for o in orders:
        oid = o.get('id')
        if oid in out:
            raise Unsettled('DUPLICATE_ORDER_ROW')
        out[oid] = order_cashflow(o)
    return out


def interval_cash_delta(before_orders, after_orders):
    """구간 현금 변화 = Σ(후 효과) − Σ(전 효과). 전 시점에 있던 주문은 후 시점에도 있어야 한다."""
    b, a = cash_effects(before_orders), cash_effects(after_orders)
    if not set(b) <= set(a):
        raise Unsettled('ORDER_ROW_DISAPPEARED')
    return sum(a.values(), D(0)) - sum(b.values(), D(0))


def quantities(holdings):
    return {k: dec(v['balance']) + dec(v['locked']) for k, v in holdings.items()}


def reconcile(before, after, live203_open_btc):
    """before/after = {'krw': {'balance','locked'}, 'holdings': {...}, 'orders': [203+95 주문], 'quiescent': bool}.

    반환 dict 의 각 값은 MATCH/MISMATCH/DEFERRED. 계좌 BTC 는 0 을 강제하지 않고 203 장부(열린 포지션 수량)와 맞춘다.
    """
    out = {'cash': DEFERRED, 'krw_locked': DEFERRED, 'btc_vs_live203': DEFERRED, 'other_holdings': DEFERRED, 'detail': {}}
    qb, qa = quantities(before['holdings']), quantities(after['holdings'])
    others = (set(qb) | set(qa)) - {'KRW', 'BTC'}
    out['other_holdings'] = MATCH if all(qb.get(c, D(0)) == qa.get(c, D(0)) for c in others) else MISMATCH
    out['detail']['other_changed'] = sorted(c for c in others if qb.get(c, D(0)) != qa.get(c, D(0)))
    if not (before.get('quiescent') is True and after.get('quiescent') is True):
        out['detail']['deferred'] = 'LIVE203_OR_DYN95_NOT_QUIESCENT'
        return out
    out['krw_locked'] = MATCH if dec(after['krw']['locked']) == 0 else MISMATCH
    if live203_open_btc is None:
        out['detail']['btc'] = 'LIVE203_POSITION_UNKNOWN'
    else:
        out['btc_vs_live203'] = MATCH if qa.get('BTC', D(0)) == live203_open_btc else MISMATCH
        out['detail']['btc'] = {'account': qa.get('BTC', D(0)), 'live203_open': live203_open_btc}
    try:
        expected = interval_cash_delta(before['orders'], after['orders'])
    except Unsettled as exc:
        out['detail']['cash'] = str(exc)
        return out
    actual = dec(after['krw']['balance']) - dec(before['krw']['balance'])
    out['cash'] = MATCH if actual == expected else MISMATCH
    out['detail']['cash'] = {'actual_delta': actual, 'order_delta': expected, 'diff': actual - expected}
    return out


def overall(checks):
    """True/MATCH 만 통과. False/MISMATCH 가 하나라도 있으면 REVIEW_REQUIRED, 아니고 DEFERRED 가 있으면 보류."""
    vals = list(checks.values())
    if any(v is False or v == MISMATCH for v in vals):
        return 'REVIEW_REQUIRED'
    if any(v == DEFERRED for v in vals):
        return 'SETTLED_RECONCILE_DEFERRED'
    if all(v is True or v == MATCH for v in vals):
        return 'COMPLETE'
    return 'REVIEW_REQUIRED'
