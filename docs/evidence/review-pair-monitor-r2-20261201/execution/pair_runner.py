"""DYNAMIC#94 병행 가동 1회 러너 — 이력 확인 → 사전 읽기 → 감시 준비(armed)·보조감시 준비 → 시작 1회 → 종료 대조.

#203 은 시작·정지·설정 변경하지 않는다. 세션을 새로 만들지 않는다. 시작 응답이 불명이면 재요청하지 않고
cancel-start 표지로 감시기에 넘긴다(실제 RUNNING 이면 감시기가 #94 를 정지·대조, 아니면 NOT_STARTED).

사용: python3 -I pair_runner.py   (같은 폴더의 run-config.json·manifest.json. 한 폴더 1회, 전체 배치 사이 잠금 1개)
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
import pair_ledger as pl  # noqa: E402
import pair_monitor as mon  # noqa: E402

HOME = pathlib.Path.home()
PREDECESSOR = HOME / 'work-batches/live-dynamic-20261129-r2'      # 11-29 #94 무거래 종료 가동(보존, 수정 안 함)
OLD_LEDGER = HOME / 'work-batches/cost-ledger-20261129'            # 옛 OWNER/BLOCKED (읽기만)
BLOCK_DIR = HOME / 'work-batches/pair94-20261201-blocks'           # 이번 병행 가동의 차단 표지·배치 간 잠금
ALLOWED_HOLDINGS = {'APENFT', 'BTC'}                               # BTC 는 203 장부와 대조, APENFT 는 무관 기존 보유
ARM_SECONDS = 150
WATCHDOG_READY_SECONDS = 20
LIVE203_QUIESCE_WAIT = 600
PLACEHOLDER = 'FILL'
SPAWN = subprocess.Popen       # 시험에서 바꾸는 IO 지점
STATE = {'lock_owned': False}

HISTORY_SQL = r"""
SELECT json_build_object(
 'dyn94',(SELECT json_build_object('status',status,'mode',trading_mode,'started_epoch',extract(epoch from started_at),
   'stopped_epoch',extract(epoch from stopped_at),'orders',(SELECT count(*) FROM "order" WHERE session_kind='DYNAMIC' AND session_id=94),
   'open_positions',(SELECT count(*) FROM position WHERE session_kind='DYNAMIC' AND session_id=94 AND status IN ('OPEN','CLOSING')),
   'cleanup_pending',(SELECT count(*) FROM position_cleanup WHERE session_kind='DYNAMIC' AND session_id=94 AND done_at IS NULL))
   FROM dynamic_session WHERE id=94),
 'live215',(SELECT json_build_object('status',status,'mode',session_type) FROM live_trading_session WHERE id=215),
 'live203',(SELECT json_build_object('status',status,'mode',session_type) FROM live_trading_session WHERE id=203));
