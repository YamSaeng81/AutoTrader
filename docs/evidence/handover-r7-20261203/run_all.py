"""r7 시험 묶음 1회(외부 호출 0). python -I -B -X utf8 run_all.py <회차>  →  <회차>/*.std*.txt, <회차>/tests.json"""
import json, os, pathlib, re, subprocess, sys
HERE = pathlib.Path(__file__).resolve().parent
R7 = HERE / 'monitor-r7'
run = HERE / sys.argv[1]
run.mkdir()
suites = ['test_handover', 'test_cont', 'test_admission', 'test_adopt', 'test_expected', 'test_existing_refuse', 'test_lease_keeper',
          'test_r1_quiescent', 'test_start_pregrant']
rows = []
for s in suites:
    p = subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8', s + '.py'], cwd=R7, capture_output=True)
    (run / (s + '.stdout.txt')).write_bytes(p.stdout); (run / (s + '.stderr.txt')).write_bytes(p.stderr)
    m = re.search(rb'Ran (\d+) tests', p.stderr)
    rows.append({'name': s, 'rc': p.returncode, 'ran': int(m.group(1)) if m else None})
# r6 기록 실패 보호 4건(총괄 시험 원문, 원천만 r7 로)
env = dict(os.environ, MONITOR_SRC=str(R7), RESULT_NAME=str(run / 'record-r7.json'))
p = subprocess.run([sys.executable, '-B', '-X', 'utf8', str(HERE.parent / 'execguard-final-20261203' / 'test_error_record.py')],
                   cwd=R7, capture_output=True, env=env)
(run / 'record-r7.stdout.txt').write_bytes(p.stdout); (run / 'record-r7.stderr.txt').write_bytes(p.stderr)
m = re.search(rb'Ran (\d+) tests', p.stderr)
rows.append({'name': 'record-r6-protection-on-r7', 'rc': p.returncode, 'ran': int(m.group(1)) if m else None})
(run / 'tests.json').write_text(json.dumps(rows, indent=1) + '\n')
print(json.dumps(rows))
sys.exit(1 if any(r['rc'] for r in rows) else 0)
