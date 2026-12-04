"""New C1 integration boundaries, using the preserved r9 simulator only."""
import copy
import json
import pathlib
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / 'transition-r9-20261203' / 'monitor-r9'))
import test_transition as fixture
import offline_gate as gate
from test_claim import bundle


class Integrated(unittest.TestCase):
    def setUp(self):
        self.blocks = [patch('socket.socket', side_effect=AssertionError('EXTERNAL_SOCKET')),
                       patch('subprocess.Popen', side_effect=AssertionError('EXTERNAL_PROCESS')),
                       patch('subprocess.run', side_effect=AssertionError('EXTERNAL_PROCESS'))]
        for p in self.blocks:
            p.start()
            self.addCleanup(p.stop)
        self.f = fixture.TransitionBase()
        self.f.setUp()
        self.addCleanup(self.f.tearDown)
        self.f.prepare_chain()
        root, _ = self.f.accept()
        self.f.pins['backend']['image'] = 'sha256:' + 'ef' * 32
        self.f.lease.boot = '12345678-1234-1234-1234-123456789012'
        self.f.lease.granted = False
        self.f.sim.run(until=lambda: all(p.rc is not None for p in self.f.procs.values())
                       and self.f.runner.rc is not None, max_seconds=1800)
        self.rec, _ = bundle(predecessor=root.name, prior_boot=fixture.th.NEW2_BOOT)
        self.rec = json.loads(self.rec)
        old = json.loads((root / fixture.tr.RECORD).read_bytes())
        phase = json.loads((root / '01-DYNAMIC-94' / 'phase.json').read_bytes())
        pids = [int((root / 'pid.txt').read_bytes()), phase['observer_pid'], phase['watchdog_pid']]
        hp = json.loads((self.f.pred / fixture.ho.RECORD).read_bytes())['predecessor']
        allpids = pids + [old['predecessor'][k] for k in ('runner_pid', 'observer_pid', 'watchdog_pid')]
        allpids += [hp[k] for k in ('runner_pid', 'observer_pid', 'watchdog_pid')]
        now = format(fixture.D(str(self.f.clock.wall())), '.6f')
        self.clock = lambda: now
        self.expected = dict(kernel_boot='synthetic-kernel', session_status='RUNNING', session_mode='REAL', order_ids=old['execution']['dyn94_order_ids'],
                             predecessor_runner_pid=pids[0], predecessor_observer_pid=pids[1], predecessor_watchdog_pid=pids[2])
        self.state = dict(self.expected, batch=root.name, product_boot=self.rec['next_boot'],
                          review_pin=self.rec['review_pin'], source_sha=self.rec['source_sha'], image_sha=self.rec['image_sha'],
                          started_epoch=self.rec['started_epoch'], observed_epoch=now, db_epoch=now,
                          open_positions=0, closing_positions=0, pending_orders=0, unsettled=0, cleanup_pending=0,
                          lease_valid=False, lease_contract_ok=True, control_processes=[], process_read_ok=True, db_read_ok=True,
                          historical_processes={str(p): 'dead' for p in allpids}, block_dir_expected=fixture.ho.listing(self.f.dir / 'blocks'))
        self.manifest = {p.relative_to(self.f.dir).as_posix(): gate.digest(p.read_bytes())
                         for p in self.f.dir.rglob('*') if p.is_file()}
        self.rec['previous_evidence_sha256'] = gate.digest(json.dumps(self.manifest, sort_keys=True, separators=(',', ':')).encode())
        self.raw = json.dumps(self.rec).encode()
        nowd = fixture.D(now)
        self.ap = json.dumps(dict(schema='maintenance-user-approval/1', record_sha256=gate.digest(self.raw), nonce='integration-approval',
                                  approved_at_epoch=str(nowd-1), expires_at_epoch=str(nowd+600), user_statement='synthetic')).encode()
        self.gate = gate.OfflineGate(self.f.dir, self.manifest, fixture.tr, lambda: copy.deepcopy(self.state), self.expected, self.clock)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_full_history_prepare_and_preflight_no_grant(self):
        before = list(self.f.events)
        gate.prepare(pathlib.Path(self.tmp.name).resolve(), self.raw, self.ap, self.gate, self.clock, expected_parent=pathlib.Path(self.tmp.name).resolve())
        self.assertEqual(gate.preflight(pathlib.Path(self.tmp.name).resolve(), self.raw, self.ap, self.gate, self.clock, expected_parent=pathlib.Path(self.tmp.name).resolve()), 'PREFLIGHT_ONLY_NOT_A_LEASE')
        self.assertEqual(self.f.events, before)

    def test_runtime_boundaries(self):
        changes = dict(product_boot='99999999-1111-2222-3333-444444444444', started_epoch='1796182968',
                       open_positions=1, closing_positions=1, pending_orders=1, unsettled=1, cleanup_pending=1,
                       lease_valid=True, lease_contract_ok=False, control_processes=[123], process_read_ok=False,
                       db_read_ok=False, order_ids=[999], session_status='STOPPED', kernel_boot='changed', db_epoch='1796182967')
        original = copy.deepcopy(self.state)
        for key, value in changes.items():
            with self.subTest(key=key):
                self.state = dict(copy.deepcopy(original), **{key: value})
                with self.assertRaises(gate.Refused): self.gate(self.rec)
        self.state = original

    def test_first_grant_boundary_rechecks_and_leaves_claim(self):
        gate.prepare(pathlib.Path(self.tmp.name).resolve(), self.raw, self.ap, self.gate, self.clock, expected_parent=pathlib.Path(self.tmp.name).resolve())
        self.state['pending_orders'] = 1
        with self.assertRaises(gate.Refused): gate.preflight(pathlib.Path(self.tmp.name).resolve(), self.raw, self.ap, self.gate, self.clock, expected_parent=pathlib.Path(self.tmp.name).resolve())
        self.assertEqual(len(list(pathlib.Path(self.tmp.name).glob('CLAIM-*'))), 1)

    def test_process_unknown_not_absence(self):
        self.state['historical_processes'][str(self.expected['predecessor_runner_pid'])] = 'permission-error'
        with self.assertRaises(gate.Refused): self.gate(self.rec)

    def test_history_byte_change_and_added_block(self):
        path = self.f.dir / 'blocks' / 'UNKNOWN'
        path.write_bytes(b'new')
        with self.assertRaisesRegex(gate.Refused, 'HISTORY_BYTES_OR_LIST_CHANGED'): self.gate(self.rec)

    def test_hashes_alone_do_not_validate_consumption(self):
        path = self.f.root / fixture.tr.CONSUMED
        doc = json.loads(path.read_bytes()); doc['markers'].reverse()
        path.write_bytes(json.dumps(doc).encode())
        self.manifest[path.relative_to(self.f.dir).as_posix()] = gate.digest(path.read_bytes())
        self.gate.manifest = self.manifest
        self.rec['previous_evidence_sha256'] = gate.digest(json.dumps(self.manifest, sort_keys=True, separators=(',', ':')).encode())
        with self.assertRaisesRegex(gate.Refused, 'OLD_CONSUMPTION_NOT_LINKED'): self.gate(self.rec)


    def rebind(self):
        self.gate.manifest = {p.relative_to(self.f.dir).as_posix(): gate.digest(p.read_bytes())
                              for p in self.f.dir.rglob('*') if p.is_file()}
        self.rec['previous_evidence_sha256']=gate.digest(json.dumps(self.gate.manifest,sort_keys=True,separators=(',',':')).encode())

    def test_root_admitting_with_proven_grant(self):
        p=self.f.dir/self.rec['predecessor']/'01-DYNAMIC-94/phase.json'
        d=json.loads(p.read_bytes());d['phase']='ADMITTING';p.write_bytes(json.dumps(d).encode());self.rebind()
        self.assertTrue(self.gate(self.rec))

    def test_root_missing_or_corrupt_first_grant(self):
        p=self.f.dir/self.rec['predecessor']/'01-DYNAMIC-94/observer-output/lease-granted.json'
        original=p.read_bytes()
        for key,value in [('first_grant',False),('product_boot_id','wrong'),('target','DYNAMIC:203'),('ttl_seconds',True)]:
            d=json.loads(original);d[key]=value;p.write_bytes(json.dumps(d).encode());self.rebind()
            with self.subTest(key=key), self.assertRaises(gate.Refused):self.gate(self.rec)
        p.unlink();self.rebind()
        with self.assertRaises(gate.Refused):self.gate(self.rec)

    def test_root_error_boolean_zero_rejected(self):
        p=self.f.dir/self.rec['predecessor']/'01-DYNAMIC-94/observer-output/error.json'
        d=json.loads(p.read_bytes());d['stop_sent_by_this_monitor']=0;p.write_bytes(json.dumps(d).encode());self.rebind()
        with self.assertRaisesRegex(gate.Refused,'CURRENT_HOLD_UNVERIFIED'):self.gate(self.rec)

    def test_root_mode_unknown_or_paper_rejected(self):
        for mode in (None,'PAPER','UNKNOWN'):
            self.state['session_mode']=mode
            with self.assertRaises(gate.Refused):self.gate(self.rec)

