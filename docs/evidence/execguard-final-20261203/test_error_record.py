"""Synthetic control-response logging failures must not turn a known HOLD into another POST."""
import os,pathlib,sys,json,unittest
from unittest.mock import patch
R=pathlib.Path(__file__).resolve().parent
SRC=pathlib.Path(os.environ.get('MONITOR_SRC',str(R.parent/'claude-execcheck-r5-20261203/adopt-r5')))
sys.path.insert(0,str(SRC));import test_expected as te
rows=[]
class RecordFailure(te.ExpectedBase):
    def tearDown(self):
        rows.append({'case':self.id(),'posts':self.raw(),'hold':self.hold()})
        (R/os.environ.get('RESULT_NAME','record-counterexample.json')).write_text(json.dumps(rows,indent=2)+'\n')
        super().tearDown()
    def test_known_503_does_not_escalate_when_error_record_fails(self):
        cfg,ctx,k=self.armed();self.cap_stale();self.reject(te.base.STOP,te.rejected(503,None))
        original=te.base.record
        def record(p,v):
            if pathlib.Path(p).name=='stop-error.json':raise OSError('SYNTHETIC_RECORD_FAILURE')
            return original(p,v)
        with patch.object(te.base,'record',record):exc=self.run_guarded(cfg,ctx,k)
        self.assertIsInstance(exc,te.cm.Hold)
        self.assertEqual(self.raw(),[te.STOP_Q])
    def test_known_409_does_not_escalate_when_error_record_fails(self):
        cfg,ctx,k=self.armed();self.cap_stale();self.reject(te.base.STOP,te.rejected(409,'CONFLICT'))
        original=te.base.record
        def record(p,v):
            if pathlib.Path(p).name=='stop-error.json':raise OSError('SYNTHETIC_RECORD_FAILURE')
            return original(p,v)
        with patch.object(te.base,'record',record):exc=self.run_guarded(cfg,ctx,k)
        self.assertIsInstance(exc,te.cm.Hold)
        self.assertEqual(self.raw(),[te.STOP_Q])
    def test_hold_block_write_failure_does_not_fallback(self):
        cfg,ctx,k=self.armed();self.cap_stale();self.reject(te.base.STOP,te.rejected(503,None))
        with patch.object(te.base,'block_entries',side_effect=OSError('SYNTHETIC_BLOCK_RECORD_FAILURE')):exc=self.run_guarded(cfg,ctx,k)
        self.assertIsInstance(exc,te.cm.Hold)
        self.assertEqual(self.raw(),[te.STOP_Q])
    def test_emergency_rejection_stays_hold_on_record_failure(self):
        cfg,ctx,k=self.armed();self.cap_stale();self.w.stop_effect=False
        self.reject(te.base.EMERGENCY,te.rejected(503,None));original=te.base.record
        def record(p,v):
            if pathlib.Path(p).name=='emergency-stop-error.json':raise OSError('SYNTHETIC_RECORD_FAILURE')
            return original(p,v)
        with patch.object(te.base,'record',record):exc=self.run_guarded(cfg,ctx,k)
        self.assertIsInstance(exc,te.cm.Hold)
        self.assertEqual(self.raw(),[te.STOP_Q,te.EMERG_Q])
if __name__=='__main__':unittest.main(verbosity=2)
