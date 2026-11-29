"""LIVE#215·DYNAMIC#94 순차 실행기 — 비용 집계 인계 → 사례별 사전 읽기 → 감시 준비 → 시작 1회 → 종료 대조.

세션을 새로 만들지 않는다(생성된 세션만 사용). 기존 ETH 순차 시험이 COMPLETE·프로세스 종료·DB 비용 일치로
인계되기 전에는 아무 세션도 시작하지 않는다. 사례가 COMPLETE 가 아니면 뒤 사례를 시작하지 않는다.

사용: python3 -I runner.py   (같은 폴더의 run-config.json·manifest.json 을 읽는다. 한 폴더에서 1회만)
"""
import datetime
import hashlib
import json
import os
import pathlib
import subprocess
import sys
import time
from decimal import Decimal as D

ROOT = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import ledger  # noqa: E402
import monitor as mon  # noqa: E402

PREDECESSOR = pathlib.Path.home() / 'work-batches/live-dynamic-20261129-r1'
LEDGER_DIR = pathlib.Path.home() / 'work-batches/cost-ledger-20261129'
ALLOWED_HOLDINGS = {'APENFT'}          # 시험과 무관한 기존 보유 1종(거래하지 않는다)
ALLOWED_REAL_LIVE = {(203, 'CREATED'), (mon.SPEC['LIVE']['sid'], 'CREATED')}
ALLOWED_REAL_DYNAMIC = {(mon.SPEC['DYNAMIC']['sid'], 'CREATED')}
ARM_SECONDS = 30

PREFLIGHT_SQL = r"""
BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL statement_timeout='15s';
SET LOCAL lock_timeout='2s';
SELECT json_build_object(
 'real_live',(SELECT COALESCE(json_agg(json_build_object('id',id,'status',status,'capital',initial_capital) ORDER BY id),'[]'::json) FROM live_trading_session WHERE session_type='REAL' AND status IN ('CREATED','RUNNING','PAUSED')),
 'real_dynamic',(SELECT COALESCE(json_agg(json_build_object('id',id,'status',status,'capital',initial_capital) ORDER BY id),'[]'::json) FROM dynamic_session WHERE trading_mode='REAL' AND status IN ('CREATED','RUNNING','PAUSED')),
 'sid203_ok',(SELECT status='CREATED' AND available_krw=20200 AND started_at IS NULL FROM live_trading_session WHERE id=203),
 'active_real_orders',(SELECT count(*) FROM "order" o LEFT JOIN live_trading_session l ON o.session_kind='LIVE' AND l.id=o.session_id LEFT JOIN dynamic_session d ON o.session_kind='DYNAMIC' AND d.id=o.session_id WHERE o.state IN ('PENDING','INTENT_READY','SUBMITTING','UNKNOWN','SUBMITTED','PARTIAL_FILLED') AND (l.session_type='REAL' OR d.trading_mode='REAL')),
 'open_real_positions',(SELECT count(*) FROM position p LEFT JOIN live_trading_session l ON p.session_kind='LIVE' AND l.id=p.session_id LEFT JOIN dynamic_session d ON p.session_kind='DYNAMIC' AND d.id=p.session_id WHERE p.status IN ('OPEN','CLOSING') AND (l.session_type='REAL' OR d.trading_mode='REAL')),
 'cleanup_pending',(SELECT count(*) FROM position_cleanup WHERE done_at IS NULL),
 'btc_h1_ready',(SELECT COALESCE(max(time) FILTER (WHERE time+interval '1 hour'<=now()) >= date_trunc('hour',now()-interval '2 minutes')-interval '1 hour',false) FROM market_data_cache WHERE coin_pair='KRW-BTC' AND timeframe='H1' AND time>=now()-interval '500 hours' AND time<=now()),
 'btc_h1_count',(SELECT count(*) FROM market_data_cache WHERE coin_pair='KRW-BTC' AND timeframe='H1' AND time>=now()-interval '500 hours' AND time<=now()),
 'btc_h1_missing',(SELECT COALESCE((extract(epoch FROM max(time)-min(time))/3600)::bigint+1-count(*),999999) FROM market_data_cache WHERE coin_pair='KRW-BTC' AND timeframe='H1' AND time>=now()-interval '500 hours' AND time+interval '1 hour'<=now()),
 'official_window_registered',EXISTS(SELECT 1 FROM exchange_maintenance_window WHERE id=2 AND exchange='UPBIT' AND scope='ALL_MARKETS' AND starts_at=TIMESTAMPTZ '2026-11-08 17:00:00+00' AND ends_at=TIMESTAMPTZ '2026-11-08 22:00:00+00' AND source='https://docs.upbit.com/kr/changelog/server_maintenance_1109' AND source_timezone='Asia/Seoul'),
 'btc_h1_covered_missing',(
   WITH have AS(SELECT time FROM market_data_cache WHERE coin_pair='KRW-BTC' AND timeframe='H1' AND time>=now()-interval '500 hours' AND time+interval '1 hour'<=now()),
   slots AS(SELECT generate_series(min(time),max(time),interval '1 hour') AS time FROM have)
   SELECT count(*) FROM slots s LEFT JOIN have h ON h.time=s.time
   JOIN exchange_maintenance_window w ON w.id=2 AND w.exchange='UPBIT' AND w.scope='ALL_MARKETS' AND w.starts_at=TIMESTAMPTZ '2026-11-08 17:00:00+00' AND w.ends_at=TIMESTAMPTZ '2026-11-08 22:00:00+00' AND w.starts_at<=s.time AND s.time+interval '1 hour'<=w.ends_at AND w.ends_at<=now()
   WHERE h.time IS NULL)
);
ROLLBACK;
"""


