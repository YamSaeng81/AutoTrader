"""5ba31072 전체 SHA 추가 최소 검증 (외부 호출 없음). python -I -B -X utf8 test_5ba_sha.py"""
import importlib.util, pathlib, subprocess, sys, unittest
HERE = pathlib.Path(__file__).resolve().parent
def load(n, p):
    s = importlib.util.spec_from_file_location(n, p); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
sg = load('sg', HERE / 'segments_checked_v3.py')
NEW = '5ba31072ed7602be573338ba9ba3691fb3ca55c7'
OLD = {'bf2514f5a6cf79196c5ad65de667baf5ebd27497': 11, '709cfd4d4e0401deca62a7560057cf828eecdab3': 12,
       '14c8d600b062aac5471a4932e2b7951a9dd33894': 12}
SIMILAR = [NEW[:12], NEW[:39], NEW.upper(), NEW[:-1] + '8', ' ' + NEW, NEW + '0', '5ba31072']
class T(unittest.TestCase):
    def item(self, sha, k): return {'product_sha': sha, 'scan_parser_sha256': k['parser_sha256']}
    def test_aggregator_new_sha_selects_12(self):
        k = sg.PRODUCT_CONTRACTS[NEW]
        got, why = sg.product_contract({'product_sha': NEW}, self.item(NEW, k))
        self.assertIsNone(why); self.assertEqual(got['parser'], 'scan12/1'); self.assertEqual(len(got['fields']), 12)
    def test_aggregator_rejects_similar(self):
        k = sg.PRODUCT_CONTRACTS[NEW]
        for s in SIMILAR:
            got, why = sg.product_contract({'product_sha': s}, self.item(s, k))
            self.assertIsNone(got, s); self.assertTrue(why.startswith('PRODUCT_SHA_'), why)
    def test_aggregator_old_contracts_unchanged(self):
        self.assertEqual(len(sg.PRODUCT_CONTRACTS), 4)
        for s, n in OLD.items(): self.assertEqual(len(sg.PRODUCT_CONTRACTS[s]['fields']), n)
    def run12(self, sha):
        return subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8', str(HERE / 'read12.py'), '--product-sha', sha, '--check-only'],
                              capture_output=True, text=True, encoding='utf-8', timeout=60)
    def test_read12_new_and_similar(self):
        r = self.run12(NEW); print('[read12 new]', r.returncode, r.stdout.strip()[:300], r.stderr.strip()[-200:])
        self.assertEqual(r.returncode, 0, r.stderr)
        for s in SIMILAR:
            r = self.run12(s); self.assertNotEqual(r.returncode, 0, s); self.assertIn('PRODUCT_SHA_UNTRUSTED', r.stderr, s)
if __name__ == '__main__': unittest.main(verbosity=2)
