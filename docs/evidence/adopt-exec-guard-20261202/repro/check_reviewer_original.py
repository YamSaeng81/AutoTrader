"""Independent local review: hashes and actual stop/escalation code with synthetic IO only."""
import hashlib,json,pathlib,sys,unittest
from unittest.mock import patch
ROOT=pathlib.Path(__file__).resolve().parent
SUB=ROOT.parent/'adopt-boundary-20261202'
sys.path.insert(0,str(SUB/'adopt-r2'))
import test_adopt as a
rows=[]
class Abort(BaseException): pass
class Escalation(a.AdoptBase):
    def test_restart_during_stop_confirmation_must_not_emergency_stop_new_execution(self):
        root=self.make_root()
        cfg=json.loads((root/'run-config.json').read_text())
        cfg['output']=str(root/'output');cfg['block_dir']=str(self.dir/'blocks')
        out=root/'output';out.mkdir()
        ctx={'mode':'adopt','since_iso':'2026-12-02T03:42:47Z','baseline_order_ids':[1,2],
             'baseline_started_epoch':a.USER_STARTED,'adopted_started_epoch':a.USER_STARTED,
             'adopted_execution':{'kind':'DYNAMIC','id':94,'started_epoch':a.USER_STARTED}}
        calls=[]
        def api(method,path,*args,**kwargs):
            calls.append({'method':method,'path':path,'started_epoch':self.w.t['started_epoch']})
            if path==a.base.STOP:
                # Original execution stopped, user starts a new execution while confirmation is pending.
                self.w.t['started_epoch']=a.USER_STARTED+600
                self.w.t['status']='RUNNING'
                return {'id':94,'status':'STOPPED'}
            raise Abort()
        try:
            with patch.object(a.base,'api',api),patch.object(a.base,'wait_status',return_value='RUNNING'),patch.object(a.cm,'pins_ok',return_value=True):
                a.cm.conclude(out,cfg,ctx,'WATCHDOG_LOST',None)
        except Abort: pass
        rows.append({'case':'restart_during_stop_confirmation','posts':calls,'synthetic_only':True})
        (ROOT/'escalation-result.json').write_text(json.dumps(rows,indent=2)+'\n')
        self.assertEqual([r['path'] for r in calls],[a.base.STOP], 'New execution must not receive emergency-stop')

if __name__=='__main__':
    checks=[]
    for line in (SUB/'SHA256SUMS').read_text().splitlines():
        if not line.strip(): continue
        expected,name=line.split(maxsplit=1);name=name.lstrip('*')
        p=SUB/name
        checks.append({'file':name,'match':p.is_file() and hashlib.sha256(p.read_bytes()).hexdigest()==expected})
    (ROOT/'hash-check.json').write_text(json.dumps(checks,indent=2)+'\n')
    if not all(x['match'] for x in checks): raise SystemExit('HASH_MISMATCH')
    print('Manifest files matched:',len(checks),flush=True)
    unittest.main()
