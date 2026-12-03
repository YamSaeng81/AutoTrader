"""Pinned backend-only maintenance. No trading control or lease POSTs."""
import ast
import copy
import datetime as dt
import hashlib
import json
import os
import pathlib
import re
import shutil
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent
HOME = pathlib.Path.home()
BATCHES = HOME / 'work-batches'
HELPER = BATCHES / 'ui-adopt-rollout-20261202-r1'
if hashlib.sha256((HELPER / 'ui_worker.py').read_bytes()).hexdigest() != '17c3f1d1aa1d5f820702bb7b346b8e14e5e5c90c910f4e14b582e8a1990521f4':
    raise RuntimeError('HELPER_CHANGED')
sys.path.insert(0, str(HELPER))
import ui_worker as u

APP, run, get, info = u.APP, u.run, u.get, u.info
OLD = '43e13c767ed63e83ba46cfc97c2ab344bc03fcaf'
NEW = 'b2da889cdabef3cc068e87b8db08f6eb3745f2dd'
BRANCH = 'candidate/expected-execution-stop-43e13c76'
IMAGE = 'sha256:efec83a5b9d3804a2dcb5f0afc2b5592c7da5459eac1f9de553cd041fc2a5605'
OLDPIN = 'a1d5895c8a6ab856bcafd10fbc8d8ff89ad9c89055d5b83b8483f03d16cf2522'
PIN = '2b3d34d1d8af3a40f3a538b37f85618c2b1bd953b9241bf90c07a1d10dad21a1'
SOURCE = BATCHES / 'execguard-stage-20261203-r1' / 'monitor-r7'
PRED = BATCHES / 'pair94-cont-20261202-r2'
NEXT = BATCHES / 'pair94-cont-20261203-r1'
BLOCK = BATCHES / 'pair94-continuous-blocks'
PLANNED = {'PIN_CHANGED', 'WATCHDOG_PIN_CHANGED', 'LEASE_HALTED_PRODUCT_BOOT_NOT_ACCEPTED', 'LEASE_HALTED_SUPERVISION_LEASE_BOOT_MISMATCH'}

def now():
    return dt.datetime.now(dt.timezone.utc).isoformat()

def kst():
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).isoformat(timespec='microseconds')

def sha(data):
    return hashlib.sha256(data).hexdigest()

def save(name, obj):
    path = ROOT / name
    with path.open('x') as f:
        json.dump(obj, f, default=str, sort_keys=True)
        f.flush()
        os.fsync(f.fileno())

def listing(root):
    result = {}
    for p in sorted(root.iterdir()):
        if p.is_symlink() or not p.is_file():
            raise RuntimeError('UNEXPECTED_BLOCK_ENTRY')
        result[p.name] = sha(p.read_bytes())
    return result

def handover_sql():
    tree = ast.parse((SOURCE / 'handover.py').read_bytes())
    sql = next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
               and any(isinstance(t, ast.Name) and t.id == 'HANDOVER_SQL' for t in n.targets))
    return json.loads(u.m.sql_query(sql))

def safe():
    if u.state() != u.EXPECTED:
        raise RuntimeError('TRADING_STATE_CHANGED_NO_ACTIVATION')
    cap = get('trading/trial-cost-cap')
    u.cap_check(cap)
    return cap

def pid_control(pid):
    try:
        cmd = (pathlib.Path('/proc') / str(pid) / 'cmdline').read_bytes()
    except (FileNotFoundError, ProcessLookupError):
        return False
    return any(x in cmd for x in (b'cont_monitor.py', b'cont_runner.py', b'pair_monitor.py', b'pair_runner.py'))

def old_hold():
    out = PRED / '01-DYNAMIC-94/observer-output'
    hold = json.loads((out / 'hold.json').read_bytes()) if (out / 'hold.json').is_file() else None
    if hold is None:
        return None
    if hold.get('reason') not in PLANNED or hold.get('stop_sent_by_this_monitor') is not False:
        raise RuntimeError('UNEXPECTED_OLD_HOLD_NO_ACTIVATION')
    phase = json.loads((PRED / '01-DYNAMIC-94/phase.json').read_bytes())
    pids = [int((PRED / 'pid.txt').read_text()), phase['observer_pid'], phase['watchdog_pid']]
    return hold if not any(pid_control(pid) for pid in pids) else None