class NewBoundaries(unittest.TestCase):
    setUp = Integrated.setUp
    rebind = Integrated.rebind
    def test_fixed_parent_rejects_alias_and_other_parent(self):
        parent=pathlib.Path(self.tmp.name).resolve()
        for supplied in (pathlib.Path('.'), parent.parent, parent/'..'/parent.name):
            with self.subTest(path=str(supplied)), self.assertRaises(gate.Refused):
                gate.prepare(supplied,self.raw,self.ap,self.gate,self.clock,expected_parent=parent)
        self.assertEqual(list(parent.glob('CLAIM-*')), [])

    def test_fixed_parent_reparse_rejected(self):
        import types
        parent=pathlib.Path(self.tmp.name).resolve()
        with patch.object(pathlib.Path,'lstat',return_value=types.SimpleNamespace(st_mode=0o40700,st_file_attributes=0x400)):
            with self.assertRaisesRegex(gate.Refused,'REPARSE'):
                gate.fixed_parent(parent,parent)

    def test_review_pid_formats(self):
        p=self.f.dir/self.rec['predecessor']/'pid.txt'
        original=p.read_bytes().strip()
        for raw in (b' '+original+b'\n',b'+'+original,b'0'+original):
            p.write_bytes(raw);self.rebind()
            with self.assertRaisesRegex(gate.Refused,'CURRENT_PIDS'):self.gate(self.rec)

    def test_review_phase_numeric_type(self):
        p=self.f.dir/self.rec['predecessor']/'01-DYNAMIC-94/phase.json'
        doc=json.loads(p.read_bytes());doc['observer_pid']=float(doc['observer_pid'])
        p.write_bytes(json.dumps(doc).encode());self.rebind()
        with self.assertRaisesRegex(gate.Refused,'CURRENT_PIDS'):self.gate(self.rec)

    def test_review_hold_time_classified(self):
        for name in ('hold.json','error.json'):
            p=self.f.dir/self.rec['predecessor']/'01-DYNAMIC-94/observer-output'/name
            doc=json.loads(p.read_bytes());doc['at']='not-a-time'
            p.write_bytes(json.dumps(doc).encode())
        self.rebind()
        with self.assertRaisesRegex(gate.Refused,'GATE_EVIDENCE'):self.gate(self.rec)

