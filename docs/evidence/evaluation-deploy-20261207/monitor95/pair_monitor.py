"""LIVE#203 병행 중 DYNAMIC#95 유한 감시기 — #95 만 관측·정지·대조한다. #203 은 읽기만 한다.

세션 생성·설정 변경·직접 주문은 없다. 시작 POST 는 pair_runner.py 가 armed·보조감시 준비 확인 뒤 1회만 보낸다.
이 프로세스가 보내는 것은 #95 정지 1회(필요 시 비상 정지 1회)뿐이며 재전송하지 않는다. #95 정지는 #95 보유를 청산할 수 있다.
#203 의 정상 BTC 매수·매도·보유는 이상이 아니다. #95 종료는 #95 의 주문·보유·정산·정리 대기로만 판정한다.

12-02 adopt-r3 (adopt-exec-guard-20261202) — r2 원문(f08ce224…)에서 바꾼 것은 제어 경계 한 가지뿐이다.
stop_once·finish·fallback 이 선택 인자 guard 를 받아 정지·비상 정지 POST 각각의 직전에 호출한다. 보류면 ControlHold(POST 0).
guard 를 넘기지 않으면(이 파일 자체의 main·watchdog 포함) 동작은 r2 와 같다. 전역 교체 없이 호출자가 명시적으로 넘긴다.

12-03 adopt-r4 (claude-execcheck-20261203) — 서버 기대 실행 비교 API 연결. 바꾼 것은 stop_once 의 두 POST 뿐이다.
- guard 가 expected_started_at(사용자 등록 원문 ISO)을 가지면 stop·emergency-stop POST 에 ?expectedStartedAt=<원문 인코딩>을 붙인다.
  POST 직전 DB 확인(check_guard)은 그대로 먼저 한다. 값이 형식이 아니면 그 POST 를 보내지 않고 ControlHold.
- 서버가 변경 없이 거절한 세 응답은 ServerControlHold(그 POST 는 보냈다) — 재전송·비상 승격·fallback 없이 호출자가 보류한다:
  409 EXECUTION_CHANGED / 503 EXECUTION_CHECK_UNAVAILABLE / 400(기대값 형식). 그 밖의 409·HTTP 오류·응답 불명은 성공도 실행 변경도
  아니며 종전 경로(기록 → 상태 확인 대기 → 같은 실행이면 비상 1회)를 따른다. stop 재전송은 어느 경우에도 없다(mark_once).
- guard 가 없거나 expected_started_at 이 없으면 경로·동작은 r3 와 같다(쿼리 없음).

12-03 adopt-r5 (claude-execcheck-r5-20261203) — 기대값 있는 제어의 모든 409·503 을 보류한다(server_hold 만 바꿨다).
- 정확한 409 EXECUTION_CHANGED / 503 EXECUTION_CHECK_UNAVAILABLE 사유는 그대로 구분한다.
- 그 밖의 409(다른 코드·코드 없음·손상 본문) → SERVER_CONFLICT_UNCONFIRMED, 그 밖의 503 → SERVER_UNAVAILABLE_UNCONFIRMED.
  같은 실행으로 추정해 비상 요청을 보내지 않는다. HTTP 상태·형식이 맞는 코드만 *-error.json 에 남기고 본문 원문은 내보내지 않는다.
- 400 은 r4 와 같다. 500·502 등 그 밖의 HTTP 오류와 응답 불명(시간 초과)은 r4 와 같은 종전 경로다(stop 재전송 0,
  이미 종료면 추가 0, 같은 실행이 여전히 RUNNING 이면 기대값 포함 비상 1회).

사용: python3 -I pair_monitor.py <config.json>            # 감시기
      python3 -I pair_monitor.py --watchdog <config.json>  # heartbeat 정지 시 #95 정지 1회만 하는 보조 감시
"""
import datetime
import decimal
import json
import os
import pathlib
import re
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import pair_ledger as pl  # noqa: E402
import safe_api  # noqa: E402

D = decimal.Decimal
APP = pathlib.Path.home() / 'crypto_trader/AutoTrader'
PRODUCT = '44ab73de7b6458dfcb7a0e50816f31e020286074'
IMAGE = 'sha256:7b936521a30cb23e379e904f29e9b331b5b09e3372dd187a0e76233c2ce8351d'
BACKEND_STARTED_AT = '2026-11-30T07:36:42.351407794Z'
STRATEGY = 'COMPOSITE_MOMENTUM_ICHIMOKU_V2'
SID = pl.DYN_SID
LIVE = pl.LIVE_SID
START = '/api/v1/dynamic-sessions/%d/start' % SID
STOP = '/api/v1/dynamic-sessions/%d/stop' % SID
EMERGENCY = '/api/v1/dynamic-sessions/%d/emergency-stop' % SID
CAP_GET = '/api/v1/trading/trial-cost-cap'
EXCLUDE = ('KRW-BTC', 'KRW-ETH')
OBSERVE_BOUNDS = (600, 43200)
POLL_SECONDS = 5
STALE_SECONDS = 30          # 두 성공 읽기(DB·한도 GET 각각) 사이가 이보다 길면 감시 공백으로 정지
START_WAIT_SECONDS = 60
START_SKEW_SECONDS = 5      # DB 시계와 서버 시계 차이 허용(로컬 PG +1.4초 관측)
STOP_CONFIRM_SECONDS = 60
CLOSING_SECONDS = 600
QUIET_SECONDS = 30
RECONCILE_ATTEMPTS = 3
RECONCILE_RETRY_SECONDS = 20
WATCHDOG_STALE_SECONDS = 90
NATURAL = {'STOP_LOSS', 'TAKE_PROFIT', 'TRAILING_STOP', 'TIME_STOP', 'STRATEGY_SIGNAL', 'BLACK_SWAN'}
CONTRACT = ("s.trading_mode='REAL' AND s.strategy_type='" + STRATEGY + "' AND s.timeframe='H1'"
            " AND s.initial_capital=10000 AND s.invest_ratio=0.55 AND s.stop_loss_pct=5 AND s.max_hold_hours=0"
            " AND s.strategy_params='{\"maxOrderKrw\":5500,\"excludeCoins\":[\"KRW-BTC\",\"KRW-ETH\"]}'::jsonb"
            " AND s.max_candidate_size=30 AND s.target_watch_size=10 AND s.min_atr_pct=0.5"
            " AND s.max_spread_pct=0.1 AND s.watchlist_refresh_min=60")