def swap_env(data):
    path = APP / '.env.execguard.uncommitted'
    with path.open('xb') as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.chmod(path, 0o600)
    os.replace(path, APP / '.env')

def prepare_handover(begin, end, lease, db):
    out = PRED / '01-DYNAMIC-94/observer-output'
    ph = json.loads((PRED / '01-DYNAMIC-94/phase.json').read_bytes())
    oc = json.loads((PRED / '01-DYNAMIC-94/observer-config.json').read_bytes())
    hold = json.loads((out / 'hold.json').read_bytes())
    next_cfg = {
        'batch_name': NEXT.name, 'mode': 'handover', 'predecessor': PRED.name,
        'interval_budget': '11027.50', 'live203_reserve': '20050', 'no_decision_grace_seconds': 4200,
        'allow_emergency_escalation': True,
        'backend_image': IMAGE, 'backend_started_at': info('autotrader-backend-1')['started'],
        'frontend_image': info('autotrader-frontend-1')['image'], 'frontend_started_at': info('autotrader-frontend-1')['started'],
        'lease': {'holder': 'pair94-cont', 'review_pin': PIN, 'accepted_product_boot_id': lease['productBootId'],
                  'accepted_kernel_boot_id': pathlib.Path('/proc/sys/kernel/random/boot_id').read_text().strip()},
    }
    rec = {
        'schema': 'pair94-planned-handover/2',
        'predecessor': {'batch': PRED.name, 'runner_pid': int((PRED / 'pid.txt').read_text()),
                        'observer_pid': ph['observer_pid'], 'watchdog_pid': ph['watchdog_pid'],
                        'run_config_sha256': sha((PRED / 'run-config.json').read_bytes()),
                        'observer_config_sha256': sha((PRED / '01-DYNAMIC-94/observer-config.json').read_bytes())},
        'execution': {'session': {'kind': 'DYNAMIC', 'id': 94, 'trading_mode': 'REAL'},
                      'started_at_kst': oc['adopt_expected_started_at'], 'started_epoch': '1796182967.594155',
                      'dyn94_order_ids': db['dyn94']['order_ids']},
        'deploy': {'window': {'begin_kst': begin, 'end_kst': end}},
        'hold': {'reason': hold['reason'], 'at': hold['at'], 'hold_sha256': sha((out / 'hold.json').read_bytes()),
                 'error_sha256': sha((out / 'error.json').read_bytes()),
                 'watchdog_held_sha256': sha((out / 'watchdog-held.json').read_bytes()) if (out / 'watchdog-held.json').is_file() else None,
                 'root_error_sha256': sha((PRED / 'error.json').read_bytes()) if (PRED / 'error.json').is_file() else None},
        'block_dir': listing(BLOCK), 'successor': {'batch': NEXT.name, 'review_pin': PIN},
    }
    raw = (json.dumps(rec, sort_keys=True, indent=1) + '\n').encode()
    NEXT.mkdir(mode=0o700)
    manifest = json.loads((SOURCE / 'policy-manifest.json').read_bytes())
    for name in list(manifest['sources']) + ['policy-manifest.json']:
        with (NEXT / name).open('xb') as f:
            f.write((SOURCE / name).read_bytes())
    with (NEXT / 'handover-record.json').open('xb') as f:
        f.write(raw)
    next_cfg['handover'] = {'record_sha256': sha(raw)}
    with (NEXT / 'run-config.json').open('x') as f:
        json.dump(next_cfg, f, sort_keys=True, indent=1)
    save('handover-prepared.json', {'at': now(), 'batch': str(NEXT), 'record_sha256': sha(raw),
                                    'review_pin': PIN, 'operator_approval_created': False, 'runner_executed': False})

