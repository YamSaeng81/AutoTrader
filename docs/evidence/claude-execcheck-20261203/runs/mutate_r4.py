"""adopt-r4 변이 점검 — 새 보호를 하나씩 없앤 임시 사본에서 test_expected(필요 시 test_adopt)가 실패하는지 본다.
사용: python -I -X utf8 mutate_r4.py <adopt-r4 폴더>   (원본 폴더는 바꾸지 않는다)
"""
import pathlib
import shutil
import subprocess
import sys
import tempfile

SRC = pathlib.Path(sys.argv[1]).resolve()
MUTANTS = [
    ('M1 server_hold 무효(409/503/400 을 종전 경로로)', 'pair_monitor.py',
     "    if not isinstance(exc, safe_api.ControlRejected):\n        return None\n",
     "    return None\n", ['test_expected.py']),
    ('M2 기대값 쿼리 미부착', 'pair_monitor.py',
     "    if guard is None or expected is None:\n        return path\n",
     "    return path\n", ['test_expected.py']),
    ('M3 러너가 epoch float 에서 시각을 다시 만듦', 'cont_runner.py',
     "reg['started_at_kst'] if cfg['mode'] == 'adopt' else None)",
     "(__import__('datetime').datetime.fromtimestamp(float(reg['started_epoch']), __import__('datetime').timezone(__import__('datetime').timedelta(hours=9))).isoformat()) if cfg['mode'] == 'adopt' else None)",
     ['test_expected.py']),
    ('M4 safe_api 기대값 형식 완화(임의 쿼리 값)', 'safe_api.py',
     "(DYNAMIC_SID, EXPECTED_KEY, _KST_ENC))", "(DYNAMIC_SID, EXPECTED_KEY, r'.*'))", ['test_expected.py']),
    ('M5 모든 409 를 실행 변경으로', 'pair_monitor.py',
     "    if exc.status == 409 and exc.code == 'EXECUTION_CHANGED':", "    if exc.status == 409:", ['test_expected.py']),
    ('M6 stop 직전 DB 확인 제거', 'pair_monitor.py',
     "    check_guard(guard, 'STOP')\n    path = control_path(STOP, guard, 'STOP')",
     "    path = control_path(STOP, guard, 'STOP')", ['test_expected.py', 'test_adopt.py']),
    ('M7 원문 시각 없는 guard 가 통과', 'cont_monitor.py',
     "            return EXEC_UNCONFIRMED\n        return current_execution_problem(self.ctx)",
     "            pass\n        return current_execution_problem(self.ctx)", ['test_expected.py']),
    ('M8 503 확인 불가를 종전 경로로', 'pair_monitor.py',
     "    if exc.status == 503 and exc.code == 'EXECUTION_CHECK_UNAVAILABLE':", "    if False:", ['test_expected.py']),
    ('M9 감시기 설정의 원문 시각·epoch 일치 검사 제거', 'cont_monitor.py',
     " or float(kst_epoch_exact(iso)) != float(be):", ":", ['test_expected.py']),
    ('M10 safe_api 기대값 요청의 HTTP 오류 분류 제거', 'safe_api.py',
     "        if _POST_EXPECTED.fullmatch(path) is None:\n            raise", "        if True:\n            raise",
     ['test_expected.py']),
]

caught = 0
for name, fname, old, new, tests in MUTANTS:
    with tempfile.TemporaryDirectory() as d:
        dst = pathlib.Path(d) / 'm'
        shutil.copytree(SRC, dst, ignore=shutil.ignore_patterns('__pycache__'))
        f = dst / fname
        s = f.read_text(encoding='utf-8')
        if s.count(old) != 1:
            print('%s: SETUP_ERROR (패턴 %d개)' % (name, s.count(old)))
            continue
        f.write_text(s.replace(old, new), encoding='utf-8', newline='\n')
        rcs = []
        for t in tests:
            p = subprocess.run([sys.executable, '-I', '-X', 'utf8', str(dst / t)], capture_output=True, cwd=dst, timeout=600)
            tail = p.stderr.decode('utf-8', 'replace').strip().splitlines()[-1:]
            rcs.append('%s rc=%d %s' % (t, p.returncode, tail[0] if tail else ''))
        hit = any(' rc=0 ' not in r + ' ' for r in rcs)
        caught += hit
        print('%s: %s | %s' % (name, 'CAUGHT' if hit else 'MISSED', ' ; '.join(rcs)))
print('TOTAL %d/%d CAUGHT' % (caught, len(MUTANTS)))
