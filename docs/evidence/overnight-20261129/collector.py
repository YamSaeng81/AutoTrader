"""Finite server-side evidence collector. No HTTP writes, starts, stops or deployments."""
import datetime as dt
import hashlib
import json
import os
import pathlib
import sys
import time

UTC = dt.timezone.utc
ROOT = pathlib.Path(__file__).resolve().parent
SOURCE = pathlib.Path.home() / 'work-batches/live-dynamic-20261129-r2'
REPORT_AT = dt.datetime(2026, 11, 29, 13, 14, tzinfo=UTC).timestamp()
RESULT_DEADLINE = dt.datetime(2026, 11, 29, 16, 0, tzinfo=UTC).timestamp()
MORNING_AT = dt.datetime(2026, 11, 29, 22, 55, tzinfo=UTC).timestamp()
END_AT = dt.datetime(2026, 11, 29, 23, 0, tzinfo=UTC).timestamp()


def write(root, name, value):
    target = root / name
    if target.exists():
        raise RuntimeError('OUTPUT_EXISTS')
    tmp = root / (name + '.uncommitted')
    with tmp.open('x', encoding='utf-8') as f:
        json.dump(value, f, ensure_ascii=False, default=str)
        f.flush()
        os.fsync(f.fileno())
    tmp.rename(target)


def load(path):
    return json.loads(path.read_text(encoding='utf-8'))


def report_capture(root, source):
    out = root / 'n03-20261129-2200'
    out.mkdir()
    hashes = {}
    for name in ['20261129-2200.txt', '20261129-2200.txt.msg',
                 '20261129-2200.txt.raw', 'last_send']:
        p = source / name
        if not p.is_file() or p.is_symlink():
            raise RuntimeError('REPORT_FILE_UNAVAILABLE')
        raw = p.read_bytes()
        if not raw:
            raise RuntimeError('REPORT_FILE_EMPTY')
        with (out / name).open('xb') as f:
            f.write(raw)
        digest = hashlib.sha256(raw).hexdigest()
        if hashlib.sha256((out / name).read_bytes()).hexdigest() != digest:
            raise RuntimeError('REPORT_COPY_MISMATCH')
        hashes[name] = {'sha256': digest, 'bytes': len(raw)}
    # Archive remains at its original location; preserve its hash without exporting logs.
    p = source / '20261129-2200.txt.log.gz'
    if not p.is_file() or p.is_symlink():
        raise RuntimeError('REPORT_ARCHIVE_UNAVAILABLE')
    h = hashlib.sha256()
    with p.open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    hashes[p.name] = {'sha256': h.hexdigest(), 'bytes': p.stat().st_size, 'copied': False}
    return {'status': 'CAPTURED_NOT_ADJUDICATED', 'files': hashes,
            'at': dt.datetime.now(UTC).isoformat(), 'regenerated': False, 'resent': False}


def trial_result(source):
    # A failure marker takes precedence over a purported successful final.
    if (source / 'error.json').is_file():
        return {'status': 'TRIAL_ERROR', 'error': load(source / 'error.json')}
    if (source / 'final.json').is_file():
        final = load(source / 'final.json')
        return {'status': 'TRIAL_RECORDED', 'trial_status': final.get('status'),
                'final': final, 'results': load(source / 'results.json') if (source / 'results.json').is_file() else None}
    return None


def ledger_snapshot():
    manifest = load(SOURCE / 'manifest.json')
    for name in ['monitor.py', 'ledger.py']:
        if hashlib.sha256((SOURCE / name).read_bytes()).hexdigest() != manifest.get(name):
            raise RuntimeError('TRIAL_SOURCE_CHANGED')
    sys.path.insert(0, str(SOURCE))
    import monitor as m
    import ledger as l
    m.check_pins()
    v = json.loads(m.sql_query(l.LEDGER_SQL), parse_float=l.D)
    s = l.summarize(v['rows'])
    blocked = sorted(p.name for p in (pathlib.Path.home() / 'work-batches/cost-ledger-20261129').glob('BLOCKED-*'))
    return {'at': dt.datetime.now(UTC).isoformat(), 'db_now': v['db_now'],
            'confirmed_total': str(s['confirmed_total']), 'worst_total': str(s['worst_total']),
            'unresolved': s['unresolved'], 'foreign_buys': v['foreign_buys'],
            'real_running': v['real_running'], 'blocked': blocked,
            'within_cap': s['worst_total'] <= l.CAP,
            'note': 'snapshot only; not continuous monitoring or strategy profitability proof'}


def stage(root, name, action):
    try:
        value = action()
        write(root, name + '.json', value)
        return True
    except Exception as exc:
        write(root, name + '-error.json', {'status': 'FAILED', 'category': type(exc).__name__,
                                         'at': dt.datetime.now(UTC).isoformat()})
        return False


def main():
    os.umask(0o077)
    if not REPORT_AT - 8 * 3600 <= time.time() < END_AT:
        raise RuntimeError('OUTSIDE_FINITE_WINDOW')
    with (ROOT / 'run-once').open('x') as f:
        f.write(str(os.getpid()))
    initial_ok = stage(ROOT, 'initial-ledger', ledger_snapshot)
    done = {'report': False, 'trial': False, 'morning': False}
    okay = {'initial': initial_ok}
    while time.time() < END_AT:
        now = time.time()
        state = {'pid': os.getpid(), 'at': dt.datetime.now(UTC).isoformat(), 'done': done,
                 'read_only': True, 'restart_on_reboot': False}
        tmp = ROOT / 'state.tmp'
        tmp.write_text(json.dumps(state), encoding='utf-8')
        tmp.replace(ROOT / 'state.json')
        if not done['report'] and now >= REPORT_AT:
            okay['report'] = stage(ROOT, 'report-capture', lambda: report_capture(ROOT, pathlib.Path.home() / 'daily-check'))
            done['report'] = True
        if not done['trial']:
            try:
                value = trial_result(SOURCE)
                if value is not None:
                    write(ROOT, 'trial-result.json', value)
                    okay['trial'] = value['status'] == 'TRIAL_RECORDED' and value.get('trial_status') == 'COMPLETE'
                    stage(ROOT, 'after-trial-ledger', ledger_snapshot)
                    done['trial'] = True
                elif now >= RESULT_DEADLINE:
                    write(ROOT, 'trial-result.json', {'status': 'NO_TERMINAL_RESULT', 'at': dt.datetime.now(UTC).isoformat()})
                    done['trial'] = True
                    okay['trial'] = False
            except Exception as exc:
                write(ROOT, 'trial-result-error.json', {'status': 'FAILED', 'category': type(exc).__name__})
                done['trial'] = True
                okay['trial'] = False
        if not done['morning'] and now >= MORNING_AT:
            okay['morning'] = stage(ROOT, 'morning-ledger', ledger_snapshot)
            done['morning'] = True
        if all(done.values()):
            break
        time.sleep(15)
    write(ROOT, 'final.json', {'status': 'COLLECTION_FINISHED' if all(done.values()) and all(okay.values()) else 'COLLECTION_INCOMPLETE',
                              'done': done, 'stage_success': okay, 'at': dt.datetime.now(UTC).isoformat(),
                              'trading_actions': 0, 'report_verdict': 'REQUIRES_REVIEW'})


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        if not (ROOT / 'collector-error.json').exists():
            write(ROOT, 'collector-error.json', {'status': 'FAILED', 'category': type(exc).__name__})
        raise SystemExit(1)
