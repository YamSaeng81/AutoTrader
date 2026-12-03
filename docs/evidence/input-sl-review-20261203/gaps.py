"""Locate WLFI cached H1 missing timestamps; never requests or writes candles."""
import json,pathlib,sys
R=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(R.parent/'ui-adopt-rollout-20261202'));import control
control.ROOT=R
SQL="""BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY;
WITH recent AS (SELECT time FROM market_data_cache WHERE coin_pair='KRW-WLFI' AND timeframe='H1' ORDER BY time DESC LIMIT 500),
closed AS (SELECT time FROM recent WHERE time+interval '1 hour'<=transaction_timestamp()),
ordered AS (SELECT time,lag(time) OVER(ORDER BY time) AS prev FROM closed),
gaps AS (SELECT generate_series(prev+interval '1 hour',time-interval '1 hour',interval '1 hour') AS missing_at FROM ordered WHERE time-prev>interval '1 hour')
SELECT json_build_object('at',clock_timestamp(),'coin','KRW-WLFI','timeframe','H1','cache_limit',500,
'closed_rows',(SELECT count(*) FROM closed),'first',(SELECT min(time) FROM closed),'last',(SELECT max(time) FROM closed),
'missing_slots',(SELECT coalesce(json_agg(missing_at ORDER BY missing_at),'[]'::json) FROM gaps));
ROLLBACK;"""
CODE=r'''import hashlib,json,pathlib,re,subprocess,sys
h=pathlib.Path.home()/'work-batches';sys.path.insert(0,str(h/'ui-adopt-rollout-20261202-r1'));import ui_worker as w
if w.run(['git','rev-parse','HEAD']).decode().strip()!='b2da889cdabef3cc068e87b8db08f6eb3745f2dd':raise RuntimeError('SOURCE_CHANGED')
q=json.load(sys.stdin);db=json.loads(w.m.sql_query(q['sql']));be=w.info('autotrader-backend-1')
p=subprocess.run(['docker','logs','--timestamps','--since',be['started'],'autotrader-backend-1'],capture_output=True,timeout=35)
if p.returncode:raise RuntimeError('LOG_READ_FAILED')
raw=p.stdout+bytes([10])+p.stderr
if len(raw)>64*1024*1024:raise RuntimeError('LOG_LIMIT_EXCEEDED')
events=[]
for line in raw.decode('utf-8','replace').splitlines():
 if '[결측 재수집] KRW-WLFI:H1' not in line:continue
 kind='ABSENT_AT_EXCHANGE_QUERY' if '거래소에도 봉이 없다' in line else 'BACKFILL_FILLED' if '다시 받아 채웠다' in line else 'FETCH_FAILED' if '수집 실패' in line else 'OTHER'
 if kind=='OTHER':continue
 events.append({'at':line.split()[0],'kind':kind,'times_utc':re.findall(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z',line),'count':int(re.search(r'(\d+)칸',line)[1]) if re.search(r'(\d+)칸',line) else None})
print(json.dumps({'at':w.now(),'db':db,'backfill_log_events':events,'log_sha256':hashlib.sha256(raw).hexdigest(),'since':be['started']}))
'''
if __name__=='__main__':
 print(control.call(CODE,json.dumps({'sql':SQL}).encode(),label='wlfi-gap-read').decode())
