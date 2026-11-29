"""유한 서버 감시기 — 미리 생성된 LIVE#215 또는 DYNAMIC#94 하나를 관측·정지·대조한다.

세션을 만들거나 거래소에 직접 주문하지 않는다. 시작 POST 는 runner.py 가 armed 확인 뒤 1회만 보낸다.
이 프로세스가 보내는 것은 등록 세션의 정지(필요 시 DYNAMIC 비상 정지) 각 1회뿐이며 재전송하지 않는다. 정지는 보유를 청산할 수 있다.

사용: python3 -I monitor.py <config.json>            # 감시기
      python3 -I monitor.py --watchdog <config.json>  # 감시기 heartbeat 정지 시 1회 정지만 하는 보조 감시
"""
import datetime
import decimal
import json
import os
import pathlib
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ledger  # noqa: E402
import safe_api  # noqa: E402

D = decimal.Decimal
APP = pathlib.Path.home() / 'crypto_trader/AutoTrader'
PRODUCT = '7afb5df5ef29e3ace6dcff57173422bacab25436'
IMAGE = 'sha256:0368f867d748699123db363932154c4c3ebdeec58db29f9f36eff190d5a99abb'
STRATEGY = 'COMPOSITE_MOMENTUM_ICHIMOKU_V2'
POLL_SECONDS = 5
STALE_SECONDS = 30          # 두 성공 읽기 사이가 이보다 길면 감시 공백으로 정지 (DYNAMIC 틱 60초보다 짧다)
START_WAIT_SECONDS = 60     # armed 후 RUNNING 확인까지
STOP_CONFIRM_SECONDS = 60
CLOSING_SECONDS = 600
QUIET_SECONDS = 30
WATCHDOG_STALE_SECONDS = 90
NATURAL = {'STOP_LOSS', 'TAKE_PROFIT', 'TRAILING_STOP', 'TIME_STOP', 'STRATEGY_SIGNAL', 'BLACK_SWAN'}

SPEC = {
    'LIVE': {'sid': safe_api.LIVE_SID, 'table': 'live_trading_session', 'log_type': 'LIVE', 'coin': 'KRW-BTC',
             'start': '/api/v1/trading/sessions/%d/start' % safe_api.LIVE_SID,
             'stop': '/api/v1/trading/sessions/%d/stop' % safe_api.LIVE_SID, 'emergency': None,
             'exclude': (), 'observe_bounds': (600, 14400)},
    'DYNAMIC': {'sid': safe_api.DYNAMIC_SID, 'table': 'dynamic_session', 'log_type': 'DYNAMIC', 'coin': None,
                'start': '/api/v1/dynamic-sessions/%d/start' % safe_api.DYNAMIC_SID,
                'stop': '/api/v1/dynamic-sessions/%d/stop' % safe_api.DYNAMIC_SID,
                'emergency': '/api/v1/dynamic-sessions/%d/emergency-stop' % safe_api.DYNAMIC_SID,
                'exclude': ('KRW-BTC', 'KRW-ETH'), 'observe_bounds': (600, 43200)},
}
CONTRACT = {
    'LIVE': ("s.session_type='REAL' AND s.strategy_type='" + STRATEGY + "' AND s.coin_pair='KRW-BTC' AND s.timeframe='H1'"
             " AND s.initial_capital=10000 AND s.invest_ratio=0.55 AND s.max_investment=5500 AND s.stop_loss_pct=5"
             " AND s.max_hold_hours=0 AND jsonb_typeof(s.strategy_params->'maxEntries')='number'"
             " AND s.strategy_params->>'maxEntries'='1'"),
    'DYNAMIC': ("s.trading_mode='REAL' AND s.strategy_type='" + STRATEGY + "' AND s.timeframe='H1'"
                " AND s.initial_capital=10000 AND s.invest_ratio=0.55 AND s.stop_loss_pct=5 AND s.max_hold_hours=0"
                " AND s.strategy_params='{\"maxOrderKrw\":5500,\"excludeCoins\":[\"KRW-BTC\",\"KRW-ETH\"]}'::jsonb"
                " AND s.max_candidate_size=30 AND s.target_watch_size=10 AND s.min_atr_pct=0.5"
                " AND s.max_spread_pct=0.1 AND s.watchlist_refresh_min=60"),
}
REGISTRATION = {
    'LIVE': ('sid=215\nsession_type=REAL\nstrategy_type=%s\ncoin_pair=KRW-BTC\ntimeframe=H1\ninitial_capital=10000\n'
             'invest_ratio=0.55\nmax_investment=5500\nmax_entries=1\n' % STRATEGY),
    'DYNAMIC': ('sid=94\ntrading_mode=REAL\nstrategy_type=%s\ntimeframe=H1\ninitial_capital=10000\ninvest_ratio=0.55\n'
                'max_order_krw=5500\nexclude_coins=["KRW-BTC", "KRW-ETH"]\n' % STRATEGY),
}
VIOLATIONS = {'CONTRACT_MISMATCH', 'BUY_LIMIT_VIOLATION', 'COST_LIMIT_VIOLATION', 'EXCLUDED_COIN_VIOLATION',
              'CAP_BREACH', 'ORDER_UNKNOWN', 'BUY_TERMINAL_UNPROVEN', 'FOREIGN_REAL_RUNNING', 'FOREIGN_SPENDING',
              'OBSERVATION_STALE', 'CLOCK_MOVED', 'NOT_RUNNING', 'START_NOT_CONFIRMED'}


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


