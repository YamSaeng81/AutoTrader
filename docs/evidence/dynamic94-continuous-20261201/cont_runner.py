"""DYNAMIC#94 연속 운용 러너 후보 — 시작(start) 또는 인수(takeover) 1회. #203 은 제어하지 않는다. 세션을 만들지 않는다.

start    : 직전 배치(12-01 pair94-20261201-r1 등)가 COMPLETE·프로세스 종료·차단 없음이고 #94 가 STOPPED·미결0·보유0일 때
           감시기 armed → 보조 감시 준비 → #94 start POST 1회. 응답 불명이면 재요청하지 않고 cancel-start 표지로 넘긴다.
takeover : 직전 연속 배치의 감시기·보조 감시·러너가 모두 죽었고(서버 재부팅·프로세스 소실), final 이 없고, 정지·시작 불명
           표지가 없을 때만 새 감시기가 이미 RUNNING 인 #94 를 이어받는다. start/stop 을 보내지 않고 시작한다.
           감시기 준비가 실패하면 감시기가 #94 정지 1회(보유 청산)·차단을 남긴다 — 감시 없는 실행을 남기지 않는다.
           핀(Git·이미지·기동 시각)이 설정과 다르면 어떤 제어도 하지 않고 끝난다(검토하지 않은 코드에 요청하지 않음).

단일 실행: 배치 폴더 run-once, 배치 간 BLOCK_DIR/RUN-LOCK(자동 해제 없음). 인수는 잠금 보유자가 죽었음을 확인한 뒤
BLOCK_DIR/TAKEOVER-<직전 배치> 를 한 번만 만들고 잠금 내용을 바꾼다 — 같은 직전 배치를 두 번 인수하지 못한다.
OS 재부팅 뒤 자동 실행(서비스·cron) 등록은 하지 않는다. 인수는 사람이 핀·상태를 검토한 뒤 1회 실행한다.

사용: python3 -I cont_runner.py   (같은 폴더의 run-config.json·manifest.json)
"""
import hashlib
import json
import os
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import pair_ledger as pl  # noqa: E402
import pair_monitor as base  # noqa: E402
import cont_monitor as cm  # noqa: E402

HOME = pathlib.Path.home()
BATCHES = HOME / 'work-batches'
BLOCK_DIR = BATCHES / 'pair94-continuous-blocks'
PREV_BLOCK_DIR = BATCHES / 'pair94-20261201-blocks'      # 12-01 유한 가동의 차단·잠금(읽기만)
ARM_SECONDS = 900       # 인수 때 #203 체결 등으로 기준점이 잠시 조용하지 않을 수 있다(capture_point 3회 시도 포함)
WATCHDOG_READY_SECONDS = 20
SPAWN = subprocess.Popen
STATE = {'lock_owned': False}
NAME = re.compile(r'pair94-(20261201-r[0-9]{1,2}|cont-2026[0-9]{4}-r[0-9]{1,2})')
RUN_KEYS = {'batch_name', 'mode', 'predecessor', 'interval_budget', 'live203_reserve', 'no_decision_grace_seconds',
            'backend_started_at', 'frontend_started_at', 'allow_emergency_escalation'}

HISTORY_SQL = r"""
SELECT json_build_object(
 'dyn94',(SELECT json_build_object('status',status,'mode',trading_mode,'started_epoch',extract(epoch from started_at),
   'active',(SELECT count(*) FROM "order" WHERE session_kind='DYNAMIC' AND session_id=94 AND state IN ('PENDING','INTENT_READY','SUBMITTING','UNKNOWN','SUBMITTED','PARTIAL_FILLED')),
   'fill_pending',(SELECT count(*) FROM "order" WHERE session_kind='DYNAMIC' AND session_id=94 AND fill_accounting_pending),
   'open_positions',(SELECT count(*) FROM position WHERE session_kind='DYNAMIC' AND session_id=94 AND status IN ('OPEN','CLOSING')),
   'cleanup_pending',(SELECT count(*) FROM position_cleanup WHERE session_kind='DYNAMIC' AND session_id=94 AND done_at IS NULL))
   FROM dynamic_session WHERE id=94),
 'live215',(SELECT json_build_object('status',status,'mode',session_type) FROM live_trading_session WHERE id=215),
 'live203',(SELECT json_build_object('status',status,'mode',session_type) FROM live_trading_session WHERE id=203));
"""