class RunnerBoundary(unittest.TestCase):
    setUp=Integrated.setUp

    def runner(self):
        from runner_candidate import FileOnlyRunner
        parent=pathlib.Path(self.tmp.name).resolve()
        return FileOnlyRunner(parent,self.raw,self.ap,self.gate,self.clock,expected_parent=parent)

    def test_real_keeper_seam_never_posts_even_after_passing_gate(self):
        import lease_keeper
        runner=self.runner();runner.prepare()
        calls=[]
        def api(method,path,body=None):
            calls.append(method)
            if method!='GET':raise AssertionError('UNEXPECTED_POST')
            return dict(enabled=True,configValid=True,productBootId=self.rec['next_boot'])
        cfg=dict(holder='offline-candidate',review_pin=self.rec['review_pin'],
                 accepted_product_boot_id=self.rec['next_boot'],accepted_kernel_boot_id='aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee')
        keeper=lease_keeper.Keeper(cfg,pathlib.Path(self.tmp.name),api,lambda *_:None,lambda *_:None,
                                   kernel_boot=lambda:'aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee')
        runner.attach_offline_keeper(keeper)
        result=runner.tick_offline(keeper,1000,1,dict(healthy=True),'synthetic-day')
        self.assertFalse(result['api_post_called'])
        self.assertIn('MAINTENANCE_OFFLINE_ONLY',result['code'])
        self.assertEqual(calls,['GET'])
        self.assertIsNone(runner.tick_offline(keeper,1030,2,dict(healthy=True),'synthetic-day'))
        self.assertFalse(keeper.granted_once)

    def test_falsy_callback_cannot_bypass_offline_write_guard(self):
        import lease_keeper
        runner=self.runner();runner.prepare()
        calls=[]
        def api(method,path,body=None):
            calls.append(method)
            if method!='GET':raise AssertionError('UNEXPECTED_POST')
            return dict(enabled=True,configValid=True,productBootId=self.rec['next_boot'])
        cfg=dict(holder='offline-candidate',review_pin=self.rec['review_pin'],
                 accepted_product_boot_id=self.rec['next_boot'],accepted_kernel_boot_id='aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee')
        keeper=lease_keeper.Keeper(cfg,pathlib.Path(self.tmp.name),api,lambda *_:None,lambda *_:None,
                                   kernel_boot=lambda:'aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee')
        runner.attach_offline_keeper(keeper)
        keeper.pregrant=lambda:None
        result=keeper.tick(1000,1,dict(healthy=True),'synthetic-day')
        self.assertEqual(calls,['GET'])
        self.assertEqual(result['code'],'RENEW_CALL_FAILED')
        # Keeper reports an attempted callback invocation; the offline adapter
        # refused it before the backing API observed any write method.
        self.assertTrue(result['api_post_called'])
        self.assertFalse(keeper.granted_once)

    def test_runner_rejects_falsy_pregrant_reassignment_before_tick(self):
        import lease_keeper
        runner=self.runner();runner.prepare()
        calls=[]
        def api(method,path,body=None):
            calls.append(method)
            if method!='GET':raise AssertionError('UNEXPECTED_POST')
            return dict(enabled=True,configValid=True,productBootId=self.rec['next_boot'])
        cfg=dict(holder='offline-candidate',review_pin=self.rec['review_pin'],
                 accepted_product_boot_id=self.rec['next_boot'],accepted_kernel_boot_id='aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee')
        keeper=lease_keeper.Keeper(cfg,pathlib.Path(self.tmp.name),api,lambda *_:None,lambda *_:None,
                                   kernel_boot=lambda:'aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee')
        runner.attach_offline_keeper(keeper)
        keeper.pregrant=lambda:None
        from claim_once import Refused
        with self.assertRaisesRegex(Refused,'OFFLINE_KEEPER_BINDING_CHANGED'):
            runner.tick_offline(keeper,1000,1,dict(healthy=True),'synthetic-day')
        self.assertEqual(runner.last_failure['stage'],'keeper-binding')
        self.assertEqual(calls,[])

        self.assertFalse(keeper.granted_once)

    def test_get_callback_reassignment_is_refused_before_post(self):
        import lease_keeper
        runner=self.runner();runner.prepare()
        calls=[]; holder={}
        def raw(method,path,body=None):
            calls.append(method)
            return dict(enabled=True,configValid=True,productBootId=self.rec['next_boot'],
                        target='DYNAMIC:94',remainingMillis=90000,firstGrant=True)
        def api(method,path,body=None):
            if method=='GET':
                holder['keeper'].api=raw
                holder['keeper'].pregrant=lambda:None
            return raw(method,path,body)
        cfg=dict(holder='offline-candidate',review_pin=self.rec['review_pin'],
                 accepted_product_boot_id=self.rec['next_boot'],accepted_kernel_boot_id='aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee')
        keeper=lease_keeper.Keeper(cfg,pathlib.Path(self.tmp.name),api,lambda *_:None,lambda *_:None,
                                   kernel_boot=lambda:'aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee')
        holder['keeper']=keeper
        runner.attach_offline_keeper(keeper)
        result=runner.tick_offline(keeper,1000,1,dict(healthy=True),'synthetic-day')
        self.assertEqual(calls,['GET'])
        self.assertFalse(result['api_post_called'])
        self.assertEqual(result['code'],'LEASE_VIEW_READ_FAILED')
        self.assertFalse(keeper.granted_once)
        self.assertIs(keeper.api,runner._bound_api)
        self.assertIs(keeper.pregrant,runner._bound_pregrant)

    def test_api_reassignment_is_rejected_by_supported_runner_entry(self):
        import lease_keeper
        runner=self.runner();runner.prepare()
        calls=[]
        def api(method,path,body=None):
            calls.append(method)
            if method!='GET':raise AssertionError('UNEXPECTED_POST')
            return dict(enabled=True,configValid=True,productBootId=self.rec['next_boot'])
        cfg=dict(holder='offline-candidate',review_pin=self.rec['review_pin'],
                 accepted_product_boot_id=self.rec['next_boot'],accepted_kernel_boot_id='aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee')
        keeper=lease_keeper.Keeper(cfg,pathlib.Path(self.tmp.name),api,lambda *_:None,lambda *_:None,
                                   kernel_boot=lambda:'aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee')
        runner.attach_offline_keeper(keeper)
        keeper.api=lambda *_:calls.append('REASSIGNED')
        from claim_once import Refused
        with self.assertRaisesRegex(Refused,'OFFLINE_KEEPER_BINDING_CHANGED'):
            runner.tick_offline(keeper,1000,1,dict(healthy=True),'synthetic-day')
        self.assertEqual(runner.last_failure['stage'],'keeper-binding')
        self.assertEqual(calls,[])

    def test_preflight_reparse_claim_folder_refused(self):
        import types
        runner=self.runner();runner.prepare()
        original=pathlib.Path.lstat
        def info(path,*args,**kwargs):
            if path.name.startswith('CLAIM-'):
                return types.SimpleNamespace(st_mode=0o40700,st_file_attributes=0x400)
            return original(path,*args,**kwargs)
        with patch.object(pathlib.Path,'lstat',info):
            self.assertIn('REPARSE',runner.before_first_grant())
            self.assertEqual(runner.last_failure['stage'],'preflight')

    def test_first_grant_state_change_refused(self):
        runner=self.runner();runner.prepare();self.state['lease_valid']=True
        self.assertIn('MAINTENANCE_PREFLIGHT_REFUSED',runner.before_first_grant())
        self.assertIn('RUNTIME_UNCONFIRMED',runner.last_failure['reason'])
        self.assertEqual(len(list(pathlib.Path(self.tmp.name).glob('CLAIM-*'))),1)

