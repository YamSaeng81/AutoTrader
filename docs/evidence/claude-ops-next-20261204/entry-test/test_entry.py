"""read11 실제 파일 진입점 시험 — claude-ops-next-20261204 CLAUDE_NEXT §2.

python -I -B -X utf8 test_entry.py

- 원격 CODE 문자열이 아니라 실제 파일(read11.py·read11_checked.py)을 `python -I` 로 __main__ 실행한다(guard_boot.py).
- 자식 프로세스는 감사 훅으로 SSH·하위 명령·네트워크를 막는다. 막힌 호출은 기록만 하고 진행하지 않는다.
- 결함·변조 시험은 임시 폴더에 같은 상대 배치(evidence/<폴더>/...)로 복사한 사본에서만 한다. 실제 파일은 읽기만 하고,
  시험 앞뒤 해시가 같음을 확인한다. 이 시험 프로세스 자신은 python 자식만 띄운다(SSH·git 호출 없음).
"""
import hashlib
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
EVID = HERE.parent.parent
BOOT = HERE / 'guard_boot.py'
FILES = {   # 상대 경로 → 커밋된 SHA256(review-r7 SHA256SUMS·read11_checked PINS 와 같은 값)
    'claude-r7-followup-20261204/scan-read11/read11.py': '1701068fd832aead3cf014c5d9166ef39acf5a14b41c187caeccf987bb43a599',
    'claude-r7-followup-20261204/scan-read11/scan11.py': '373fc882c8bcee504a5c8e34105b811eb9acec0d1380c41bc8db40e54b817e3e',
    'review-r7-followup-20261204/read11_checked.py': None,
    'ui-adopt-rollout-20261202/control.py': None,
}
READ11 = 'claude-r7-followup-20261204/scan-read11/read11.py'
CHECKED = 'review-r7-followup-20261204/read11_checked.py'
HEAD = 'bf2514f5a6cf79196c5ad65de667baf5ebd27497'


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def snapshot(root):
    """폴더별 파일 목록·해시(새 파일이 생겼는지 보려고)."""
    dirs = {pathlib.PurePosixPath(k).parent for k in FILES}
    return {str(d): sorted((f.name, sha(f)) for f in (root / d).iterdir() if f.is_file()) for d in dirs}


def run(root, rel, *args):
    with tempfile.TemporaryDirectory() as t:
        rec = pathlib.Path(t) / 'rec.json'
        p = subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8', str(BOOT), str(rec), str(root / rel), *args],
                           capture_output=True, timeout=60, cwd=t)
        out = json.loads(rec.read_text(encoding='utf-8')) if rec.exists() else {'outcome': 'NO_RECORD'}
    out['rc'], out['stdout'], out['stderr'] = p.returncode, p.stdout.decode('utf-8', 'replace'), p.stderr.decode('utf-8', 'replace')
    return out


class Base(unittest.TestCase):
    def setUp(self):
        self.real_before = {k: sha(EVID / k) for k in FILES}
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name) / 'evidence'
        for k in FILES:
            (self.root / k).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(EVID / k, self.root / k)
        self.before = snapshot(self.root)

    def tearDown(self):
        self.tmp.cleanup()
        self.assertEqual({k: sha(EVID / k) for k in FILES}, self.real_before, '실제 파일이 바뀌었다')

    def edit(self, rel, old, new):
        p = self.root / rel
        s = p.read_text(encoding='utf-8')
        self.assertEqual(s.count(old), 1, old)
        p.write_text(s.replace(old, new), encoding='utf-8', newline='')

    def assertNoExternal(self, r):
        self.assertEqual(r['blocked'], [], r)

    def assertNoNewFiles(self):
        self.assertEqual(snapshot(self.root), self.before)


class Pins(unittest.TestCase):
    def test_real_files_match_pins(self):
        for k, h in FILES.items():
            if h:
                self.assertEqual(sha(EVID / k), h, k)
        s = (EVID / CHECKED).read_text(encoding='utf-8')
        for k, h in FILES.items():
            if h:
                self.assertIn("'%s':'%s'" % (pathlib.PurePosixPath(k).name, h), s)


class OriginalEntry(Base):
    def test_original_read11_fails_before_ssh(self):
        r = run(self.root, READ11)
        self.assertEqual((r['outcome'], r.get('exc_type')), ('EXCEPTION', 'ModuleNotFoundError'), r)
        self.assertIn("'control'", r['exc'])
        self.assertNoExternal(r)
        self.assertIsNone(r['control_file'])
        self.assertNoNewFiles()

    def test_original_read11_real_location_fails_before_ssh(self):
        """실제 위치의 제출 원문을 그대로 실행해도 SSH 전에 같은 결함으로 멈춘다(파일 변경 없음)."""
        before = snapshot(EVID)
        r = run(EVID, READ11)
        self.assertEqual(r.get('exc_type'), 'ModuleNotFoundError', r)
        self.assertNoExternal(r)
        self.assertEqual(snapshot(EVID), before)