def pid_alive(pid, marker):
    try:
        cmd = pathlib.Path('/proc/%d/cmdline' % int(pid)).read_bytes()
    except (FileNotFoundError, ProcessLookupError, ValueError, TypeError):
        return False
    return marker in cmd


def load_json(p):
    return json.loads(p.read_text(), parse_float=pl.D) if p.is_file() else None


def validate_run_config(cfg):
    if 'FILL' in json.dumps(cfg):
        raise RuntimeError('CONFIG_PLACEHOLDER_UNFILLED')
    if set(cfg) != RUN_KEYS or cfg['mode'] not in ('start', 'takeover'):
        raise RuntimeError('CONFIG_KEYS_REJECTED')
    if not NAME.fullmatch(str(cfg['batch_name'])) or not NAME.fullmatch(str(cfg['predecessor'])) \
            or cfg['batch_name'] == cfg['predecessor']:
        raise RuntimeError('BATCH_NAME_REJECTED')
    if cfg['mode'] == 'takeover' and not cfg['predecessor'].startswith('pair94-cont-'):
        raise RuntimeError('TAKEOVER_ONLY_FROM_CONTINUOUS_BATCH')
    cm.validate_started_at(cfg)


def procs_dead(batch):
    """배치의 러너·감시기·보조 감시가 모두 죽었는가. pid 기록이 없으면 확인 불가(False)."""
    pid = (batch / 'pid.txt').read_text().strip() if (batch / 'pid.txt').is_file() else None
    phase = load_json(batch / '01-DYNAMIC-94' / 'phase.json') or {}
    if pid is None or not phase.get('observer_pid'):
        return False, ['PID_RECORD_MISSING']
    alive = [n for n, p, m in (('runner', pid, b'_runner.py'), ('observer', phase.get('observer_pid'), b'_monitor.py'),
                               ('watchdog', phase.get('watchdog_pid'), b'_monitor.py')) if p and pid_alive(p, m)]
    return not alive, alive


def check_start_history(pred, prev_blocks):
    final = load_json(pred / 'final.json')
    dead, alive = procs_dead(pred)
    lock = load_json(prev_blocks / 'RUN-LOCK') if (prev_blocks / 'RUN-LOCK').is_file() else None
    db = json.loads(base.sql_query(HISTORY_SQL), parse_float=pl.D)
    d94 = db.get('dyn94') or {}
    checks = {
        'predecessor_final_complete_gate_pass': isinstance(final, dict) and final.get('status') == 'COMPLETE' and final.get('gate') == 'PASS',
        'predecessor_no_error': not (pred / 'error.json').exists(),
        'predecessor_processes_dead': dead,
        'predecessor_lock_holder_dead': lock is None or not pid_alive(lock.get('pid'), b'_runner.py'),
        'previous_blocks_clear': not any(prev_blocks.glob('BLOCKED-*')),
        'dyn94_stopped_real_settled': d94.get('status') == 'STOPPED' and d94.get('mode') == 'REAL' and d94.get('started_epoch') is not None
                                      and all(d94.get(k) == 0 for k in ('active', 'fill_pending', 'open_positions', 'cleanup_pending')),
        'live215_not_running': (db.get('live215') or {}).get('status') not in ('RUNNING', 'PAUSED'),
        'live203_real': (db.get('live203') or {}).get('mode') == 'REAL',
    }
    return all(checks.values()), {'checks': checks, 'alive': alive, 'db': db, 'started_epoch': d94.get('started_epoch')}


def check_takeover_history(pred):
    out = pred / '01-DYNAMIC-94' / 'observer-output'
    dead, alive = procs_dead(pred)
    checks = {
        'predecessor_was_armed': (out / 'armed.json').is_file(),
        'predecessor_no_final': not (out / 'final.json').exists() and not (pred / 'final.json').exists(),
        'predecessor_no_stop_or_unknown_start': not any((out / n).exists() for n in ('sent-stop', 'sent-emergency-stop', 'cancel-start.flag',
                                                                                    'watchdog-fired.json')),
        'predecessor_processes_dead': dead,
    }
    return all(checks.values()), {'checks': checks, 'alive': alive}


