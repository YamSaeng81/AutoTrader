import contextlib,hashlib,importlib.util,json,pathlib,tempfile,unittest
from unittest.mock import patch
spec=importlib.util.spec_from_file_location('dec_observe',pathlib.Path(__file__).with_name('observe.py'));m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

class CaptureBoundaries(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory();self.home=pathlib.Path(self.t.name);self.out=self.home/'job';self.out.mkdir();self.src=self.home/'daily-check';self.src.mkdir();self.tag='20261130-1000'
  for n in [self.tag+'.txt',self.tag+'.txt.msg',self.tag+'.txt.raw','last_send']:(self.src/n).write_bytes(('original '+n).encode())
  (self.home/'sid203-ledger').mkdir();(self.home/'sid203-ledger/20261130.txt').write_bytes(b'original ledger')
  self.stack=contextlib.ExitStack();self.stack.enter_context(patch.object(m,'ROOT',self.out));self.stack.enter_context(patch.object(pathlib.Path,'home',return_value=self.home))
 def tearDown(self):self.stack.close();self.t.cleanup()
 def test_capture_keeps_raw_and_does_not_adjudicate(self):
  before={p.name:p.read_bytes() for p in self.src.iterdir()};m.capture(self.tag,ledger=True)
  meta=json.loads((self.out/('report-'+self.tag+'.json')).read_text());self.assertEqual(meta['verdict'],'CAPTURED_NOT_ADJUDICATED');self.assertFalse(meta['regenerated']);self.assertEqual(len(meta['files']),5)
  for n,b in before.items():self.assertEqual((self.src/n).read_bytes(),b);self.assertEqual((self.out/('report-'+self.tag)/n).read_bytes(),b)
 def test_missing_file_never_produces_capture_commit(self):
  (self.src/(self.tag+'.txt.raw')).unlink()
  with self.assertRaisesRegex(RuntimeError,'REPORT_UNAVAILABLE'):m.capture(self.tag)
  self.assertFalse((self.out/('report-'+self.tag+'.json')).exists())
 def test_duplicate_commit_is_not_overwritten(self):
  m.save('one.json',{'n':1});before=(self.out/'one.json').read_bytes()
  with self.assertRaisesRegex(RuntimeError,'RECORD_ALREADY_EXISTS'):m.save('one.json',{'n':2})
  self.assertEqual((self.out/'one.json').read_bytes(),before)

if __name__=='__main__':unittest.main()
