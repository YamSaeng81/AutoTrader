"""Independent synthetic counterexamples. All IO uses submitted test doubles; no production."""
import json,pathlib,sys,tempfile,unittest
from unittest.mock import patch
ROOT=pathlib.Path(__file__).resolve().parent
import os  # 총괄 원문에서 바꾼 곳: 대상 사본·출력 파일명만 환경 변수로 받는다(시험 본문 불변)
SUB=(ROOT.parent.parent/os.environ['REPRO_SUB']).resolve();OUT_NAME='adopt-counterexamples-%s.json'%os.environ['REPRO_LABEL']
sys.path.insert(0,str(SUB));sys.dont_write_bytecode=True
import test_adopt as a
cm,cr,base=a.cm,a.cr,a.base
rows=[]

class RestartBoundaries(a.AdoptBase):
    def tearDown(self):
        rows.append({'case':self.id(),'control_posts':self.control_posts(),'lease_posts':len(self.lease_posts()),
                     'status':self.w.t['status'],'started_epoch':self.w.t['started_epoch']})
        (ROOT/OUT_NAME).write_text(json.dumps(rows,indent=2)+'\n')
        super().tearDown()

    def test_watchdog_does_not_stop_different_session_execution(self):
        self.launch()
        self.w.t['started_epoch']=a.USER_STARTED+600
        base.SLEEP=self.clock.sleep
        self.clock.sleep(base.WATCHDOG_STALE_SECONDS+5)
        cm.watchdog(str(self.folder/'observer-config.json'),max_loops=1)
        self.assertEqual(self.control_posts(),[],'Different execution must HOLD, not stop')

    def test_cap_stale_does_not_override_changed_start(self):
        self.launch()
        cfg=json.loads((self.folder/'observer-config.json').read_text())
        ctx=json.loads((self.out/'armed.json').read_text())['ctx']
        keeper=cm.make_keeper(cfg,self.out);keeper.granted_once=True
        self.w.t['started_epoch']=a.USER_STARTED+600
        self.w.cap_fail=True
        original=base.read
        def slow_read(since):
            result=original(since);self.clock.sleep(base.STALE_SECONDS+5);return result
        base.read=slow_read;base.SLEEP=self.clock.sleep
        try:cm.run_armed(cfg,ctx,self.out,{},keeper,max_loops=1)
        except RuntimeError:pass
        self.assertEqual(self.control_posts(),[],'Observed changed start must take priority over stale cap')

    def test_empty_lease_targets_are_not_admitted(self):
        root=self.make_root();cfg=json.loads((root/'run-config.json').read_text());reg=cr.load_registration(root,cfg)
        import lease_api
        original=lease_api.request
        def missing_target(method,*args,**kwargs):
            view=original(method,*args,**kwargs)
            if method=='GET':view['targets']=[]
            return view
        lease_api.request=missing_target
        ok,h=cr.check_adopt_history(root,cfg,reg,self.dir/a.PRED,self.dir/'prev',self.dir/'blocks')
        rows.append({'case':'empty_targets_preflight','accepted':ok,'checks':h['checks']})
        self.assertFalse(ok,'Missing target must not prove no valid lease')

class ProcessOwnership(unittest.TestCase):
    def test_control_process_ancestor_is_not_a_shell_wrapper(self):
        with tempfile.TemporaryDirectory() as d:
            proc=pathlib.Path(d)
            for pid,parent,cmd in [(1,0,b'/sbin/init'),(100,1,b'python3\0cont_monitor.py\0cfg'),(200,100,b'python3\0cont_runner.py')]:
                p=proc/str(pid);p.mkdir();(p/'cmdline').write_bytes(cmd)
                (p/'stat').write_text('%d (python) S %d 1 1 0'%(pid,parent))
            actual=cr.control_procs(200,proc)
            rows.append({'case':'actual_control_ancestor','found':actual,'expected':[100]})
            (ROOT/OUT_NAME).write_text(json.dumps(rows,indent=2)+'\n')
            self.assertEqual(actual,[100],'A control process parent must not be silently excluded')

if __name__=='__main__':unittest.main(verbosity=2)