def record(name, value, folder=ROOT):
    mon.record(folder / name, value)


def validate_config(cfg, now):
    cases = cfg.get('cases')
    if not isinstance(cases, list) or not 1 <= len(cases) <= 2 or len({c.get('kind') for c in cases}) != len(cases):
        raise RuntimeError('CASES_REJECTED')
    for c in cases:
        if c.get('kind') != 'DYNAMIC' or c.get('sid') != mon.SPEC['DYNAMIC']['sid']:
            raise RuntimeError('CASE_TARGET_REJECTED')
        lo, hi = mon.SPEC[c['kind']]['observe_bounds']
        if type(c.get('observe_seconds')) is not int or not lo <= c['observe_seconds'] <= hi:
            raise RuntimeError('OBSERVE_SECONDS_REJECTED')
        if type(c.get('no_decision_grace_seconds')) is not int or not 120 <= c['no_decision_grace_seconds'] <= 7200:
            raise RuntimeError('GRACE_REJECTED')
        if c['kind'] == 'LIVE' and c.get('session_budget') != str(ledger.RESERVE):
            raise RuntimeError('LIVE_BUDGET_MUST_BE_ONE_RESERVE')
        if c['kind'] == 'DYNAMIC':
            b = ledger.dec(c.get('session_budget'))
            if b < ledger.RESERVE or b > ledger.CAP:
                raise RuntimeError('DYNAMIC_BUDGET_REJECTED')
    na = cfg.get('not_after_epoch')
    if not isinstance(na, (int, float)) or isinstance(na, bool) or not now < na <= now + 12 * 3600:
        raise RuntimeError('NOT_AFTER_REJECTED')
    if type(cfg.get('backend_started_at')) is not str or not cfg['backend_started_at']:
        raise RuntimeError('BACKEND_STARTED_AT_REQUIRED')
    if type(cfg.get('allow_emergency_escalation')) is not bool:
        raise RuntimeError('ESCALATION_FLAG_REQUIRED')


def pid_alive(pid, marker):
    try:
        cmd = pathlib.Path('/proc/%d/cmdline' % int(pid)).read_bytes()
    except (FileNotFoundError, ProcessLookupError, ValueError):
        return False
    return marker in cmd


def handoff():
    """기존 ETH 순차 시험의 비용 집계를 넘겨받는다. 실패하면 어떤 세션도 시작하지 않는다."""
    def load(p):
        return json.loads(p.read_text(), parse_float=D) if p.is_file() else None
    pid_txt = PREDECESSOR / 'pid.txt'
    if not pid_txt.is_file():
        raise RuntimeError('PREDECESSOR_PID_UNKNOWN')
    alive = pid_alive(pid_txt.read_text().strip(), b'runner.py')
    phase = load(PREDECESSOR / 'phase.json') or {}
    if phase.get('observer_pid') and pid_alive(phase['observer_pid'], b'monitor.py'):
        alive = True
    if phase.get('watchdog_pid') and pid_alive(phase['watchdog_pid'], b'monitor.py'):
        alive = True
    lv = json.loads(mon.sql_query(ledger.LEDGER_SQL), parse_float=D)
    ok, why, total = ledger.handoff_check(load(PREDECESSOR / 'final.json'), (PREDECESSOR / 'error.json').exists(), alive, lv)
    value = {'ok': ok, 'reason': why, 'handoff_total': total, 'predecessor': str(PREDECESSOR), 'ledger_rows': len(lv['rows']),
             'db_now': lv['db_now'], 'at': datetime.datetime.now(datetime.timezone.utc).isoformat()}
    record('handoff.json', value)
    if not ok:
        raise RuntimeError('HANDOFF_REFUSED_' + why)
    LEDGER_DIR.mkdir(mode=0o700, exist_ok=True)
    owner = LEDGER_DIR / 'OWNER'
    if owner.exists():
        prior_owner = json.loads(owner.read_text())
        if prior_owner.get('owner') != str(PREDECESSOR) or pid_alive(prior_owner.get('pid'), b'runner.py'):
            raise RuntimeError('COST_OWNER_NOT_RETIRED')
        archived = LEDGER_DIR / 'OWNER-before-dynamic-20261129-r2'
        if archived.exists():
            raise RuntimeError('OWNER_ARCHIVE_EXISTS_NO_RETRY')
        owner.rename(archived)
    if not mon.mark_once(LEDGER_DIR / 'OWNER', json.dumps({'owner': str(ROOT), 'pid': os.getpid(), 'handoff_total': str(total),
                                                          'predecessor': str(PREDECESSOR), 'at': value['at']})):
        raise RuntimeError('LEDGER_ALREADY_OWNED')
    return total


