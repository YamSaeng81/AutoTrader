"""Read-only review of the submitted pure model. No production or remote calls."""
import copy
import hashlib
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent
SOURCE = ROOT.parent / 'handover-gap-20261203'
sys.path.insert(0, str(SOURCE))
import test_handover_model as fixtures
import handover_model as model

checksums = []
for line in (SOURCE / 'SHA256SUMS').read_text(encoding='utf-8').splitlines():
    digest, name = line.split(' *', 1)
    checksums.append({'file': name, 'matches': hashlib.sha256((SOURCE / name).read_bytes()).hexdigest() == digest})
cases = []
for name in ('unknown_live215_status', 'conflicting_started_at', 'boolean_active_count'):
    record, approval, observed = fixtures.fixture()
    if name == 'unknown_live215_status':
        observed['live215']['status'] = None
    elif name == 'conflicting_started_at':
        record['execution']['started_at_kst'] = '2020-01-01T00:00:00+09:00'
        fixtures.rebind(record, approval)
    else:
        observed['dyn94']['active'] = False
    failed = model.evaluate(record, approval, observed)
    cases.append({'case': name, 'expected': 'REJECT', 'actual': 'ACCEPT' if not failed else 'REJECT', 'failed_conditions': failed})
result = {'source_manifest': checksums, 'counterexamples': cases, 'production_calls': 0}
(ROOT / 'model-review.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
print(json.dumps(result, ensure_ascii=False, indent=2))
assert all(row['matches'] for row in checksums)
assert all(row['actual'] == 'ACCEPT' for row in cases), 'Counterexample behavior changed; review again.'