class CheckedEntry(Base):
    def test_check_only_no_remote(self):
        r = run(self.root, CHECKED, '--check-only')
        self.assertEqual(r['outcome'], 'RETURNED', r)
        self.assertEqual(json.loads(r['stdout']), {'import': 'OK', 'source_hashes': 'OK', 'head': HEAD, 'remote_calls': 0})
        self.assertNoExternal(r)
        self.assertEqual(pathlib.Path(r['control_file']).resolve(), (self.root / 'ui-adopt-rollout-20261202/control.py').resolve())
        self.assertEqual(pathlib.Path(r['control_root']).resolve(), (self.root / 'review-r7-followup-20261204').resolve())
        self.assertNoNewFiles()

    def test_check_only_real_location(self):
        before = snapshot(EVID)
        r = run(EVID, CHECKED, '--check-only')
        self.assertEqual(r['outcome'], 'RETURNED', r)
        self.assertEqual(json.loads(r['stdout'])['remote_calls'], 0)
        self.assertNoExternal(r)
        self.assertEqual(snapshot(EVID), before)

    def test_no_args_reaches_ssh_and_is_blocked(self):
        """인자 없으면 실제로 SSH 를 부르려 한다 — 대역이 막고, 결과·전송 파일은 쓰지 않는다."""
        r = run(self.root, CHECKED)
        self.assertEqual(r['outcome'], 'BLOCKED', r)
        self.assertEqual(len(r['blocked']), 1)
        cmd = ' '.join(r['blocked'][0]['args'])   # Windows 는 한 줄 명령 문자열
        self.assertEqual(r['blocked'][0]['event'], 'subprocess.Popen')
        self.assertTrue(cmd.startswith('C:/Windows/System32/OpenSSH/ssh.exe') and ' cat-prod ' in cmd, cmd)
        self.assertIn('python3 -c ', cmd)   # 원격 짧은 실행기(인용은 Windows 명령 줄 변환으로 바뀐다)
        self.assertIn('readonly-input-sl', cmd)
        self.assertNotIn('docker logs', cmd)   # 원격 본문은 명령 줄이 아니라 stdin 으로 간다
        self.assertNoNewFiles()

    def test_read11_changed(self):
        self.edit(READ11, "label='scan-read11'", "label='scan-read12'")
        r = run(self.root, CHECKED, '--check-only')
        self.assertEqual((r['outcome'], r['exit']), ('SYSTEM_EXIT', 'READ_SOURCE_CHANGED:read11.py'), r)
        self.assertNoExternal(r)

    def test_scan11_changed(self):
        self.edit('claude-r7-followup-20261204/scan-read11/scan11.py', "SCAN11_VERSION = 'scan11/1'", "SCAN11_VERSION = 'scan11/2'")
        r = run(self.root, CHECKED, '--check-only')
        self.assertEqual(r['exit'], 'READ_SOURCE_CHANGED:scan11.py', r)
        self.assertNoExternal(r)

    def test_head_pin_changed_even_if_hash_pins_updated(self):
        self.edit(READ11, HEAD, 'b2da889c' + HEAD[8:])
        self.edit(CHECKED, FILES[READ11], sha(self.root / READ11))
        r = run(self.root, CHECKED, '--check-only')
        self.assertEqual(r['exit'], 'HEAD_PIN_CHANGED', r)
        self.assertNoExternal(r)

    def test_wrong_arguments_rejected_before_ssh(self):
        for args in (['--check'], ['--check-only', 'x'], ['status'], ['--CHECK-ONLY']):
            r = run(self.root, CHECKED, *args)
            self.assertEqual((r['outcome'], r['exit']), ('SYSTEM_EXIT', 'UNKNOWN_ARGUMENT'), (args, r))
            self.assertNoExternal(r)
        self.assertNoNewFiles()

    def test_control_missing_fails_before_ssh(self):
        (self.root / 'ui-adopt-rollout-20261202/control.py').unlink()
        r = run(self.root, CHECKED, '--check-only')
        self.assertEqual(r.get('exc_type'), 'ModuleNotFoundError', r)
        self.assertNoExternal(r)


class Guard(unittest.TestCase):
    def test_guard_blocks_captured_reference_and_socket(self):
        """대역 자체 확인: 미리 붙잡은 subprocess.run·소켓 연결도 막힌다."""
        with tempfile.TemporaryDirectory() as t:
            p = pathlib.Path(t) / 'x.py'
            p.write_text('import subprocess\nrun = subprocess.run\nrun(["git", "rev-parse", "HEAD"])\n', encoding='utf-8')
            r = run(pathlib.Path(t), 'x.py')
            self.assertEqual(r['outcome'], 'BLOCKED', r)
            self.assertIn('git rev-parse HEAD', ' '.join(r['blocked'][0]['args']))
            p.write_text('import socket\nsocket.create_connection(("127.0.0.1", 9))\n', encoding='utf-8')
            r = run(pathlib.Path(t), 'x.py')
            self.assertEqual(r['outcome'], 'BLOCKED', r)
            self.assertTrue(r['blocked'][0]['event'].startswith('socket.'), r)
            p.write_text('import os\nos.system("echo hi")\n', encoding='utf-8')
            self.assertEqual(run(pathlib.Path(t), 'x.py')['blocked'][0]['event'], 'os.system')


if __name__ == '__main__':
    unittest.main(verbosity=2)
