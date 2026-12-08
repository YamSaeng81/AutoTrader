import hashlib,json,pathlib,shutil,tempfile,unittest,sys
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
from decimal import Decimal as D
from unittest.mock import patch
import test_cont as tc
import test_admission as ta
cr,cm,base=tc.cr,tc.cm,tc.base

class RestartHistory(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=pathlib.Path(self.tmp.name)
        self.pred=self.root/'pair95-cont-20261207-r1';self.pred.mkdir()
        old=pathlib.Path(__file__).resolve().parents[2]/'evaluation-deploy-20261207/monitor95-r2'
        manifest=json.loads((old/'policy-manifest.json').read_bytes())
        for name in ['policy-manifest.json',*manifest['sources']]:(self.pred/name).write_bytes((old/name).read_bytes())
        self.final={'sid':95,'reason':'STOPPED_EXTERNALLY','gate':'PASS','orders':[],'positions':[],'buy_count':0,'sell_count':0,
                    'checks':{k:True for k in ['gate_pass','dyn95_settled','dyn95_traded_back_to_baseline','other_holdings_unchanged','btc_vs_live203_ledger','cash_vs_applied_orders_203_95','krw_locked_zero','cap_view_ok_after']}}
        self.final['checks']['reason_not_violation']=False
        self.f=self.pred/'01-DYNAMIC-95/observer-output/final.json';self.f.parent.mkdir(parents=True)
        self.blocks=self.root/'pair95-continuous-blocks';self.blocks.mkdir();(self.blocks/'RUN-LOCK').write_text('old lock stays')
        self.db={'dyn95':dict(status='STOPPED',mode='REAL',started_epoch=D('1796625431.948852'),order_ids=[],active=0,fill_pending=0,open_positions=0,cleanup_pending=0),'live203':{'mode':'REAL'},'live215':{'status':'STOPPED'}}
        self.old={'status':'STOPPED','orders':[12341,12344],'residual':0};self.dead=True;self.others=[]
        self.refresh_proof()
    def tearDown(self):self.tmp.cleanup()
    def refresh_proof(self):
        self.f.write_text(json.dumps(self.final))
        self.proof={'schema':'empty95-planned-restart/1','old_final_sha256':hashlib.sha256(self.f.read_bytes()).hexdigest(),'old_blocks':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in self.blocks.iterdir()}}
        (self.root/'restart-proof.json').write_text(json.dumps(self.proof))
    def check(self):
        snapshot={p.relative_to(self.root).as_posix():p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        with patch.object(cr,'ROOT',self.root),patch.object(cr,'BATCHES',self.root),patch.object(cr,'procs_dead',return_value=(self.dead,[])),patch.object(cr,'control_procs',return_value=self.others),patch.object(base,'sql_query',side_effect=lambda sql:json.dumps(self.db if sql==cr.ADOPT_SQL else self.old,default=str)):
            try:return cr.check_start_history(self.pred,None)[0]
            finally:self.assertEqual(snapshot,{p.relative_to(self.root).as_posix():p.read_bytes() for p in self.root.rglob('*') if p.is_file()})
    def test_clean_planned_stop_accepted_without_file_changes(self):self.assertTrue(self.check())
    def test_wrong_execution_running_unknown_mode_orders_and_residual_refused(self):
        for key,value in [('started_epoch',D('1796625431.948853')),('status','RUNNING'),('status','CREATED'),('mode','PAPER'),('mode',None),('order_ids',[77]),('active',1),('fill_pending',1),('open_positions',1),('cleanup_pending',1),('active',None)]:
            with self.subTest(key=key,value=value):
                old=self.db['dyn95'][key];self.db['dyn95'][key]=value;self.assertFalse(self.check());self.db['dyn95'][key]=old
    def test_alive_predecessor_or_other_controller_refused(self):
        self.dead=False;self.assertFalse(self.check());self.dead=True;self.others=[123];self.assertFalse(self.check())
    def test_old_final_change_refused(self):
        self.f.write_text('{}')
        with self.assertRaisesRegex(RuntimeError,'OLD_FINAL_CHANGED'):self.check()
    def test_bad_final_reason_or_checks_refused_even_with_fresh_proof(self):
        self.final['reason']='WATCHDOG_LOST';self.refresh_proof()
        with self.assertRaisesRegex(RuntimeError,'NOT_CLEAN'):self.check()
        self.final['reason']='STOPPED_EXTERNALLY';self.final['checks']['cash_vs_applied_orders_203_95']=False;self.refresh_proof()
        with self.assertRaisesRegex(RuntimeError,'NOT_CLEAN'):self.check()
    def test_missing_final_check_refused(self):
        del self.final['checks']['gate_pass'];self.refresh_proof()
        with self.assertRaisesRegex(RuntimeError,'NOT_CLEAN'):self.check()
    def test_new_or_modified_old_block_refused(self):
        (self.blocks/'BLOCKED-unexpected').write_text('unexpected')
        with self.assertRaisesRegex(RuntimeError,'OLD_BLOCKS_CHANGED'):self.check()
    def test_old_source_change_refused(self):
        with (self.pred/'cont_monitor.py').open('ab') as f:f.write(b'\n# changed\n')
        with self.assertRaisesRegex(RuntimeError,'OLD_SOURCE_CHANGED'):self.check()
    def test_old94_cost_records_stay_required(self):
        self.old['orders']=[];self.assertFalse(self.check())
    def test_proof_missing_or_malformed_refused(self):
        (self.root/'restart-proof.json').write_text('{}')
        with self.assertRaisesRegex(RuntimeError,'PROOF_REJECTED'):self.check()

class RestartRunnerIntegration(ta.StartIntegration):
    def setUp(self):
        super().setUp();self.w.t.update(orders=[],positions=[],open_positions=0,decision_count=0)

if __name__=='__main__':unittest.main(verbosity=2)
