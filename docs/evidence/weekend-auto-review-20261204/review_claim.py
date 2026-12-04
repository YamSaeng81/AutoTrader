"""Independent review of maintenance-claim-candidate-20261204/claim_once.py @25015467.
Repro tests: PASS means the counterexample is reproduced (current behaviour).
Control tests: PASS means the claimed property holds. Network is blocked.
"""
import concurrent.futures,hashlib,json,multiprocessing,os,pathlib,runpy,socket,sys,tempfile,threading,unittest
SRC=pathlib.Path(__file__).resolve().parent.parent/'maintenance-claim-candidate-20261204'/'claim_once.py'
PINNED='7645f89794d4e493541977811037c8dcca0c3642552f27e181b50657d10fd04b'
assert hashlib.sha256(SRC.read_bytes()).hexdigest()==PINNED,'claim_once.py changed'
def _blocked(*a,**k):raise RuntimeError('NETWORK_BLOCKED')
socket.socket.connect=_blocked;socket.create_connection=_blocked
m=runpy.run_path(str(SRC));Refused=m['Refused'];claim=m['claim_once']
NOW='1796611201'
def bundle(ap_changes=None,**changes):
    rec=dict(schema='maintenance-claim-record/1',predecessor='pair94-cont-20261204-r1',successor='pair94-cont-20261207-r1',
             started_epoch='1796182967.594155',prior_boot='0c8b0dc9-ef86-4748-91aa-67adf8e80a13',
             next_boot='12345678-1234-1234-1234-123456789012',review_pin='a'*64,source_sha='b'*40,
             image_sha='c'*64,previous_evidence_sha256='d'*64)
    rec.update(changes);raw=json.dumps(rec).encode()
    ap=dict(schema='maintenance-user-approval/1',record_sha256=hashlib.sha256(raw).hexdigest(),nonce='review-nonce-1',
            approved_at_epoch='1796611200',expires_at_epoch='1796611800',user_statement='synthetic review approval')
    ap.update(ap_changes or {})
    return raw,json.dumps(ap).encode()
def ok(_):return True
def clk():return NOW
def _proc(args):
    root,i,barrier=args
    r,a=bundle(successor='pair94-cont-20261207-r%d'%(i+1))
    barrier.wait()
    try:claim(root,r,a,ok,clk);return 'winner'
    except Refused as e:return str(e)