REGISTRATION = ('sid=95\ntrading_mode=REAL\nstrategy_type=%s\ntimeframe=H1\ninitial_capital=10000\ninvest_ratio=0.55\n'
                'max_order_krw=5500\nexclude_coins=["KRW-BTC", "KRW-ETH"]\n' % STRATEGY)
VIOLATIONS = {'CONTRACT_MISMATCH', 'COST_LIMIT_VIOLATION', 'EXCLUDED_COIN_VIOLATION', 'ORDER_UNKNOWN',
              'BUY_TERMINAL_UNPROVEN', 'FOREIGN_REAL_RUNNING', 'FOREIGN_SPENDING', 'FOREIGN_ACTIVITY',
              'OBSERVATION_STALE', 'CAP_READ_STALE', 'CLOCK_MOVED', 'NOT_RUNNING', 'START_NOT_CONFIRMED',
              'START_PREDATES_ARMING', 'ROW_UNJUDGEABLE', 'STOPPED_EXTERNALLY'}
# 시험에서 바꾸는 IO 지점 — 실제 실행에서는 그대로 둔다.
SLEEP = time.sleep
MONO = time.monotonic
WALL = time.time


# ── 기록 ──────────────────────────────────────────────────────────────

def record(path, value):
    data = (json.dumps(value, ensure_ascii=True, default=str, sort_keys=True) + '\n').encode()
    tmp = path.with_suffix(path.suffix + '.uncommitted')
    with tmp.open('xb') as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def mark_once(path, text):
    """한 번만 만드는 표지. 이미 있으면 False — 같은 요청을 다시 보내지 않는다."""
    try:
        with path.open('x') as f:
            f.write(text + '\n')
            f.flush()
            os.fsync(f.fileno())
        return True
    except FileExistsError:
        return False


def utc():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def block_entries(block_dir, reason):
    """다음 #95 가동 차단 표지. 러너/발사기는 BLOCKED-* 가 하나라도 있으면 시작하지 않는다."""
    try:
        name = 'BLOCKED-DYNAMIC-95-%s.json' % datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
        record(pathlib.Path(block_dir) / name, {'sid': SID, 'reason': reason, 'at': utc()})
    except Exception:
        pass   # 표지 기록 실패는 final 이 없다는 사실로 러너가 이미 멈춘다


def safe_reason(exc):
    s = str(exc)
    return s if re.fullmatch(r'[A-Z0-9_:]{1,120}', s) else 'DETAIL_WITHHELD'


# ── 읽기 ──────────────────────────────────────────────────────────────

def sql_query(sql, sid=None, tabular=False):
    args = ['docker', 'compose', '-f', 'docker-compose.prod.yml', 'exec', '-T', '-e',
            'PGOPTIONS=-c default_transaction_read_only=on -c statement_timeout=15000 -c lock_timeout=2000',
            'db', 'psql', '-X', '-qA', '-F', '|', '-P', 'footer=off', '-v', 'ON_ERROR_STOP=1', '-U', 'trader', '-d', 'crypto_auto_trader']
    if not tabular:
        args.append('-t')
    if sid is not None:
        args += ['-v', 'sid=' + str(int(sid))]
    p = subprocess.run(args, input=sql.encode(), capture_output=True, cwd=APP, timeout=40)
    if p.returncode or p.stderr:
        raise RuntimeError('READ_FAILED')
    return p.stdout


def token():
    values = [x.split('=', 1)[1].strip() for x in (APP / '.env').read_text().splitlines() if x.startswith('API_AUTH_TOKEN=')]
    if len(values) != 1 or not values[0]:
        raise RuntimeError('AUTH_NOT_CONFIGURED')
    return values[0]


def api(method, path):
    return safe_api.request(method, path, token(), parse_float=D)


def _orders(kind, sid_expr):
    return f"""(SELECT COALESCE(json_agg(json_build_object('id',o.id,'side',upper(o.side),'coin',o.coin_pair,'state',o.state,
   'order_type',o.order_type,'price',o.price,'requested',o.quantity,'reserved',o.reserved_krw,
   'funds',o.applied_executed_funds,'fee',o.applied_paid_fee,'pending',o.fill_accounting_pending,'failure_code',o.failure_code,
   'volume',o.reported_executed_volume,'cancel_confirmed',o.cancel_confirmed_at IS NOT NULL,'sell_applied',o.sell_applied_at IS NOT NULL,
   'created_at',o.created_at) ORDER BY o.id),'[]'::json) FROM "order" o WHERE o.session_kind='{kind}' AND o.session_id={sid_expr})"""


def _counts(kind, sid_expr):
    return f"""'active_orders',(SELECT count(*) FROM "order" o WHERE o.session_kind='{kind}' AND o.session_id={sid_expr} AND o.state IN ('PENDING','INTENT_READY','SUBMITTING','UNKNOWN','SUBMITTED','PARTIAL_FILLED')),
 'fill_pending',(SELECT count(*) FROM "order" o WHERE o.session_kind='{kind}' AND o.session_id={sid_expr} AND o.fill_accounting_pending),
 'sell_unapplied',(SELECT count(*) FROM "order" o WHERE o.session_kind='{kind}' AND o.session_id={sid_expr} AND upper(o.side)='SELL' AND o.state='FILLED' AND o.sell_applied_at IS NULL),
 'cleanup_pending',(SELECT count(*) FROM position_cleanup c WHERE c.session_kind='{kind}' AND c.session_id={sid_expr} AND c.done_at IS NULL)"""


# ── 소유 분류(한 곳에 정의, NULL 안전) ──────────────────────────────────
# 주문·포지션·정리 대기 행 a 를 MEMBER(정상 203/95) / FOREIGN_REAL(확인된 다른 REAL) / PAPER(종류·세션 모드가
# 일치하는 확인된 모의) / UNKNOWN(종류·세션 ID NULL, 없는 세션, 종류·모드 불일치, 알 수 없는 종류) 로 나눈다.
# 모든 조건은 (식) IS TRUE 로만 참이 되므로 NULL 이 섞이면 MEMBER/REAL/PAPER 로 분류되지 않고 UNKNOWN 으로 떨어진다.
# 외부 집계는 FOREIGN_REAL 과 UNKNOWN 을 센다. 확인된 PAPER 를 REAL 로 바꾸지 않는다.
OWNER_CLASSES = ('MEMBER', 'FOREIGN_REAL', 'PAPER', 'UNKNOWN')
BLOCKING_CLASSES = "('FOREIGN_REAL','UNKNOWN')"


