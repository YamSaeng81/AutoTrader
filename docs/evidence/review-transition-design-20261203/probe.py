"""Offline reviewer probes. No production, network, or process control."""
import importlib.util
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / 'transition-design-20261203'
sys.path.insert(0, str(SRC))
import test_transition_model as f
import transition_model as m

def run(name, edit):
    w = f.world_now()
    edit(w)
    rec, ap = f.make(w, [f.P1], f.S2)
    ok, checks = m.judge(w, rec, ap)
    return {'case': name, 'accepted_by_model': ok,
            'failed_checks': [k for k, v in checks.items() if not v]}

def bad_approval(w):
    b = w['batches'][f.P1]
    b['handover-approval.used.json'] = m.jb({'handover_record_sha256': '0' * 64,
                                          'successor_batch': 'wrong-batch'})
    key = m.marker_name('HANDOVER-', f.P0, f.EP)
    old = json.loads(w['block_dir'][key])
    del w['block_dir']['HANDOVER-APPROVAL-' + old['approval_sha256']]
    old['approval_sha256'] = m.sha(b['handover-approval.used.json'])
    raw = m.jb(old)
    w['block_dir'][key] = raw
    w['block_dir']['HANDOVER-APPROVAL-' + old['approval_sha256']] = raw

rows = [
    run('process inspection permission failure is not proven absence',
        lambda w: w['procs'].update({w['batches'][f.P1]['observer_pid']: 'permission-denied'})),
    run('historical approval contradicts historical record and successor', bad_approval),
    run('historical consumed record has no semantic binding',
        lambda w: w['batches'][f.P1].update({'handover-consumed.json': m.jb({'markers': ['wrong']})})),
]
assert all(x['accepted_by_model'] for x in rows), rows
(HERE / 'counterexamples.json').write_text(json.dumps(rows, indent=2) + '\n', encoding='utf-8')
print(json.dumps(rows))
