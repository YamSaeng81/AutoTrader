import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from runtime_observer import ProcReader, RuntimeObserver, Refused


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        boot = self.root / 'sys/kernel/random/boot_id'
        boot.parent.mkdir(parents=True)
        boot.write_text('boot-a\n', encoding='ascii')
        self.proc = ProcReader(self.root, 'boot-a', ['cont_monitor.py', 'cont_runner.py'])

    def process(self, pid=123, cmd=b'python3\0-I\0/x/cont_monitor.py\0'):
        folder = self.root / str(pid)
        folder.mkdir()
        # Fields 3..21 followed by starttime field22.
        (folder / 'stat').write_bytes(str(pid).encode() + b' (name (spaces)) S ' + b'0 ' * 18 + b'99\n')
        (folder / 'cmdline').write_bytes(cmd)
        return folder

    def observer(self, **changes):
        facts = dict(db_read_ok=True, lease_read_ok=True, db_epoch='100', lease_observed_epoch='100')
        facts.update(changes)
        return RuntimeObserver(lambda: facts, self.proc, [123], lambda: '100', lambda: 0)

    def test_dead_and_no_controls(self):
        result = self.observer()()
        self.assertEqual(result['historical_processes'], {'123': 'dead'})
        self.assertEqual(result['control_processes'], [])

    def test_actual_control_detected(self):
        self.process()
        result = self.observer()()
        self.assertEqual(result['control_processes'], [123])
        self.assertEqual(result['historical_processes']['123'], 'alive')

    def test_reused_pid_still_alive(self):
        self.process(cmd=b'other\0')
        self.assertEqual(self.observer()()['historical_processes']['123'], 'alive')

    def test_permission_error_never_dead(self):
        with patch.object(Path, 'read_bytes', side_effect=PermissionError):
            with self.assertRaisesRegex(Refused, 'PROC_READ_UNCONFIRMED'):
                self.proc.sample([123])

    def test_partial_pid_not_dead(self):
        self.process()
        (self.root / '123/cmdline').unlink()
        with self.assertRaisesRegex(Refused, 'PARTIALLY'):
            self.proc.sample([123])

    def test_boot_changed(self):
        (self.root / 'sys/kernel/random/boot_id').write_text('other', encoding='ascii')
        with self.assertRaisesRegex(Refused, 'KERNEL_BOOT_CHANGED'):
            self.observer()()

    def test_truncated_cmdline(self):
        self.process(cmd=b'python3\0/x/cont_monitor.py')
        with self.assertRaisesRegex(Refused, 'TRUNCATED'):
            self.observer()()

    def test_process_facts_cannot_be_injected(self):
        with self.assertRaisesRegex(Refused, 'SPOOFED'):
            self.observer(process_read_ok=True)()

    def test_old_future_and_missing_time(self):
        for value in ('94', '101', None, 'NaN', True):
            with self.subTest(value=value), self.assertRaises(Refused):
                self.observer(db_epoch=value)()

    def test_read_success_not_truthy(self):
        for key in ('db_read_ok', 'lease_read_ok'):
            with self.subTest(key=key), self.assertRaises(Refused):
                self.observer(**{key: 1})()

    def test_fresh_read_every_time(self):
        seen = []
        def read():
            seen.append(1)
            return dict(db_read_ok=True, lease_read_ok=True, db_epoch=100, lease_observed_epoch=100)
        observer = RuntimeObserver(read, self.proc, [123], lambda: 100, lambda: 0)
        observer(); observer()
        self.assertEqual(len(seen), 2)

    def test_clock_rollback(self):
        observer = self.observer()
        observer.clock = iter([100, 99]).__next__
        with self.assertRaisesRegex(Refused, 'WINDOW'):
            observer()


if __name__ == '__main__':
    unittest.main()
