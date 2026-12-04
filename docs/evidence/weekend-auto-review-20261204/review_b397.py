"""Claude probes @ b397e278: consumed-state reporting on second runner. No network."""
import pathlib, unittest
import test_offline_gate as T
class P(T.RunnerFailureReport):
    def test_Q12_already_consumed_reported_unknown(self):
        from runner_candidate import FileOnlyRunner
        parent=pathlib.Path(self.tmp.name).resolve()
        a=FileOnlyRunner(parent,self.raw,self.ap,self.gate,self.clock,expected_parent=parent); a.prepare()
        b=FileOnlyRunner(parent,self.raw,self.ap,self.gate,self.clock,expected_parent=parent)
        try: b.prepare()
        except Exception as e: print('Q12',type(e).__name__,e)
        print('Q12 last_failure',b.last_failure)
        self.assertIsNone(b.last_failure['consumed'])
if __name__=='__main__': unittest.main(verbosity=2,defaultTest='P')
