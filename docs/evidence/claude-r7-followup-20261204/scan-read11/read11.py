"""read11 — input-sl-review-20261203/read.py 의 새 사본(원본 불변). 바뀐 것은 #94 스캔 줄 수집뿐이다.
- 스캔 줄은 scan11.py 로 11칸 정확한 이름을 수집한다(정상0·누락·null/형식오류·중복·한 줄 잘림 구분, 0 으로 채우지 않음).
- 원격 코드 = scan11.py 원문 + EXPECTED_HEAD + REMOTE. 출력에 scan_collection(수집 범위·건수·이전 원천 5칸 한계)과
  scan_parser_sha256 을 더한다.
- 원격 HEAD 고정값을 운영 source bf2514f5a 로 바꿨다(원본은 b2da889c). 실행 전 총괄이 이 고정값의 뜻을 확인한다.
- 서버 실행은 Codex 몫이다. 이 사본은 로컬에서 컴파일·파서 시험만 했다.
Read existing current-container logs and count-only session metadata; no outbound exchange calls."""
import hashlib,json,pathlib,sys
R=pathlib.Path(__file__).resolve().parent
EXPECTED_HEAD='bf2514f5a6cf79196c5ad65de667baf5ebd27497'
SCAN11=(R/'scan11.py').read_bytes().decode('utf-8')
sys.path.insert(0,str(R.parent/'ui-adopt-rollout-20261202'))
import control
control.ROOT=R
REMOTE=r'''import collections,hashlib,json,pathlib,re,subprocess,sys
h=pathlib.Path.home()/'work-batches';sys.path.insert(0,str(h/'ui-adopt-rollout-20261202-r1'));import ui_worker as w
if w.run(['git','rev-parse','HEAD']).decode().strip()!=EXPECTED_HEAD:raise RuntimeError('SOURCE_CHANGED')
be=w.info('autotrader-backend-1')
p=subprocess.run(['docker','logs','--timestamps','--since',be['started'],'autotrader-backend-1'],capture_output=True,timeout=35)
if p.returncode:raise RuntimeError('LOG_READ_FAILED')
raw=p.stdout+b'\n'+p.stderr
if len(raw)>64*1024*1024:raise RuntimeError('LOG_LIMIT_EXCEEDED')
lines=sorted([x for x in raw.decode('utf-8','replace').splitlines() if x.strip()],key=lambda x:x.split()[0])
guard={};guard_events=[];scan_lines=[];protection=[];counts=collections.Counter()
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
 if scan11_is_scan_line(line):scan_lines.append(line)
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
scan=scan11_collect(scan_lines,94)
sql="""SELECT json_build_object('at',clock_timestamp(),'session',(SELECT json_build_object('id',id,'status',status,'mode',trading_mode,'scan_state',scan_state,'watchlist_json',watchlist_json,'watchlist_refreshed_at',watchlist_refreshed_at) FROM dynamic_session WHERE id=94),'open_positions',(SELECT count(*) FROM position WHERE status IN ('OPEN','CLOSING') AND ((session_kind='LIVE' AND session_id=203) OR (session_kind='DYNAMIC' AND session_id=94))));"""
print(json.dumps({'at':w.now(),'backend':be,'log_window':{'since':be['started'],'first':lines[0].split()[0] if lines else None,'last':lines[-1].split()[0] if lines else None,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'capture_scope':'current container only'},'guards':guard,'guard_events':guard_events,'dyn94_scans':scan['dyn94_scans'],'scan_collection':scan['scan_collection'],'protection_events':protection,'protection_counts':dict(counts),'db':json.loads(w.m.sql_query(sql)),'health':w.get('trading/health/exchange')}))
'''
CODE=SCAN11+'\nEXPECTED_HEAD=%r\n' % EXPECTED_HEAD+REMOTE
if __name__=='__main__':
    # Keep remote shell command short and quoting independent of source text.
    raw=control.call("import json,sys;exec(compile(json.load(sys.stdin)['code'],'readonly-input-sl','exec'))",json.dumps({'code':CODE}).encode(),label='scan-read11')
    v=json.loads(raw)
    v['scan_parser_sha256']=hashlib.sha256(SCAN11.encode('utf-8')).hexdigest()
    print(json.dumps(v,ensure_ascii=False))