def owner_join(a):
    return (f" LEFT JOIN live_trading_session {a}_l ON {a}_l.id={a}.session_id AND {a}.session_kind='LIVE'"
            f" LEFT JOIN dynamic_session {a}_d ON {a}_d.id={a}.session_id AND {a}.session_kind IN ('DYNAMIC','DYN_PAPER')")


def owner_class(a):
    return (f"(CASE"
            f" WHEN ({a}.session_kind='LIVE' AND {a}.session_id={LIVE} AND {a}_l.session_type='REAL') IS TRUE"
            f"   OR ({a}.session_kind='DYNAMIC' AND {a}.session_id={SID} AND {a}_d.trading_mode='REAL') IS TRUE THEN 'MEMBER'"
            f" WHEN ({a}.session_kind='LIVE' AND {a}_l.session_type='REAL') IS TRUE"
            f"   OR ({a}.session_kind='DYNAMIC' AND {a}_d.trading_mode='REAL') IS TRUE THEN 'FOREIGN_REAL'"
            f" WHEN ({a}.session_kind='LIVE' AND {a}_l.session_type='PAPER') IS TRUE"
            f"   OR ({a}.session_kind='DYN_PAPER' AND {a}_d.trading_mode='PAPER') IS TRUE THEN 'PAPER'"
            f" ELSE 'UNKNOWN' END)")


def owner_count_sql(table, a, where):
    """table 행 중 where 를 만족하고 소유가 FOREIGN_REAL/UNKNOWN 인 행 수."""
    return f"(SELECT count(*) FROM {table} {a}{owner_join(a)} WHERE ({where}) AND {owner_class(a)} IN {BLOCKING_CLASSES})"


def owner_breakdown_sql(table, a, where):
    """검증·기록용 — 분류별 행 수."""
    return (f"(SELECT COALESCE(json_object_agg(k,n),'{{}}'::json) FROM (SELECT {owner_class(a)} AS k,count(*) n FROM {table} {a}{owner_join(a)}"
            f" WHERE ({where}) GROUP BY 1) q)")


ACTIVE_SQL = "('PENDING','INTENT_READY','SUBMITTING','UNKNOWN','SUBMITTED','PARTIAL_FILLED')"


def snapshot_sql(since_iso):
    """한 SELECT 문(한 스냅숏). since_iso 이후 203·95 밖의 REAL/소유 불명 매수를 FOREIGN 으로 센다."""
    datetime.datetime.fromisoformat(since_iso)   # 형식 검사 — 문자열을 SQL 에 넣기 전
    if not re.fullmatch(r'[0-9T:.+\-]{19,40}', since_iso):
        raise ValueError('SINCE_REJECTED')
    return f"""
SELECT json_build_object(
 'target',(SELECT json_build_object('id',s.id,'status',s.status,'contract_ok',({CONTRACT}),
 'available_krw',s.available_krw,'started_epoch',extract(epoch from s.started_at),'stopped_epoch',extract(epoch from s.stopped_at),
 'scan_state',s.scan_state,'current_coin',s.current_coin_pair,
 'decision_count',(SELECT count(*) FROM strategy_log WHERE session_type='DYNAMIC' AND session_id=s.id AND s.started_at IS NOT NULL AND created_at>=s.started_at),
 'decisions',(SELECT COALESCE(json_agg(x),'[]'::json) FROM (SELECT created_at,coin_pair,signal,left(reason,400) AS reason,was_executed,left(blocked_reason,300) AS blocked_reason,ruleset_hash FROM strategy_log WHERE session_type='DYNAMIC' AND session_id=s.id AND s.started_at IS NOT NULL AND created_at>=s.started_at ORDER BY id DESC LIMIT 3) x),
 'orders',{_orders('DYNAMIC', 's.id')},
 'positions',(SELECT COALESCE(json_agg(json_build_object('id',p.id,'coin',p.coin_pair,'status',p.status,'exit_reason',p.exit_reason,
   'invested_krw',p.invested_krw,'realized_pnl',p.realized_pnl,'position_fee',p.position_fee,'size',p.size,
   'opened_at',p.opened_at,'closed_at',p.closed_at,'ruleset_hash',p.ruleset_hash) ORDER BY p.id),'[]'::json)
   FROM position p WHERE p.session_kind='DYNAMIC' AND p.session_id=s.id),
 'open_positions',(SELECT count(*) FROM position p WHERE p.session_kind='DYNAMIC' AND p.session_id=s.id AND p.status IN ('OPEN','CLOSING')),
 {_counts('DYNAMIC', 's.id')})
 FROM dynamic_session s WHERE s.id={SID}),
 'live203',(SELECT json_build_object('id',l.id,'status',l.status,'session_type',l.session_type,'available_krw',l.available_krw,
 'orders',{_orders('LIVE', 'l.id')},
 'open_positions',(SELECT COALESCE(json_agg(json_build_object('id',p.id,'coin',p.coin_pair,'status',p.status,'size',p.size) ORDER BY p.id),'[]'::json)
   FROM position p WHERE p.session_kind='LIVE' AND p.session_id=l.id AND p.status IN ('OPEN','CLOSING')),
 {_counts('LIVE', 'l.id')})
 FROM live_trading_session l WHERE l.id={LIVE}),
 'real_running',(SELECT COALESCE(json_agg(x ORDER BY x->>'kind', (x->>'id')::bigint),'[]'::json) FROM (
   SELECT json_build_object('kind','LIVE','id',id,'status',status) AS x FROM live_trading_session WHERE session_type='REAL' AND status IN ('RUNNING','PAUSED')
   UNION ALL
   SELECT json_build_object('kind','DYNAMIC','id',id,'status',status) FROM dynamic_session WHERE trading_mode='REAL' AND status IN ('RUNNING','PAUSED')) q),
 'foreign_buys',{owner_count_sql('"order"', 'o', "upper(o.side)='BUY' AND o.created_at >= TIMESTAMPTZ '" + since_iso + "'")},
 'foreign_active',{owner_count_sql('"order"', 'o', 'o.state IN ' + ACTIVE_SQL)},
 'foreign_open_positions',{owner_count_sql('position', 'p', "p.status IN ('OPEN','CLOSING')")},
 'foreign_cleanup',{owner_count_sql('position_cleanup', 'c', 'c.done_at IS NULL')},
 'db_now',now());
"""


