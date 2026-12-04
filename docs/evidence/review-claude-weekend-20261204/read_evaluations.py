"""One bounded read: aggregate evaluation keys, no amounts/account/row IDs."""
import datetime as dt,hashlib,json,pathlib,re,sys
R=pathlib.Path(__file__).resolve().parent
E=R.parent
FIXED=E/'review-r7-followup-20261204/scan-read11-result.json'
PIN='d09eff018d9b155099e76c51111092b419ab545b6ab3341e1793b48b1bd1ee7e'
sys.path.insert(0,str(E/'ui-adopt-rollout-20261202'))
import control
control.ROOT=R

def bounds():
    raw=FIXED.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=PIN:raise RuntimeError('FIXED_SOURCE_CHANGED')
    v=json.loads(raw)
    def parse(s):
        return dt.datetime.fromisoformat(re.sub(r'(\.\d{6})\d+',r'\1',s).replace('Z','+00:00')).astimezone(dt.timezone.utc)
    start,end=parse(v['backend']['started']),parse(v['at'])
    if not dt.timedelta(0)<end-start<dt.timedelta(hours=1):raise RuntimeError('WINDOW_REJECTED')
    return start.replace(minute=0,second=0,microsecond=0).isoformat(),start.isoformat(),end.isoformat()

def sql():
    prior,start,end=bounds()
    return f"""BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL TIME ZONE 'UTC';
WITH scope AS MATERIALIZED (
 SELECT l.coin_pair,l.timeframe,l.ruleset_hash,l.signal,l.created_at,
        l.indicators_json->>'closedCandleTime' AS closed_time
 FROM strategy_log l JOIN dynamic_session s ON s.id=l.session_id AND s.id=94 AND s.trading_mode='REAL'
 WHERE l.session_type='DYNAMIC' AND l.session_id=94
   AND l.created_at >= TIMESTAMPTZ '{prior}' AND l.created_at < TIMESTAMPTZ '{end}'
), cur AS (SELECT * FROM scope WHERE created_at >= TIMESTAMPTZ '{start}'),
prev AS (SELECT * FROM scope WHERE created_at < TIMESTAMPTZ '{start}'),
ck AS (SELECT coin_pair,timeframe,ruleset_hash,closed_time,count(*) AS n FROM cur
 WHERE coin_pair IS NOT NULL AND timeframe IS NOT NULL AND closed_time IS NOT NULL
 GROUP BY coin_pair,timeframe,ruleset_hash,closed_time),
pk AS (SELECT DISTINCT coin_pair,timeframe,ruleset_hash,closed_time FROM prev)
SELECT json_build_object(
 'read_only',current_setting('transaction_read_only'),'timezone',current_setting('TimeZone'),
 'statement_timeout',current_setting('statement_timeout'),'lock_timeout',current_setting('lock_timeout'),
 'owner_real',EXISTS(SELECT 1 FROM dynamic_session WHERE id=94 AND trading_mode='REAL'),
 'v96',(SELECT count(*) FROM flyway_schema_history WHERE version='96' AND success AND checksum=-424836241),
 'failed_migrations',(SELECT count(*) FROM flyway_schema_history WHERE NOT success),
 'current_rows',(SELECT count(*) FROM cur),'prior_rows',(SELECT count(*) FROM prev),
 'hold_rows',(SELECT count(*) FROM cur WHERE signal='HOLD'),
 'sell_rows',(SELECT count(*) FROM cur WHERE signal='SELL'),
 'buy_rows',(SELECT count(*) FROM cur WHERE signal='BUY'),
 'unknown_signal_rows',(SELECT count(*) FROM cur WHERE (signal IN ('HOLD','SELL','BUY')) IS NOT TRUE),
 'missing_key_rows',(SELECT count(*) FROM cur WHERE coin_pair IS NULL OR timeframe IS NULL OR closed_time IS NULL),
 'unknown_ruleset_rows',(SELECT count(*) FROM cur WHERE ruleset_hash IS NULL),
 'current_distinct_keys',(SELECT count(*) FROM ck),
 'duplicate_rows_inside_window',(SELECT coalesce(sum(n-1),0) FROM ck),
 'same_rule_keys_seen_before_boot',(SELECT count(*) FROM ck c WHERE c.ruleset_hash IS NOT NULL AND EXISTS(
   SELECT 1 FROM pk p WHERE p.coin_pair=c.coin_pair AND p.timeframe=c.timeframe
    AND p.ruleset_hash=c.ruleset_hash AND p.closed_time=c.closed_time)),
 'keys_seen_before_boot_any_ruleset',(SELECT count(*) FROM ck c WHERE EXISTS(
   SELECT 1 FROM pk p WHERE p.coin_pair=c.coin_pair AND p.timeframe=c.timeframe AND p.closed_time=c.closed_time)),
 'distinct_closed_times',(SELECT count(DISTINCT closed_time) FROM cur)
);
COMMIT;"""

def check(v):
    if v.get('read_only')!='on' or v.get('timezone')!='UTC' or v.get('owner_real') is not True:
        raise RuntimeError('META_REJECTED')
    if v.get('statement_timeout') not in ('15s','15000ms') or v.get('lock_timeout') not in ('2s','2000ms'):
        raise RuntimeError('GUARD_REJECTED')
    if v.get('v96')!=1 or v.get('failed_migrations')!=0:raise RuntimeError('SCHEMA_REJECTED')
    keys=['current_rows','prior_rows','hold_rows','sell_rows','buy_rows','unknown_signal_rows','missing_key_rows',
          'unknown_ruleset_rows','current_distinct_keys','duplicate_rows_inside_window',
          'same_rule_keys_seen_before_boot','keys_seen_before_boot_any_ruleset','distinct_closed_times']
    if any(type(v.get(k)) is not int or v[k]<0 for k in keys):raise RuntimeError('COUNTS_REJECTED')
    if sum(v[k] for k in ['hold_rows','sell_rows','buy_rows','unknown_signal_rows'])!=v['current_rows']:
        raise RuntimeError('SUM_REJECTED')

if __name__=='__main__':
    if sys.argv[1:]!=['read-once']:raise SystemExit('EXPECTED_READ_ONCE')
    query=sql()
    code="""import json,pathlib,sys
sys.path.insert(0,str(pathlib.Path.home()/'work-batches/ui-adopt-rollout-20261202-r1'));import ui_worker as w
c=json.load(sys.stdin)
expected='bf2514f5a6cf79196c5ad65de667baf5ebd27497'
if w.run(['git','rev-parse','HEAD']).decode().strip()!=expected:raise SystemExit('SOURCE_PIN_CHANGED')
before=w.info('autotrader-backend-1')
if before['image']!='sha256:f6ef5ba9e1c923eb35b0ff356b040d440566ab01fa70fd32d2e5f07601674194' or before['restarts']!=0 or not before['running']:raise SystemExit('IMAGE_PIN_CHANGED')
v=json.loads(w.m.sql_query(c['sql']))
after=w.info('autotrader-backend-1')
if before!=after:raise SystemExit('RUNTIME_CHANGED_DURING_READ')
print(json.dumps({'at':w.now(),'backend':before,'window':c['window'],'aggregates':v}))
"""
    raw=control.call(code,json.dumps({'sql':query,'window':bounds()}).encode(),label='evaluation-read')
    v=json.loads(raw);check(v['aggregates'])
    (R/'evaluation-result.json').write_bytes(raw)
    print(json.dumps(v,ensure_ascii=False))
