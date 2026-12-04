"""러너 phase·부모 종료 경계 시험 — claude-ops-next-20261204 CLAUDE_NEXT §3. 코드·보존 파일만 쓴다.

python -I -B -X utf8 test_phase_boundary.py                         (원문 monitor-bf, 핀 c9cf1cfe — 현재 동작 고정)
RUNNER_CODE_DIR=<monitor-bf-r11> python -I -B -X utf8 test_phase_boundary.py   (r11 후보)

- 대상 원문 폴더를 임시 폴더로 복사해 import 한다(원문 폴더는 읽기만, __pycache__ 도 안 만든다).
- cont_runner.run 을 실제 코드 그대로 돌리고 프로세스 생성(SPAWN)·SLEEP·MONO·phase 기록만 대역으로 바꾼다.
  감시기/보조 감시는 가짜 프로세스이고, 러너가 그것을 죽이거나 제어하지 않았는지 본다.
- __main__ 의 예외 처리는 원문 AST 의 `if __name__ == '__main__':` 블록을 그대로 실행한다(main 만 대역).
- 사용자 도우미(approve_and_run.py) 출력 실패는 실제 파일을 entry-test/guard_boot.py 로 python -I 실행한다(exec·SSH 차단).
- 서버·SSH·DB·임대·세션 호출 0. 실제 ADMITTING 파일·운영 명령은 다루지 않는다.
"""
import ast
import contextlib
import hashlib
import io
import json
import os
import pathlib
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
EVID = HERE.parent.parent
ORIG = EVID / 'review-transition-r9-20261204' / 'monitor-bf'
CODE_SRC = pathlib.Path(os.environ.get('RUNNER_CODE_DIR') or ORIG).resolve()
ORIG_PIN = 'c9cf1cfe7576e1418a87b04d940682c76e7ca7e9a8cbd8f9aa7edc7f0607433c'
HELPER = EVID / 'input-integrity-deploy-20261204' / 'approve_and_run.py'
BOOT = HERE.parent / 'entry-test' / 'guard_boot.py'
REAL_SUBPROCESS_RUN = subprocess.run   # 도우미 시험의 python 자식 실행에만 쓴다

_TMP = tempfile.TemporaryDirectory()
CODE = pathlib.Path(_TMP.name) / 'code'
shutil.copytree(CODE_SRC, CODE, ignore=shutil.ignore_patterns('__pycache__'))
sys.path.insert(0, str(CODE))
sys.dont_write_bytecode = True


def _forbidden(*a, **k):
    raise AssertionError('EXTERNAL_CALL_ATTEMPTED')


import cont_runner as cr  # noqa: E402
import pair_monitor as base  # noqa: E402
import lease_keeper as lk  # noqa: E402

cr.SPAWN = _forbidden   # 각 시험이 가짜로 바꾼다
socket.create_connection = _forbidden
CANDIDATE = hasattr(cr, 'record_runner_exit')
MAIN_SRC = (CODE / 'cont_runner.py').read_text(encoding='utf-8')


class Interrupt(KeyboardInterrupt):
    pass


class FakeProc:
    def __init__(self, pid, on_wait=None):
        self.pid, self.on_wait, self.signals = pid, on_wait, []

    def poll(self):
        return None   # 계속 산다(러너가 끝나도)

    def wait(self):
        if self.on_wait:
            return self.on_wait()
        return 0

    def terminate(self):
        self.signals.append('TERM')

    def kill(self):
        self.signals.append('KILL')

    send_signal = lambda self, s: self.signals.append(s)  # noqa: E731