def decision_summary_sql():
    w = "session_type='DYNAMIC' AND session_id=%d AND created_at>=(SELECT started_at FROM dynamic_session WHERE id=%d)" % (SID, SID)
    return f"""
SELECT json_build_object(
 'total',(SELECT count(*) FROM strategy_log WHERE {w}),
 'by_signal',(SELECT COALESCE(json_object_agg(signal,n),'{{}}'::json) FROM (SELECT signal,count(*) n FROM strategy_log WHERE {w} GROUP BY signal) q),
 'executed',(SELECT count(*) FROM strategy_log WHERE {w} AND was_executed),
 'blocked_top',(SELECT COALESCE(json_agg(json_build_object('reason',r,'n',n) ORDER BY n DESC),'[]'::json) FROM (SELECT left(blocked_reason,80) r,count(*) n FROM strategy_log WHERE {w} AND blocked_reason IS NOT NULL GROUP BY 1 ORDER BY 2 DESC LIMIT 5) q),
 'coins_evaluated',(SELECT count(DISTINCT coin_pair) FROM strategy_log WHERE {w}),
 'ruleset_hashes',(SELECT COALESCE(json_agg(DISTINCT ruleset_hash),'[]'::json) FROM strategy_log WHERE {w}),
 'first_at',(SELECT min(created_at) FROM strategy_log WHERE {w}),
 'last_at',(SELECT max(created_at) FROM strategy_log WHERE {w}));
"""


def read(since_iso):
    return json.loads(sql_query(snapshot_sql(since_iso)), parse_float=D)


def read_cap():
    """제품 한도 GET. 실패는 예외 그대로(0·통과로 바꾸지 않는다)."""
    return api('GET', CAP_GET)


def holdings_map(summary):
    if summary.get('apiKeyConfigured') is not True or not isinstance(summary.get('holdings'), list):
        raise RuntimeError('ACCOUNT_SUMMARY_UNAVAILABLE')
    out = {}
    for h in summary['holdings']:
        cur = h.get('currency')
        if not isinstance(cur, str) or cur in out:
            raise RuntimeError('ACCOUNT_SUMMARY_SHAPE')
        out[cur] = {'balance': str(pl.dec(h.get('balance'))), 'locked': str(pl.dec(h.get('locked')))}
    return out


# ── 판단 (순수 함수) ──────────────────────────────────────────────────

def unproven_terminal(o):
    return ((o.get('state') == 'FAILED' and o.get('failure_code') not in pl.NO_EXECUTION_PROOF)
            or (o.get('state') == 'CANCELLED' and o.get('cancel_confirmed') is not True))


def quiescent(snap):
    """203·95 모두 진행 중 주문·회계 대기·매도 미반영·정리 대기 0. 열린 보유(203 BTC 등)는 허용."""
    t, l = snap.get('target'), snap.get('live203')
    if not isinstance(t, dict) or not isinstance(l, dict):
        return False
    return all(x.get(k) == 0 for x in (t, l) for k in ('active_orders', 'fill_pending', 'sell_unapplied', 'cleanup_pending'))


def live203_open_btc(snap):
    """203 열린 BTC 포지션 수량 합. CLOSING·다른 코인·형태 이상이면 None(대조 보류)."""
    l = snap.get('live203')
    if not isinstance(l, dict) or not isinstance(l.get('open_positions'), list):
        return None
    total = D(0)
    for p in l['open_positions']:
        if p.get('status') != 'OPEN' or p.get('coin') != 'KRW-BTC':
            return None
        try:
            total += pl.dec(p.get('size'))
        except ValueError:
            return None
    return total


def fingerprint(snap):
    t, l = snap.get('target') or {}, snap.get('live203') or {}
    return json.dumps([t.get('orders'), t.get('positions'), l.get('orders'), l.get('open_positions')], sort_keys=True, default=str)


def started_in_interval(t, ctx):
    s = t.get('started_epoch')
    base = ctx['baseline_started_epoch']
    return s is not None and (base is None or float(s) > float(base))


def decide(snap, cap_view, ctx, now):
    """정지 사유 또는 None. #203 의 상태·거래·보유는 사유가 되지 않는다(외부 REAL 실행·외부 매수만 사유).

    ctx: armed_epoch, deadline_epoch, not_after_epoch, baseline_started_epoch, no_decision_grace_seconds,
         session_budget(Decimal), live203_reserve(Decimal, 0=보호 안 함).
    """
    t = snap.get('target')
    if not isinstance(t, dict) or t.get('contract_ok') is not True:
        return 'CONTRACT_MISMATCH'
    status = t.get('status')
    if status in ('STOPPED', 'EMERGENCY_STOPPED', 'CREATED'):
        if started_in_interval(t, ctx):
            return 'STOPPED_EXTERNALLY' if status != 'CREATED' else 'NOT_RUNNING'
        return 'START_NOT_CONFIRMED' if now - ctx['armed_epoch'] >= START_WAIT_SECONDS else None
    if status != 'RUNNING':
        return 'NOT_RUNNING'
    if t.get('started_epoch') is None or float(t['started_epoch']) < ctx['armed_epoch'] - START_SKEW_SECONDS:
        return 'START_PREDATES_ARMING'
    allowed = [{'kind': 'DYNAMIC', 'id': SID, 'status': 'RUNNING'}]
    running = snap.get('real_running')
    if not isinstance(running, list) or any(x not in allowed and not (x.get('kind') == 'LIVE' and x.get('id') == LIVE) for x in running) \
            or allowed[0] not in running:
        return 'FOREIGN_REAL_RUNNING'
    if snap.get('foreign_buys') != 0:
        return 'FOREIGN_SPENDING'
    if snap.get('foreign_active') != 0 or snap.get('foreign_open_positions') != 0 or snap.get('foreign_cleanup') != 0:
        return 'FOREIGN_ACTIVITY'
    orders = t.get('orders') or []
    for o in orders:
        if o.get('state') not in pl.KNOWN_STATES or o.get('state') == 'UNKNOWN':
            return 'ORDER_UNKNOWN'
    buys = [o for o in orders if o.get('side') == 'BUY']
    for o in buys:
        try:
            requested = pl.dec(o.get('requested'), True)
        except ValueError:
            requested = None
        if requested is None or requested > pl.DYN_MAX_ORDER:
            return 'COST_LIMIT_VIOLATION'
        if o.get('coin') in EXCLUDE:
            return 'EXCLUDED_COIN_VIOLATION'
        if unproven_terminal(o):
            return 'BUY_TERMINAL_UNPROVEN'
    problem, usage = pl.check_cap_view(cap_view)
    if problem:
        return problem
    fee = usage['fee_rate']
    try:
        mine, _ = pl.session_bound(orders, fee)
    except ValueError:
        return 'ROW_UNJUDGEABLE'
    nxt = pl.next_bound(fee)
    if mine + nxt > ctx['session_budget']:
        return 'SESSION_BUDGET_EXHAUSTED'           # 다음 1건을 감시 예산 안에서 낼 수 없다 — 정지(보유 청산 포함)
    live = snap.get('live203') or {}
    live_buys = [o for o in (live.get('orders') or []) if o.get('side') == 'BUY']
    if ctx['live203_reserve'] > 0 and not live_buys and usage['remaining'] - nxt < ctx['live203_reserve']:
        return 'LIVE203_RESERVE_PROTECTED'          # #95 다음 1건이 203 첫 매수 몫(20,050)을 잠식 — 정지
    if usage['remaining'] < nxt and not t.get('open_positions') and not t.get('active_orders'):
        return 'CAP_NO_FURTHER_ENTRY'               # 제품이 신규 매수를 거절하고 보유도 없다 — 정상 종료
    # 한도 부족 + 보유 중이면 제품이 신규 매수를 거절하므로 정지하지 않고 자연 청산·기한을 기다린다.
    started = t.get('started_epoch')
    if not buys and not t.get('decision_count') and now - float(started) >= ctx['no_decision_grace_seconds']:
        return 'NO_DECISION_WITHIN_REGISTERED_GRACE'
    if now >= ctx['deadline_epoch'] or now >= ctx['not_after_epoch']:
        return 'OBSERVATION_DEADLINE'
    return None


