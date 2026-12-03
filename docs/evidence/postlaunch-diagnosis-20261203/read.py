"""One read-only SSH call: existing report bytes, bounded lease records, count-only diagnostics."""
import base64, json, pathlib, sys
ROOT = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / 'ui-adopt-rollout-20261202'))
import control
control.ROOT = ROOT
SQL = """BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY;
SELECT (CASE WHEN current_setting('statement_timeout')='15s' AND current_setting('lock_timeout')='2s' THEN '1' ELSE 'GUARD_MISMATCH' END)::integer;
SELECT json_build_object('snapshot_at',clock_timestamp(),
'decisions',(SELECT coalesce(json_agg(t),'[]'::json) FROM (
SELECT session_type,session_id,signal,count(*) AS rows,min(created_at) AS first_at,max(created_at) AS last_at,
 count(*) FILTER(WHERE was_executed) AS marked_executed,
 count(*) FILTER(WHERE blocked_reason IS NOT NULL) AS has_block_reason
FROM strategy_log WHERE created_at >= '2026-12-03T00:00:00+09:00' AND created_at <= transaction_timestamp()
 AND ((session_type='LIVE' AND session_id=203) OR (session_type='DYNAMIC' AND session_id=94))
GROUP BY session_type,session_id,signal ORDER BY session_type,session_id,signal) t),
'blocks',(SELECT coalesce(json_agg(t),'[]'::json) FROM (
SELECT session_type,session_id,CASE
 WHEN blocked_reason ILIKE '%lease%' OR blocked_reason LIKE '%임대%' THEN 'SUPERVISION_LEASE'
 WHEN blocked_reason ILIKE '%TRIAL_COST_CAP%' THEN 'TRIAL_COST_CAP'
 ELSE 'OTHER_REQUIRES_REVIEW' END AS bucket,count(*) AS rows
FROM strategy_log WHERE created_at >= '2026-12-03T00:00:00+09:00' AND created_at <= transaction_timestamp()
 AND ((session_type='LIVE' AND session_id=203) OR (session_type='DYNAMIC' AND session_id=94)) AND blocked_reason IS NOT NULL
GROUP BY 1,2,3) t),
'new_orders',(SELECT coalesce(json_agg(t),'[]'::json) FROM (
SELECT session_kind,session_id,side,state,count(*) AS rows,min(created_at) AS first_at,max(created_at) AS last_at
FROM "order" WHERE created_at >= '2026-12-03T00:00:00+09:00' AND created_at <= transaction_timestamp()
 AND ((session_kind='LIVE' AND session_id=203) OR (session_kind='DYNAMIC' AND session_id=94)) GROUP BY 1,2,3,4) t),
'strategy_usage',(SELECT coalesce(json_agg(t),'[]'::json) FROM (
SELECT 'LIVE' AS kind,id,status,session_type AS mode,strategy_type AS strategy,
 strategy_params ?| array['bidVolume','askVolume'] AS has_book_params
FROM live_trading_session WHERE strategy_type IN ('ORDERBOOK_IMBALANCE','COMPOSITE_ETH','COMPOSITE_BREAKOUT_ICHIMOKU')
UNION ALL SELECT 'DYNAMIC',id,status,trading_mode,strategy_type,strategy_params ?| array['bidVolume','askVolume']
FROM dynamic_session WHERE strategy_type IN ('ORDERBOOK_IMBALANCE','COMPOSITE_ETH','COMPOSITE_BREAKOUT_ICHIMOKU')
UNION ALL SELECT 'PAPER',id,status,'PAPER',strategy_name,strategy_params ?| array['bidVolume','askVolume']
FROM paper_trading.virtual_balance WHERE id NOT BETWEEN 522 AND 587 AND strategy_name IN ('ORDERBOOK_IMBALANCE','COMPOSITE_ETH','COMPOSITE_BREAKOUT_ICHIMOKU')) t));
ROLLBACK;"""
remote = r'''import base64,datetime,hashlib,json,pathlib,sys
h=pathlib.Path.home()/'work-batches';sys.path.insert(0,str(h/'ui-adopt-rollout-20261202-r1'));import ui_worker as w
payload=json.load(sys.stdin)
if w.run(['git','rev-parse','HEAD']).decode().strip()!='b2da889cdabef3cc068e87b8db08f6eb3745f2dd':raise RuntimeError('SOURCE_CHANGED')
db=w.m.sql_query(payload['sql']).decode().split('\n',1)
if len(db)!=2 or db[0].strip()!='1':raise RuntimeError('SQL_SHAPE_CHANGED')
v={'at':w.now(),'db':json.loads(db[1].strip()),'reports':{},'lease_records':{},'hold':{},'day_state':None}
d=h/'dec-day-observe-20261203-r1';c=json.loads((d/'capture-20261203-1000.json').read_bytes())
for name,meta in c['files'].items():
 p=d/'report-20261203-1000'/name
 if p.is_symlink() or not p.is_file():raise RuntimeError('REPORT_PATH_INVALID')
 b=p.read_bytes()
 if hashlib.sha256(b).hexdigest()!=meta['sha256']:raise RuntimeError('REPORT_HASH_CHANGED')
 v['reports'][name]={'sha256':meta['sha256'],'bytes':len(b),'base64':base64.b64encode(b).decode()}
v['report_capture']=c;v['day_state']=json.loads((d/'state.json').read_bytes())
for job in ['pair94-cont-20261202-r2','pair94-cont-20261203-r1']:
 out=h/job/'01-DYNAMIC-94/observer-output';p=out/'lease.jsonl'
 if p.is_file():
  rows=[]
  for line in p.read_bytes().splitlines():
   r=json.loads(line);a=r.get('at')
   if isinstance(a,(int,float)) and 1796269680 <= a:
    rows.append({k:r.get(k) for k in ['at','ok','first_grant','code','remaining_seconds']})
  v['lease_records'][job]={'rows':rows,'whole_file_sha256':hashlib.sha256(p.read_bytes()).hexdigest()}
 p=out/'hold.json'
 if p.is_file():
  r=json.loads(p.read_bytes());v['hold'][job]={k:r.get(k) for k in ['at','reason']}
print(json.dumps(v))
'''
if __name__ == '__main__':
    # Send source via stdin; do not put multiline SQL/source in an SSH shell command.
    wrapper="""import json,sys
envelope=json.load(sys.stdin)
try:
 exec(compile(envelope['source'],'readonly-diagnosis','exec'),{'payload':{'sql':envelope['sql']}})
except Exception as e:
 print(json.dumps({'diagnostic_error_type':type(e).__name__,'fixed_reason':str(e) if str(e) in ['SOURCE_CHANGED','READ_FAILED','SQL_SHAPE_CHANGED','REPORT_PATH_INVALID','REPORT_HASH_CHANGED'] else 'DETAIL_NOT_EXPORTED'}))
"""
    source=remote.replace('payload=json.load(sys.stdin)','')
    raw=control.call(wrapper,json.dumps({'source':source,'sql':SQL}).encode(),label='diagnosis-r3-read')
    v=json.loads(raw)
    if 'diagnostic_error_type' in v:
        print(json.dumps(v));raise SystemExit(1)
    print(json.dumps({'at':v['at'],'db':v['db'],'reports':{k:{'bytes':r['bytes'],'sha256':r['sha256']} for k,r in v['reports'].items()},'lease_rows':{k:len(r['rows']) for k,r in v['lease_records'].items()},'hold':v['hold']},ensure_ascii=False))
