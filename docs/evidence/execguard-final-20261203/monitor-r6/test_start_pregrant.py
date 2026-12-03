"""No implicit liquidation before this monitor has been admitted, including start races."""
import pathlib,sys,unittest
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
import test_admission as ta
cm,base=ta.cm,ta.base

class StartNotAdmitted(ta.Harness):
    mode='start'

    def assert_unliquidated(self):
        self.assertEqual(self.stops(),[])
        self.assertEqual(self.lease_posts(),[])
        self.assertEqual(self.w.t['open_positions'],1)
        self.assertTrue((self.out/'hold.json').is_file())

    def test_running_target_between_history_and_arm_is_held(self):
        self.w.t['status']='RUNNING';self.w.dyn_buy()
        with self.assertRaises(RuntimeError):cm.main(str(self.cfg_path),max_loops=1)
        self.assert_unliquidated()

    def test_observer_exception_before_first_grant_is_held(self):
        cfg,budget,reserve=cm.load_config(self.cfg_path)
        self.out.mkdir();ctx,view=cm.arm(cfg,budget,reserve,self.out)
        keeper=cm.make_keeper(cfg,self.out)
        self.w.t['status']='RUNNING';self.w.dyn_buy()
        with patch.object(cm,'loop',side_effect=RuntimeError('READ_FAILED')):
            with self.assertRaises(RuntimeError):cm.run_armed(cfg,ctx,self.out,view,keeper,max_loops=1)
        self.assert_unliquidated()

    def test_watchdog_before_first_grant_is_held(self):
        self.out.mkdir();base.record(self.out/'armed.json',{'mode':'start','ctx':{'since_iso':base.utc()}})
        base.beat(self.out)
        self.w.t['status']='RUNNING';self.w.dyn_buy()
        self.clock.sleep(base.WATCHDOG_STALE_SECONDS+5)
        self.assertEqual(cm.watchdog(str(self.cfg_path),max_loops=2),'HELD')
        self.assert_unliquidated()

if __name__=='__main__':unittest.main(verbosity=2)