def classify_exits(positions):
    out = {'natural': 0, 'forced': 0, 'entry_rejected': 0, 'open_or_unknown': 0}
    for p in positions:
        r = p.get('exit_reason')
        if p.get('status') != 'CLOSED':
            out['open_or_unknown'] += 1
        elif r in NATURAL:
            out['natural'] += 1
        elif r == 'FORCED_STOP':
            out['forced'] += 1
        elif r == 'ENTRY_REJECTED':
            out['entry_rejected'] += 1
        else:
            out['open_or_unknown'] += 1
    return out


def settled94(t):
    return (t['status'] in ('STOPPED', 'EMERGENCY_STOPPED') and not t['active_orders'] and not t['open_positions']
            and not t['cleanup_pending'] and not t['fill_pending'] and not t['sell_unapplied'])


# ── 대조 시점 ───────────────────────────────────────────────────────────

def capture_point(since_iso, out=None):
    """DB 읽기 → 계좌 GET → DB 읽기. 두 DB 읽기의 203·95 주문/보유가 같고 조용할 때만 quiescent=True."""
    last = None
    for attempt in range(RECONCILE_ATTEMPTS):
        a = read(since_iso)
        chance = api('GET', '/api/v1/settings/upbit/order-chance?market=KRW-BTC')
        if chance['market']['id'] != 'KRW-BTC' or chance['bid_account']['currency'] != 'KRW':
            raise RuntimeError('BROKER_MARKET_MISMATCH')
        holdings = holdings_map(api('GET', '/api/v1/account/summary'))
        b = read(since_iso)
        same = fingerprint(a) == fingerprint(b)
        last = {'krw': {'balance': pl.dec(chance['bid_account']['balance']), 'locked': pl.dec(chance['bid_account']['locked'])},
                'holdings': holdings, 'orders': (b['target']['orders'] or []) + (b['live203']['orders'] or []),
                'quiescent': same and quiescent(a) and quiescent(b), 'live203_open_btc': live203_open_btc(b),
                'attempt': attempt + 1, 'db_now': b.get('db_now'), 'snapshot': b}
        if last['quiescent']:
            return last
        if out is not None:
            beat(out)
        SLEEP(RECONCILE_RETRY_SECONDS)
    return last


# ── 정지·종료 ───────────────────────────────────────────────────────────

def beat(out):
    record(out / 'heartbeat.json', {'at': WALL(), 'pid': os.getpid()})


def wait_status(since_iso, out, seconds):
    end = MONO() + seconds
    while True:
        st = read(since_iso)['target']['status']
        if st not in ('RUNNING', 'PAUSED') or MONO() >= end:
            return st
        beat(out)
        SLEEP(5)


class ControlHold(RuntimeError):
    """guard 가 자동 제어 POST 직전에 보류를 요구했다(그 POST 는 보내지 않았다). 보류 기록은 호출자가 남긴다.

    fallback 의 catch-all 이 이 예외를 삼켜 정지/비상 정지 시도로 이어지지 않게 별도 형으로 둔다."""

    def __init__(self, reason, point):
        super().__init__(reason + '_BEFORE_' + point)
        self.reason, self.point = reason, point


class ServerControlHold(ControlHold):
    """adopt-r4: 기대값을 실은 제어 POST 를 서버가 변경 없이 거절했다(그 POST 는 보냈다). 재전송·비상 승격 없이 보류."""

    def __init__(self, reason, point):
        RuntimeError.__init__(self, reason + '_AT_' + point)
        self.reason, self.point = reason, point


def control_path(path, guard, point):
    """adopt-r4: guard 가 등록 원문 시각을 가지면 기대값 쿼리를 붙인다. 형식이 아니면 POST 전에 보류한다."""
    expected = getattr(guard, 'expected_started_at', None)
    if guard is None or expected is None:
        return path
    try:
        return path + safe_api.expected_query(expected)
    except ValueError:
        raise ControlHold('EXPECTED_STARTED_AT_INVALID', point) from None


def server_hold(exc, point):
    """기대값 있는 제어의 서버 거절 → ServerControlHold. 409·503 은 코드와 무관하게 모두 보류(r5), 정확한 코드만 사유를 구분한다.
    그 밖(500·502 등 HTTP 오류·응답 불명)은 None — 종전 경로."""
    if not isinstance(exc, safe_api.ControlRejected):
        return None
    if exc.status == 409:
        return ServerControlHold('SERVER_EXECUTION_CHANGED' if exc.code == 'EXECUTION_CHANGED' else 'SERVER_CONFLICT_UNCONFIRMED', point)
    if exc.status == 503:
        return ServerControlHold('SERVER_EXECUTION_CHECK_UNAVAILABLE' if exc.code == 'EXECUTION_CHECK_UNAVAILABLE'
                                 else 'SERVER_UNAVAILABLE_UNCONFIRMED', point)
    if exc.status == 400:
        return ServerControlHold('SERVER_EXPECTED_PARAM_REJECTED', point)
    return None


def control_error(exc):
    rec = {'category': type(exc).__name__, 'reason': safe_reason(exc)}
    if isinstance(exc, safe_api.ControlRejected):
        rec.update(http_status=exc.status, code=exc.code)
    return rec


