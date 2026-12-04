"""기존 monitor-r9 시험 묶음을 원문 monitor-bf 와 r11 후보에 같은 방식으로 돌린다(임시 배치: 대상 원문 + 시험 + fixtures). 외부 호출은 시험 자체 대역.
python -I -B -X utf8 runs/regress_monitor.py → runs/regress-monitor.json"""
import json, pathlib, re, shutil, subprocess, sys, tempfile
HERE = pathlib.Path(__file__).resolve().parent
EVID = HERE.parent.parent
T9 = EVID / 'transition-r9-20261203'
TARGETS = {'monitor-bf(c9cf1cfe)': EVID / 'review-transition-r9-20261204/monitor-bf', 'monitor-bf-r11(candidate)': HERE.parent / 'runner-phase/monitor-bf-r11'}
tests = sorted(p.name for p in (T9 / 'monitor-r9').glob('test_*.py'))
out = {}
for label, src in TARGETS.items():
    with tempfile.TemporaryDirectory() as t:
        mon = pathlib.Path(t) / 'monitor'
        shutil.copytree(src, mon, ignore=shutil.ignore_patterns('__pycache__'))
        for n in tests:
            shutil.copyfile(T9 / 'monitor-r9' / n, mon / n)
        for d in ('fixtures', 'templates'):
            if (T9 / d).is_dir():
                shutil.copytree(T9 / d, pathlib.Path(t) / d)
        rows = []
        for n in tests:
            p = subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8', n], cwd=mon, capture_output=True, timeout=900)
            text = (p.stdout + p.stderr).decode('utf-8', 'replace')
            ran = re.search(r'^Ran (\d+) tests?', text, re.M)
            tail = re.findall(r'^(OK.*|FAILED.*)$', text, re.M)
            rows.append({'test': n, 'rc': p.returncode, 'ran': int(ran.group(1)) if ran else None, 'result': tail[-1] if tail else text[-300:]})
            print(label, rows[-1])
        out[label] = rows
(HERE / 'regress-monitor.json').write_text(json.dumps(out, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
