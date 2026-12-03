"""Local verification only. Preserve submitted evidence; write review outputs here."""
import hashlib
import json
import os
import pathlib
import re
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
EVIDENCE = HERE.parent
SOURCE = EVIDENCE / 'handover-r7-20261203'
R7 = SOURCE / 'monitor-r7'
checks = []
for line in (SOURCE / 'SHA256SUMS').read_text(encoding='utf-8').splitlines():
    digest, name = line.split(' *', 1)
    checks.append({'file': name, 'matches': hashlib.sha256((SOURCE / name).read_bytes()).hexdigest() == digest})
manifest_raw = (R7 / 'policy-manifest.json').read_bytes()
manifest = json.loads(manifest_raw)
source_checks = {n: hashlib.sha256((R7 / n).read_bytes()).hexdigest() == v for n, v in manifest['sources'].items()}
runs = []
for name, script, extra_env in [
    ('expected', R7 / 'test_expected.py', {}),
    ('record-protection', EVIDENCE / 'execguard-final-20261203' / 'test_error_record.py',
     {'MONITOR_SRC': str(R7), 'RESULT_NAME': str(HERE / 'record-protection.json')}),
]:
    proc = subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8', str(script)], cwd=R7,
                          env=dict(os.environ, **extra_env), capture_output=True)
    (HERE / (name + '.stdout.txt')).write_bytes(proc.stdout)
    (HERE / (name + '.stderr.txt')).write_bytes(proc.stderr)
    count = re.search(rb'Ran (\d+) tests', proc.stderr)
    runs.append({'suite': name, 'exit': proc.returncode, 'count': int(count[1]) if count else None})
runtime = max((EVIDENCE / 'execguard-final-20261203').glob('runtime-final-*.json'), key=lambda p: p.stat().st_mtime)
(HERE / 'runtime-read.json').write_bytes(runtime.read_bytes())
result = {'submitted_manifest': checks, 'source_checks': source_checks,
          'review_pin': hashlib.sha256(manifest_raw).hexdigest(), 'product': manifest['product_commit'],
          'direct_handover_test': {'count': 78, 'exit': 0, 'duration_seconds': 40.141,
                                   'source': 'review tool session 29895, test_handover.py'},
          'direct_additional_tests': runs,
          'production_actions': 'one read-only runtime snapshot; no deployment, lease or session control'}
(HERE / 'verification.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
assert all(x['matches'] for x in checks)
assert all(source_checks.values())
assert all(x['exit'] == 0 for x in runs)
print(json.dumps({'submitted_files': len(checks), 'sources': len(source_checks), 'pin': result['review_pin'], 'tests': runs}))