"""


def record(name, value, folder=None):
    mon.record((folder or ROOT) / name, value)


def validate_config(cfg, now):
    """승인값 미입력(FILL…)·범위 밖이면 원격 호출·POST 전에 거절한다."""
    if PLACEHOLDER in json.dumps(cfg):
        raise RuntimeError('CONFIG_PLACEHOLDER_UNFILLED')
    if set(cfg) != {'batch_name', 'observe_seconds', 'no_decision_grace_seconds', 'session_budget', 'live203_reserve',
                    'not_after_epoch', 'allow_emergency_escalation'}:
        raise RuntimeError('CONFIG_KEYS_REJECTED')
    lo, hi = mon.OBSERVE_BOUNDS
    if type(cfg['observe_seconds']) is not int or not lo <= cfg['observe_seconds'] <= hi:
        raise RuntimeError('OBSERVE_SECONDS_REJECTED')
    if type(cfg['no_decision_grace_seconds']) is not int or not 120 <= cfg['no_decision_grace_seconds'] <= 7200:
        raise RuntimeError('GRACE_REJECTED')
    budget, reserve = pl.dec(cfg['session_budget']), pl.dec(cfg['live203_reserve'])
    if budget < pl.next_bound(pl.FEE_RATE_MAX) or pl.PRIOR + reserve + budget > pl.CAP:
        raise RuntimeError('SESSION_BUDGET_REJECTED')
    na = cfg['not_after_epoch']
    if not isinstance(na, (int, float)) or isinstance(na, bool) or not now < na <= now + 14 * 3600:
        raise RuntimeError('NOT_AFTER_REJECTED')
    if type(cfg['allow_emergency_escalation']) is not bool:
        raise RuntimeError('ESCALATION_FLAG_REQUIRED')


def pid_alive(pid, marker):
    try:
        cmd = pathlib.Path('/proc/%d/cmdline' % int(pid)).read_bytes()
    except (FileNotFoundError, ProcessLookupError, ValueError, TypeError):
        return False
    return marker in cmd


def history(predecessor=PREDECESSOR, old_ledger=OLD_LEDGER):
    """기존 #94 의 11-29 STOPPED·무거래 종료와 옛 프로세스 종료를 확인한다. 옛 기록은 읽기만 한다."""
    def load(p):
        return json.loads(p.read_text(), parse_float=D) if p.is_file() else None
    final = load(predecessor / 'final.json')
    phase = load(predecessor / 'phase.json') or {}
    pid = (predecessor / 'pid.txt').read_text().strip() if (predecessor / 'pid.txt').is_file() else None
    alive = [n for n, p, m in (('runner', pid, b'runner.py'), ('observer', phase.get('observer_pid'), b'monitor.py'),
                               ('watchdog', phase.get('watchdog_pid'), b'monitor.py')) if p and pid_alive(p, m)]
    case = (final or {}).get('cases', [None])[0] if isinstance((final or {}).get('cases'), list) and final['cases'] else None
    owner = load(old_ledger / 'OWNER') if (old_ledger / 'OWNER').is_file() else None
    db = json.loads(mon.sql_query(HISTORY_SQL), parse_float=D)
    d94 = db.get('dyn94') or {}
    checks = {
        'predecessor_final_complete': isinstance(final, dict) and final.get('status') == 'COMPLETE',
        'predecessor_no_error': not (predecessor / 'error.json').exists(),
        'predecessor_case_94_no_trade': isinstance(case, dict) and case.get('kind') == 'DYNAMIC' and case.get('sid') == 94
                                        and case.get('status') == 'COMPLETE' and case.get('gate') == 'PASS'
                                        and case.get('buy_count') == 0 and case.get('sell_count') == 0,
        'predecessor_processes_dead': not alive and pid is not None,
        'old_owner_process_dead': owner is None or not pid_alive(owner.get('pid'), b'runner.py'),
        'old_ledger_not_blocked': not any(old_ledger.glob('BLOCKED-*')),
        'dyn94_stopped_real_empty': d94.get('status') == 'STOPPED' and d94.get('mode') == 'REAL' and d94.get('orders') == 0
                                    and d94.get('open_positions') == 0 and d94.get('cleanup_pending') == 0
                                    and d94.get('started_epoch') is not None,
        'live215_not_running': (db.get('live215') or {}).get('status') not in ('RUNNING', 'PAUSED'),
        'live203_real': (db.get('live203') or {}).get('mode') == 'REAL',
    }
    value = {'checks': checks, 'alive': alive, 'db': db, 'predecessor': str(predecessor), 'at': mon.utc(),
             'previous_interval': {'started_epoch': d94.get('started_epoch'), 'stopped_epoch': d94.get('stopped_epoch')}}
    return all(checks.values()), value


def wait_live203_quiescent(since_iso, seconds=LIVE203_QUIESCE_WAIT):
    end = mon.MONO() + seconds
    while True:
        snap = mon.read(since_iso)
        if mon.quiescent(snap):
            return True, snap
        if mon.MONO() >= end:
            return False, snap
        mon.SLEEP(10)