def check_guard(guard, point):
    """adopt-r3: 제어 POST 직전 확인. guard 는 호출자가 명시적으로 넘기며(없으면 기존 동작 그대로), 보류 사유 또는 None 을 돌려준다.
    guard 자체의 예외도 보류다(확인 실패를 같은 실행으로 보지 않는다)."""
    if guard is None:
        return
    try:
        problem = guard()
    except Exception as exc:
        problem = 'GUARD_FAILED_' + type(exc).__name__
    if problem:
        raise ControlHold(problem, point)


def stop_once(since_iso, out, status, allow_emergency, tag='', guard=None):
    """#95 정지 1회, 확인 실패 시 비상 정지 1회. 둘 다 재전송하지 않는다. 최종 상태를 돌려준다.
    guard 가 있으면 정지·비상 정지 POST 각각의 직전에 다시 확인하고, 보류면 ControlHold(POST 0)."""
    if status not in ('RUNNING', 'PAUSED'):
        return status
    check_guard(guard, 'STOP')
    path = control_path(STOP, guard, 'STOP')
    if mark_once(out / 'sent-stop', utc() + tag):
        try:
            record(out / 'stop-response.json', api('POST', path))
        except Exception as exc:
            held = server_hold(exc, 'STOP')
            if held:
                # Known server HOLD is a control decision, independent of audit file success.
                try:
                    record(out / 'stop-error.json', control_error(exc))
                finally:
                    raise held from None
            record(out / 'stop-error.json', control_error(exc))
    status = wait_status(since_iso, out, STOP_CONFIRM_SECONDS)
    if status in ('RUNNING', 'PAUSED') and allow_emergency:
        check_guard(guard, 'EMERGENCY_STOP')     # 정지 확인 대기(최대 60초) 뒤 — 그동안 바뀐 실행을 비상 정지하지 않는다
        path = control_path(EMERGENCY, guard, 'EMERGENCY_STOP')
        if mark_once(out / 'sent-emergency-stop', utc() + tag):
            try:
                record(out / 'emergency-stop-response.json', api('POST', path))
            except Exception as exc:
                held = server_hold(exc, 'EMERGENCY_STOP')
                if held:
                    try:
                        record(out / 'emergency-stop-error.json', control_error(exc))
                    finally:
                        raise held from None
                record(out / 'emergency-stop-error.json', control_error(exc) if guard is not None else {'category': type(exc).__name__})
        status = wait_status(since_iso, out, STOP_CONFIRM_SECONDS)
    return status


def run_gate(out):
    (out / 'gate.txt').write_bytes(sql_query((HERE / 'gate-dynamic.sql').read_text(encoding='utf-8'), sid=SID, tabular=True))
    (out / 'gate-rc.txt').write_text('0\n')
    (out / 'registration.txt').write_text(REGISTRATION)
    p = subprocess.run([sys.executable, '-I', str(HERE / 'dyn_gate_check.py'), str(out / 'gate.txt'), str(out / 'gate-rc.txt'),
                        str(out / 'registration.txt')], capture_output=True, timeout=60)
    (out / 'gate-verdict.txt').write_bytes(p.stdout)
    verdict = p.stdout.split(b'\n', 1)[0].decode('utf-8', 'replace').strip().replace('VERDICT ', '') if not p.stderr else 'FAIL'
    return p.returncode == 0 and not p.stderr and verdict == 'PASS', verdict


def finish(out, cfg, ctx, reason, guard=None):
    since = ctx['since_iso']
    before = read(since)
    record(out / 'stop-reason.json', {'reason': reason, 'before': before})
    status = stop_once(since, out, before['target']['status'], cfg.get('allow_emergency_escalation') is True, guard=guard)
    if status in ('RUNNING', 'PAUSED'):
        raise RuntimeError('STOP_UNCONFIRMED')
    t0 = read(since)['target']
    if not started_in_interval(t0, ctx):
        if t0['orders'] or [p for p in t0['positions'] if p.get('status') != 'CLOSED']:
            raise RuntimeError('NOT_STARTED_WITH_ACTIVITY')
        record(out / 'final.json', {'status': 'NOT_STARTED', 'reason': reason, 'sid': SID, 'orders': 0,
                                    'note': 'start not observed in this interval; no stop sent', 'at': utc()})
        return 'NOT_STARTED'
    end = MONO() + CLOSING_SECONDS
    while True:
        snap = read(since)
        record(out / 'closing-state.json', snap)
        if settled94(snap['target']):
            break
        if MONO() >= end:
            raise RuntimeError('CLOSING_UNCONFIRMED')
        beat(out)
        SLEEP(10)
    for _ in range(QUIET_SECONDS // 10):   # 정지 직전 claim 된 #95 주문의 늦은 체결·정리를 한 번 더 기다린다
        beat(out)
        SLEEP(10)
    snap = read(since)
    record(out / 'settled-state.json', snap)
    t = snap['target']
    if not settled94(t):
        raise RuntimeError('LATE_ACTIVITY_AFTER_STOP')
    gate_ok, verdict = run_gate(out)
    beat(out)
    baseline = json.loads((out / 'baseline.json').read_text(), parse_float=D)
    after = capture_point(since, out)
    record(out / 'reconcile-after.json', {k: v for k, v in after.items() if k != 'snapshot'})
    rec = pl.reconcile(baseline, after, after['live203_open_btc'])
    traded = sorted({o['coin'] for o in t['orders']})
    qb, qa = pl.quantities(baseline['holdings']), pl.quantities(after['holdings'])
    residual = {c: str(qa.get(c.split('-', 1)[1], D(0))) for c in traded}
    cap_problem, cap_usage = 'CAP_READ_FAILED', None
    try:
        cap_problem, cap_usage = pl.check_cap_view(read_cap())
    except Exception:
        pass
    checks = {
        'gate_pass': gate_ok,
        'dyn95_settled': True,     # settled94 를 위에서 확인(미정이면 예외로 끝난다)
        'dyn95_traded_back_to_baseline': all(qa.get(c.split('-', 1)[1], D(0)) == qb.get(c.split('-', 1)[1], D(0)) for c in traded),
        'other_holdings_unchanged': rec['other_holdings'],
        'btc_vs_live203_ledger': rec['btc_vs_live203'],
        'cash_vs_applied_orders_203_95': rec['cash'],
        'krw_locked_zero': rec['krw_locked'],
        'cap_view_ok_after': cap_problem is None,
        'reason_not_violation': reason not in VIOLATIONS,
    }
    try:
        mine, unconfirmed = pl.session_bound(t['orders'], cap_usage['fee_rate'] if cap_usage else pl.FEE_RATE_MAX)
    except ValueError:
        mine, unconfirmed = None, None
        checks['dyn95_rows_judgeable'] = False
    summary = json.loads(sql_query(decision_summary_sql()), parse_float=D)
    final = {
        'status': pl.overall(checks), 'reason': reason, 'sid': SID, 'strategy': STRATEGY, 'timeframe': 'H1',
        'product': PRODUCT, 'image': IMAGE, 'gate': verdict, 'checks': checks, 'reconcile_detail': rec['detail'],
        'traded_coins': traded, 'residual': residual,
        'buy_count': sum(1 for o in t['orders'] if o['side'] == 'BUY'),
        'sell_count': sum(1 for o in t['orders'] if o['side'] == 'SELL'),
        'dyn95_bound': mine, 'dyn95_unconfirmed_rows': unconfirmed, 'cap_after': cap_usage, 'cap_problem_after': cap_problem,
        'positions': t['positions'], 'exit_classes': classify_exits(t['positions']), 'decisions': summary,
        'orders': t['orders'], 'live203_status_after': (snap.get('live203') or {}).get('status'),
        'live203_controlled': False, 'strategy_profitability_proven': False, 'at': utc(),
    }
    record(out / 'final.json', final)
    if final['status'] != 'COMPLETE':
        block_entries(cfg['block_dir'], 'FINAL_' + final['status'] + ':' + reason)
    return final['status']


# ── 진입점 ─────────────────────────────────────────────────────────────

def check_pins():
    head = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=APP, capture_output=True, timeout=30)
    raw = subprocess.run(['docker', 'inspect', 'autotrader-backend-1'], capture_output=True, timeout=30)
    if head.returncode or raw.returncode or head.stderr or raw.stderr:
        raise RuntimeError('RUNTIME_PIN_MISMATCH')
    c = json.loads(raw.stdout)[0]
    if (head.stdout.decode().strip() != PRODUCT or c.get('Image') != IMAGE or c['State'].get('StartedAt') != BACKEND_STARTED_AT
            or c.get('RestartCount') != 0 or c['State'].get('Running') is not True):
        raise RuntimeError('RUNTIME_PIN_MISMATCH')