def acquire(cfg, root, block_dir):
    """배치 간 단일 잠금. start 는 새 잠금, takeover 는 죽은 보유자의 잠금을 한 번만 넘겨받는다."""
    block_dir.mkdir(mode=0o700, exist_ok=True)
    if any(block_dir.glob('BLOCKED-*')):
        raise RuntimeError('ENTRY_BLOCKED')
    holder = {'batch': str(root), 'pid': os.getpid(), 'at': base.utc(), 'mode': cfg['mode']}
    lock = block_dir / 'RUN-LOCK'
    if cfg['mode'] == 'start':
        if not base.mark_once(lock, json.dumps(holder)):
            raise RuntimeError('ANOTHER_PAIR94_BATCH_HOLDS_LOCK')
    else:
        old = load_json(lock)
        if not isinstance(old, dict) or pathlib.Path(old.get('batch', '')).name != cfg['predecessor']:
            raise RuntimeError('LOCK_NOT_HELD_BY_PREDECESSOR')
        if pid_alive(old.get('pid'), b'_runner.py'):
            raise RuntimeError('LOCK_HOLDER_ALIVE')
        if not base.mark_once(block_dir / ('TAKEOVER-' + cfg['predecessor']), json.dumps(holder)):
            raise RuntimeError('PREDECESSOR_ALREADY_TAKEN_OVER')
        base.record(lock, holder)
    STATE['lock_owned'] = True


def spawn(args, log_path):
    with log_path.open('xb') as log:
        return SPAWN([sys.executable, '-I', '-u'] + args, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)


def run(cfg, folder, block_dir, baseline_started_epoch):
    out = folder / 'observer-output'
    mcfg = {'kind': 'DYNAMIC', 'sid': pl.DYN_SID, 'mode': cfg['mode'], 'interval_budget': cfg['interval_budget'],
            'live203_reserve': cfg['live203_reserve'], 'no_decision_grace_seconds': cfg['no_decision_grace_seconds'],
            'baseline_started_epoch': baseline_started_epoch, 'backend_started_at': cfg['backend_started_at'],
            'frontend_started_at': cfg['frontend_started_at'], 'output': str(out), 'block_dir': str(block_dir),
            'allow_emergency_escalation': cfg['allow_emergency_escalation']}
    base.record(folder / 'observer-config.json', mcfg)
    child = spawn([str(ROOT / 'cont_monitor.py'), str(folder / 'observer-config.json')], folder / 'observer.log')
    base.record(folder / 'phase.json', {'phase': 'ARMING', 'observer_pid': child.pid, 'watchdog_pid': None})
    until = base.MONO() + ARM_SECONDS
    while not (out / 'armed.json').is_file():
        if child.poll() is not None or base.MONO() >= until:
            raise RuntimeError('OBSERVER_NOT_ARMED')   # takeover 면 감시기가 이미 정지·차단을 남겼다
        base.SLEEP(0.2)
    dog = spawn([str(ROOT / 'cont_monitor.py'), '--watchdog', str(folder / 'observer-config.json')], folder / 'watchdog.log')
    base.record(folder / 'phase.json', {'phase': 'WATCHDOG_STARTING', 'observer_pid': child.pid, 'watchdog_pid': dog.pid})
    ready = pathlib.Path(str(out) + '.watchdog-ready.json')
    until = base.MONO() + WATCHDOG_READY_SECONDS
    while not ready.is_file():
        if dog.poll() is not None or base.MONO() >= until:
            if cfg['mode'] == 'start':
                (out / 'cancel-start.flag').open('x').close()   # 시작 안 함 — 감시기가 NOT_STARTED 로 닫는다
                raise RuntimeError('WATCHDOG_NOT_READY_NO_START')
            raise RuntimeError('WATCHDOG_NOT_READY')        # takeover: 감시기가 WATCHDOG_LOST 로 정지·대조한다
        base.SLEEP(0.2)
    if cfg['mode'] == 'start':
        try:
            if child.poll() is not None or dog.poll() is not None:
                raise RuntimeError('MONITOR_EXITED_BEFORE_START')
            if (ROOT / 'CANCEL').exists() or any(block_dir.glob('BLOCKED-*')):
                raise RuntimeError('START_WITHHELD')
            if not base.mark_once(folder / 'sent-start', base.utc()):
                raise RuntimeError('START_ALREADY_SENT')
            started = base.api('POST', base.START)
            base.record(folder / 'start-response.json', started)
            if started.get('id') != pl.DYN_SID or started.get('status') != 'RUNNING':
                raise RuntimeError('START_NOT_CONFIRMED')
        except Exception:
            try:
                (out / 'cancel-start.flag').open('x').close()
            except FileExistsError:
                pass
            raise
    base.record(folder / 'phase.json', {'phase': 'OBSERVING', 'observer_pid': child.pid, 'watchdog_pid': dog.pid})
    rc = child.wait()       # 연속 운용 — 기한 없음. 러너가 죽어도 감시기·보조 감시는 계속된다(start_new_session).
    if rc or not (out / 'final.json').is_file():
        raise RuntimeError('OBSERVER_UNCONFIRMED_FINAL')
    return json.loads((out / 'final.json').read_text(), parse_float=pl.D)


