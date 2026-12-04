"""이 제출의 시험·비교를 한 번에 돌려 runs/<이름>.log 와 runs/tests.json 을 쓴다. 서버·SSH·DB 호출 없음.
python -I -B -X utf8 runs/run_tests.py
(독립 체크아웃 재현 때도 같은 명령을 그 체크아웃에서 실행한다.)"""
import hashlib, json, os, pathlib, re, subprocess, sys, tempfile
ROOT = pathlib.Path(__file__).resolve().parent.parent
RUNS = ROOT / 'runs'
EVID = ROOT.parent
R8 = str((EVID / 'claude-r7-followup-20261204' / 'cause-r8').resolve())
R11 = str((ROOT / 'runner-phase' / 'monitor-bf-r11').resolve())
PLAN = [  # (기록 이름, 폴더, 시험 파일, 추가 환경, 기대)
    ('test_segments_r9-on-r9', 'cause-r9', 'test_segments_r9.py', {}, '통과'),
    ('test_segments_r9-on-r8-before', 'cause-r9', 'test_segments_r9.py', {'CAUSE_CODE_DIR': R8}, '수정 전 r8: scan_read11 모양 없음 → 오류 보존'),
    ('test_segments_r8-on-r9', 'cause-r9', 'test_segments_r8.py', {}, '통과'),
    ('test_segments_r7-on-r9', 'cause-r9', 'test_segments_r7.py', {}, '통과'),
    ('test_segments_r6-on-r9', 'cause-r9', 'test_segments_r6.py', {}, '통과'),
    ('test_segments_r5-on-r9', 'cause-r9', 'test_segments_r5.py', {}, 'r7·r8 과 같은 의도된 1건(EMA200차단 결측을 0 으로 안 봄)'),
    ('test_segments-on-r9', 'cause-r9', 'test_segments.py', {}, '통과'),
    ('test_cause-on-r9', 'cause-r9', 'test_cause.py', {}, '통과'),
    ('test_entry', 'entry-test', 'test_entry.py', {}, '통과'),
    ('test_phase_boundary-on-original', 'runner-phase', 'test_phase_boundary.py', {}, '통과(원문 동작 고정)'),
    ('test_phase_boundary-on-r11', 'runner-phase', 'test_phase_boundary.py', {'RUNNER_CODE_DIR': R11}, '통과(후보)'),
]
rows = []
for name, folder, test, env, expect in PLAN:
    p = subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8', test], cwd=ROOT / folder, env=dict(os.environ, **env), capture_output=True)
    log = p.stdout + p.stderr
    (RUNS / (name + '.log')).write_bytes(log.replace(b'\r\n', b'\n'))
    text = log.decode('utf-8', 'replace')
    ran = re.search(r'^Ran (\d+) tests?', text, re.M)
    tail = re.findall(r'^(OK.*|FAILED.*)$', text, re.M)
    rows.append({'name': name, 'rc': p.returncode, 'ran': int(ran.group(1)) if ran else None,
                 'result': tail[-1].strip() if tail else None, 'expected': expect})
    print(name, p.returncode, rows[-1]['ran'], rows[-1]['result'])
# 과거 원천 r8 대 r9 출력 비교(바이트)·12-04 r9 출력 재생성 일치
hist = []
with tempfile.TemporaryDirectory() as t:
    for f in ('sources-20261201.json', 'sources-20261202.json', 'sources-20261203.json', 'sources-20261203-r5.json'):
        outs = {}
        for tag, code in (('r8', pathlib.Path(R8)), ('r9', ROOT / 'cause-r9')):
            d = pathlib.Path(t) / tag / f
            subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8', str(code / 'cause_summary.py'), str(code / f), str(d)], check=True,
                           capture_output=True)
            outs[tag] = {x.name: hashlib.sha256(x.read_bytes()).hexdigest() for x in sorted(d.iterdir())}
        hist.append({'sources': f, 'r8': outs['r8'], 'identical': outs['r8'] == outs['r9']})
    d = pathlib.Path(t) / 'now'
    subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8', str(ROOT / 'cause-r9/cause_summary.py'), str(ROOT / 'cause-r9/sources-20261204.json'),
                    str(d)], check=True, capture_output=True)
    regen = {x.name: (x.read_bytes() == (ROOT / 'out' / x.name).read_bytes()) for x in sorted(d.iterdir())}
(RUNS / 'tests.json').write_bytes((json.dumps({'tests': rows, 'history_r8_vs_r9': hist, 'out_20261204_regenerated_identical': regen},
                                              ensure_ascii=False, indent=1) + '\n').encode('utf-8'))
print('history identical', all(h['identical'] for h in hist), 'regen', regen)