def load_config(path):
    cfg = json.loads(pathlib.Path(path).read_text())
    if cfg.get('kind') != 'DYNAMIC' or cfg.get('sid') != SID:
        raise RuntimeError('CONFIG_REJECTED')
    obs = cfg.get('observe_seconds')
    if type(obs) is not int or not OBSERVE_BOUNDS[0] <= obs <= OBSERVE_BOUNDS[1]:
        raise RuntimeError('OBSERVE_SECONDS_REJECTED')
    grace = cfg.get('no_decision_grace_seconds')
    if type(grace) is not int or not 120 <= grace <= 7200:
        raise RuntimeError('GRACE_REJECTED')
    budget = pl.dec(cfg.get('session_budget'))
    reserve = pl.dec(cfg.get('live203_reserve'))
    if budget < pl.next_bound(pl.FEE_RATE_MAX) or pl.PRIOR + reserve + budget > pl.CAP:
        raise RuntimeError('SESSION_BUDGET_REJECTED')
    na = cfg.get('not_after_epoch')
    if not isinstance(na, (int, float)) or isinstance(na, bool):
        raise RuntimeError('NOT_AFTER_REJECTED')
    be = cfg.get('baseline_started_epoch')
    if be is not None and (not isinstance(be, (int, float)) or isinstance(be, bool)):
        raise RuntimeError('BASELINE_REJECTED')
    if not isinstance(cfg.get('output'), str) or not isinstance(cfg.get('block_dir'), str):
        raise RuntimeError('CONFIG_REJECTED')
    return cfg, budget, reserve


def arm(cfg, budget, reserve, out):
    """초기 확인 → 대조 기준점 → armed.json. 실패하면 armed 를 쓰지 않는다(러너는 시작 POST 를 보내지 않는다)."""
    now = WALL()
    if now >= cfg['not_after_epoch']:
        raise RuntimeError('NOT_AFTER_PASSED')
    since = datetime.datetime.fromtimestamp(now, datetime.timezone.utc).isoformat()
    initial = read(since)
    t, live = initial.get('target'), initial.get('live203')
    if not isinstance(t, dict) or t.get('contract_ok') is not True or t.get('status') != 'STOPPED':
        raise RuntimeError('INITIAL_TARGET_NOT_STOPPED')
    if t['orders'] or [p for p in t['positions'] if p.get('status') != 'CLOSED'] or t['active_orders'] or t['cleanup_pending']:
        raise RuntimeError('INITIAL_TARGET_NOT_EMPTY')
    if t.get('started_epoch') != cfg.get('baseline_started_epoch') and not (
            t.get('started_epoch') is not None and cfg.get('baseline_started_epoch') is not None
            and float(t['started_epoch']) == float(cfg['baseline_started_epoch'])):
        raise RuntimeError('BASELINE_STARTED_CHANGED')
    if not isinstance(live, dict) or live.get('session_type') != 'REAL':
        raise RuntimeError('LIVE203_NOT_REAL')
    running = initial.get('real_running')
    if not isinstance(running, list) or any(not (x.get('kind') == 'LIVE' and x.get('id') == LIVE) for x in running):
        raise RuntimeError('FOREIGN_REAL_RUNNING_BEFORE_START')
    if initial.get('foreign_active') or initial.get('foreign_open_positions') or initial.get('foreign_cleanup'):
        raise RuntimeError('FOREIGN_ACTIVITY_BEFORE_START')
    view = read_cap()
    problem, usage = pl.check_cap_view(view)
    if problem:
        raise RuntimeError('CAP_NOT_READY_' + problem)
    nxt = pl.next_bound(usage['fee_rate'])
    live_buys = [o for o in live['orders'] if o.get('side') == 'BUY']
    need = nxt + (reserve if not live_buys else D(0))
    if usage['remaining'] < need:
        raise RuntimeError('CAP_REMAINING_BELOW_FIRST_ORDER')
    base = capture_point(since)
    if not base['quiescent']:
        raise RuntimeError('BASELINE_NOT_QUIESCENT_NO_START')
    if base['live203_open_btc'] is None or pl.quantities(base['holdings']).get('BTC', D(0)) != base['live203_open_btc']:
        raise RuntimeError('BASELINE_BTC_NOT_LIVE203_LEDGER')
    if base['krw']['locked'] != 0:
        raise RuntimeError('KRW_LOCKED_BEFORE_START')
    record(out / 'baseline.json', {k: v for k, v in base.items() if k != 'snapshot'})
    now = WALL()
    ctx = {'armed_epoch': now, 'since_iso': since, 'deadline_epoch': now + cfg['observe_seconds'] + START_WAIT_SECONDS,
           'not_after_epoch': cfg['not_after_epoch'], 'baseline_started_epoch': cfg.get('baseline_started_epoch'),
           'no_decision_grace_seconds': cfg['no_decision_grace_seconds'], 'session_budget': budget, 'live203_reserve': reserve}
    record(out / 'armed.json', {'sid': SID, 'pid': os.getpid(), 'ctx': ctx, 'cap_before': usage,
                                'live203_status': live.get('status'), 'live203_buy_rows': len(live_buys)})
    return ctx, view