class RunnerFailureReport(unittest.TestCase):
    setUp=Integrated.setUp

    def test_preclaim_refusal_remains_unknown(self):
        from runner_candidate import FileOnlyRunner
        parent=pathlib.Path(self.tmp.name).resolve()
        self.state['pending_orders']=1
        runner=FileOnlyRunner(parent,self.raw,self.ap,self.gate,self.clock,expected_parent=parent)
        with self.assertRaises(gate.Refused):
            runner.prepare()
        self.assertEqual(runner.last_failure['stage'],'prepare')
        self.assertIsNone(runner.last_failure['consumed'])
        self.assertEqual(list(parent.glob('CLAIM-*')),[])

    def test_second_runner_reports_predecessor_already_consumed(self):
        from runner_candidate import FileOnlyRunner
        parent=pathlib.Path(self.tmp.name).resolve()
        first=FileOnlyRunner(parent,self.raw,self.ap,self.gate,self.clock,expected_parent=parent)
        first.prepare()
        second=FileOnlyRunner(parent,self.raw,self.ap,self.gate,self.clock,expected_parent=parent)
        with self.assertRaisesRegex(gate.Refused, 'PREDECESSOR_ALREADY_CONSUMED'):
            second.prepare()
        self.assertEqual(second.last_failure, dict(
            stage='prepare', consumed=True, reason='PREDECESSOR_ALREADY_CONSUMED'))
        self.assertEqual(len(list(parent.glob('CLAIM-*'))),1)
        self.assertTrue((next(parent.glob('CLAIM-*'))/'receipt.json').is_file())

    def test_preflight_preserves_consumed_state_after_gate_failure(self):
        import claim_once
        from runner_candidate import FileOnlyRunner
        parent=pathlib.Path(self.tmp.name).resolve()
        calls=[]
        def gate(_):
            calls.append(True)
            return len(calls)==1
        runner=FileOnlyRunner(parent,self.raw,self.ap,gate,self.clock,expected_parent=parent)
        with self.assertRaises(claim_once.ClaimFailure) as caught:
            runner.prepare()
        self.assertEqual(caught.exception.stage,'post_claim_gate')
        self.assertTrue(runner.last_failure['consumed'])
        self.assertIn('MAINTENANCE_PREFLIGHT_REFUSED',runner.before_first_grant())
        self.assertEqual(runner.last_failure['stage'],'preflight')
        self.assertTrue(runner.last_failure['consumed'])
        self.assertEqual(len(list(parent.glob('CLAIM-*'))),1)

    def test_prepare_receipt_failure_remains_machine_readable(self):
        import claim_once
        from runner_candidate import FileOnlyRunner
        parent=pathlib.Path(self.tmp.name).resolve()
        runner=FileOnlyRunner(parent,self.raw,self.ap,self.gate,self.clock,expected_parent=parent)
        original=claim_once.write_exclusive
        def fail(path,raw):
            if path.name=='receipt.json':raise OSError('synthetic receipt report boundary')
            original(path,raw)
        with patch.object(claim_once,'write_exclusive',fail):
            with self.assertRaises(claim_once.ClaimFailure):runner.prepare()
        self.assertEqual(runner.last_failure['stage'],'receipt')
        self.assertTrue(runner.last_failure['consumed'])
        self.assertIn('MAINTENANCE_PREFLIGHT_REFUSED',runner.before_first_grant())
        self.assertEqual(runner.last_failure['stage'],'preflight')
        self.assertTrue(runner.last_failure['consumed'])
        self.assertEqual(len(list(parent.glob('CLAIM-*'))),1)

if __name__ == '__main__': unittest.main(verbosity=2)