def preflight(baseline_started_epoch):
    since = mon.utc()
    ok203, snap = wait_live203_quiescent(since)
    chance = mon.api('GET', '/api/v1/settings/upbit/order-chance?market=KRW-BTC')
    holdings = mon.holdings_map(mon.api('GET', '/api/v1/account/summary'))
    problem, usage = pl.check_cap_view(mon.read_cap())
    market = chance['market']
    fee = pl.dec(chance['bid_fee'])
    t = snap['target']
    positive = {k for k, v in holdings.items() if k != 'KRW' and pl.dec(v['balance']) + pl.dec(v['locked']) > 0}
    checks = {
        'live203_and_dyn94_quiescent': ok203,
        'dyn94_stopped_contract': t['status'] == 'STOPPED' and t['contract_ok'] is True,
        'dyn94_same_previous_interval': t.get('started_epoch') is not None and float(t['started_epoch']) == float(baseline_started_epoch),
        'no_foreign_activity': snap['foreign_active'] == 0 and snap['foreign_open_positions'] == 0 and snap['foreign_cleanup'] == 0,
        'real_running_only_live203': all(x.get('kind') == 'LIVE' and x.get('id') == pl.LIVE_SID for x in snap['real_running']),
        'cap_view_ok': problem is None,
        'krw_unlocked': pl.dec(chance['bid_account']['locked']) == 0,
        'krw_covers_dyn94_and_live203_ledgers': pl.dec(chance['bid_account']['balance'])
                                               >= pl.dec(t['available_krw']) + pl.dec(snap['live203']['available_krw']),
        'fee_within_trial_bound': fee <= pl.FEE_RATE_MAX,
        'minimum_within_order': pl.dec(market['bid']['min_total']) <= pl.DYN_MAX_ORDER and pl.dec(market['ask']['min_total']) <= pl.DYN_MAX_ORDER,
        'market_order_types': market['state'] == 'active' and 'price' in market['bid_types'] and 'market' in market['ask_types'],
        'holdings_baseline_only': positive <= ALLOWED_HOLDINGS,
    }
    value = {'checks': checks, 'cap': usage, 'cap_problem': problem, 'fee': fee, 'holdings_currencies': sorted(holdings),
             'live203_status': snap['live203'].get('status'), 'at': mon.utc()}
    return all(checks.values()), value


def spawn(args, log_path):
    with log_path.open('xb') as log:
        return SPAWN([sys.executable, '-I', '-u'] + args, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)


def run(cfg, folder, block_dir, baseline_started_epoch):
    out = folder / 'observer-output'
    mcfg = {'kind': 'DYNAMIC', 'sid': pl.DYN_SID, 'observe_seconds': cfg['observe_seconds'], 'session_budget': cfg['session_budget'],
            'live203_reserve': cfg['live203_reserve'], 'no_decision_grace_seconds': cfg['no_decision_grace_seconds'],
            'not_after_epoch': cfg['not_after_epoch'], 'baseline_started_epoch': baseline_started_epoch,
            'output': str(out), 'block_dir': str(block_dir), 'allow_emergency_escalation': cfg['allow_emergency_escalation']}
    record('observer-config.json', mcfg, folder)
    child = spawn([str(ROOT / 'pair_monitor.py'), str(folder / 'observer-config.json')], folder / 'observer.log')
    until = mon.MONO() + ARM_SECONDS
    while not (out / 'armed.json').is_file():
        if child.poll() is not None or mon.MONO() >= until:
            raise RuntimeError('OBSERVER_NOT_ARMED_NO_START')
        mon.SLEEP(0.2)
    if json.loads((out / 'armed.json').read_text())['sid'] != pl.DYN_SID or child.poll() is not None:
        raise RuntimeError('ARMED_TARGET_MISMATCH')
    dog = spawn([str(ROOT / 'pair_monitor.py'), '--watchdog', str(folder / 'observer-config.json')],
                folder / 'watchdog.log')
    ready = pathlib.Path(str(out) + '.watchdog-ready.json')
    until = mon.MONO() + WATCHDOG_READY_SECONDS
    while not ready.is_file():
        if dog.poll() is not None or mon.MONO() >= until:
            (out / 'cancel-start.flag').open('x').close()   # 시작 안 함 — 감시기는 NOT_STARTED 로 닫는다
            raise RuntimeError('WATCHDOG_NOT_READY_NO_START')
        mon.SLEEP(0.2)
    record('phase.json', {'phase': 'STARTING', 'observer_pid': child.pid, 'watchdog_pid': dog.pid}, folder)
    try:
        if child.poll() is not None or dog.poll() is not None:
            raise RuntimeError('MONITOR_EXITED_BEFORE_START')
        if (ROOT / 'CANCEL').exists() or any(block_dir.glob('BLOCKED-*')) or time.time() >= cfg['not_after_epoch']:
            raise RuntimeError('START_WITHHELD')
        if not mon.mark_once(folder / 'sent-start', mon.utc()):
            raise RuntimeError('START_ALREADY_SENT')
        started = mon.api('POST', mon.START)
        record('start-response.json', started, folder)
        if started.get('id') != pl.DYN_SID or started.get('status') != 'RUNNING':
            raise RuntimeError('START_NOT_CONFIRMED')
    except Exception:
        try:
            (out / 'cancel-start.flag').open('x').close()
        except FileExistsError:
            pass
        raise
    record('phase.json', {'phase': 'OBSERVING', 'observer_pid': child.pid, 'watchdog_pid': dog.pid}, folder)
    rc = child.wait(timeout=cfg['observe_seconds'] + mon.START_WAIT_SECONDS + mon.CLOSING_SECONDS + mon.QUIET_SECONDS + 1200)
    if rc or not (out / 'final.json').is_file():
        raise RuntimeError('OBSERVER_UNCONFIRMED_FINAL')
    return json.loads((out / 'final.json').read_text(), parse_float=D)


