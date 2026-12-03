"""Read existing current-container logs and count-only session metadata; no outbound exchange calls."""
import json,pathlib,sys
R=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(R.parent/'ui-adopt-rollout-20261202'))
import control
control.ROOT=R
CODE=r'''import collections,hashlib,json,pathlib,re,subprocess,sys
h=pathlib.Path.home()/'work-batches';sys.path.insert(0,str(h/'ui-adopt-rollout-20261202-r1'));import ui_worker as w
if w.run(['git','rev-parse','HEAD']).decode().strip()!='b2da889cdabef3cc068e87b8db08f6eb3745f2dd':raise RuntimeError('SOURCE_CHANGED')
be=w.info('autotrader-backend-1')
p=subprocess.run(['docker','logs','--timestamps','--since',be['started'],'autotrader-backend-1'],capture_output=True,timeout=35)
if p.returncode:raise RuntimeError('LOG_READ_FAILED')
raw=p.stdout+b'\n'+p.stderr
if len(raw)>64*1024*1024:raise RuntimeError('LOG_LIMIT_EXCEEDED')
lines=sorted([x for x in raw.decode('utf-8','replace').splitlines() if x.strip()],key=lambda x:x.split()[0])
guard={};guard_events=[];scans=[];protection=[];counts=collections.Counter()
for line in lines:
 at=line.split()[0]
 if 'CandleFreshnessGuard - ' in line:
  m=re.search(r'\[캔들 최신성\] (\S+) (판정 불가|판정 재개)',line)
  if m:
   problem='MISSING_SLOTS' if re.search(r'결측 \d+칸',line) else 'LATEST_CLOSED_MISSING' if '최신 완료 봉 없음' in line else 'OTHER'
   slots=re.search(r'결측 (\d+)칸\(허용 (\d+)\)',line)
   e={'at':at,'key':m[1],'state':'OPEN_AT_LAST_LOG' if m[2]=='판정 불가' else 'RECOVERED_AT_LAST_LOG','problem':problem}
   if slots:e.update(missing=int(slots[1]),allowed=int(slots[2]))
   guard_events.append(e);guard[m[1]]=e
 if '[Dynamic] SCANNING 완료:' in line and re.search(r'\bid=94\b',line):
  metrics=dict((k,int(v)) for k,v in re.findall(r'(캔들부족|캔들미갱신|HOLD|SELL|레짐|EMA200차단|BTC게이트|블랙스완|BUY)=(\d+)',line))
  m=re.search(r'감시 (\d+)개',line)
  scans.append({'at':at,'watched':int(m[1]) if m else None,'metrics':metrics})
 if 'LiveTradingService - ' in line and '[§9]' in line:
  kind=None
  for fragment,code in [('REST ticker fallback 활성화','FALLBACK_ENABLED'),('REST ticker fallback 비활성화','FALLBACK_DISABLED_WS_RESUMED'),('REST ticker fallback 실패','FALLBACK_FETCH_FAILED'),('SL 미점검 경고','LIVE_SL_STALE'),('REST 강제 시세 갱신 실패','LIVE_FORCE_REFRESH_FAILED')]:
   if fragment in line:kind=code;break
  if kind:protection.append({'at':at,'kind':kind});counts[kind]+=1
 if 'DynamicTradingService - ' in line and '[Dynamic][§9]' in line:
  m=re.search(r'sessionId=(\d+)',line)
  if m and m[1]=='94':
   e={'at':at,'kind':'DYNAMIC_SL_STALE','session_id':94,'rest_success':None,'subscribed':None}
   e['rest_success']=True if 'REST강제갱신=성공' in line else False if 'REST강제갱신=실패' in line else None
   e['subscribed']=True if 'WS구독=있음' in line else False if 'WS구독=없음' in line else None
   protection.append(e);counts[e['kind']]+=1
sql="""SELECT json_build_object('at',clock_timestamp(),'session',(SELECT json_build_object('id',id,'status',status,'mode',trading_mode,'scan_state',scan_state,'watchlist_json',watchlist_json,'watchlist_refreshed_at',watchlist_refreshed_at) FROM dynamic_session WHERE id=94),'open_positions',(SELECT count(*) FROM position WHERE status IN ('OPEN','CLOSING') AND ((session_kind='LIVE' AND session_id=203) OR (session_kind='DYNAMIC' AND session_id=94))));"""
print(json.dumps({'at':w.now(),'backend':be,'log_window':{'since':be['started'],'first':lines[0].split()[0] if lines else None,'last':lines[-1].split()[0] if lines else None,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'capture_scope':'current container only'},'guards':guard,'guard_events':guard_events,'dyn94_scans':scans,'protection_events':protection,'protection_counts':dict(counts),'db':json.loads(w.m.sql_query(sql)),'health':w.get('trading/health/exchange')}))
'''
if __name__=='__main__':
    # Keep remote shell command short and quoting independent of source text.
    raw=control.call("import json,sys;exec(compile(json.load(sys.stdin)['code'],'readonly-input-sl','exec'))",json.dumps({'code':CODE}).encode(),label='input-sl-read')
    v=json.loads(raw)
    print(json.dumps(v,ensure_ascii=False))
