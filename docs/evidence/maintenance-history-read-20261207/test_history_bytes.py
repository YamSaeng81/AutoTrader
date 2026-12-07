import hashlib,json,pathlib,shutil,sys,tempfile,unittest
R=pathlib.Path(__file__).resolve().parent;sys.path.insert(0,str(R))
import history_bytes as h
class HistoryBoundary(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory(prefix='history-bytes-');self.root=pathlib.Path(self.temp.name)/'raw';shutil.copytree(R/'raw',self.root)
  self.manifest=h.strict((R/'raw-manifest.json').read_bytes())
 def tearDown(self):self.temp.cleanup()
 def edit(self,name,change,refresh=False):
  p=self.root/name;value=json.loads(p.read_bytes());change(value);raw=json.dumps(value).encode();p.write_bytes(raw)
  if refresh:self.manifest[name]=hashlib.sha256(raw).hexdigest()
 def test_real_preserved_history(self):
  result=h.audit(self.root,self.manifest);self.assertFalse(result['admission_authorized']);self.assertEqual(result['files_checked'],34)
 def test_raw_reserialization_is_not_original_bytes(self):
  self.edit(h.PREVIOUS+'/handover-consumed.json',lambda v:None)
  with self.assertRaisesRegex(h.Refused,'SOURCE_HASH_CHANGED'):h.audit(self.root,self.manifest)
 def test_unknown_marker_cannot_be_accepted_by_merely_hashing(self):
  n=h.BLOCKS+'/BLOCKED-UNREVIEWED';b=b'{}';(self.root/n).write_bytes(b);self.manifest[n]=hashlib.sha256(b).hexdigest()
  with self.assertRaisesRegex(h.Refused,'MARKER_INVENTORY_CHANGED'):h.audit(self.root,self.manifest)
 def test_observer_spec_change_rejected_even_with_new_file_hash(self):
  self.edit(h.CURRENT+'/01-DYNAMIC-94/observer-config.json',lambda v:v['transition'].update(record_sha256='0'*64),True)
  with self.assertRaisesRegex(h.Refused,'OBSERVER_NOT_LINKED'):h.audit(self.root,self.manifest)
 def test_false_first_grant_rejected_even_with_new_file_hash(self):
  self.edit(h.CURRENT+'/01-DYNAMIC-94/observer-output/lease-granted.json',lambda v:v.update(first_grant=False),True)
  with self.assertRaisesRegex(h.Refused,'FIRST_GRANT_INVALID'):h.audit(self.root,self.manifest)
if __name__=='__main__':unittest.main(verbosity=2)
