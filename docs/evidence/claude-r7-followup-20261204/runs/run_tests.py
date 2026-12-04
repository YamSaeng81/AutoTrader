"""이 제출의 직접 관련 시험을 한 번에 돌려 runs/<이름>.log 와 runs/tests.json 을 쓴다. 외부 호출 없음.

python -I -B -X utf8 runs/run_tests.py
"""
import json
import os
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
RUNS = ROOT / 'runs'
R7 = str((ROOT / '..' / 'claude-cause-r7-20261204' / 'cause-r7').resolve())
R9 = str((ROOT / '..' / 'transition-recovery-r9-20261204').resolve())
PLAN = [  # (기록 이름, 폴더, 시험 파일, 추가 환경, 기대)
    ('test_segments_r8-on-r8', 'cause-r8', 'test_segments_r8.py', {}, '통과'),
    ('test_segments_r8-on-r7-before', 'cause-r8', 'test_segments_r8.py', {'CAUSE_CODE_DIR': R7}, '수정 전 r7 반례 실패 보존'),
    ('test_segments_r7-on-r8', 'cause-r8', 'test_segments_r7.py', {}, '통과(완전 원천 바이트 동일 포함)'),
    ('test_segments_r6-on-r8', 'cause-r8', 'test_segments_r6.py', {}, '통과'),
    ('test_segments_r5-on-r8', 'cause-r8', 'test_segments_r5.py', {}, 'r7 과 같은 의도된 1건(EMA200차단 결측을 0 으로 안 봄)'),
    ('test_segments-on-r8', 'cause-r8', 'test_segments.py', {}, '통과'),
    ('test_cause-on-r8', 'cause-r8', 'test_cause.py', {}, '통과'),
    ('test_classify_r10-on-r10', 'recovery-r10', 'test_classify_r10.py', {}, '통과'),
    ('test_classify_r10-on-r9-before', 'recovery-r10', 'test_classify_r10.py', {'CLASSIFY_CODE_DIR': R9}, '수정 전 r9 반례 실패 보존'),
    ('test_classify-on-r10', 'recovery-r10', 'test_classify.py', {}, '기대 변경 6건: 옛 합성 부여 파일(target x·boot boot·설정 lease 없음)이 GRANT_EVIDENCE_INVALID'),
    ('test_classify_r9sim-on-r10', 'recovery-r10', 'test_classify_r9sim.py', {}, '통과(r9 실제 시뮬레이터 파일)'),
    ('test_scan11', 'scan-read11', 'test_scan11.py', {}, '통과'),
]
rows = []
for name, folder, test, env, expect in PLAN:
    e = dict(os.environ, **env)
    p = subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8', test], cwd=ROOT / folder, env=e, capture_output=True)
    log = p.stdout + p.stderr
    (RUNS / (name + '.log')).write_bytes(log)
    text = log.decode('utf-8', 'replace')
    ran = re.search(r'^Ran (\d+) tests?', text, re.M)
    tail = re.findall(r'^(OK.*|FAILED.*)$', text, re.M)
    rows.append({'name': name, 'rc': p.returncode, 'ran': int(ran.group(1)) if ran else None, 'result': tail[-1] if tail else None,
                 'expected': expect})
    print(name, p.returncode, rows[-1]['ran'], rows[-1]['result'])
(RUNS / 'tests.json').write_bytes((json.dumps(rows, ensure_ascii=False, indent=1) + '\n').encode('utf-8'))