def preflight(case, cfg):
    kind, sid = case['kind'], case['sid']
    head = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=mon.APP, capture_output=True, timeout=30)
    dirty = subprocess.run(['git', 'status', '--porcelain', '--untracked-files=no'], cwd=mon.APP, capture_output=True, timeout=30)
    rt = subprocess.run(['docker', 'inspect', '--format', '{{.Image}}|{{.State.StartedAt}}', 'autotrader-backend-1'], capture_output=True, timeout=30)
    if head.returncode or dirty.returncode or rt.returncode or head.stderr or dirty.stderr or rt.stderr:
        raise RuntimeError('PIN_READ_FAILED')
    if head.stdout.decode().strip() != mon.PRODUCT or dirty.stdout.strip() or rt.stdout.decode().strip().split('|') != [mon.IMAGE, cfg['backend_started_at']]:
        raise RuntimeError('RUNTIME_PIN_MISMATCH')
    # Actual container settings and this startup's activation line; no secret values are exported.
    inspect = subprocess.run(['docker','inspect','autotrader-backend-1'],capture_output=True,timeout=30)
    if inspect.returncode or inspect.stderr:
        raise RuntimeError('GUARD_ENV_READ_FAILED')
    container = json.loads(inspect.stdout)[0]
    actual = {}
    for item in container['Config']['Env']:
        k,_,v=item.partition('=')
        if k.startswith('TRADING_TRIALCOSTCAP_'):
            if k in actual:raise RuntimeError('DUPLICATE_GUARD_ENV')
            actual[k]=v
    expected={'TRADING_TRIALCOSTCAP_TRIALID':'live-dynamic-20261129','TRADING_TRIALCOSTCAP_CAPKRW':'50000','TRADING_TRIALCOSTCAP_PRIORKRW':'9954.18210375','TRADING_TRIALCOSTCAP_EPOCH':'2026-11-28T00:00:00+09:00','TRADING_TRIALCOSTCAP_FEERATE':'0.0025','TRADING_TRIALCOSTCAP_MEMBERS':'LIVE:215,DYNAMIC:94','TRADING_TRIALCOSTCAP_NONMEMBERS':'REJECT'}
    if actual != expected:
        raise RuntimeError('PRODUCT_GUARD_ENV_MISMATCH')
    logs=subprocess.run(['docker','logs','--since',cfg['backend_started_at'],'autotrader-backend-1'],capture_output=True,timeout=30)
    if logs.returncode:
        raise RuntimeError('GUARD_STARTUP_LOG_READ_FAILED')
    text=(logs.stdout+logs.stderr).decode('utf-8')
    active='\uc2dc\ud5d8 \ub204\uc801 \ub9e4\uc218 \uc6d0\uac00 \ud55c\ub3c4: trial=live-dynamic-20261129 cap=50000 prior=9954.18210375'
    if active not in text or 'nonMembers=REJECT' not in text:
        raise RuntimeError('PRODUCT_GUARD_ACTIVATION_UNCONFIRMED')
    quality=json.loads(mon.sql_query("SELECT row_to_json(x) FROM (SELECT scan_max_candidate_size,scan_min_atr_pct,scan_max_spread_pct,scan_min_trade_value_krw,scan_max_atr_pct,scan_require_uptrend,scan_exclude_crashing FROM risk_config) x;"))
    universe={}
    for key in ('SHARED_UNIVERSE_ENABLED','SHARED_UNIVERSE_TIMEFRAME','SHARED_UNIVERSE_REFRESH_MIN'):
        values=[x.split('=',1)[1] for x in container['Config']['Env'] if x.startswith(key+'=')]
        if len(values)>1:raise RuntimeError('DUPLICATE_UNIVERSE_ENV')
        universe[key]={'present':bool(values),'value':values[0] if values else None}
    db = json.loads(mon.sql_query(PREFLIGHT_SQL), parse_float=D)
    chance = mon.api('GET', '/api/v1/settings/upbit/order-chance?market=KRW-BTC')
    holdings = mon.holdings_map(mon.api('GET', '/api/v1/account/summary'))
    market = chance['market']
    live = {(x['id'], x['status']) for x in db['real_live']}
    dyn = {(x['id'], x['status']) for x in db['real_dynamic']}
    alloc = sum(ledger.dec(x['capital']) for x in db['real_live'] + db['real_dynamic'])
    fee = ledger.dec(chance['bid_fee'])
    positive = {k for k, v in holdings.items() if D(v['balance']) + D(v['locked']) > 0}
    checks = {
        'real_live_allowed': live <= ALLOWED_REAL_LIVE,
        'real_dynamic_allowed': dyn <= ALLOWED_REAL_DYNAMIC,
        'target_created': (sid, 'CREATED') in (live if kind == 'LIVE' else dyn),
        'sid203_unchanged': db['sid203_ok'] is True,
        'no_active_real_orders': db['active_real_orders'] == 0,
        'no_open_real_positions': db['open_real_positions'] == 0,
        'no_cleanup_pending': db['cleanup_pending'] == 0,
        'krw_covers_real_allocations': ledger.dec(chance['bid_account']['balance']) >= alloc,
        'krw_unlocked': ledger.dec(chance['bid_account']['locked']) == 0,
        'fee_within_reserve': ledger.MAX_ORDER * (1 + fee) <= ledger.RESERVE,
        'fee_within_product_trial_bound': fee <= D('0.0025'),
        'minimum_within_order': ledger.dec(market['bid']['min_total']) <= ledger.MAX_ORDER and ledger.dec(market['ask']['min_total']) <= ledger.MAX_ORDER,
        'market_order_types': market['state'] == 'active' and 'price' in market['bid_types'] and 'market' in market['ask_types'],
        'holdings_baseline_only': positive <= ALLOWED_HOLDINGS,
    }
    if kind == 'LIVE':
        checks['btc_zero'] = ledger.dec(chance['ask_account']['balance']) == 0 and ledger.dec(chance['ask_account']['locked']) == 0
        checks['btc_h1_input_ready'] = (db['btc_h1_ready'] is True and db['btc_h1_count'] >= 480 and db['official_window_registered'] is True
                                        and 0 <= db['btc_h1_missing'] - db['btc_h1_covered_missing'] <= 2)
    value = {'kind': kind, 'sid': sid, 'checks': checks, 'db': db, 'fee': fee, 'alloc': alloc,
             'holdings_currencies': sorted(holdings), 'quality_profile':quality, 'selected_universe_env':universe, 'universe_effective_binding_confirmed':False, 'at': datetime.datetime.now(datetime.timezone.utc).isoformat()}
    return all(checks.values()), value


