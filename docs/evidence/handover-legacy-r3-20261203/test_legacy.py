import copy
import hashlib
import json
import pathlib
import shutil
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'monitor-r8a'))
import handover as ho

EVIDENCE = ROOT.parent
PACKAGE = EVIDENCE / 'review-adopt-r3-20261202/release-package'
CAPTURE = EVIDENCE / 'ui-adopt-rollout-20261202/capture-074033822042Z/pair94-cont-20261202-r2'

class Legacy(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.pred = pathlib.Path(self.temp.name)
        manifest = json.loads((PACKAGE / 'policy-manifest.json').read_bytes())
        for name in list(manifest['sources']) + ['policy-manifest.json']:
            shutil.copyfile(PACKAGE / name, self.pred / name)
        for name in ['run-config.json', 'adopt-registration.json']:
            shutil.copyfile(CAPTURE / name, self.pred / name)
        cfg = ho.strict_json((self.pred / 'run-config.json').read_bytes())
        # The saved capture predates admission and has no observer-config. Construct only the
        # legacy fields this function uses; live read confirmed that the expected-at field is absent.
        self.oc = {'mode': 'adopt', 'lease': cfg['lease']}
        reg = ho.strict_json((self.pred / 'adopt-registration.json').read_bytes())
        self.ex = {k: reg[k] for k in ['started_at_kst', 'started_epoch']}

    def tearDown(self):
        self.temp.cleanup()

    def check(self):
        return ho.predecessor_execution_matches(self.pred, self.oc, self.ex)

    def test_original_registered_r3_accepted_without_history_edits(self):
        self.assertNotIn('adopt_expected_started_at', self.oc)
        before = {p.name: ho.sha(p.read_bytes()) for p in self.pred.iterdir()}
        self.assertTrue(self.check())
        self.assertEqual(before, {p.name: ho.sha(p.read_bytes()) for p in self.pred.iterdir()})

    def test_changed_original_source_refused(self):
        with (self.pred / 'cont_monitor.py').open('ab') as f:
            f.write(b'\n# changed\n')
        self.assertFalse(self.check())

    def test_wrong_legacy_pin_refused(self):
        self.oc['lease']['review_pin'] = '0' * 64
        self.assertFalse(self.check())

    def test_changed_registration_refused(self):
        with (self.pred / 'adopt-registration.json').open('ab') as f:
            f.write(b' ')
        self.assertFalse(self.check())

    def test_explicit_wrong_new_field_cannot_fallback(self):
        self.oc['adopt_expected_started_at'] = '2020-01-01T00:00:00+09:00'
        self.assertFalse(self.check())

    def test_different_execution_refused(self):
        self.ex['started_epoch'] = '1796182967.594156'
        self.assertFalse(self.check())

    def test_missing_registration_is_not_accepted(self):
        (self.pred / 'adopt-registration.json').unlink()
        with self.assertRaises(Exception):
            self.check()

    def test_registration_not_user_started_even_if_rebound_refused(self):
        reg = json.loads((self.pred / 'adopt-registration.json').read_bytes())
        reg['user_started'] = False
        raw = json.dumps(reg).encode()
        (self.pred / 'adopt-registration.json').write_bytes(raw)
        cfg = json.loads((self.pred / 'run-config.json').read_bytes())
        cfg['adopt']['registration_sha256'] = ho.sha(raw)
        (self.pred / 'run-config.json').write_text(json.dumps(cfg))
        self.assertFalse(self.check())

if __name__ == '__main__':
    unittest.main(verbosity=2)
