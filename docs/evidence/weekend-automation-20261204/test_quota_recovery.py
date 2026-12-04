import datetime as dt,pathlib,runpy,unittest,json,tempfile,types
from unittest.mock import patch
m=runpy.run_path(str(pathlib.Path(__file__).with_name('quota_recovery.py')))
cfg={'session_id':'known','retry_after_utc':'2026-12-04T09:49:00+00:00','displayed_reset':'6:49 PM'}
after=dt.datetime(2026,12,4,9,50,tzinfo=dt.timezone.utc)
screen="You've hit your usage limit. Try again at 6:49 PM.\nAsk Codex to do anything"

class Recovery(unittest.TestCase):
    def ok(self,now=after,state='error',sid='known',text=screen):
        return m['eligible'](now,cfg,{'state':state,'orcaSessionId':sid},text)
    def test_only_after_reset(self):self.assertTrue(self.ok())
    def test_before_reset(self):self.assertFalse(self.ok(now=after-dt.timedelta(minutes=2)))
    def test_wrong_agent(self):self.assertFalse(self.ok(sid='another'))
    def test_running_never_restarted(self):self.assertFalse(self.ok(state='working'))
    def test_unknown_state(self):self.assertFalse(self.ok(state='unknown'))
    def test_generic_error_not_quota(self):self.assertFalse(self.ok(text='error\nAsk Codex to do anything'))
    def test_quota_without_idle_prompt(self):self.assertFalse(self.ok(text="You've hit your usage limit"))
    def test_permission_menu_never_answered(self):self.assertFalse(self.ok(text=screen+'\nWould you like to run this command?'))
    def test_new_reset_time_not_assumed_cleared(self):self.assertFalse(self.ok(text=screen.replace('6:49 PM','10:49 PM')))

    def test_only_one_error_recovery_marker(self):
        agent={'orcaSessionId':'known','state':'error','worktreeId':'w','paneKey':'t:l'}
        responses=[{'ok':True,'result':{'terminals':[{'agentIdentity':'codex','tabId':'t','leafId':'l','handle':'term'}]}},
                   {'ok':True,'result':{'terminal':{'tail':screen.splitlines()}}}]
        def fake(*_a,**_k):
            return types.SimpleNamespace(returncode=0,stdout=json.dumps(responses[fake.calls%2]).encode())
        fake.calls=0
        def counted(*a,**k):
            r=fake(*a,**k);fake.calls+=1;return r
        with tempfile.TemporaryDirectory() as t,patch.object(m['subprocess'],'run',counted):
            self.assertTrue(m['admit_once'](t,'unused',{'workspace_id':'w'},[agent],cfg,after))
            self.assertFalse(m['admit_once'](t,'unused',{'workspace_id':'w'},[agent],cfg,after))
            self.assertEqual(len(list(pathlib.Path(t).glob('*.once.json'))),1)

    def test_live_worker_never_queried_or_restarted(self):
        def forbidden(*a,**k):raise AssertionError('UNEXPECTED_QUERY')
        agent={'orcaSessionId':'known','state':'working','worktreeId':'w'}
        with patch.object(m['subprocess'],'run',forbidden):
            self.assertFalse(m['admit_once']('unused','unused',{'workspace_id':'w'},[agent],cfg,after))

    def test_precheck_wait_does_not_call_orca(self):
        p=runpy.run_path(str(pathlib.Path(__file__).with_name('precheck.py')),run_name='test_import')
        main=p['main'];g=main.__globals__;old_r,old_dt=g['R'],g['dt']
        class Clock(dt.datetime):
            @classmethod
            def now(cls,tz=None):return dt.datetime(2026,12,4,7,58,tzinfo=dt.timezone.utc)
        with tempfile.TemporaryDirectory() as t:
            root=pathlib.Path(t);(root/'config.json').write_text(json.dumps({'core':{'quota_recovery':cfg}}))
            g['R']=root;g['dt']=types.SimpleNamespace(datetime=Clock,timezone=dt.timezone)
            try:
                with patch.object(p['subprocess'],'run',side_effect=AssertionError('ORCA_MUST_NOT_RUN_BEFORE_RESET')):
                    self.assertEqual(main('core'),1)
            finally:g['R'],g['dt']=old_r,old_dt

if __name__=='__main__':unittest.main(verbosity=2)
