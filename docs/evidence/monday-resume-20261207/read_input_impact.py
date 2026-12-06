"""Bounded six-market read; no candle fetch/backfill, settings or trading controls."""
import json,pathlib,runpy
ROOT=pathlib.Path(__file__).resolve().parent
m=runpy.run_path(str(ROOT/'read_runtime.py'),run_name='impact_import')
control=m['control'];control.ROOT=ROOT
SQL="""BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL TIME ZONE 'UTC';
WITH targets(coin) AS (VALUES ('KRW-WLFI'),('KRW-BREV'),('KRW-COMP'),('KRW-BSV'),('KRW-XCN'),('KRW-EUL'))
SELECT json_build_object('at',statement_timestamp(),'read_only',current_setting('transaction_read_only'),
 'dynamic',(SELECT json_build_object('status',status,'mode',trading_mode,'watchlist',watchlist_json,'refreshed_at',watchlist_refreshed_at) FROM dynamic_session WHERE id=94),
 'live203',(SELECT json_build_object('status',status,'coin',coin_pair) FROM live_trading_session WHERE id=203),
 'markets',(SELECT json_agg(json_build_object('coin',t.coin,
  'last_eval',(SELECT json_build_object('at',l.created_at,'closed_time',l.indicators_json->>'closedCandleTime','signal',l.signal)
    FROM strategy_log l WHERE l.session_type='DYNAMIC' AND l.session_id=94 AND l.coin_pair=t.coin
    AND l.created_at>=TIMESTAMPTZ '2026-12-04 05:16:51.421692Z' ORDER BY l.created_at DESC LIMIT 1),
  'last_closed_cached',(SELECT max(c.time) FROM market_data_cache c WHERE c.coin_pair=t.coin AND c.timeframe='H1' AND c.time < date_trunc('hour',statement_timestamp())),
  'closed_rows_last_6h',(SELECT count(DISTINCT c.time) FROM market_data_cache c WHERE c.coin_pair=t.coin AND c.timeframe='H1'
     AND c.time>=date_trunc('hour',statement_timestamp())-interval '6 hours' AND c.time<date_trunc('hour',statement_timestamp())))) FROM targets t));
COMMIT;"""
REMOTE=r'''
import json,pathlib,subprocess,sys
sys.path.insert(0,str(pathlib.Path.home()/'work-batches/ui-adopt-rollout-20261202-r1'));import ui_worker as w
c=json.load(sys.stdin);before=w.info('autotrader-backend-1')
if w.run(['git','rev-parse','HEAD']).decode().strip()!='bf2514f5a6cf79196c5ad65de667baf5ebd27497':raise RuntimeError('SOURCE_PIN_CHANGED')
if before['image']!='sha256:f6ef5ba9e1c923eb35b0ff356b040d440566ab01fa70fd32d2e5f07601674194':raise RuntimeError('IMAGE_PIN_CHANGED')
data=json.loads(w.m.sql_query(c['sql']))
p=subprocess.run(['docker','logs','--timestamps','--since',before['started'],'autotrader-backend-1'],capture_output=True,timeout=35)
if p.returncode:raise RuntimeError('LOG_READ_FAILED')
raw=p.stdout+b'\n'+p.stderr
if len(raw)>64*1024*1024:raise RuntimeError('LOG_SCOPE_EXCEEDED')
lines=sorted(raw.decode('utf-8').splitlines(),key=lambda s:s.split()[0] if s.split() else '')
selected={}
for line in lines:
 if 'id=94 ' in line or 'id=94,' in line:
  for label,needle in [('scan','SCANNING 시작:'),('shortage','캔들부족 내역:')]:
   if needle in line:selected[label]=line
 if 'CandleFreshnessGuard - ' in line and ('판정 재개' in line or '판정 불가' in line):
  for coin in ['WLFI','BREV','COMP','BSV','XCN','EUL']:
   if 'KRW-'+coin+':H1' in line:selected[coin]=line
if w.info('autotrader-backend-1')!=before:raise RuntimeError('RUNTIME_CHANGED_DURING_READ')
print(json.dumps({'backend':before,'db':data,'latest_selected_log_lines':selected,'log_bytes':len(raw),'log_scope_start':before['started']}))
'''
if __name__=='__main__':
    raw=control.call(REMOTE,json.dumps({'sql':SQL}).encode(),label='input-impact')
    (ROOT/'input-impact.json').write_bytes(raw)
    print(raw.decode())