class Harness:
    """cont_runner.run(transition) 을 대역으로 돌린다."""

    def __init__(self, t, grant='before', sleep_action=None, record_fault=None, on_wait=None):
        self.root = pathlib.Path(t) / 'pair94-cont-20261204-r1'
        self.folder = self.root / '01-DYNAMIC-94'
        self.folder.mkdir(parents=True)
        self.out = self.folder / 'observer-output'
        self.granted = self.out / lk.GRANTED_FILE
        self.grant, self.sleep_action, self.record_fault = grant, sleep_action, record_fault
        self.phases, self.procs, self.clock = [], [], [0.0]
        self.on_wait = on_wait

    def write_grant(self):
        base.record(self.granted, {'at': 1796361892.7125137, 'first_grant': True, 'product_boot_id': 'boot', 'target': 'DYNAMIC:94',
                                   'ttl_seconds': 90})

    def spawn(self, args, stdin=None, stdout=None, stderr=None, start_new_session=None):
        assert start_new_session is True
        if '--watchdog' in args:
            pathlib.Path(str(self.out) + '.watchdog-ready.json').write_text('{}')
            if self.grant == 'before':
                self.write_grant()
            p = FakeProc(4002)
        else:
            self.out.mkdir()
            (self.out / 'armed.json').write_text('{}')
            p = FakeProc(4001, self.on_wait)
        self.procs.append(p)
        return p

    def sleep(self, s):
        self.clock[0] += s
        if self.sleep_action:
            self.sleep_action(self)

    def record(self, path, value, _orig=base.record):
        if path.name == 'phase.json':
            self.phases.append(value['phase'])
            if self.record_fault and value['phase'] == 'OBSERVING':
                self.record_fault(self, path, value)
        return _orig(path, value)

    def run(self):
        cfg = {'mode': 'transition', 'interval_budget': 1, 'live203_reserve': 1, 'no_decision_grace_seconds': 1,
               'backend_started_at': 'x', 'frontend_started_at': 'x', 'backend_image': 'x', 'frontend_image': 'x',
               'allow_emergency_escalation': False, 'lease': {'accepted_product_boot_id': 'boot'}}
        saved = (cr.SPAWN, base.SLEEP, base.MONO, base.record)
        cr.SPAWN, base.SLEEP, base.MONO, base.record = self.spawn, self.sleep, lambda: self.clock[0], self.record
        try:
            return cr.run(cfg, self.folder, self.root / 'blocks', 1796182967.594155, 'x', {'spec': 'x'})
        finally:
            cr.SPAWN, base.SLEEP, base.MONO, base.record = saved

    def phase_file(self):
        return json.loads((self.folder / 'phase.json').read_text())['phase']

    def monitors_untouched(self):
        return all(p.signals == [] and p.poll() is None for p in self.procs) and not (self.out / 'cancel-start.flag').exists() \
            and not (self.out / 'hold.json').exists()


def main_block(root, exc, lock_owned=True):
    """원문 __main__ 블록을 main 대역으로 실행 → (결과, 파일 목록)."""
    tree = ast.parse(MAIN_SRC)
    node = [n for n in tree.body if isinstance(n, ast.If) and ast.unparse(n.test) == "__name__ == '__main__'"]
    assert len(node) == 1
    code = compile(ast.Module(body=node, type_ignores=[]), 'cont_runner.py#__main__', 'exec')
    blocks = root / 'blocks'
    blocks.mkdir(exist_ok=True)
    g = cr.__dict__
    saved = {k: g[k] for k in ('ROOT', 'BLOCK_DIR', 'main', 'parse_cli')}
    saved_state = dict(cr.STATE)
    saved_sig = {n: signal.getsignal(getattr(signal, n)) for n in ('SIGTERM', 'SIGHUP') if hasattr(signal, n)}

    def fake_main(**k):
        if callable(exc):
            exc()
        raise exc

    g.update(ROOT=root, BLOCK_DIR=blocks, main=fake_main, parse_cli=lambda a: (None, 'approval.json'))
    cr.STATE['lock_owned'] = lock_owned
    name = g['__name__']
    g['__name__'] = '__main__'
    try:
        exec(code, g)
        outcome = 'RETURNED'
    except SystemExit as e:
        outcome = 'SystemExit:%s' % e.code
    except BaseException as e:   # noqa: BLE001
        outcome = 'RAISED:' + type(e).__name__
    finally:
        g['__name__'] = name
        g.update(saved)
        cr.STATE.clear()
        cr.STATE.update(saved_state)
        for n, h in saved_sig.items():
            signal.signal(getattr(signal, n), h)
    files = sorted(p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file())
    return outcome, files


