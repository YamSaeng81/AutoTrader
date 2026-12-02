"""adopt-r3 변이 점검 — 새 보호를 하나씩 제거한 사본에서 새 경계 시험(AdoptControlGuard)과 총괄 재현이 실패하는지 본다.

사용: python -I runs/mutate_r3.py   (adopt-exec-guard-20261202 폴더에서). 사본은 임시 폴더에만 만들고 adopt-r3 는 바꾸지 않는다.
"""
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent.parent
SRC = HERE / 'adopt-r3'
MUTANTS = [
    ('M1 check_guard 무효화', 'pair_monitor.py',
     "    if guard is None:\n        return\n    try:\n        problem = guard()",
     "    if True:\n        return\n    try:\n        problem = guard()"),
    ('M2 정지 직전 확인 제거', 'pair_monitor.py',
     "    check_guard(guard, 'STOP')\n", ""),
    ('M3 비상 정지 직전 확인 제거', 'pair_monitor.py',
     "        check_guard(guard, 'EMERGENCY_STOP')", "        pass"),
    ('M4 fallback 이 ControlHold 를 삼킴', 'pair_monitor.py',
     "    except ControlHold:\n        raise\n", ""),
    ('M5 conclude 가 guard 를 넘기지 않음', 'cont_monitor.py',
     "    guard = None if reason in KEEP_STOP_REASONS else execution_guard(ctx)", "    guard = None"),
    ('M6 run_armed fallback 이 guard 를 넘기지 않음', 'cont_monitor.py',
     "exc, guard=execution_guard(ctx))", "exc, guard=None)"),
    ('M7 watchdog 이 guard 를 넘기지 않음', 'cont_monitor.py',
     "' watchdog', guard=guard)", "' watchdog', guard=None)"),
    ('M8 conclude 가 ControlHold 를 Hold 로 바꾸지 않음', 'cont_monitor.py',
     "    except base.ControlHold as ch:\n        h = control_hold_reason(ch, reason)         #",
     "    except ZeroDivisionError as ch:\n        h = control_hold_reason(ch, reason)         #"),
]


def run(folder, args, env=None):
    p = subprocess.run([sys.executable, '-I'] + args, cwd=folder, capture_output=True, text=True, encoding='utf-8',
                       errors='replace', env=env, timeout=600)
    tail = [l for l in p.stderr.splitlines() if l.startswith(('Ran ', 'OK', 'FAILED'))]
    return p.returncode, ' '.join(tail)


lines = []
for name, fname, old, new in MUTANTS:
    with tempfile.TemporaryDirectory() as tmp:
        dst = pathlib.Path(tmp) / 'adopt-r3'
        shutil.copytree(SRC, dst, ignore=shutil.ignore_patterns('__pycache__'))
        f = dst / fname
        s = f.read_bytes().decode()
        assert s.count(old) == 1, (name, old)
        f.write_bytes(s.replace(old, new).encode())
        rc_t, t = run(dst, ['test_adopt.py', 'AdoptControlGuard'])
        env = dict(os.environ, ADOPT_SRC=str(dst), OUT_NAME='mutant-tmp.json')
        rc_r, r = run(HERE / 'repro', [str(HERE / 'repro' / 'check_r3.py')], env)
        (HERE / 'repro' / 'mutant-tmp.json').unlink(missing_ok=True)
        caught = rc_t != 0
        lines.append('%s | %s | new tests rc=%d %s | reviewer repro rc=%d %s | %s'
                     % (name, fname, rc_t, t, rc_r, r, 'CAUGHT' if caught else 'NOT CAUGHT'))
        print(lines[-1], flush=True)
print('ALL CAUGHT' if all(l.endswith('| CAUGHT') for l in lines) else 'SOME NOT CAUGHT')