class Base(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=pathlib.Path(self.tmp.name)
    def tearDown(self):self.tmp.cleanup()
    def claims(self,root=None):return sorted((root or self.root).glob('CLAIM-*'))

class Repro(Base):
    def test_R1_batch_alias_r01_double_consumes_same_execution(self):
        # Real batch names in docs use r1..r9 without leading zero; regex r[0-9]{1,2} admits r01.
        r,a=bundle();claim(self.root,r,a,ok,clk)
        r2,a2=bundle(predecessor='pair94-cont-20261204-r01',successor='pair94-cont-20261207-r2')
        rc=claim(self.root,r2,a2,ok,clk)
        self.assertEqual(rc['status'],'CLAIM_RECORDED_NOT_A_LEASE')
        self.assertEqual(len(self.claims()),2)
    def test_R2_invalid_calendar_date_accepted(self):
        r,a=bundle(predecessor='pair94-cont-20261399-r1')
        self.assertEqual(claim(self.root,r,a,ok,clk)['status'],'CLAIM_RECORDED_NOT_A_LEASE')
    def test_R3_second_parent_is_independent_namespace(self):
        other=pathlib.Path(tempfile.mkdtemp(dir=self.root))
        r,a=bundle();claim(self.root,r,a,ok,clk)
        self.assertEqual(claim(other,r,a,ok,clk)['status'],'CLAIM_RECORDED_NOT_A_LEASE')
    def test_R4_gate_exception_after_mkdir_is_not_Refused_and_consumes(self):
        calls=[]
        def gate(_):
            calls.append(1)
            if len(calls)==2:raise ValueError('gate io error')
            return True
        r,a=bundle()
        with self.assertRaises(ValueError):claim(self.root,r,a,gate,clk)
        self.assertEqual(len(self.claims()),1)
        self.assertFalse((self.claims()[0]/'receipt.json').exists())
        with self.assertRaisesRegex(Refused,'ALREADY_CONSUMED'):claim(self.root,r,a,ok,clk)
    def test_R5_receipt_write_failure_consumes_without_receipt(self):
        g=claim.__globals__;orig=g['write_exclusive'];n=[0]
        def w(p,raw):
            n[0]+=1
            if n[0]==3:raise OSError('synthetic receipt failure')
            return orig(p,raw)
        g['write_exclusive']=w
        try:
            r,a=bundle()
            with self.assertRaises(OSError):claim(self.root,r,a,ok,clk)
        finally:g['write_exclusive']=orig
        d=self.claims()[0]
        self.assertTrue((d/'record.json').exists() and (d/'approval.json').exists())
        self.assertFalse((d/'receipt.json').exists())
        with self.assertRaisesRegex(Refused,'ALREADY_CONSUMED'):claim(self.root,r,a,ok,clk)
    def test_R6_started_epoch_after_approval_not_checked(self):
        # Predecessor "started" after the approval/claim time is still accepted by the primitive.
        r,a=bundle(started_epoch='1796611900')
        self.assertEqual(claim(self.root,r,a,ok,clk)['status'],'CLAIM_RECORDED_NOT_A_LEASE')

class Control(Base):
    def test_C1_integer_and_zero_fraction_same_identity(self):
        r,a=bundle(started_epoch='1796182967');claim(self.root,r,a,ok,clk)
        for txt,succ in (('1796182967.0','r2'),('1796182967.000000','r3')):
            r,a=bundle(started_epoch=txt,successor='pair94-cont-20261207-'+succ)
            with self.assertRaisesRegex(Refused,'ALREADY_CONSUMED'):claim(self.root,r,a,ok,clk)
    def test_C2_window_boundary_3600_ok_3600_000001_refused(self):
        r,a=bundle(ap_changes=dict(expires_at_epoch='1796614800'))
        self.assertEqual(claim(self.root,r,a,ok,clk)['status'],'CLAIM_RECORDED_NOT_A_LEASE')
        r,a=bundle(ap_changes=dict(expires_at_epoch='1796614800.000001'),started_epoch='1796182968')
        with self.assertRaisesRegex(Refused,'APPROVAL_WINDOW'):claim(self.root,r,a,ok,clk)
    def test_C3_now_equal_expiry_refused_now_equal_approved_ok(self):
        r,a=bundle()
        with self.assertRaisesRegex(Refused,'EXPIRED'):claim(self.root,r,a,ok,lambda:'1796611800')
        self.assertEqual(self.claims(),[])
        self.assertEqual(claim(self.root,r,a,ok,lambda:'1796611200')['status'],'CLAIM_RECORDED_NOT_A_LEASE')
    def test_C4_bad_clock_values_fail_closed(self):
        r,a=bundle()
        for v in (1796611201.5,'1796611201.1234567',' 1796611201','1796611201\n','١٧٩٦٦١١٢٠١',None):
            with self.assertRaises(Refused):claim(self.root,r,a,ok,lambda v=v:v)
        self.assertEqual(self.claims(),[])
    def test_C5_unicode_digits_in_epoch_refused(self):
        r,a=bundle(started_epoch='١٧٩٦١٨٢٩٦٧')
        with self.assertRaisesRegex(Refused,'TIME_INVALID'):claim(self.root,r,a,ok,clk)
    def test_C6_gate_exception_before_mkdir_no_claim(self):
        r,a=bundle()
        def gate(_):raise ValueError('x')
        with self.assertRaises(ValueError):claim(self.root,r,a,gate,clk)
        self.assertEqual(self.claims(),[])
    def test_C7_gate_cannot_mutate_record_for_identity(self):
        r,a=bundle()
        def gate(d):d['predecessor']='pair94-cont-20261204-r9';d['started_epoch']='1796182900';return True
        rc=claim(self.root,r,a,gate,clk)
        self.assertEqual(rc['predecessor'],'pair94-cont-20261204-r1')
        r2,a2=bundle(successor='pair94-cont-20261207-r2')
        with self.assertRaisesRegex(Refused,'ALREADY_CONSUMED'):claim(self.root,r2,a2,ok,clk)
    def test_C8_bytes_subclass_and_str_refused(self):
        r,a=bundle()
        class B(bytes):pass
        for args in ((B(r),a),(r.decode(),a),(r,bytearray(a))):
            with self.assertRaisesRegex(Refused,'RAW_BYTES'):claim(self.root,*args,ok,clk)
    def test_C9_multiprocess_race_one_winner(self):
        n=8;ctx=multiprocessing.get_context('spawn')
        with ctx.Manager() as mgr:
            barrier=mgr.Barrier(n)
            with ctx.Pool(n) as pool:res=pool.map(_proc,[(str(self.root),i,barrier) for i in range(n)])
        self.assertEqual(res.count('winner'),1)
        self.assertEqual(res.count('PREDECESSOR_ALREADY_CONSUMED'),n-1)
        self.assertEqual(len(self.claims()),1)
    def test_C10_extra_or_missing_approval_field_refused(self):
        r,a=bundle();ap=json.loads(a);ap['extra']='x'
        with self.assertRaisesRegex(Refused,'APPROVAL_SHAPE'):claim(self.root,r,json.dumps(ap).encode(),ok,clk)
        ap=json.loads(a);del ap['nonce']
        with self.assertRaisesRegex(Refused,'APPROVAL_SHAPE'):claim(self.root,r,json.dumps(ap).encode(),ok,clk)
        self.assertEqual(self.claims(),[])

if __name__=='__main__':unittest.main(verbosity=2)
