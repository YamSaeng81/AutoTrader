import copy,json,unittest
from unittest.mock import patch
import test_cont as tc
cr,cm,base,pl=tc.cr,tc.cm,tc.base,tc.pl

class FreshArm(tc.Base):
    def setUp(self):
        super().setUp()
        self.w.t.update(status='CREATED',started_epoch=None,stopped_epoch=None,orders=[],positions=[],open_positions=0,decision_count=0)
        self.cfg_obj['baseline_started_epoch']=None
        self.cfg_path.write_text(json.dumps(self.cfg_obj))
    def test_created_arms_and_starts_under_live_lease(self):
        cfg,(ctx,view)=self.arm()
        self.assertIsNone(ctx['baseline_started_epoch'])
        self.assertEqual(self.posts(),[])
        self.run_loop(2,cfg,(ctx,view))
        self.assertEqual(self.posts().count(base.START),1)
        self.assertEqual(self.w.t['status'],'RUNNING')
    def test_started_created_is_not_fresh(self):
        self.w.t['started_epoch']=tc.PREV_STARTED
        with self.assertRaises(RuntimeError):self.arm()
        self.assertEqual(self.posts(),[])
    def test_past_order_is_not_fresh(self):
        self.w.t['orders']=copy.deepcopy(tc.PAST)
        with self.assertRaises(RuntimeError):self.arm()
    def test_old_member_is_required_and_cost_does_not_reset(self):
        v=self.w.api('GET',base.CAP_GET);self.assertIsNone(pl.check_cap_view(v)[0])
        self.assertIn(('DYNAMIC',94),pl.MEMBERS)
        v['members']=[m for m in v['members'] if not(m['kind']=='DYNAMIC' and m['id']==94)]
        self.assertIsNotNone(pl.check_cap_view(v)[0])

class FreshHistory(unittest.TestCase):
    def setUp(self):
        self.db={'dyn95':dict(status='CREATED',mode='REAL',started_epoch=None,order_ids=[],active=0,fill_pending=0,open_positions=0,cleanup_pending=0),
                 'live203':{'mode':'REAL'},'live215':{'status':'STOPPED'}}
        self.old={'status':'STOPPED','orders':[12341,12344],'residual':0}
    def check(self):
        with patch.object(base,'sql_query',side_effect=lambda sql:json.dumps(self.db if sql==cr.ADOPT_SQL else self.old)),patch.object(cr,'control_procs',return_value=[]):
            return cr.check_start_history(None,None)[0]
    def test_fresh_only(self):self.assertTrue(self.check())
    def test_running_or_previously_started_refused(self):
        for k,v in (('status','RUNNING'),('started_epoch',1),('order_ids',[9]),('mode','PAPER'),('active',None)):
            with self.subTest(k=k):
                old=self.db['dyn95'][k];self.db['dyn95'][k]=v
                self.assertFalse(self.check());self.db['dyn95'][k]=old
    def test_old_history_and_residual_preserved(self):
        for k,v in (('status','RUNNING'),('orders',[]),('residual',1)):
            old=self.old[k];self.old[k]=v;self.assertFalse(self.check());self.old[k]=old
    def test_existing_controller_refused(self):
        with patch.object(base,'sql_query',side_effect=lambda sql:json.dumps(self.db if sql==cr.ADOPT_SQL else self.old)),patch.object(cr,'control_procs',return_value=[123]):
            self.assertFalse(cr.check_start_history(None,None)[0])

import test_admission as ta
class FreshRunnerIntegration(ta.StartIntegration):
    def setUp(self):
        super().setUp()
        self.w.t.update(status='CREATED',started_epoch=None,stopped_epoch=None,orders=[],positions=[],open_positions=0,decision_count=0)
        self.cfg_obj['baseline_started_epoch']=None
        self.cfg_path.write_text(json.dumps(self.cfg_obj))
    def launch(self,*args,**kwargs):
        with patch.object(tc,'PREV_STARTED',None):
            return super().launch(*args,**kwargs)

if __name__=='__main__':unittest.main(verbosity=2)
