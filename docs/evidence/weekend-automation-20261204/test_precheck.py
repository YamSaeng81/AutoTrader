import datetime as dt,pathlib,runpy,unittest
m=runpy.run_path(str(pathlib.Path(__file__).with_name('precheck.py')),run_name='test_import')

class Gate(unittest.TestCase):
    def check(self,agents,done=False,now=None):
        return m['admit'](now or dt.datetime(2026,12,5,tzinfo=dt.timezone.utc),agents,'mine',done)
    def test_fresh_workspace(self):self.assertTrue(self.check([]))
    def test_idle_or_done(self):
        for state in ('done','idle'):self.assertTrue(self.check([{'worktreeId':'mine','state':state}]))
    def test_working_skips(self):self.assertFalse(self.check([{'worktreeId':'mine','state':'working'}]))
    def test_unknown_state_skips(self):self.assertFalse(self.check([{'worktreeId':'mine'}]))
    def test_different_workspace_does_not_block(self):self.assertTrue(self.check([{'worktreeId':'other','state':'working'}]))
    def test_malformed_inventory_skips(self):
        for x in (None,{},[None]):self.assertFalse(self.check(x))
    def test_completed_work_skips(self):self.assertFalse(self.check([],True))
    def test_expired_skips(self):self.assertFalse(self.check([],now=m['END']))
    def test_naive_clock_skips(self):self.assertFalse(self.check([],now=dt.datetime(2026,12,5)))

if __name__=='__main__':unittest.main(verbosity=2)