class Source(unittest.TestCase):
    def test_original_pin_and_no_signal_handlers(self):
        """원문은 manifest 핀 c9cf1cfe 와 같고, 러너에 신호 처리기가 없다 → SIGHUP·SIGTERM 은 기본 동작(즉시 종료, 기록 없음)."""
        self.assertEqual(hashlib.sha256((ORIG / 'policy-manifest.json').read_bytes()).hexdigest(), ORIG_PIN)
        src = (ORIG / 'cont_runner.py').read_text(encoding='utf-8')
        self.assertNotIn('import signal', src)
        self.assertNotIn('signal.signal', src)
        handlers = [ast.unparse(h.type) for n in ast.walk(ast.parse(src)) if isinstance(n, ast.Try) for h in n.handlers if h.type]
        self.assertNotIn('KeyboardInterrupt', ' '.join(handlers))
        self.assertNotIn('BaseException', ' '.join(handlers))

    def test_runner_prints_nothing_after_start_in_original(self):
        tree = ast.parse((ORIG / 'cont_runner.py').read_text(encoding='utf-8'))
        run = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'run'][0]
        self.assertEqual([n for n in ast.walk(run) if isinstance(n, ast.Call) and ast.unparse(n.func) == 'print'], [])


class Boundary(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)

    def test_normal_grant_then_observing_then_wait(self):
        """정상: 부여 파일이 이미 있으면 ADMITTING 바로 다음 OBSERVING, 그 뒤 child.wait 에서 무기한 대기."""
        def later_ctrl_c():
            raise Interrupt()
        h = Harness(self.t.name, grant='before', on_wait=later_ctrl_c)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), self.assertRaises(KeyboardInterrupt):
            h.run()
        self.assertEqual(h.phases, ['ARMING', 'WATCHDOG_STARTING', 'ADMITTING', 'OBSERVING'])
        self.assertEqual(h.phase_file(), 'OBSERVING')   # 대기 중 Ctrl+C 는 OBSERVING 을 바꾸지 않는다
        self.assertTrue(h.monitors_untouched())
        self.assertEqual(bool(buf.getvalue()), CANDIDATE)
        if CANDIDATE:
            self.assertIn('OBSERVING 기록 완료', buf.getvalue())

    def test_ctrl_c_in_wait_after_grant_leaves_admitting(self):
        """부여 파일이 대기 1초 사이에 생기고 그 SLEEP 중 Ctrl+C → ADMITTING 잔존·임시 파일 없음(운영 관측과 같은 모양)."""
        def act(h):
            if not h.granted.exists():
                h.write_grant()
            raise Interrupt()
        h = Harness(self.t.name, grant='late', sleep_action=act)
        with self.assertRaises(KeyboardInterrupt):
            h.run()
        self.assertEqual(h.phase_file(), 'ADMITTING')
        self.assertTrue(h.granted.exists())
        self.assertFalse((h.folder / 'phase.json.uncommitted').exists())
        self.assertTrue(h.monitors_untouched())   # 부모가 끝나도 감시·보조 감시는 건드리지 않는다
        outcome, files = main_block(h.root, KeyboardInterrupt())
        self.assertNotIn('error.json', files)
        self.assertFalse(any(f.startswith('blocks/BLOCKED-RUNNER') for f in files))
        if CANDIDATE:
            self.assertEqual(outcome, 'SystemExit:130')
            x = json.loads((h.root / 'runner-exit.json').read_text())
            self.assertEqual((x['category'], x['phase_file_at_exit'], x['granted_file_exists_at_exit'], x['phase_uncommitted_exists_at_exit']),
                             ('KeyboardInterrupt', 'ADMITTING', True, False))
        else:
            self.assertEqual(outcome, 'RAISED:KeyboardInterrupt')
            self.assertNotIn('runner-exit.json', files)

    def test_ctrl_c_before_grant_same_files_in_original(self):
        """부여 전 Ctrl+C 도 원문 파일 모양은 같다(ADMITTING·error 없음) — 부여 파일은 감시기가 뒤에 만들 수 있어 순서를 못 가른다."""
        def act(h):
            raise Interrupt()
        h = Harness(self.t.name, grant='never', sleep_action=act)
        with self.assertRaises(KeyboardInterrupt):
            h.run()
        self.assertEqual(h.phase_file(), 'ADMITTING')
        self.assertFalse(h.granted.exists())
        outcome, files = main_block(h.root, KeyboardInterrupt())
        self.assertNotIn('error.json', files)
        if CANDIDATE:
            self.assertFalse(json.loads((h.root / 'runner-exit.json').read_text())['granted_file_exists_at_exit'])

    def test_interrupt_inside_observing_record_leaves_uncommitted(self):
        """OBSERVING 기록 도중(임시 파일 생성 뒤) 끊기면 phase.json.uncommitted 가 남는다 — 운영(없음)과 다른 모양."""
        def fault(h, path, value):
            path.with_suffix(path.suffix + '.uncommitted').write_bytes(b'{"phase": "OBSERVING"}')
            raise Interrupt()
        h = Harness(self.t.name, grant='before', record_fault=fault)
        with self.assertRaises(KeyboardInterrupt):
            h.run()
        self.assertEqual(h.phase_file(), 'ADMITTING')
        self.assertTrue((h.folder / 'phase.json.uncommitted').exists())
        if CANDIDATE:
            main_block(h.root, KeyboardInterrupt())
            self.assertTrue(json.loads((h.root / 'runner-exit.json').read_text())['phase_uncommitted_exists_at_exit'])

    def test_phase_record_failure_writes_error_and_block_marker(self):
        """OBSERVING 기록 실패(OSError) → Exception 경로: error.json + BLOCKED-RUNNER(원문·후보 같음). 운영 관측(runner_error null)과 다르다."""
        def fault(h, path, value):
            raise OSError(28, 'No space left on device (test double)')
        h = Harness(self.t.name, grant='before', record_fault=fault)
        with self.assertRaises(OSError) as e:
            h.run()
        self.assertEqual(h.phase_file(), 'ADMITTING')
        self.assertTrue(h.monitors_untouched())   # 러너 실패도 감시기를 멈추지 않는다(차단 표지는 다음 시작만 막는다)
        outcome, files = main_block(h.root, e.exception)
        self.assertEqual(outcome, 'SystemExit:1')
        self.assertIn('error.json', files)
        self.assertEqual(json.loads((h.root / 'error.json').read_text())['category'], 'OSError')
        self.assertEqual(len([f for f in files if f.startswith('blocks/BLOCKED-RUNNER-')]), 1)
        self.assertNotIn('runner-exit.json', files)

    def test_stale_uncommitted_makes_record_fail(self):
        """이전 임시 파일이 남아 있으면 base.record 의 xb 생성이 FileExistsError → 같은 Exception 경로."""
        h = Harness(self.t.name, grant='before')
        orig_record = h.record

        def record(path, value):
            if path.name == 'phase.json' and value['phase'] == 'OBSERVING':
                path.with_suffix(path.suffix + '.uncommitted').write_bytes(b'stale')
            return orig_record(path, value)
        h.record = record
        with self.assertRaises(FileExistsError):
            h.run()
        self.assertEqual(h.phase_file(), 'ADMITTING')
        outcome, files = main_block(h.root, FileExistsError('phase.json.uncommitted'))
        self.assertEqual((outcome, 'error.json' in files), ('SystemExit:1', True))

    def test_main_without_lock_writes_error_only(self):
        _, files = main_block(pathlib.Path(self.t.name), RuntimeError('X'), lock_owned=False)
        self.assertEqual([f for f in files if f != 'blocks'], ['error.json'])

    def test_sigterm_and_sighup(self):
        """원문: 처리기 없음(기본 동작 = 기록 없이 종료, Source 시험). 후보: SIGTERM·SIGHUP 을 runner-exit 로 남긴다."""
        if not CANDIDATE:
            self.assertFalse(hasattr(cr, 'install_exit_signals'))
            return
        root = pathlib.Path(self.t.name)
        outcome, files = main_block(root, lambda: cr._raise_interrupted(signal.SIGTERM, None))
        self.assertEqual(outcome, 'SystemExit:130')
        self.assertEqual(json.loads((root / 'runner-exit.json').read_text())['category'], 'SIGTERM')
        self.assertNotIn('error.json', files)
        if hasattr(signal, 'SIGHUP'):
            (root / 'runner-exit.json').unlink()
            main_block(root, lambda: cr._raise_interrupted(signal.SIGHUP, None))
            self.assertEqual(json.loads((root / 'runner-exit.json').read_text())['category'], 'SIGHUP')

    def test_sigterm_handler_installed_by_main_block(self):
        if not CANDIDATE:
            return
        main_block(pathlib.Path(self.t.name), RuntimeError('X'), lock_owned=False)   # main_block 이 끝나면 처리기를 되돌린다
        cr.install_exit_signals()
        try:
            self.assertIs(signal.getsignal(signal.SIGTERM), cr._raise_interrupted)
        finally:
            signal.signal(signal.SIGTERM, signal.SIG_DFL)

    def test_notice_output_failure_is_not_runner_error(self):
        """후보 안내 출력 실패(터미널 종료 EIO) → notice-failed.json 만, phase OBSERVING 유지, error·차단 없음, 감시 종료까지 대기."""
        class Broken(io.StringIO):
            def write(self, s):
                raise OSError(5, 'Input/output error (test double)')

        def finish():
            (h.out / 'final.json').write_text('{"status": "COMPLETE"}')
            return 0
        h = Harness(self.t.name, grant='before', on_wait=finish)
        with contextlib.redirect_stdout(Broken()):
            final = h.run()
        self.assertEqual(final, {'status': 'COMPLETE'})
        self.assertEqual(h.phase_file(), 'OBSERVING')
        self.assertEqual((h.folder / 'notice-failed.json').exists(), CANDIDATE)
        self.assertFalse((h.root / 'error.json').exists())


