import datetime as dt,pathlib,runpy,unittest,hashlib,tempfile,types,os,json
m=runpy.run_path(str(pathlib.Path(__file__).with_name('weekend_observer.py')),run_name='test_import')

class Schedule(unittest.TestCase):
    def test_end_monday(self):
        end=dt.datetime.fromtimestamp(m['END'],dt.timezone(dt.timedelta(hours=9)))
        self.assertEqual(end.isoformat(),'2026-12-07T08:10:00+09:00')
        self.assertEqual(end.weekday(),0)
    def test_predecessor_boundary(self):
        self.assertEqual(dt.datetime.fromtimestamp(m['START'],dt.timezone(dt.timedelta(hours=9))).isoformat(),'2026-12-05T08:40:00+09:00')
    def test_report_schedule(self):
        self.assertEqual(len(m['REPORTS']),4)
        for tag,at in m['REPORTS']:
            k=dt.datetime.fromtimestamp(at,dt.timezone(dt.timedelta(hours=9)))
            self.assertEqual(k.strftime('%Y%m%d'),tag[:8])
            self.assertEqual(k.strftime('%H:%M'),tag[-4:-2]+':14')
            self.assertTrue(m['START']<at<m['END'])
    def test_completed_and_absent(self):
        self.assertTrue(m['previous_ready']({'status':'OBSERVATIONS_FINISHED_REQUIRES_REVIEW'},False))
    def test_does_not_overlap(self):
        for state in (True,None,0):
            self.assertFalse(m['previous_ready']({'status':'OBSERVATIONS_FINISHED_REQUIRES_REVIEW'},state))
    def test_failed_or_missing_predecessor(self):
        for v in (None,{},[],{'status':'ERROR'},{'status':'RUNNING'}):
            self.assertFalse(m['previous_ready'](v,False))

class ReusedLoop(unittest.TestCase):
    def source(self):
        p=pathlib.Path(__file__).resolve().parent.parent/'input-integrity-deploy-20261204/day_observer.py'
        b=p.read_bytes();self.assertEqual(hashlib.sha256(b).hexdigest(),m['BASE_SHA'])
        return b.decode('utf-8')
    def execute(self,root,fail=False):
        times=iter([0,0,2]);saved=[]
        def snapshot():
            if fail:raise RuntimeError('TEST_READ_FAILURE')
            return {'alerts':['INPUT_GUARD_OPEN_AT_LAST_LOG']}
        base=types.SimpleNamespace(ROOT=pathlib.Path(root),END=1,REPORTS=[],os=os,json=json,dt=dt,
            time=types.SimpleNamespace(time=lambda:next(times),monotonic=lambda:0,sleep=lambda _:None),
            w=types.SimpleNamespace(now=lambda:'1970-01-01T00:00:00Z'),snapshot=snapshot,
            save=lambda n,v:saved.append((n,v)))
        m['install_main'](base,self.source());base.main()
        return dict(saved),json.loads((pathlib.Path(root)/'state.json').read_bytes())
    def test_real_main_sample_and_finish(self):
        with tempfile.TemporaryDirectory() as t:
            saved,state=self.execute(t)
            self.assertEqual(saved['final.json']['samples'],1)
            self.assertEqual(saved['final.json']['alert_samples'],1)
            self.assertEqual(state['read_errors'],0)
            self.assertEqual(saved['final.json']['trading_controls'],0)
    def test_read_failure_not_zero_success(self):
        with tempfile.TemporaryDirectory() as t:
            saved,state=self.execute(t,True)
            self.assertNotIn('sample-0001.json',saved)
            self.assertTrue(saved['sample-0001-error.json']['values_not_assumed_zero'])
            self.assertEqual(state['read_errors'],1)
    def test_changed_loop_rejected(self):
        with self.assertRaisesRegex(RuntimeError,'SAMPLE_INTERVAL_SOURCE_CHANGED'):
            m['install_main'](types.SimpleNamespace(),self.source().replace('time.monotonic()-last>=300','False'))

if __name__=='__main__':unittest.main(verbosity=2)
