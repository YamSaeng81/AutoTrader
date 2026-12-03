"""Narrow follow-up: fixed-code block classification, admitted interval, current health."""
import json,pathlib,sys
R=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(R.parent/'ui-adopt-rollout-20261202'))
import control
control.ROOT=R
SQL="""BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY;
SELECT json_build_object('at',clock_timestamp(),
'blocks',(SELECT coalesce(json_agg(t),'[]'::json) FROM (
 SELECT session_type,session_id,CASE WHEN blocked_reason='청산할 포지션 없음' THEN 'NO_POSITION_TO_SELL'
 WHEN blocked_reason='SCANNING — 보유 포지션 없음(청산 대상 아님)' THEN 'SCANNING_NO_POSITION_TO_SELL'
 ELSE 'OTHER_UNCONFIRMED' END AS reason_code,count(*) AS rows
 FROM strategy_log WHERE created_at>='2026-12-03T00:00:00+09:00' AND created_at<=transaction_timestamp()
 AND ((session_type='LIVE' AND session_id=203) OR (session_type='DYNAMIC' AND session_id=94)) AND blocked_reason IS NOT NULL
 GROUP BY 1,2,3) t),
'after_user_grant',(SELECT coalesce(json_agg(t),'[]'::json) FROM (
 SELECT signal,count(*) AS rows,min(created_at) AS first_at,max(created_at) AS last_at
 FROM strategy_log WHERE session_type='DYNAMIC' AND session_id=94
 AND created_at>='2026-12-03T13:20:14.359592+09:00' AND created_at<=transaction_timestamp() GROUP BY signal) t));
ROLLBACK;"""
CODE="""import json,pathlib,sys
h=pathlib.Path.home()/'work-batches';sys.path.insert(0,str(h/'ui-adopt-rollout-20261202-r1'));import ui_worker as w
p=json.load(sys.stdin)
v=json.loads(w.m.sql_query(p['sql']).decode())
print(json.dumps({'db':v,'health':w.get('trading/health/exchange')}))
"""
if __name__=='__main__':
    v=json.loads(control.call(CODE,json.dumps({'sql':SQL}).encode(),label='details-read'))
    print(json.dumps(v,ensure_ascii=False))
