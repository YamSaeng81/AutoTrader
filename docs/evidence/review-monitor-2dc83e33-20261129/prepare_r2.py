"""Create a separate reviewed LIVE-only copy; never edit Claude's fixed submission."""
from pathlib import Path
import hashlib,json
root=Path(__file__).resolve().parent
src=root.parent/'live-dynamic-monitor-20261129'
dst=root.parent/'live-monitor-reviewed-20261129'
dst.mkdir()
names=['ledger.py','monitor.py','runner.py','safe_api.py','gate-dynamic.sql','dyn_gate_check.py','gate_check.py','recovery-gate-v4.sql','launch.py','read_status.py']
for n in names:(dst/n).write_bytes((src/n).read_bytes())
(dst/'.gitattributes').write_text('* -text\n')
def change(n,old,new):
 p=dst/n;s=p.read_text(encoding='utf-8')
 if s.count(old)!=1:raise SystemExit('REPLACEMENT_COUNT_'+n)
 p.write_text(s.replace(old,new),encoding='utf-8',newline='\n')
change('monitor.py',"def beat(out):\n    try:\n        record(out / 'heartbeat.json', {'at': time.time(), 'pid': os.getpid()})\n    except Exception:\n        pass", "def beat(out):\n    record(out / 'heartbeat.json', {'at': time.time(), 'pid': os.getpid()})")
change('monitor.py',"'gate_pass': verdict == 'PASS',", "'gate_pass': p.returncode == 0 and not p.stderr and verdict == 'PASS',")
change('monitor.py',"if (out / 'armed.json').exists() and hb.exists() and time.time() - hb.stat().st_mtime > WATCHDOG_STALE_SECONDS:","armed = out / 'armed.json'\n        last = hb if hb.exists() else armed\n        if armed.exists() and time.time() - last.stat().st_mtime > WATCHDOG_STALE_SECONDS:")
change('monitor.py',"block_entries(cfg['ledger_dir'], kind, 'WATCHDOG_HARD_LIMIT_NO_FINAL')", "try:\n        try:\n            status = read(kind)['target']['status']\n        except Exception:\n            status = 'RUNNING'\n        stop_once(kind, out, status, cfg.get('allow_emergency_escalation') is True, ' watchdog hard limit')\n    finally:\n        block_entries(cfg['ledger_dir'], kind, 'WATCHDOG_HARD_LIMIT_NO_FINAL')")
change('runner.py',"kind, sid = case['kind'], case['sid']\n    folder = ROOT", "kind, sid = case['kind'], case['sid']\n    if kind != 'LIVE':\n        raise RuntimeError('DYNAMIC_PRODUCT_BUDGET_GUARD_REQUIRED')\n    folder = ROOT")
change('runner.py',"if c.get('kind') not in mon.SPEC or c.get('sid') != mon.SPEC[c['kind']]['sid']:","if c.get('kind') != 'LIVE' or c.get('sid') != mon.SPEC['LIVE']['sid']:")
old="ok, why, total = ledger.handoff_check(load(PREDECESSOR / 'final.json'), (PREDECESSOR / 'error.json').exists(), alive, lv)"
new="""pred = load(PREDECESSOR / 'final.json')
    closure = 'COMPLETE'
    if pred is None:
        err_path = PREDECESSOR / 'error.json'
        err = load(err_path)
        cfg = load(ROOT / 'run-config.json') or {}
        approved = cfg.get('closed_predecessor_error_sha256')
        if not err_path.is_file() or approved != hashlib.sha256(err_path.read_bytes()).hexdigest():
            raise RuntimeError('PREDECESSOR_CLOSURE_NOT_APPROVED')
        if alive or err != {'category':'RuntimeError','http_status':None,'reason':'PREFLIGHT_REJECTED','status':'UNCONFIRMED_STOPPED_BATCH'}:
            raise RuntimeError('PREDECESSOR_CLOSURE_REJECTED')
        results = load(PREDECESSOR / 'results.json')
        budget = load(PREDECESSOR / 'budget.json')
        if not results or any(x.get('gate') != 'PASS' or x.get('cash_order_match') is not True for x in results):
            raise RuntimeError('PREDECESSOR_CASES_UNCONFIRMED')
        if budget.get('reserved_unresolved') != '0' or D(str(budget.get('cap'))) != ledger.CAP:
            raise RuntimeError('PREDECESSOR_BUDGET_UNCONFIRMED')
        expected = ledger.PRIOR + sum(ledger.dec(x['buy_total_cost']) for x in results)
        if D(str(budget.get('spent_confirmed'))) != expected:
            raise RuntimeError('PREDECESSOR_COST_MISMATCH')
        verified_sids = {x['sid'] for x in results}
        for folder in PREDECESSOR.glob('[0-9][0-9]-*'):
            response = load(folder / 'create-response.json')
            if (folder / 'sent-create').exists() and (not response or response.get('id') not in verified_sids):
                raise RuntimeError('PREDECESSOR_UNKNOWN_CREATION')
            if (folder / 'sent-start').exists() and (not response or response.get('id') not in verified_sids):
                raise RuntimeError('PREDECESSOR_UNKNOWN_START')
        snapshot = ledger.summarize(lv['rows'])
        ok = (lv.get('foreign_buys') == 0 and lv.get('real_running') == []
              and snapshot['unresolved'] == 0 and snapshot['confirmed_total'] == expected)
        why, total = ('CLOSED_ABORTED_NO_EXPOSURE' if ok else 'CLOSED_ABORTED_LEDGER_MISMATCH'), expected
        closure = 'CLOSED_ABORTED_NO_EXPOSURE'
    else:
        ok, why, total = ledger.handoff_check(pred, (PREDECESSOR / 'error.json').exists(), alive, lv)"""
change('runner.py',old,new)
change('runner.py',"'predecessor': str(PREDECESSOR), 'ledger_rows': len(lv['rows']),", "'predecessor': str(PREDECESSOR), 'closure': closure, 'ledger_rows': len(lv['rows']),")
# No change to original launch/name constraints. A new untouched deployment directory will be selected.
report={n:{'old':hashlib.sha256((src/n).read_bytes()).hexdigest(),'new':hashlib.sha256((dst/n).read_bytes()).hexdigest()} for n in names}
(root/'reviewed-copy-changes.json').write_text(json.dumps(report,indent=2)+'\n')
print(dst)
