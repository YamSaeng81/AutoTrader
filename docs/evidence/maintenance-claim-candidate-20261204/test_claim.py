import concurrent.futures,hashlib,json,pathlib,runpy,tempfile,threading,unittest
m=runpy.run_path(str(pathlib.Path(__file__).with_name('claim_once.py')))
Refused=m['Refused']
PredecessorAlreadyConsumed=m['PredecessorAlreadyConsumed']

def bundle(**changes):
    rec=dict(schema='maintenance-claim-record/1',predecessor='pair94-cont-20261204-r1',successor='pair94-cont-20261207-r1',
             started_epoch='1796182967.594155',prior_boot='0c8b0dc9-ef86-4748-91aa-67adf8e80a13',
             next_boot='12345678-1234-1234-1234-123456789012',review_pin='a'*64,source_sha='b'*40,
             image_sha='c'*64,previous_evidence_sha256='d'*64)
    rec.update(changes)
    raw=json.dumps(rec).encode()
    ap=dict(schema='maintenance-user-approval/1',record_sha256=hashlib.sha256(raw).hexdigest(),nonce='test-unique-1',
            approved_at_epoch='1796611200',expires_at_epoch='1796611800',user_statement='synthetic direct approval')
    return raw,json.dumps(ap).encode()

class Claim(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=pathlib.Path(self.tmp.name)
        (self.root/'OLD-MARKER').write_bytes(b'unchanged')
    def tearDown(self):self.tmp.cleanup()
    def call(self,raw=None,ap=None,gate=lambda _:True,clock=lambda:'1796611201'):
        r,a=bundle()
        return m['claim_once'](self.root,r if raw is None else raw,a if ap is None else ap,gate,clock)
    def test_one_receipt_not_lease(self):
        self.assertEqual(self.call()['status'],'CLAIM_RECORDED_NOT_A_LEASE')
        self.assertEqual((self.root/'OLD-MARKER').read_bytes(),b'unchanged')
    def test_same_approval_no_replay(self):
        self.call()
        with self.assertRaisesRegex(PredecessorAlreadyConsumed,'ALREADY_CONSUMED') as caught:self.call()
        self.assertIs(caught.exception.consumed,True)
    def test_changed_successor_and_nonce_still_one_predecessor(self):
        self.call();r,a=bundle(successor='pair94-cont-20261207-r2')
        ap=json.loads(a);ap['nonce']='second-approval'
        with self.assertRaisesRegex(Refused,'ALREADY_CONSUMED'):self.call(r,json.dumps(ap).encode())
    def test_concurrent_distinct_approvals(self):
        barrier=threading.Barrier(12)
        def go(i):
            r,a=bundle(successor='pair94-cont-20261207-r%d'%(i+1));barrier.wait()
            try:self.call(r,a);return 'winner'
            except Refused as e:return str(e)
        with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:results=list(pool.map(go,range(12)))
        self.assertEqual(results.count('winner'),1)
        self.assertEqual(results.count('PREDECESSOR_ALREADY_CONSUMED'),11)
    def test_gate_false_before_claim(self):
        for value in (False,None,1,'true'):
            with self.assertRaises(Refused):self.call(gate=lambda _:value)
        self.assertEqual(list(self.root.glob('CLAIM-*')),[])
    def test_gate_changes_after_claim(self):
        values=iter([True,False])
        with self.assertRaisesRegex(Refused,'post_claim_gate'):self.call(gate=lambda _:next(values))
        self.assertEqual(len(list(self.root.glob('CLAIM-*'))),1)
        self.assertEqual(list(self.root.glob('CLAIM-*/receipt.json')),[])
        with self.assertRaisesRegex(Refused,'ALREADY_CONSUMED'):self.call()
    def test_expired_after_write_no_receipt(self):
        values=iter(['1796611201','1796611201','1796611201','1796611800'])
        with self.assertRaisesRegex(Refused,'post_claim_gate'):self.call(clock=lambda:next(values))
        self.assertEqual(list(self.root.glob('CLAIM-*/receipt.json')),[])
        self.assertEqual(len(list(self.root.glob('CLAIM-*'))),1)
    def test_gate_wait_crosses_expiry_before_claim(self):
        values=iter(['1796611201','1796611800'])
        with self.assertRaisesRegex(Refused,'EXPIRED'):self.call(clock=lambda:next(values))
        self.assertEqual(list(self.root.glob('CLAIM-*')),[])
    def test_equivalent_epoch_text_cannot_duplicate_claim(self):
        r,a=bundle(started_epoch='1796182967.1');self.call(r,a)
        r,a=bundle(started_epoch='1796182967.100000',successor='pair94-cont-20261207-r2')
        with self.assertRaisesRegex(Refused,'ALREADY_CONSUMED'):self.call(r,a)
    def test_record_mutation_not_approved(self):
        r,a=bundle();bad=json.loads(r);bad['review_pin']='e'*64
        with self.assertRaisesRegex(Refused,'APPROVAL_BINDING'):self.call(json.dumps(bad).encode(),a)
        self.assertEqual(list(self.root.glob('CLAIM-*')),[])
    def test_time_precision_is_exact(self):
        r,a=bundle();ap=json.loads(a);ap['expires_at_epoch']='1796611201.000001'
        ap['approved_at_epoch']='1796611200.000001'
        self.call(r,json.dumps(ap).encode(),clock=lambda:'1796611201.000000')
    def test_overlong_approval(self):
        r,a=bundle();ap=json.loads(a);ap['expires_at_epoch']='1796614801'
        with self.assertRaisesRegex(Refused,'APPROVAL_WINDOW'):self.call(r,json.dumps(ap).encode())
    def test_duplicate_and_nonfinite_json(self):
        for raw in (b'{"x":1,"x":2}',b'{"x":NaN}',b'{"x":Infinity}'):
            with self.assertRaises(Refused):self.call(raw=raw)
    def test_same_boot_not_a_new_maintenance(self):
        r,a=bundle(next_boot='0c8b0dc9-ef86-4748-91aa-67adf8e80a13')
        with self.assertRaisesRegex(Refused,'BOOT_NOT_CHANGED'):self.call(r,a)
    def test_failure_during_write_leaves_consumed_claim(self):
        original=m['claim_once'].__globals__['write_exclusive']
        def fail(*_):raise OSError('synthetic record failure')
        m['claim_once'].__globals__['write_exclusive']=fail
        try:
            with self.assertRaisesRegex(Refused,'CLAIM_FAILURE:record'):self.call()
        finally:m['claim_once'].__globals__['write_exclusive']=original
        with self.assertRaisesRegex(Refused,'ALREADY_CONSUMED'):self.call()
    def test_missing_parent_is_not_created(self):
        r,a=bundle()
        with self.assertRaisesRegex(Refused,'PARENT_UNCONFIRMED'):
            m['claim_once'](self.root/'missing',r,a,lambda _:True,lambda:'1796611201')
    def test_execution_epoch_change_requires_new_approval(self):
        r,a=bundle();rec=json.loads(r);rec['started_epoch']='1796182967.594156'
        with self.assertRaisesRegex(Refused,'APPROVAL_BINDING'):self.call(json.dumps(rec).encode(),a)

    def test_root_json_epoch_preserves_decimal(self):
        from decimal import Decimal
        obj=m['strict_json'](b'{"epoch":1796182967.594155}')
        self.assertIsInstance(obj['epoch'],Decimal)
        self.assertEqual(obj['epoch'],Decimal('1796182967.594155'))
    def test_root_leading_zero_batch_rejected(self):
        for batch in ('pair94-cont-20261204-r01','pair94-cont-20261204-r0','pair94-cont-20261204-r00'):
            r,a=bundle(predecessor=batch)
            with self.assertRaisesRegex(Refused,'BATCH_INVALID'):self.call(r,a)
        self.assertEqual(list(self.root.glob('CLAIM-*')),[])
    def test_root_impossible_batch_date_rejected(self):
        for day in ('20261399','20260230','20260001','20261200'):
            r,a=bundle(predecessor='pair94-cont-'+day+'-r1')
            with self.assertRaisesRegex(Refused,'BATCH_DATE_INVALID'):self.call(r,a)
        self.assertEqual(list(self.root.glob('CLAIM-*')),[])

class FailureBoundaries(unittest.TestCase):
    setUp=Claim.setUp
    tearDown=Claim.tearDown
    call=Claim.call
    def test_gate_exception_after_consumption_classified(self):
        count=0
        def check(_):
            nonlocal count
            count+=1
            if count==2: raise ValueError('synthetic evidence failure')
            return True
        with self.assertRaises(m['ClaimFailure']) as caught:self.call(gate=check)
        self.assertEqual(caught.exception.stage,'post_claim_gate')
        self.assertTrue(caught.exception.consumed)
        self.assertIsInstance(caught.exception.__cause__,Refused)
        with self.assertRaisesRegex(Refused,'ALREADY_CONSUMED'):self.call()

    def test_receipt_write_failure_preserves_consumption(self):
        scope=m['claim_once'].__globals__;original=scope['write_exclusive']
        def fail(path,raw):
            if path.name=='receipt.json':raise OSError('synthetic receipt failure')
            return original(path,raw)
        scope['write_exclusive']=fail
        try:
            with self.assertRaises(m['ClaimFailure']) as caught:self.call()
        finally:scope['write_exclusive']=original
        self.assertEqual(caught.exception.stage,'receipt')
        self.assertTrue(caught.exception.consumed)
        self.assertEqual(len(list(self.root.glob('CLAIM-*/record.json'))),1)
        with self.assertRaisesRegex(Refused,'ALREADY_CONSUMED'):self.call()

class InterruptBoundary(unittest.TestCase):
    setUp=Claim.setUp
    tearDown=Claim.tearDown
    call=Claim.call

    def test_keyboard_interrupt_after_consumption_is_classified(self):
        scope=m['claim_once'].__globals__;original=scope['write_exclusive']
        def interrupt(*_):raise KeyboardInterrupt('synthetic cancellation')
        scope['write_exclusive']=interrupt
        try:
            with self.assertRaises(KeyboardInterrupt) as caught:self.call()
        finally:scope['write_exclusive']=original
        self.assertTrue(caught.exception.consumed)
        self.assertEqual(caught.exception.stage,'record')
        with self.assertRaisesRegex(Refused,'ALREADY_CONSUMED'):self.call()

    def test_mkdir_failure_unknown_consumption_no_retry(self):
        from unittest.mock import patch
        with patch.object(pathlib.Path,'mkdir',side_effect=PermissionError('synthetic mkdir denial')):
            with self.assertRaises(m['ClaimFailure']) as caught:self.call()
        self.assertEqual(caught.exception.stage,'mkdir')
        self.assertIsNone(caught.exception.consumed)
        self.assertEqual(list(self.root.glob('CLAIM-*')),[])

if __name__=='__main__':unittest.main(verbosity=2)