def main(root=ROOT, block_dir=BLOCK_DIR, prev_blocks=PREV_BLOCK_DIR, batches=BATCHES):
    os.umask(0o077)
    cfg = json.loads((root / 'run-config.json').read_text())
    validate_run_config(cfg)
    if root.name != cfg['batch_name']:
        raise RuntimeError('BATCH_FOLDER_MISMATCH')
    manifest = json.loads((root / 'manifest.json').read_text())
    for name, digest in manifest.items():
        if pathlib.Path(name).name != name or hashlib.sha256((root / name).read_bytes()).hexdigest() != digest:
            raise RuntimeError('SOURCE_HASH_MISMATCH')
    if not base.mark_once(root / 'run-once', str(os.getpid())):
        raise RuntimeError('ALREADY_RAN')
    (root / 'pid.txt').write_text(str(os.getpid()) + '\n')
    if not cm.pins_ok(cfg):
        raise RuntimeError('RUNTIME_PIN_MISMATCH')     # 잠금 전 — 제어·차단 표지 없음
    pred = batches / cfg['predecessor']
    if cfg['mode'] == 'start':
        ok, hist = check_start_history(pred, prev_blocks)
    else:
        ok, hist = check_takeover_history(pred)
    base.record(root / 'history.json', hist)
    if not ok:
        raise RuntimeError('HISTORY_NOT_CLOSED' if cfg['mode'] == 'start' else 'TAKEOVER_PRECONDITION_FAILED')
    acquire(cfg, root, block_dir)       # 이 뒤 실패만 차단 표지를 남긴다
    folder = root / '01-DYNAMIC-94'
    folder.mkdir(mode=0o700)
    baseline = float(hist['started_epoch']) if cfg['mode'] == 'start' else None
    final = run(cfg, folder, block_dir, baseline)
    base.record(root / 'final.json', {'status': final.get('status'), 'reason': final.get('reason'), 'gate': final.get('gate'),
                                      'checks': final.get('checks'), 'buy_count': final.get('buy_count'),
                                      'sell_count': final.get('sell_count'), 'mode': cfg['mode'], 'live203_controlled': False,
                                      'strategy_profitability_proven': False, 'at': base.utc()})
    return final


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        try:
            if STATE['lock_owned'] and BLOCK_DIR.is_dir():
                base.record(BLOCK_DIR / ('BLOCKED-RUNNER-%d.json' % os.getpid()), {'reason': type(exc).__name__ + ':' + base.safe_reason(exc)})
        except Exception:
            pass
        base.record(ROOT / 'error.json', {'status': 'INCOMPLETE_NO_RETRY', 'category': type(exc).__name__, 'reason': base.safe_reason(exc)})
        raise SystemExit(1)