class Helper(unittest.TestCase):
    """사용자 도우미: 승인 기록 → 안내 출력 → os.execv(러너). 출력 실패는 러너 시작 전이다."""

    def batch(self, t):
        root = pathlib.Path(t) / 'pair94-cont-20261204-r1'
        root.mkdir()
        shutil.copyfile(HELPER, root / 'approve_and_run.py')
        for f in ORIG.iterdir():
            if f.is_file():
                shutil.copyfile(f, root / f.name)
        rec = b'{"synthetic": "transition record for helper output test"}\n'
        (root / 'transition-record.json').write_bytes(rec)
        sha = hashlib.sha256(rec).hexdigest()
        (root / 'run-config.json').write_text(json.dumps({'mode': 'transition', 'batch_name': root.name, 'predecessor': 'pair94-cont-20261203-r1',
                                                          'transition': {'record_sha256': sha}, 'lease': {'review_pin': ORIG_PIN}}))
        return root, sha

    def go(self, root, sha, *flags):
        rec = root.parent / 'rec.json'
        p = REAL_SUBPROCESS_RUN([sys.executable, '-I', '-B', '-X', 'utf8', str(BOOT), *flags, str(rec), str(root / 'approve_and_run.py'),
                                 '--approve-and-run', sha], capture_output=True, timeout=60, cwd=str(root.parent))
        out = json.loads(rec.read_text(encoding='utf-8'))
        out['stdout'] = p.stdout.decode('utf-8', 'replace')
        return out

    def test_helper_normal_reaches_execv_only(self):
        with tempfile.TemporaryDirectory() as t:
            root, sha = self.batch(t)
            r = self.go(root, sha)
            self.assertEqual(r['outcome'], 'BLOCKED', r)
            self.assertTrue(r['blocked'][0]['event'].startswith('os.exec'), r)
            self.assertIn('cont_runner.py', ' '.join(r['blocked'][0]['args']))
            self.assertIn('--transition-approval', ' '.join(r['blocked'][0]['args']))
            self.assertIn('인계 1회 실행', r['stdout'])
            self.assertTrue((root / 'operator-approval.json').exists())
            self.assertFalse((root / '01-DYNAMIC-94').exists())   # 러너 전 — phase 없음

    def test_helper_output_failure_before_runner(self):
        """안내 출력 실패 → 승인 파일만 남고 execv 전 예외. 러너·phase·임대 없음. 다시 실행하면 ALREADY_REQUESTED."""
        with tempfile.TemporaryDirectory() as t:
            root, sha = self.batch(t)
            r = self.go(root, sha, '--broken-stdout')
            self.assertEqual((r['outcome'], r.get('exc_type')), ('EXCEPTION', 'OSError'), r)
            self.assertEqual(r['blocked'], [])
            self.assertTrue((root / 'operator-approval.json').exists())
            self.assertFalse((root / '01-DYNAMIC-94').exists())
            r2 = self.go(root, sha)
            self.assertEqual((r2['outcome'], r2['exit']), ('SYSTEM_EXIT', 'ALREADY_REQUESTED_DO_NOT_RERUN'), r2)


if __name__ == '__main__':
    print('CODE', CODE_SRC.relative_to(EVID).as_posix(), 'candidate' if CANDIDATE else 'original')
    unittest.main(verbosity=2)
