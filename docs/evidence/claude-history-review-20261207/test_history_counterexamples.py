"""Claude 독립 반례: 매니페스트를 함께 갱신한 자기 일관적 변조가 history_bytes.audit를 통과하는지 확인한다.
각 시험은 '통과(=반례 재현)'를 기대한다. 원본 raw·제품·감시 파일은 수정하지 않고 임시 사본만 바꾼다."""
import hashlib,json,pathlib,shutil,sys,tempfile,unittest
SRC=pathlib.Path(__file__).resolve().parent.parent/'maintenance-history-read-20261207';sys.path.insert(0,str(SRC))
import history_bytes as h
C=h.CURRENT
class Counterexamples(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory(prefix='claude-hist-');self.root=pathlib.Path(self.t.name)/'raw';shutil.copytree(SRC/'raw',self.root)
  self.m=h.strict((SRC/'raw-manifest.json').read_bytes())
 def tearDown(self):self.t.cleanup()
 def put(self,name,raw):(self.root/name).write_bytes(raw);self.m[name]=hashlib.sha256(raw).hexdigest();return self.m[name]
 def js(self,name):return json.loads((self.root/name).read_bytes())
 def test_A_forged_approval_relinked_without_fixed_pin(self):
  # 승인 원문을 바꾸고 소비 사양·감시 설정만 새 해시로 맞춘다. 표지 이름의 승인 해시(fad3...)와는 대조하지 않는다.
  a=self.js(C+'/transition-approval.used.json');a['claude_forged']=True
  sha=self.put(C+'/transition-approval.used.json',json.dumps(a).encode())
  c=self.js(C+'/transition-consumed.json');c['spec']['approval_sha256']=sha;self.put(C+'/transition-consumed.json',json.dumps(c).encode())
  o=self.js(C+'/01-DYNAMIC-94/observer-config.json');o['transition']['approval_sha256']=sha;self.put(C+'/01-DYNAMIC-94/observer-config.json',json.dumps(o).encode())
  marker=[n for n in c['markers'] if n.startswith('TRANSITION-APPROVAL-')][0]
  self.assertNotIn(sha,marker)
  self.assertEqual(h.audit(self.root,self.m)['status'],'HISTORICAL_BYTES_LINKED_NOT_ADMISSION')
 def test_B_forged_lease_identity_and_first_grant(self):
  # 현재 run-config 임대·감시 임대·최초 부여 기록을 같은 가짜 boot id로 함께 바꾼다.
  fake='00000000-0000-0000-0000-000000000000'
  cfg=self.js(C+'/run-config.json');cfg['lease']['accepted_product_boot_id']=fake;self.put(C+'/run-config.json',json.dumps(cfg).encode())
  o=self.js(C+'/01-DYNAMIC-94/observer-config.json');o['lease']=cfg['lease'];self.put(C+'/01-DYNAMIC-94/observer-config.json',json.dumps(o).encode())
  g=self.js(C+'/01-DYNAMIC-94/observer-output/lease-granted.json');g['product_boot_id']=fake;self.put(C+'/01-DYNAMIC-94/observer-output/lease-granted.json',json.dumps(g).encode())
  self.assertTrue(h.audit(self.root,self.m)['first_grant_evidence'])
 def test_C_unlinked_history_file_counted_as_checked(self):
  # 원점 배치 hold.json은 고정 참조가 아니다. 내용을 바꾸고 매니페스트만 갱신해도 files_checked=34로 보고된다.
  self.put(h.ORIGIN+'/01-DYNAMIC-94/observer-output/hold.json',b'{"claude_forged":true}')
  self.assertEqual(h.audit(self.root,self.m)['files_checked'],34)
 def test_D_extra_unrelated_file_inflates_count(self):
  self.put(C+'/claude-extra.json',b'{}')
  self.assertEqual(h.audit(self.root,self.m)['files_checked'],35)
if __name__=='__main__':unittest.main(verbosity=2)