def main():
    os.umask(0o077)
    save('run-once.json', {'at': now(), 'pid': os.getpid()})
    if NEXT.exists():
        raise RuntimeError('SUCCESSOR_ALREADY_EXISTS')
    stage = json.loads((SOURCE.parent / 'final.json').read_bytes())
    if stage.get('image') != IMAGE or stage.get('status') != 'BACKEND_IMAGE_STAGED_NOT_ACTIVATED':
        raise RuntimeError('STAGED_IMAGE_NOT_ACCEPTED')
    manifest_raw = (SOURCE / 'policy-manifest.json').read_bytes()
    if sha(manifest_raw) != PIN:
        raise RuntimeError('MANIFEST_CHANGED')
    for name, digest in json.loads(manifest_raw)['sources'].items():
        if sha((SOURCE / name).read_bytes()) != digest:
            raise RuntimeError('SOURCE_CHANGED')
    prior = BATCHES / 'execguard-activate-20261203-r1'
    error = json.loads((prior / 'error.json').read_bytes())
    prior_before = json.loads((prior / 'before.json').read_bytes())
    prior_launch = json.loads((prior / 'launch.json').read_bytes())
    proc = pathlib.Path('/proc') / str(prior_launch['pid']) / 'cmdline'
    if proc.exists() and str(prior / 'activate_worker.py').encode() in proc.read_bytes():
        raise RuntimeError('PRIOR_ATTEMPT_STILL_RUNNING')
    if error.get('reason') != 'OLD_MONITOR_NOT_QUIESCENT_NO_RESTART' or (prior / 'restart-intent.json').exists():
        raise RuntimeError('PRIOR_ATTEMPT_NOT_PRE_RESTART_TIMEOUT')
    if sha((APP / '.env').read_bytes()) != prior_before['env_sha256']:
        raise RuntimeError('PRIOR_SETTINGS_NOT_UNCHANGED')
    if run(['git', 'rev-parse', 'HEAD']).decode().strip() != NEW or run(['git', 'status', '--porcelain', '--untracked-files=no']).strip():
        raise RuntimeError('OPERATION_SOURCE_CHANGED')
    save('resume-basis.json', {'prior_error_sha256': sha((prior / 'error.json').read_bytes()),
                              'reason': '120_SECOND_WAIT_SHORTER_THAN_300_SECOND_MONITOR_PIN_CHECK',
                              'previous_restart_started': False, 'at': now()})
    before = {'backend': info('autotrader-backend-1'), 'frontend': info('autotrader-frontend-1')}
    staged_before = json.loads((SOURCE.parent / 'before.json').read_bytes())
    if any(before[k] != staged_before[k] for k in before):
        raise RuntimeError('RUNTIME_CHANGED')
    cap = safe()
    db = handover_sql()  # actual new SQL contract, read-only PGOPTIONS through fixed helper
    if db.get('live215', {}).get('status') not in {'CREATED', 'STOPPED', 'EMERGENCY_STOPPED', 'DELETED'} or db.get('live215', {}).get('mode') != 'REAL':
        raise RuntimeError('LIVE215_NOT_HANDOVER_READY')
    env = (APP / '.env').read_bytes()
    newenv, n = re.subn(rb'(?m)^(SUPERVISION_LEASE_REVIEW_PIN=)' + OLDPIN.encode() + rb'(\r?)$',
                       lambda m: m[1] + PIN.encode() + m[2], env)
    if n != 1:
        raise RuntimeError('OLD_ENV_PIN_MISMATCH')
    cfg = json.loads(run(u.DC + ['config', '--format', 'json']))
    if cfg['services']['backend']['environment'].get('TRADING_SUPERVISIONLEASE_REVIEWPIN') != OLDPIN:
        raise RuntimeError('OLD_EFFECTIVE_PIN_MISMATCH')
    cron = run(['crontab', '-l'])
    lease0 = get('trading/supervision-lease')
    if lease0.get('productBootId') != '0e517376-ed85-48b2-a19b-733e6a6a7372':
        raise RuntimeError('OLD_BOOT_CHANGED')
    save('before.json', {'at': now(), 'containers': before, 'db': db, 'cap': cap,
                         'env_sha256': sha(env), 'cron_sha256': sha(cron), 'block_files': listing(BLOCK)})
    with (ROOT / 'private.env.backup').open('xb') as f:
        f.write(env)
    run(['git', 'fetch', '--quiet', 'origin', 'refs/heads/' + BRANCH + ':refs/remotes/origin/' + BRANCH])
    if run(['git', 'rev-parse', 'refs/remotes/origin/' + BRANCH]).decode().strip() != NEW:
        raise RuntimeError('REMOTE_SOURCE_CHANGED')
    paths = run(['git', 'diff', '--name-only', OLD, NEW]).decode().splitlines()
    if any(not p.startswith('web-api/src/') for p in paths) or len(paths) != 12:
        raise RuntimeError('UNEXPECTED_SOURCE_SCOPE')
    safe()
    begin = json.loads((prior / 'activation-intent.json').read_bytes())['begin_kst']
    save('activation-intent.json', {'at': now(), 'begin_kst': begin, 'source': NEW, 'image': IMAGE, 'pin': PIN})
    run(['git', 'switch', '--detach', NEW], True)
    # Changing the reviewed source pin first lets the old monitor leave via its planned HOLD.
    deadline = time.monotonic() + 360
    while time.monotonic() < deadline:
        if old_hold() is not None:
            break
        time.sleep(3)
    else:
        raise RuntimeError('OLD_MONITOR_NOT_QUIESCENT_NO_RESTART')
    safe()
    if (APP / '.env').read_bytes() != env or run(['crontab', '-l']) != cron:
        raise RuntimeError('SETTINGS_CHANGED_BEFORE_RESTART')
    swap_env(newenv)
    cfgnew = json.loads(run(u.DC + ['config', '--format', 'json']))
    a, b = copy.deepcopy(cfg), copy.deepcopy(cfgnew)
    for obj in (a, b):
        obj['services']['backend']['environment'].pop('TRADING_SUPERVISIONLEASE_REVIEWPIN', None)
    if a != b or cfgnew['services']['backend']['environment'].get('TRADING_SUPERVISIONLEASE_REVIEWPIN') != PIN:
        raise RuntimeError('UNRELATED_EFFECTIVE_SETTINGS_CHANGED')
    safe()
    run(['docker', 'tag', IMAGE, 'autotrader-backend:latest'])
    save('restart-intent.json', {'at': now(), 'image': IMAGE})
    run(u.DC + ['up', '-d', '--no-deps', '--no-build', '--force-recreate', 'backend'], True)
    deadline = time.monotonic() + 240
    while time.monotonic() < deadline:
        backend = info('autotrader-backend-1')
        if backend['image'] != IMAGE or backend['restarts']:
            raise RuntimeError('NEW_BACKEND_RUNTIME_INVALID')
        try:
            safe()
            lease = get('trading/supervision-lease')
            u.lease_check(lease)
            if get('trading/health/exchange').get('status') == 'UP':
                break
        except Exception:
            pass
        time.sleep(3)
    else:
        raise RuntimeError('NEW_BACKEND_ACCEPT_TIMEOUT')
    if info('autotrader-frontend-1') != before['frontend']:
        raise RuntimeError('FRONTEND_CHANGED')
    if (APP / '.env').read_bytes() != newenv or run(['crontab', '-l']) != cron or json.loads(run(u.DC + ['config', '--format', 'json'])) != cfgnew:
        raise RuntimeError('SETTINGS_CHANGED_AFTER_RESTART')
    safe()
    db = handover_sql()
    end = kst()
    if old_hold() is None:
        raise RuntimeError('PREDECESSOR_NOT_ENDED')
    prepare_handover(begin, end, lease, db)
    checks = u.authenticated_reads()
    save('final.json', {'status': 'BACKEND_DEPLOYED_HANDOVER_PREPARED_NO_LEASE_GRANTED', 'at': now(),
                        'source': NEW, 'backend': info('autotrader-backend-1'), 'frontend': info('autotrader-frontend-1'),
                        'cap': get('trading/trial-cost-cap'), 'lease': lease, 'db': u.state(), 'api_checks': checks,
                        'handover_batch': str(NEXT), 'pin': PIN, 'cron_unchanged': True, 'lease_grants': 0, 'trading_controls': 0})

if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        save('error.json', {'status': 'MAINTENANCE_STOPPED_NO_AUTOMATIC_RETRY', 'at': now(),
                            'reason': str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__,
                            'automatic_rollback': False, 'operator_review_required': True})
        raise SystemExit(1)