def loop(cfg, ctx, out, cap_view):
    mono0, wall0 = MONO(), WALL()
    last_db = last_cap = MONO()
    while True:
        snap = read(ctx['since_iso'])
        last_db = MONO()
        try:
            cap_view = read_cap()
            last_cap = MONO()
        except Exception:
            pass   # 한도 GET 실패 — 공백이 STALE_SECONDS 를 넘으면 정지한다. 제품 잠금 안 한도는 그대로 유효하다.
        now_m, now = MONO(), WALL()
        record(out / 'state.json', {'at': utc(), 'snapshot': snap, 'cap': cap_view})
        beat(out)
        if (out / 'cancel-start.flag').exists():
            reason = 'START_NOT_CONFIRMED'   # 응답 불명 시작이 실제 RUNNING 이면 finish 가 정지한다. 재요청 없음.
        elif (HERE / 'CANCEL').exists() or (out.parent / 'CANCEL').exists():
            reason = 'OPERATOR_CANCEL'
        elif abs((now - wall0) - (now_m - mono0)) > 2:
            reason = 'CLOCK_MOVED'
        elif now_m - last_cap > STALE_SECONDS:
            reason = 'CAP_READ_STALE'
        else:
            reason = decide(snap, cap_view, ctx, now)
        if reason:
            return finish(out, cfg, ctx, reason)
        SLEEP(POLL_SECONDS)
        if MONO() - last_db > STALE_SECONDS + POLL_SECONDS:
            return finish(out, cfg, ctx, 'OBSERVATION_STALE')


def main(config_path):
    cfg, budget, reserve = load_config(config_path)
    check_pins()
    out = pathlib.Path(cfg['output'])
    out.mkdir(mode=0o700)
    ctx = None
    try:
        ctx, view = arm(cfg, budget, reserve, out)
        return loop(cfg, ctx, out, view)
    except Exception as exc:
        fallback(cfg, ctx, out, 'OBSERVER_FAILURE:' + type(exc).__name__, exc)
        raise


def fallback(cfg, ctx, out, block_reason, exc, guard=None):
    """armed 뒤 읽기·기록·정지 실패 — #95 를 실행 중으로 남기지 않도록 정지 1회(+비상 1회)만 시도하고 미완료로 둔다.
    guard 의 보류(ControlHold)는 삼키지 않고 호출자에게 넘긴다(보류 기록·차단은 호출자가 남긴다)."""
    try:
        if ctx is not None:
            try:
                status = read(ctx['since_iso'])['target']['status']
            except Exception:
                status = 'RUNNING'   # 읽을 수 없으면 실행 중으로 보고 정지를 시도한다
            stop_once(ctx['since_iso'], out, status, cfg.get('allow_emergency_escalation') is True, ' observer failure fallback',
                      guard=guard)
    except ControlHold:
        raise
    except Exception:
        pass   # 실패·불확실한 정지를 성공으로 해석하거나 재전송하지 않는다
    block_entries(cfg['block_dir'], block_reason)
    try:
        record(out / 'error.json', {'status': 'INCOMPLETE', 'category': type(exc).__name__, 'reason': safe_reason(exc),
                                    'armed': ctx is not None})
    except Exception:
        pass


def watchdog(config_path, max_loops=None):
    """감시기 heartbeat 가 멈추면 #95 정지 1회(+비상 1회)만 보내고 다음 가동을 막는다. 유한 실행."""
    cfg, _, _ = load_config(config_path)
    out = pathlib.Path(cfg['output'])
    record(pathlib.Path(cfg['output'] + '.watchdog-ready.json'), {'pid': os.getpid(), 'at': utc()})
    hard_end = WALL() + cfg['observe_seconds'] + START_WAIT_SECONDS + CLOSING_SECONDS + 1800
    loops = 0
    while WALL() < hard_end and (max_loops is None or loops < max_loops):
        loops += 1
        if (out / 'final.json').exists() or (out / 'error.json').exists():
            return 'OBSERVER_DONE'
        armed = out / 'armed.json'
        hb = out / 'heartbeat.json'
        last = hb if hb.exists() else armed
        if armed.exists() and WALL() - last.stat().st_mtime > WATCHDOG_STALE_SECONDS:
            since = json.loads(armed.read_text())['ctx']['since_iso']
            try:
                status = read(since)['target']['status']
            except Exception:
                status = 'RUNNING'
            try:
                stop_once(since, out, status, cfg.get('allow_emergency_escalation') is True, ' watchdog')
            finally:
                block_entries(cfg['block_dir'], 'WATCHDOG_HEARTBEAT_STALE')
                record(out / 'watchdog-fired.json', {'at': WALL(), 'status_before': status})
            return 'FIRED'
        SLEEP(10)
    if max_loops is not None and WALL() < hard_end:
        return 'LOOP_LIMIT'
    if (out / 'armed.json').exists():
        since = json.loads((out / 'armed.json').read_text())['ctx']['since_iso']
        try:
            try:
                status = read(since)['target']['status']
            except Exception:
                status = 'RUNNING'
            stop_once(since, out, status, cfg.get('allow_emergency_escalation') is True, ' watchdog hard limit')
        finally:
            block_entries(cfg['block_dir'], 'WATCHDOG_HARD_LIMIT_NO_FINAL')
    return 'HARD_LIMIT'


if __name__ == '__main__':
    try:
        if len(sys.argv) == 3 and sys.argv[1] == '--watchdog':
            watchdog(sys.argv[2])
        elif len(sys.argv) == 2:
            main(sys.argv[1])
        else:
            raise RuntimeError('USAGE')
    except Exception as exc:
        print(json.dumps({'status': 'INCOMPLETE', 'category': type(exc).__name__}))
        raise SystemExit(1)
