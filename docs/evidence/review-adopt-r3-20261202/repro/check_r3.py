"""총괄 재현(review-adopt-r2-20261202/check.py) 사본 — 대상 폴더·출력 이름만 바꿀 수 있게 했다. 외부 호출 0, 합성 IO만.

원문과 다른 점(원문은 check_reviewer_original.py 로 바이트 그대로 보존):
- ADOPT_SRC 환경 변수: 가져올 감시 원문 폴더(기본 adopt-r2 — 원문과 같다). OUT_NAME: 결과 JSON 이름.
- 수정본은 새 실행을 만나면 정지 없이 보류(cm.Hold)로 끝난다. 원문은 Abort 만 잡으므로 Hold 도 같은 자리에서 잡는다.
  POST 목록 단언([STOP] 뿐이어야 함)은 원문 그대로다. Hold 가 났으면 hold.json 의 사유와 비상 정지 0 을 함께 남긴다.
- 원문의 제출 체크섬(adopt-boundary-20261202/SHA256SUMS) 대조도 그대로 한다(과거 제출 불변 확인).
"""
import hashlib,json,os,pathlib,sys,unittest
from unittest.mock import patch
ROOT=pathlib.Path(__file__).resolve().parent
EVID=ROOT.parent.parent
SUB=EVID/'adopt-boundary-20261202'
SRC=pathlib.Path(os.environ.get('ADOPT_SRC',str(SUB/'adopt-r2'))).resolve()
OUT_NAME=os.environ.get('OUT_NAME','escalation-result.json')
sys.path.insert(0,str(SRC))
import test_adopt as a
assert pathlib.Path(a.cm.__file__).resolve().parent==SRC, a.cm.__file__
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
        ended='RETURNED'
        try:
            with patch.object(a.base,'api',api),patch.object(a.base,'wait_status',return_value='RUNNING'),patch.object(a.cm,'pins_ok',return_value=True):
                a.cm.conclude(out,cfg,ctx,'WATCHDOG_LOST',None)
        except Abort: ended='ABORT_ON_UNEXPECTED_POST'
        except a.cm.Hold as h: ended='HOLD:'+str(h)
        hold=json.loads((out/'hold.json').read_text()) if (out/'hold.json').exists() else None
        rows.append({'case':'restart_during_stop_confirmation','source':SRC.name,'ended':ended,'posts':calls,
                     'hold_reason':hold and hold['reason'],'stop_sent_by_this_monitor':hold and hold['stop_sent_by_this_monitor'],
                     'blocked':sorted(p.name for p in (self.dir/'blocks').glob('BLOCKED-*')) and True,'synthetic_only':True})
        (ROOT/OUT_NAME).write_text(json.dumps(rows,indent=2)+'\n')
        self.assertEqual([r['path'] for r in calls],[a.base.STOP], 'New execution must not receive emergency-stop')

if __name__=='__main__':
    checks=[]
    for line in (SUB/'SHA256SUMS').read_text().splitlines():
        if not line.strip(): continue
        expected,name=line.split(maxsplit=1);name=name.lstrip('*')
        p=SUB/name
        checks.append({'file':name,'match':p.is_file() and hashlib.sha256(p.read_bytes()).hexdigest()==expected})
    if not all(x['match'] for x in checks): raise SystemExit('HASH_MISMATCH')
    print('Manifest files matched:',len(checks),'source:',SRC,flush=True)
    unittest.main()
