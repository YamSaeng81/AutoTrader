"""r9 직접 시험 실행기 — 외부 호출 0. python -I -B -X utf8 check.py <회차 이름>  (기존 회차 폴더를 덮어쓰지 않는다)

1) 총괄 probe.py 를 수정 전 가짜 모형(transition-design-20261203)의 임시 사본에서 그대로 실행해 3반례가 '잘못 수용'됨을 보존한다.
   원 검토 폴더에는 쓰지 않는다(probe 는 자기 폴더에 결과를 쓰므로 임시 사본에서 돌린다).
2) monitor-r9 의 새 전환 시험 + 직접 영향받는 기존 감시 시험(r8a 에서 바이트 그대로 가져온 시험 파일) + 기록 실패 시험(MONITOR_SRC=r9).
"""
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent
SRC = ROOT / 'monitor-r9'
EV = ROOT.parent
OUT = ROOT / 'runs' / sys.argv[1]
OUT.mkdir(parents=True)

with tempfile.TemporaryDirectory() as td:
    td = pathlib.Path(td)
    shutil.copytree(EV / 'transition-design-20261203', td / 'transition-design-20261203')
    (td / 'review').mkdir()
    shutil.copyfile(EV / 'review-transition-design-20261203' / 'probe.py', td / 'review' / 'probe.py')
    p = subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8', str(td / 'review' / 'probe.py')], capture_output=True)
    (OUT / 'probe-before.stdout.txt').write_bytes(p.stdout)
    (OUT / 'probe-before.stderr.txt').write_bytes(p.stderr)
    produced = (td / 'review' / 'counterexamples.json').read_bytes()
    (OUT / 'probe-before.counterexamples.json').write_bytes(produced)
    same = produced.replace(b'\r\n', b'\n') == (EV / 'review-transition-design-20261203' / 'counterexamples.json').read_bytes().replace(b'\r\n', b'\n')
rows = [{'name': 'probe-before-model', 'exit': p.returncode, 'accepted_by_model': [r['accepted_by_model'] for r in json.loads(produced)],
         'same_as_review_file': same}]
for name, script, env in [
    ('transition', SRC / 'test_transition.py', {}),
    ('handover', SRC / 'test_handover.py', {}),
    ('adopt', SRC / 'test_adopt.py', {}),
    ('cont', SRC / 'test_cont.py', {}),
    ('admission', SRC / 'test_admission.py', {}),
    ('lease_keeper', SRC / 'test_lease_keeper.py', {}),
    ('existing_refuse', SRC / 'test_existing_refuse.py', {}),
    ('start_pregrant', SRC / 'test_start_pregrant.py', {}),
    ('r1_quiescent', SRC / 'test_r1_quiescent.py', {}),
    ('expected', SRC / 'test_expected.py', {}),
    ('record', EV / 'execguard-final-20261203/test_error_record.py', {'MONITOR_SRC': str(SRC), 'RESULT_NAME': str(OUT / 'record.json')}),
]:
    p = subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8', str(script)], cwd=SRC, env=dict(os.environ, **env), capture_output=True)
    (OUT / (name + '.stdout.txt')).write_bytes(p.stdout)
    (OUT / (name + '.stderr.txt')).write_bytes(p.stderr)
    count = re.search(rb'Ran (\d+) tests', p.stderr)
    rows.append({'name': name, 'exit': p.returncode, 'count': int(count[1]) if count else None})
(OUT / 'tests.json').write_text(json.dumps(rows, indent=2) + '\n')
print(json.dumps(rows))
raise SystemExit(1 if any(r['exit'] for r in rows) else 0)
