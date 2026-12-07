import hashlib
import importlib.util
import json
import shutil
import tempfile
import unittest
from pathlib import Path
import history_checked as h

review_path = h.SOURCE.parent / 'claude-history-review-20261207/test_history_counterexamples.py'
spec = importlib.util.spec_from_file_location('preserved_counterexamples', review_path)
review = importlib.util.module_from_spec(spec)
spec.loader.exec_module(review)


class Corrected(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.root = Path(self.t.name) / 'raw'
        shutil.copytree(h.SOURCE / 'raw', self.root)
        self.manifest = h.strict((h.SOURCE / 'raw-manifest.json').read_bytes())

    def test_preserved_snapshot_and_scoped_result(self):
        result = h.audit(self.root, self.manifest)
        self.assertEqual(result['hash_verified_files'], 34)
        self.assertEqual(len(result['partial_relation_checked_files']), 8)
        self.assertEqual(len(result['hash_only_files']), 26)
        self.assertFalse(result['admission_authorized'])
        self.assertEqual(result['full_historical_semantics'], 'NOT_CHECKED')

    def test_original_four_mutations_rejected(self):
        # Invoke the unchanged mutation bodies; rejection precedes their old
        # acceptance assertions. Original source/output remains untouched.
        previous = review.h
        review.h = h
        try:
            for name in unittest.defaultTestLoader.getTestCaseNames(review.Counterexamples):
                case = review.Counterexamples(name)
                case.setUp()
                try:
                    with self.subTest(name=name), self.assertRaisesRegex(h.Refused, 'MANIFEST_PIN_CHANGED'):
                        getattr(case, name)()
                finally:
                    case.tearDown()
        finally:
            review.h = previous

    def test_unregistered_file_rejected_without_manifest_edit(self):
        (self.root / 'unregistered.json').write_bytes(b'{}')
        with self.assertRaisesRegex(h.Refused, 'INVENTORY'):
            h.audit(self.root, self.manifest)

    def test_bytes_changed_under_original_manifest(self):
        (self.root / h.ORIGIN / '01-DYNAMIC-94/observer-output/hold.json').write_bytes(b'{}')
        with self.assertRaisesRegex(h.Refused, 'SOURCE_HASH_CHANGED'):
            h.audit(self.root, self.manifest)

    def test_marker_semantics_independent_of_manifest_pin(self):
        file = self.root / h.CURRENT / 'transition-consumed.json'
        value = json.loads(file.read_bytes())
        value['markers'][1] = 'TRANSITION-APPROVAL-' + '0' * 64
        file.write_bytes(json.dumps(value).encode())
        self.manifest[file.relative_to(self.root).as_posix()] = hashlib.sha256(file.read_bytes()).hexdigest()
        with self.assertRaisesRegex(h.Refused, 'MARKER_NAMES'):
            h.marker_links(h.old.Sources(self.root, self.manifest))


if __name__ == '__main__':
    unittest.main(verbosity=2)
