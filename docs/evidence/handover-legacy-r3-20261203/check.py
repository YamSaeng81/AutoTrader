import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
ROOT = pathlib.Path(__file__).resolve().parent
SRC = ROOT / 'monitor-r8a'
for p in (ROOT.parent / 'handover-r7-20261203/monitor-r7').glob('test_*.py'):
    target = SRC / p.name
    if target.exists() and target.read_bytes() != p.read_bytes():
        raise SystemExit('REUSED_TEST_SOURCE_CHANGED')
    if not target.exists():
        shutil.copyfile(p, target)
OUT = ROOT / (sys.argv[1] if len(sys.argv) == 2 else 'pass1')
OUT.mkdir()
rows = []
for name, script, env in [
    ('legacy', ROOT / 'test_legacy.py', {}),
    ('handover', SRC / 'test_handover.py', {}),
    ('expected', SRC / 'test_expected.py', {}),
    ('record', ROOT.parent / 'execguard-final-20261203/test_error_record.py',
     {'MONITOR_SRC': str(SRC), 'RESULT_NAME': str(OUT / 'record.json')}),
]:
    p = subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8', str(script)], cwd=SRC,
                       env=dict(os.environ, **env), capture_output=True)
    (OUT / (name + '.stdout.txt')).write_bytes(p.stdout)
    (OUT / (name + '.stderr.txt')).write_bytes(p.stderr)
    count = re.search(rb'Ran (\d+) tests', p.stderr)
    rows.append({'name': name, 'exit': p.returncode, 'count': int(count[1]) if count else None})
    if p.returncode:
        break
(OUT / 'tests.json').write_text(json.dumps(rows, indent=2) + '\n')
print(json.dumps(rows))
raise SystemExit(1 if any(r['exit'] for r in rows) else 0)