def main(root=ROOT, block_dir=BLOCK_DIR):
    os.umask(0o077)
    cfg = json.loads((root / 'run-config.json').read_text())
    validate_config(cfg, time.time())
    manifest = json.loads((root / 'manifest.json').read_text())
    for name, digest in manifest.items():
        if pathlib.Path(name).name != name or hashlib.sha256((root / name).read_bytes()).hexdigest() != digest:
            raise RuntimeError('SOURCE_HASH_MISMATCH')
    if not mon.mark_once(root / 'run-once', str(os.getpid())):
        raise RuntimeError('ALREADY_RAN')
    block_dir.mkdir(mode=0o700, exist_ok=True)
    if any(block_dir.glob('BLOCKED-*')):
        raise RuntimeError('ENTRY_BLOCKED')
    if not mon.mark_once(block_dir / 'RUN-LOCK', json.dumps({'batch': str(root), 'pid': os.getpid(), 'at': mon.utc()})):
        raise RuntimeError('ANOTHER_PAIR94_BATCH_HOLDS_LOCK')
    STATE['lock_owned'] = True     # 이 뒤 실패만 차단 표지를 남긴다(중복 실행이 진행 중인 정상 배치를 막지 않게)
    mon.check_pins()
    ok, hist = history()
    record('history.json', hist, root)
    if not ok:
        raise RuntimeError('HISTORY_NOT_CLOSED')
    base = float(hist['previous_interval']['started_epoch'])
    folder = root / '01-DYNAMIC-94'
    folder.mkdir(mode=0o700)
    ok, pf = preflight(base)
    record('preflight.json', pf, folder)
    if not ok:
        raise RuntimeError('PREFLIGHT_REJECTED')
    final = run(cfg, folder, block_dir, base)
    record('final.json', {'status': final.get('status'), 'reason': final.get('reason'), 'gate': final.get('gate'),
                          'checks': final.get('checks'), 'buy_count': final.get('buy_count'), 'sell_count': final.get('sell_count'),
                          'live203_controlled': False, 'strategy_profitability_proven': False, 'at': mon.utc()}, root)
    return final


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        try:
            if STATE['lock_owned'] and BLOCK_DIR.is_dir():
                mon.record(BLOCK_DIR / ('BLOCKED-RUNNER-%d.json' % os.getpid()), {'reason': type(exc).__name__ + ':' + mon.safe_reason(exc)})
        except Exception:
            pass
        record('error.json', {'status': 'INCOMPLETE_NO_RETRY', 'category': type(exc).__name__, 'reason': mon.safe_reason(exc)})
        raise SystemExit(1)
