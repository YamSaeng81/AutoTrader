"""adopt-r2 새 보호를 하나씩 제거한 임시 사본에서 test_adopt 를 돌려 실패(=탐지)를 확인한다."""
import pathlib, shutil, subprocess, sys, tempfile
sys.stdout.reconfigure(encoding='utf-8')   # -I 는 PYTHONIOENCODING 을 무시한다(Windows cp949)
SRC = pathlib.Path(sys.argv[1])
M = [
 ('M1 hold_reason_before_stop 실행 확인 제거', 'cont_monitor.py', "    e = current_execution_problem(ctx)\n    if e:\n        return e + '_BEFORE_STOP:' + reason", "    e = None\n    if e:\n        return e + '_BEFORE_STOP:' + reason"),
 ('M2 반복 사유 우선순위 제거', 'cont_monitor.py', "        exec_bad = execution_problem(ctx, snap.get('target'))\n", "        exec_bad = None\n"),
 ('M3 보조 감시 실행 확인 제거', 'cont_monitor.py', "            if e:\n                h = 'WATCHDOG_' + e\n            elif", "            if False:\n                pass\n            elif"),
 ('M4 읽기 실패를 같은 실행으로 봄', 'cont_monitor.py', "    except Exception:\n        return EXEC_UNCONFIRMED\n    return execution_problem(ctx, t)", "    except Exception:\n        return None\n    return execution_problem(ctx, t)"),
 ('M5 조상 전체 제외(r1 방식)', 'cont_runner.py', "        if int(d.name) in mine and shell_runner_wrapper(cmd):", "        if int(d.name) in mine:"),
 ('M6 래퍼 표지 검증 제거', 'cont_runner.py', "    return marks == [RUNNER_MARKER]", "    return True"),
 ('M7 권한 오류 무시', 'cont_runner.py', "        except OSError:\n            raise RuntimeError('PROC_CMDLINE_UNREADABLE')", "        except OSError:\n            continue"),
 ('M8 94 행 정확히 하나 조건 제거', 'cont_runner.py', "and len(names) == len(set(names)) and len(mine) == 1", ""),
 ('M9 무효 행 remainingMillis 0 조건 제거', 'cont_runner.py', "                 and (r['valid'] or r['remainingMillis'] == 0) for r in rows)", "                 for r in rows)"),
 ('M10 정책 값(holder·TTL·유예) 제거', 'cont_runner.py', "              and view['holder'] == LEASE_POLICY['holder'] and type(view['ttlMaxSeconds']) is int\n              and view['ttlMaxSeconds'] == lease_api.TTL_MAX and type(view['settleGraceSeconds']) is int\n              and view['settleGraceSeconds'] == LEASE_POLICY['settle_grace_seconds'])", ")"),
]
for name, f, old, new in M:
    with tempfile.TemporaryDirectory() as d:
        d = pathlib.Path(d) / 'm'
        shutil.copytree(SRC, d, ignore=shutil.ignore_patterns('__pycache__'))
        s = (d / f).read_bytes().decode('utf-8')
        assert s.count(old) == 1, name
        (d / f).write_bytes(s.replace(old, new).encode('utf-8'))
        p = subprocess.run([sys.executable, '-I', 'test_adopt.py'], cwd=d, capture_output=True, text=True, encoding='utf-8', errors='replace')
        fails = sorted({l.split(' (')[0] for l in p.stderr.splitlines() if l.endswith('... FAIL') or l.endswith('... ERROR')})
        print('%s: rc=%d %s caught_by=%s' % (name, p.returncode, 'DETECTED' if p.returncode else 'NOT_DETECTED', ','.join(fails)))
