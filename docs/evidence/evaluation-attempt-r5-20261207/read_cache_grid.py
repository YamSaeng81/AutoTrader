"""One bounded read of stored H4/D1 time grids and migration version; no fetch/backfill."""
import json,pathlib,runpy
R=pathlib.Path(__file__).resolve().parent
m=runpy.run_path(str(R.parent/'monday-resume-20261207/read_runtime.py'),run_name='cache_import')
control=m['control'];control.ROOT=R
SQL="""BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL TIME ZONE 'UTC';
WITH frames(tf,period) AS (VALUES ('H4',14400),('D1',86400)), sampled AS (
 SELECT f.tf,f.period,c.time FROM frames f CROSS JOIN LATERAL (
  SELECT time FROM market_data_cache WHERE timeframe=f.tf AND time>=statement_timestamp()-interval '14 days'
  ORDER BY time DESC LIMIT 5000) c)
SELECT json_build_object('at',statement_timestamp(),'read_only',current_setting('transaction_read_only'),
 'v97_rows',(SELECT count(*) FROM flyway_schema_history WHERE version='97'),
 'latest_successful_version',(SELECT max(version::integer) FROM flyway_schema_history WHERE success),
 'frames',(SELECT json_agg(json_build_object('timeframe',f.tf,'sample_rows',(SELECT count(*) FROM sampled s WHERE s.tf=f.tf),
  'off_utc_grid',(SELECT count(*) FROM sampled s WHERE s.tf=f.tf AND mod(extract(epoch from s.time),f.period)<>0),
  'min_time',(SELECT min(time) FROM sampled s WHERE s.tf=f.tf),'max_time',(SELECT max(time) FROM sampled s WHERE s.tf=f.tf))) FROM frames f));
COMMIT;"""
REMOTE="""import json,pathlib,sys
sys.path.insert(0,str(pathlib.Path.home()/'work-batches/ui-adopt-rollout-20261202-r1'));import ui_worker as w
c=json.load(sys.stdin);before=w.info('autotrader-backend-1')
if w.run(['git','rev-parse','HEAD']).decode().strip()!='bf2514f5a6cf79196c5ad65de667baf5ebd27497':raise RuntimeError('SOURCE_PIN_CHANGED')
if before['image']!='sha256:f6ef5ba9e1c923eb35b0ff356b040d440566ab01fa70fd32d2e5f07601674194':raise RuntimeError('IMAGE_PIN_CHANGED')
v=json.loads(w.m.sql_query(c['sql']))
if w.info('autotrader-backend-1')!=before:raise RuntimeError('RUNTIME_CHANGED')
print(json.dumps({'backend':before,'result':v,'scope':'latest up to 5000 stored rows per timeframe within 14 days; not an exchange specification'}))
"""
if __name__=='__main__':
    raw=control.call(REMOTE,json.dumps({'sql':SQL}).encode(),label='cache-grid')
    (R/'cache-grid-result.json').write_bytes(raw);print(raw.decode())
