"""Bounded historical lease rows and retained system logs; read-only, no exchange/API controls."""
import json,pathlib,sys
R=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(R.parent/'ui-adopt-rollout-20261202'));import control
control.ROOT=R
CODE=r'''import datetime as dt,hashlib,json,pathlib,re,sys
h=pathlib.Path.home()/'work-batches';sys.path.insert(0,str(h/'ui-adopt-rollout-20261202-r1'));import ui_worker as w
root=h/'pair94-cont-20261202-r2';p=root/'01-DYNAMIC-94/observer-output/lease.jsonl'
raw=p.read_bytes();rows=[];tail=[]
for line in raw.splitlines():
 r=json.loads(line);a=r.get('at')
 if type(a) not in (int,float):raise RuntimeError('LEASE_TIME_INVALID')
 record={k:r.get(k) for k in ['at','ok','first_grant','code','remaining_seconds']}
 if 1796262542 <= a <= 1796269738:rows.append(record)
 if 1796270437 <= a <= 1796270480:tail.append(record)
holdpath=root/'01-DYNAMIC-94/observer-output/hold.json';hold=json.loads(holdpath.read_bytes())
v={'at':w.now(),'lease_records':{'pair94-cont-20261202-r2':{'rows':rows,'tail_rows':tail,'whole_file_sha256':hashlib.sha256(raw).hexdigest(),'selected_epoch_range':[1796262542,1796269738]}},'hold':{'pair94-cont-20261202-r2':{k:hold.get(k) for k in ['at','reason']}},'retained_logs':[]}
base=w.APP/'logs/backend'
for name in ['system.2026-12-02.log','system.2026-12-03.log','system.log']:
 p=base/name
 if not p.exists():v['retained_logs'].append({'name':name,'exists':False});continue
 if p.is_symlink() or not p.is_file() or p.stat().st_size>128*1024*1024:raise RuntimeError('LOG_PATH_OR_LIMIT')
 digest=hashlib.sha256();events=[];anchor=[];first=None;last=None
 with p.open('rb') as f:
  for line in f:
   digest.update(line);s=line.decode('utf-8','replace')
   m=re.match(r'(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3}) ',s)
   if not m:continue
   t=m[1];first=first or t;last=t
   axis='UTC_MATCH_N03' if '2026-12-02 14:55:00' <= t <= '2026-12-02 15:10:00.999' else 'KST_CANDIDATE' if '2026-12-02 23:55:00' <= t <= '2026-12-03 00:10:00.999' else None
   if axis is None or '[§9]' not in s:continue
   code=None
   for fragment,c in [('REST ticker fallback 활성화','FALLBACK_ENABLED'),('REST ticker fallback 비활성화','FALLBACK_DISABLED_WS_RESUMED'),('REST ticker fallback 실패','FALLBACK_FETCH_FAILED'),('SL 미점검 경고','LIVE_SL_STALE'),('SL 미점검 세션 강제 복구 실패','FORCE_REFRESH_FAILED'),('실시간 SL 미점검 강제 복구 실패','DYNAMIC_FORCE_REFRESH_FAILED'),('[Dynamic][§9] SL 미점검','DYNAMIC_SL_STALE')]:
    if fragment in s:code=c;break
   if code is None:continue
   e={'logged_at_without_zone':t,'candidate_axis':axis,'code':code}
   if code=='FALLBACK_ENABLED':
    n=re.search(r'감시 코인 (\d+)개',s);e['watched_coins']=int(n[1]) if n else None
   if t=='2026-12-02 15:01:18.357' and code=='FALLBACK_FETCH_FAILED':anchor.append(t)
   events.append(e)
 v['retained_logs'].append({'name':name,'exists':True,'bytes':p.stat().st_size,'read_sha256':digest.hexdigest(),'first_logged_at_without_zone':first,'last_logged_at_without_zone':last,'n03_exact_failure_anchor':anchor,'events':events})
print(json.dumps(v))
'''
if __name__=='__main__':
 raw=control.call("import json,sys;exec(compile(json.load(sys.stdin)['code'],'historical-read','exec'))",json.dumps({'code':CODE}).encode(),label='history-read')
 v=json.loads(raw)
 print(json.dumps({'at':v['at'],'lease_rows':{k:len(r['rows']) for k,r in v['lease_records'].items()},'tail_rows':{k:r['tail_rows'] for k,r in v['lease_records'].items()},'retained_logs':v['retained_logs']},ensure_ascii=False))