def block_entries(ledger_dir, kind, reason):
    """후속 사례 시작 차단 표지. runner 는 BLOCKED-* 가 하나라도 있으면 다음 사례를 시작하지 않는다."""
    name = 'BLOCKED-%s-%d-%s.json' % (kind, SPEC[kind]['sid'], datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    try:
        record(pathlib.Path(ledger_dir) / name, {'kind': kind, 'sid': SPEC[kind]['sid'], 'reason': reason,
                                                 'at': datetime.datetime.now(datetime.timezone.utc).isoformat()})
    except Exception:
        pass   # 표지 기록 실패는 final 이 없다는 사실로 runner 가 이미 멈춘다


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


def snapshot_sql(kind):
    sp = SPEC[kind]
    sid, table, lt = sp['sid'], sp['table'], sp['log_type']
    extra = "'coin_pair',s.coin_pair" if kind == 'LIVE' else "'scan_state',s.scan_state,'current_coin',s.current_coin_pair"
    return f"""
SELECT json_build_object('target',(SELECT json_build_object('id',s.id,'status',s.status,
 'contract_ok',({CONTRACT[kind]}),
 'available_krw',s.available_krw,'started_epoch',extract(epoch from s.started_at),{extra},
 'decision_count',(SELECT count(*) FROM strategy_log WHERE session_type='{lt}' AND session_id=s.id),
 'decisions',(SELECT COALESCE(json_agg(x),'[]'::json) FROM (SELECT created_at,coin_pair,signal,left(reason,400) AS reason,was_executed,left(blocked_reason,300) AS blocked_reason,ruleset_hash FROM strategy_log WHERE session_type='{lt}' AND session_id=s.id ORDER BY id DESC LIMIT 3) x),
 'orders',(SELECT COALESCE(json_agg(json_build_object('id',o.id,'side',upper(o.side),'coin',o.coin_pair,'state',o.state,'requested',o.quantity,
   'funds',o.applied_executed_funds,'fee',o.applied_paid_fee,'pending',o.fill_accounting_pending,'failure_code',o.failure_code,
   'volume',o.reported_executed_volume,'cancel_confirmed',o.cancel_confirmed_at IS NOT NULL,'sell_applied',o.sell_applied_at IS NOT NULL,
   'created_at',o.created_at) ORDER BY o.id),'[]'::json) FROM "order" o WHERE o.session_kind='{kind}' AND o.session_id=s.id),
 'positions',(SELECT COALESCE(json_agg(json_build_object('id',p.id,'coin',p.coin_pair,'status',p.status,'exit_reason',p.exit_reason,
   'invested_krw',p.invested_krw,'realized_pnl',p.realized_pnl,'position_fee',p.position_fee,'size',p.size,
   'opened_at',p.opened_at,'closed_at',p.closed_at,'ruleset_hash',p.ruleset_hash) ORDER BY p.id),'[]'::json)
   FROM position p WHERE p.session_kind='{kind}' AND p.session_id=s.id),
 'active_orders',(SELECT count(*) FROM "order" o WHERE o.session_kind='{kind}' AND o.session_id=s.id AND o.state IN ('PENDING','INTENT_READY','SUBMITTING','UNKNOWN','SUBMITTED','PARTIAL_FILLED')),
 'open_positions',(SELECT count(*) FROM position p WHERE p.session_kind='{kind}' AND p.session_id=s.id AND p.status IN ('OPEN','CLOSING')),
 'cleanup_pending',(SELECT count(*) FROM position_cleanup c WHERE c.session_kind='{kind}' AND c.session_id=s.id AND c.done_at IS NULL),
 'fill_pending',(SELECT count(*) FROM "order" o WHERE o.session_kind='{kind}' AND o.session_id=s.id AND o.fill_accounting_pending),
 'sell_unapplied',(SELECT count(*) FROM "order" o WHERE o.session_kind='{kind}' AND o.session_id=s.id AND upper(o.side)='SELL' AND o.state='FILLED' AND o.sell_applied_at IS NULL))
 FROM {table} s WHERE s.id={sid}),
 'ledger',{ledger.LEDGER_EXPR});
"""


def decision_summary_sql(kind):
    sp = SPEC[kind]
    return f"""
SELECT json_build_object(
 'total',(SELECT count(*) FROM strategy_log WHERE session_type='{sp['log_type']}' AND session_id={sp['sid']}),
 'by_signal',(SELECT COALESCE(json_object_agg(signal,n),'{{}}'::json) FROM (SELECT signal,count(*) n FROM strategy_log WHERE session_type='{sp['log_type']}' AND session_id={sp['sid']} GROUP BY signal) q),
 'executed',(SELECT count(*) FROM strategy_log WHERE session_type='{sp['log_type']}' AND session_id={sp['sid']} AND was_executed),
 'blocked_top',(SELECT COALESCE(json_agg(json_build_object('reason',r,'n',n) ORDER BY n DESC),'[]'::json) FROM (SELECT left(blocked_reason,80) r,count(*) n FROM strategy_log WHERE session_type='{sp['log_type']}' AND session_id={sp['sid']} AND blocked_reason IS NOT NULL GROUP BY 1 ORDER BY 2 DESC LIMIT 5) q),
 'coins_evaluated',(SELECT count(DISTINCT coin_pair) FROM strategy_log WHERE session_type='{sp['log_type']}' AND session_id={sp['sid']}),
 'ruleset_hashes',(SELECT COALESCE(json_agg(DISTINCT ruleset_hash),'[]'::json) FROM strategy_log WHERE session_type='{sp['log_type']}' AND session_id={sp['sid']}),
 'first_at',(SELECT min(created_at) FROM strategy_log WHERE session_type='{sp['log_type']}' AND session_id={sp['sid']}),
 'last_at',(SELECT max(created_at) FROM strategy_log WHERE session_type='{sp['log_type']}' AND session_id={sp['sid']}));
"""


def read(kind):
    return json.loads(sql_query(snapshot_sql(kind)), parse_float=D)


# ── 판단 (순수 함수 — test_monitor.py 가 직접 부른다) ─────────────────────

def unproven_terminal(o):
    return ((o.get('state') == 'FAILED' and o.get('failure_code') not in ledger.PROOF_CODES)
            or (o.get('state') == 'CANCELLED' and o.get('cancel_confirmed') is not True))


def decide(kind, snap, ctx, now):
    """정지 사유 또는 None. ctx: deadline_epoch, armed_epoch, no_decision_grace_seconds, session_budget."""
    sp = SPEC[kind]
    t, lv = snap.get('target'), snap.get('ledger')
    if not isinstance(t, dict) or not isinstance(lv, dict) or t.get('contract_ok') is not True:
        return 'CONTRACT_MISMATCH'
    status = t.get('status')
    if status in ('STOPPED', 'EMERGENCY_STOPPED'):
        return 'ALREADY_STOPPED'
    if status == 'CREATED':
        return 'START_NOT_CONFIRMED' if now - ctx['armed_epoch'] >= START_WAIT_SECONDS else None
    if status != 'RUNNING':
        return 'NOT_RUNNING'
    if lv.get('foreign_buys') != 0:
        return 'FOREIGN_SPENDING'
    if lv.get('real_running') != [{'kind': kind, 'id': sp['sid'], 'status': 'RUNNING'}]:
        return 'FOREIGN_REAL_RUNNING'
    orders = t.get('orders') or []
    buys = [o for o in orders if o.get('side') == 'BUY']
    sells = [o for o in orders if o.get('side') == 'SELL']
    if kind == 'LIVE' and len(buys) > 1:
        return 'BUY_LIMIT_VIOLATION'
    for o in orders:
        if o.get('state') not in ledger.KNOWN_STATES or o.get('state') == 'UNKNOWN':
            return 'ORDER_UNKNOWN'
    for o in buys:
        requested = ledger.dec(o.get('requested'), True)
        if requested is None or requested > ledger.MAX_ORDER:
            return 'COST_LIMIT_VIOLATION'
        confirmed, _, ok = ledger.order_cost(o)
        if ok and confirmed > ledger.RESERVE:
            return 'COST_LIMIT_VIOLATION'
        if o.get('coin') in sp['exclude'] or (kind == 'LIVE' and o.get('coin') != sp['coin']):
            return 'EXCLUDED_COIN_VIOLATION'
        if unproven_terminal(o):
            return 'BUY_TERMINAL_UNPROVEN'
    s = ledger.summarize(lv['rows'])
    if s['worst_total'] > ledger.CAP:
        return 'CAP_BREACH'
    mine = s['by_session'].get('%s#%d' % (kind, sp['sid']), {'worst': D(0)})
    if kind == 'DYNAMIC':
        # 반복 매수 가능 — 다음 1건이 최악으로 체결돼도 전체·세션 한도 안일 때만 계속한다.
        if not ledger.headroom_ok(s['worst_total']):
            return 'BUDGET_HEADROOM_EXHAUSTED'
        if mine['worst'] + ledger.RESERVE > ctx['session_budget']:
            return 'SESSION_BUDGET_EXHAUSTED'
    else:
        # LIVE 는 maxEntries=1 — 매수 행이 생긴 뒤에는 추가 매수가 제품에서 거절된다. 매수 전에만 여유를 본다.
        if not buys and not ledger.headroom_ok(s['worst_total']):
            return 'BUDGET_HEADROOM_EXHAUSTED'
        if (buys and sells and not t.get('open_positions') and not t.get('active_orders')
                and all(x.get('state') == 'FILLED' and x.get('pending') is False and x.get('funds') is not None
                        and x.get('fee') is not None for x in sells)):
            return 'NATURAL_EXIT_SETTLED'
    started = t.get('started_epoch')
    if (not buys and not t.get('decision_count') and started is not None
            and now - float(started) >= ctx['no_decision_grace_seconds']):
        return 'NO_DECISION_WITHIN_REGISTERED_GRACE'
    if now >= ctx['deadline_epoch']:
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


def order_totals(orders):
    """확정 체결만 합산. 미확정 행이 있으면 ValueError — 손익을 추정하지 않는다."""
    buy_gross = buy_funds = buy_fee = sell_funds = sell_fee = D(0)
    for o in orders:
        if o.get('side') == 'BUY':
            c, _, ok = ledger.order_cost(o)
            if not ok:
                raise ValueError('BUY_COST_UNCONFIRMED')
            buy_gross += c
            if c:
                buy_funds += ledger.dec(o['funds'])
                buy_fee += ledger.dec(o['fee'])
        elif o.get('side') == 'SELL':
            if o.get('state') in ('FAILED', 'CANCELLED') and o.get('funds') is None:
                if unproven_terminal(o) or o.get('pending') is not False:
                    raise ValueError('SELL_SOURCE_UNCONFIRMED')
                continue
            if o.get('pending') is not False or o.get('funds') is None or o.get('fee') is None or o.get('state') not in ('FILLED', 'CANCELLED'):
                raise ValueError('SELL_SOURCE_UNCONFIRMED')
            sell_funds += ledger.dec(o['funds'])
            sell_fee += ledger.dec(o['fee'])
        else:
            raise ValueError('ORDER_SIDE_UNKNOWN')
    return {'buy_gross': buy_gross, 'buy_funds': buy_funds, 'buy_fee': buy_fee, 'sell_funds': sell_funds,
            'sell_fee': sell_fee, 'sell_net': sell_funds - sell_fee, 'order_net_pnl': sell_funds - sell_fee - buy_gross}


def holdings_map(summary):
    if summary.get('apiKeyConfigured') is not True or not isinstance(summary.get('holdings'), list):
        raise RuntimeError('ACCOUNT_SUMMARY_UNAVAILABLE')
    out = {}
    for h in summary['holdings']:
        cur = h.get('currency')
        if not isinstance(cur, str) or cur in out:
            raise RuntimeError('ACCOUNT_SUMMARY_SHAPE')
        out[cur] = {'balance': str(ledger.dec(h.get('balance'))), 'locked': str(ledger.dec(h.get('locked'))),
                    'eval_krw': str(h.get('evalValue'))}
    return out


def same_quantities(a, b):
    def q(m):
        return {k: (D(str(v['balance'])), D(str(v['locked']))) for k, v in m.items()}
    return q(a) == q(b)


# ── 정지·종료 ───────────────────────────────────────────────────────────

def beat(out):
    record(out / 'heartbeat.json', {'at': time.time(), 'pid': os.getpid()})


def wait_status(kind, out, seconds):
    end = time.monotonic() + seconds
    while True:
        st = read(kind)['target']['status']
        if st != 'RUNNING' and st != 'PAUSED':
            return st
        if time.monotonic() >= end:
            return st
        beat(out)
        time.sleep(5)


def stop_once(kind, out, status, allow_emergency, tag=''):
    """등록 세션에 정지 1회, 확인 실패 시 DYNAMIC 비상 정지 1회. 둘 다 재전송하지 않는다. 최종 상태를 돌려준다."""
    sp = SPEC[kind]
    if status not in ('RUNNING', 'PAUSED'):
        return status
    if mark_once(out / 'sent-stop', datetime.datetime.now(datetime.timezone.utc).isoformat() + tag):
        try:
            record(out / 'stop-response.json', api('POST', sp['stop']))
        except Exception as exc:
            record(out / 'stop-error.json', {'category': type(exc).__name__, 'reason': str(exc) if str(exc).isupper() else 'DETAIL_WITHHELD'})
    status = wait_status(kind, out, STOP_CONFIRM_SECONDS)
    if status in ('RUNNING', 'PAUSED') and sp['emergency'] and allow_emergency:
        if mark_once(out / 'sent-emergency-stop', datetime.datetime.now(datetime.timezone.utc).isoformat() + tag):
            try:
                record(out / 'emergency-stop-response.json', api('POST', sp['emergency']))
            except Exception as exc:
                record(out / 'emergency-stop-error.json', {'category': type(exc).__name__})
        status = wait_status(kind, out, STOP_CONFIRM_SECONDS)
    return status


def settled(t):
    return (t['status'] in ('STOPPED', 'EMERGENCY_STOPPED') and not t['active_orders'] and not t['open_positions']
            and not t['cleanup_pending'] and not t['fill_pending'] and not t['sell_unapplied'])


def finish(kind, out, cfg, reason):
    sp = SPEC[kind]
    before = read(kind)
    record(out / 'stop-reason.json', {'reason': reason, 'before': before})
    status = stop_once(kind, out, before['target']['status'], cfg.get('allow_emergency_escalation') is True)
    if status in ('RUNNING', 'PAUSED'):
        raise RuntimeError('STOP_UNCONFIRMED')
    if status == 'CREATED':
        t = read(kind)['target']
        if t['orders'] or t['positions']:
            raise RuntimeError('CREATED_WITH_ACTIVITY')
        record(out / 'final.json', {'status': 'NOT_STARTED', 'reason': reason, 'kind': kind, 'sid': sp['sid'],
                                    'orders': 0, 'note': 'start not observed; no stop sent'})
        return
    end = time.monotonic() + CLOSING_SECONDS
    while True:
        snap = read(kind)
        record(out / 'closing-state.json', snap)
        if settled(snap['target']):
            break
        if time.monotonic() >= end:
            raise RuntimeError('CLOSING_UNCONFIRMED')
        beat(out)
        time.sleep(10)
    # 정지 직전 claim 된 주문의 늦은 체결·정리를 한 번 더 기다린다.
    for _ in range(QUIET_SECONDS // 10):
        beat(out)
        time.sleep(10)
    snap = read(kind)
    t, lv = snap['target'], snap['ledger']
    record(out / 'settled-state.json', snap)
    if not settled(t):
        raise RuntimeError('LATE_ACTIVITY_AFTER_STOP')
    # DB 게이트 — LIVE 는 기존 v4 판정기 그대로, DYNAMIC 은 같은 정의의 DYNAMIC 판정기.
    sql_name, checker = ('recovery-gate-v4.sql', 'gate_check.py') if kind == 'LIVE' else ('gate-dynamic.sql', 'dyn_gate_check.py')
    (out / 'gate.txt').write_bytes(sql_query((HERE / sql_name).read_text(encoding='utf-8'), sid=sp['sid'], tabular=True))
    (out / 'gate-rc.txt').write_text('0\n')
    (out / 'registration.txt').write_text(REGISTRATION[kind])
    p = subprocess.run([sys.executable, '-I', str(HERE / checker), str(out / 'gate.txt'), str(out / 'gate-rc.txt'),
                        str(out / 'registration.txt')], capture_output=True, timeout=60)
    (out / 'gate-verdict.txt').write_bytes(p.stdout)
    verdict = p.stdout.split(b'\n', 1)[0].decode('utf-8', 'replace').strip().replace('VERDICT ', '') if not p.stderr else 'FAIL'
    beat(out)
    # 거래소 대조 — 매매한 모든 코인 잔량 0, 전체 보유 목록 불변, KRW 잠금 0, 현금 증감 = 주문 원천 손익.
    traded = sorted({o['coin'] for o in t['orders']} | ({sp['coin']} if sp['coin'] else set()))
    broker_before = json.loads((out / 'broker-before.json').read_text(), parse_float=D)
    residual, krw = {}, None
    for coin in traded or ['KRW-BTC']:
        beat(out)
        chance = api('GET', '/api/v1/settings/upbit/order-chance?market=' + coin)
        asset = coin.split('-', 1)[1]
        if chance['market']['id'] != coin or chance['ask_account']['currency'] != asset or chance['bid_account']['currency'] != 'KRW':
            raise RuntimeError('BROKER_MARKET_MISMATCH')
        if coin in traded:
            residual[coin] = {'balance': str(ledger.dec(chance['ask_account']['balance'])), 'locked': str(ledger.dec(chance['ask_account']['locked']))}
        krw = {'balance': ledger.dec(chance['bid_account']['balance']), 'locked': ledger.dec(chance['bid_account']['locked'])}
    holdings_after = holdings_map(api('GET', '/api/v1/account/summary'))
    record(out / 'broker-after.json', {'residual': residual, 'krw': krw, 'holdings': holdings_after})
    checks = {
        'gate_pass': p.returncode == 0 and not p.stderr and verdict == 'PASS',
        'traded_residual_zero': all(D(v['balance']) == 0 and D(v['locked']) == 0 for v in residual.values()),
        'holdings_unchanged': same_quantities(broker_before['holdings'], holdings_after),
        'krw_locked_zero': krw['locked'] == 0,
    }
    try:
        totals = order_totals(t['orders'])
        cash_delta = krw['balance'] - D(str(broker_before['krw']['balance']))
        checks['cash_order_match'] = cash_delta == totals['order_net_pnl']
    except ValueError as exc:
        totals, cash_delta = {'error': str(exc)}, None
        checks['cash_order_match'] = False
    s = ledger.summarize(lv['rows'])
    mine = s['by_session'].get('%s#%d' % (kind, sp['sid']), {'buys': 0, 'confirmed': D(0), 'worst': D(0), 'unresolved': 0})
    checks['ledger_resolved'] = s['unresolved'] == 0
    checks['ledger_within_cap'] = s['worst_total'] <= ledger.CAP
    checks['reason_not_violation'] = reason not in VIOLATIONS
    if kind == 'LIVE':
        checks['live_single_buy'] = mine['buys'] <= 1
    summary = json.loads(sql_query(decision_summary_sql(kind)), parse_float=D)
    final = {
        'status': 'COMPLETE' if all(checks.values()) else 'REVIEW_REQUIRED', 'reason': reason, 'kind': kind,
        'sid': sp['sid'], 'strategy': STRATEGY, 'timeframe': 'H1', 'product': PRODUCT, 'image': IMAGE,
        'gate': verdict, 'checks': checks, 'traded_coins': traded, 'residual': residual,
        'buy_count': mine['buys'], 'sell_count': sum(1 for o in t['orders'] if o['side'] == 'SELL'),
        'totals': totals, 'cash_delta': cash_delta, 'positions': t['positions'],
        'exit_classes': classify_exits(t['positions']), 'decisions': summary,
        'ledger_after': {'confirmed_total': s['confirmed_total'], 'worst_total': s['worst_total'], 'unresolved': s['unresolved'],
                         'cap': ledger.CAP, 'session_confirmed': mine['confirmed']},
        'orders': t['orders'], 'strategy_profitability_proven': False,
    }
    record(out / 'final.json', final)
    if final['status'] != 'COMPLETE':
        block_entries(cfg['ledger_dir'], kind, 'FINAL_' + final['status'] + ':' + reason)


# ── 진입점 ─────────────────────────────────────────────────────────────

def check_pins():
    head = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=APP, capture_output=True, timeout=30)
    image = subprocess.run(['docker', 'inspect', '--format', '{{.Image}}', 'autotrader-backend-1'], capture_output=True, timeout=30)
    if head.returncode or image.returncode or head.stderr or image.stderr or head.stdout.decode().strip() != PRODUCT or image.stdout.decode().strip() != IMAGE:
        raise RuntimeError('RUNTIME_PIN_MISMATCH')


def load_config(path):
    cfg = json.loads(pathlib.Path(path).read_text())
    kind = cfg.get('kind')
    if kind not in SPEC or cfg.get('sid') != SPEC[kind]['sid']:
        raise RuntimeError('CONFIG_REJECTED')
    lo, hi = SPEC[kind]['observe_bounds']
    obs = cfg.get('observe_seconds')
    if type(obs) is not int or not lo <= obs <= hi:
        raise RuntimeError('OBSERVE_SECONDS_REJECTED')
    budget = ledger.dec(cfg.get('session_budget'))
    if budget < ledger.RESERVE or budget > ledger.CAP:
        raise RuntimeError('SESSION_BUDGET_REJECTED')
    grace = cfg.get('no_decision_grace_seconds')
    if type(grace) is not int or not 120 <= grace <= 7200:
        raise RuntimeError('GRACE_REJECTED')
    return cfg, kind, budget


def main(config_path):
    cfg, kind, budget = load_config(config_path)
    sp = SPEC[kind]
    check_pins()
    out = pathlib.Path(cfg['output'])
    out.mkdir(mode=0o700)
    try:
        initial = read(kind)
        t, lv = initial['target'], initial['ledger']
        if t is None or t.get('contract_ok') is not True or t['status'] != 'CREATED' or t['orders'] or t['positions']:
            raise RuntimeError('INITIAL_TARGET_NOT_CREATED_EMPTY')
        s = ledger.summarize(lv['rows'])
        if lv['foreign_buys'] != 0 or lv['real_running'] != [] or s['unresolved'] or not ledger.headroom_ok(s['worst_total']):
            raise RuntimeError('LEDGER_NOT_READY')
        if s['worst_total'] + budget > ledger.CAP:
            raise RuntimeError('SESSION_BUDGET_ABOVE_REMAINING')
        chance = api('GET', '/api/v1/settings/upbit/order-chance?market=KRW-BTC')
        if chance['market']['id'] != 'KRW-BTC' or chance['bid_account']['currency'] != 'KRW':
            raise RuntimeError('BROKER_MARKET_MISMATCH')
        holdings = holdings_map(api('GET', '/api/v1/account/summary'))
        if ledger.dec(chance['bid_account']['locked']) != 0:
            raise RuntimeError('KRW_LOCKED_BEFORE_START')
        if kind == 'LIVE' and (ledger.dec(chance['ask_account']['balance']) != 0 or ledger.dec(chance['ask_account']['locked']) != 0):
            raise RuntimeError('TRIAL_ASSET_NOT_ZERO_BEFORE_START')
        record(out / 'broker-before.json', {'krw': {'balance': chance['bid_account']['balance'], 'locked': chance['bid_account']['locked']},
                                            'holdings': holdings})
        now = time.time()
        ctx = {'armed_epoch': now, 'deadline_epoch': now + cfg['observe_seconds'] + START_WAIT_SECONDS,
               'no_decision_grace_seconds': cfg['no_decision_grace_seconds'], 'session_budget': budget}
        record(out / 'armed.json', {'kind': kind, 'sid': sp['sid'], 'pid': os.getpid(), 'ctx': ctx, 'initial': initial,
                                    'ledger_before': {'confirmed_total': s['confirmed_total'], 'worst_total': s['worst_total']}})
        mono0, wall0, last_ok = time.monotonic(), time.time(), time.monotonic()
        while True:
            snap = read(kind)
            now_m = time.monotonic()
            gap, last_ok = now_m - last_ok, now_m
            now = time.time()
            record(out / 'state.json', {'at': datetime.datetime.now(datetime.timezone.utc).isoformat(), 'snapshot': snap})
            beat(out)
            if (out / 'cancel-start.flag').exists():
                reason = 'START_NOT_CONFIRMED'   # 응답을 잃은 시작이 실제로 RUNNING 이면 finish 가 정지한다
            elif (HERE / 'CANCEL').exists() or (out.parent / 'CANCEL').exists():
                reason = 'OPERATOR_CANCEL'
            elif abs((now - wall0) - (now_m - mono0)) > 2:
                reason = 'CLOCK_MOVED'
            elif gap > STALE_SECONDS:
                reason = 'OBSERVATION_STALE'
            else:
                reason = decide(kind, snap, ctx, now)
            if reason:
                finish(kind, out, cfg, reason)
                return
            time.sleep(POLL_SECONDS)
    except Exception as exc:
        # armed 뒤 읽기·기록·정지 실패 — 실행 중인 세션을 남기지 않도록 정지 1회(+DYNAMIC 비상 1회)만 시도하고 미완료로 둔다.
        try:
            if (out / 'armed.json').exists():
                try:
                    status = read(kind)['target']['status']
                except Exception:
                    status = 'RUNNING'   # 읽을 수 없으면 실행 중으로 보고 정지를 시도한다
                stop_once(kind, out, status, cfg.get('allow_emergency_escalation') is True, ' observer failure fallback')
        except Exception:
            pass   # 실패·불확실한 정지를 성공으로 해석하거나 재전송하지 않는다
        block_entries(cfg['ledger_dir'], kind, 'OBSERVER_FAILURE:' + type(exc).__name__)
        record(out / 'error.json', {'status': 'INCOMPLETE', 'category': type(exc).__name__,
                                    'reason': str(exc) if str(exc).isupper() else 'DETAIL_WITHHELD'})
        raise


def watchdog(config_path):
    """감시기 heartbeat 가 멈추면 등록 세션에 정지 1회(+DYNAMIC 비상 1회)만 보내고 후속 진입을 막는다. 유한 실행."""
    cfg, kind, _ = load_config(config_path)
    out = pathlib.Path(cfg['output'])
    hard_end = time.time() + cfg['observe_seconds'] + START_WAIT_SECONDS + CLOSING_SECONDS + 1800
    while time.time() < hard_end:
        if (out / 'final.json').exists() or (out / 'error.json').exists():
            return
        hb = out / 'heartbeat.json'
        armed = out / 'armed.json'
        last = hb if hb.exists() else armed
        if armed.exists() and time.time() - last.stat().st_mtime > WATCHDOG_STALE_SECONDS:
            try:
                status = read(kind)['target']['status']
            except Exception:
                status = 'RUNNING'   # 읽을 수 없으면 실행 중으로 보고 정지를 시도한다
            try:
                stop_once(kind, out, status, cfg.get('allow_emergency_escalation') is True, ' watchdog')
            finally:
                block_entries(cfg['ledger_dir'], kind, 'WATCHDOG_HEARTBEAT_STALE')
                record(out / 'watchdog-fired.json', {'at': time.time(), 'status_before': status})
            return
        time.sleep(10)
    try:
        try:
            status = read(kind)['target']['status']
        except Exception:
            status = 'RUNNING'
        stop_once(kind, out, status, cfg.get('allow_emergency_escalation') is True, ' watchdog hard limit')
    finally:
        block_entries(cfg['ledger_dir'], kind, 'WATCHDOG_HARD_LIMIT_NO_FINAL')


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