def run_case(index, case, cfg, manifest):
    kind, sid = case['kind'], case['sid']
    folder = ROOT / ('%02d-%s-%d' % (index, kind, sid))
    folder.mkdir(mode=0o700)
    ok, pf = preflight(case, cfg)
    record('preflight.json', pf, folder)
    if not ok:
        raise RuntimeError('PREFLIGHT_REJECTED')
    for name, digest in manifest.items():
        if hashlib.sha256((ROOT / name).read_bytes()).hexdigest() != digest:
            raise RuntimeError('SOURCE_HASH_MISMATCH')
    out = folder / 'observer-output'
    mcfg = {'kind': kind, 'sid': sid, 'observe_seconds': case['observe_seconds'], 'session_budget': case['session_budget'],
            'no_decision_grace_seconds': case['no_decision_grace_seconds'], 'output': str(out), 'ledger_dir': str(LEDGER_DIR),
            'allow_emergency_escalation': cfg['allow_emergency_escalation']}
    record('observer-config.json', mcfg, folder)
    with (folder / 'observer.log').open('xb') as log:
        child = subprocess.Popen([sys.executable, '-I', '-u', str(ROOT / 'monitor.py'), str(folder / 'observer-config.json')],
                                 stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
    until = time.monotonic() + ARM_SECONDS
    while not (out / 'armed.json').is_file():
        if child.poll() is not None or time.monotonic() >= until:
            raise RuntimeError('OBSERVER_NOT_ARMED_NO_START')
        time.sleep(0.2)
    if json.loads((out / 'armed.json').read_text())['sid'] != sid or child.poll() is not None:
        raise RuntimeError('ARMED_TARGET_MISMATCH')
    with (folder / 'watchdog.log').open('xb') as log:
        dog = subprocess.Popen([sys.executable, '-I', '-u', str(ROOT / 'monitor.py'), '--watchdog', str(folder / 'observer-config.json')],
                               stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
    record('phase.json', {'phase': 'STARTING', 'case': index, 'kind': kind, 'sid': sid, 'observer_pid': child.pid, 'watchdog_pid': dog.pid})
    try:
        if not mon.mark_once(folder / 'sent-start', datetime.datetime.now(datetime.timezone.utc).isoformat()):
            raise RuntimeError('START_ALREADY_SENT')
        started = mon.api('POST', mon.SPEC[kind]['start'])
        record('start-response.json', started, folder)
        if started.get('id') != sid or started.get('status') != 'RUNNING':
            raise RuntimeError('START_NOT_CONFIRMED')
    except Exception:
        (out / 'cancel-start.flag').open('x').close()   # 감시기가 CREATED 를 보면 시작 안 됨으로 닫고, RUNNING 이면 정지한다
        raise
    record('phase.json', {'phase': 'OBSERVING', 'case': index, 'kind': kind, 'sid': sid, 'observer_pid': child.pid, 'watchdog_pid': dog.pid})
    rc = child.wait(timeout=case['observe_seconds'] + mon.START_WAIT_SECONDS + mon.CLOSING_SECONDS + mon.QUIET_SECONDS + 900)
    if rc or not (out / 'final.json').is_file():
        raise RuntimeError('CASE_UNCONFIRMED_STOP_SEQUENCE')
    final = json.loads((out / 'final.json').read_text(), parse_float=D)
    return final


def main():
    os.umask(0o077)
    cfg = json.loads((ROOT / 'run-config.json').read_text())
    validate_config(cfg, time.time())
    manifest = json.loads((ROOT / 'manifest.json').read_text())
    for name, digest in manifest.items():
        if pathlib.Path(name).name != name or hashlib.sha256((ROOT / name).read_bytes()).hexdigest() != digest:
            raise RuntimeError('SOURCE_HASH_MISMATCH')
    if not mon.mark_once(ROOT / 'run-once', str(os.getpid())):
        raise RuntimeError('ALREADY_RAN')
    mon.check_pins()
    total = handoff()
    results = []
    for index, case in enumerate(cfg['cases'], 1):
        if (ROOT / 'CANCEL').exists():
            raise RuntimeError('OPERATOR_CANCELLED')
        if any(LEDGER_DIR.glob('BLOCKED-*')):
            raise RuntimeError('ENTRY_BLOCKED')
        if time.time() >= cfg['not_after_epoch']:
            raise RuntimeError('NOT_AFTER_PASSED')
        final = run_case(index, case, cfg, manifest)
        results.append({k: final.get(k) for k in ('status', 'reason', 'kind', 'sid', 'gate', 'buy_count', 'sell_count', 'checks', 'ledger_after')})
        record('results.json', results)
        if final.get('status') != 'COMPLETE':
            raise RuntimeError('CASE_' + str(final.get('status')) + '_STOP_SEQUENCE')
    lv = json.loads(mon.sql_query(ledger.LEDGER_SQL), parse_float=D)
    s = ledger.summarize(lv['rows'])
    record('final.json', {'status': 'COMPLETE', 'handoff_total': total, 'cases': results, 'confirmed_total': s['confirmed_total'],
                          'worst_total': s['worst_total'], 'cap': ledger.CAP, 'strategy_profitability_proven': False,
                          'at': datetime.datetime.now(datetime.timezone.utc).isoformat()})


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        try:
            if LEDGER_DIR.is_dir():
                mon.record(LEDGER_DIR / ('BLOCKED-RUNNER-%d.json' % os.getpid()), {'reason': type(exc).__name__ + ':' + (str(exc) if str(exc).isupper() else 'DETAIL_WITHHELD')})
        except Exception:
            pass
        record('error.json', {'status': 'INCOMPLETE_STOPPED_SEQUENCE', 'category': type(exc).__name__,
                              'reason': str(exc) if str(exc).isupper() else 'DETAIL_WITHHELD'})
        raise SystemExit(1)
