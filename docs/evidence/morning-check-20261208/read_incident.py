"""Read #203 stop cause, overnight counts and monitor records. No controls."""
import json,pathlib,runpy
R=pathlib.Path(__file__).resolve().parent
c=runpy.run_path(str(R.parent/'ui-adopt-rollout-20261202/control.py'),run_name='morning_incident_transport')
c['call'].__globals__['ROOT']=R
code='''import hashlib,json,pathlib,re,subprocess,sys
h=pathlib.Path.home()/'work-batches';helper=h/'ui-adopt-rollout-20261202-r1'
if hashlib.sha256((helper/'ui_worker.py').read_bytes()).hexdigest()!='17c3f1d1aa1d5f820702bb7b346b8e14e5e5c90c910f4e14b582e8a1990521f4':raise RuntimeError('HELPER_CHANGED')
sys.path.insert(0,str(helper));import ui_worker as u
sql="""SELECT json_build_object(
 'live203',(SELECT json_build_object('id',id,'status',status,'strategy',strategy_type,'timeframe',timeframe,'started_at',started_at,'stopped_at',stopped_at,'circuit_reason',circuit_breaker_reason,'circuit_at',circuit_breaker_triggered_at,'circuit_count',circuit_breaker_trip_count) FROM live_trading_session WHERE id=203),
 'decisions95',(SELECT COALESCE(json_agg(x),'[]'::json) FROM (SELECT signal,count(*) AS count FROM strategy_log WHERE session_type='DYNAMIC' AND session_id=95 GROUP BY signal) x),
 'decisions203',(SELECT COALESCE(json_agg(x),'[]'::json) FROM (SELECT signal,count(*) AS count FROM strategy_log WHERE session_type='LIVE' AND session_id=203 AND created_at>=TIMESTAMPTZ '2026-12-07T06:34:07Z' GROUP BY signal) x),
 'claims95',(SELECT json_build_object('count',count(*),'first',min(claimed_at),'last',max(claimed_at),'distinct_bars',count(DISTINCT closed_candle_time)) FROM evaluation_attempt WHERE engine='DYNAMIC' AND session_id=95),
 'last95',(SELECT COALESCE(json_agg(x),'[]'::json) FROM (SELECT created_at,coin_pair,signal,was_executed,blocked_reason,left(reason,350) AS reason FROM strategy_log WHERE session_type='DYNAMIC' AND session_id=95 ORDER BY id DESC LIMIT 12) x));"""
db=json.loads(u.m.sql_query(sql));b=u.info('autotrader-backend-1')
p=subprocess.run(['docker','logs','--timestamps','--since',b['started'],'autotrader-backend-1'],capture_output=True,timeout=45)
if p.returncode:raise RuntimeError('INCIDENT_LOG_READ_FAILED')
lines=(p.stdout+p.stderr).decode(errors='replace').splitlines()
patterns=('거래소 DOWN','거래소 복구','세션 자동 재시작','제한시험이다','모든 실전매매 세션','거래소 연결','비상 정지','비상정지','EMERGENCY_STOPPED','APPLICATION FAILED','OutOfMemoryError')
events=[line for line in lines if any(k in line for k in patterns)]
inputs=[line for line in lines if '[Dynamic] 캔들부족 내역:' in line and 'id=95 ' in line]
out=h/'pair95-cont-20261207-r1/01-DYNAMIC-95/observer-output'
renewals=[json.loads(s) for s in (out/'lease.jsonl').read_text().splitlines()] if (out/'lease.jsonl').is_file() else []
lease_errors=[row for row in renewals if row.get('ok') is not True]
def doc(p):return json.loads(p.read_bytes()) if p.is_file() else None
obs=h/'postdeploy95-observe-20261207-r1'
print(json.dumps({'at':u.now(),'db':db,'backend':b,'exchange_health':u.get('trading/health/exchange'),'events':events[:60]+events[-100:] if len(events)>160 else events,'event_count':len(events),'event_output_truncated':len(events)>160,'latest_input_diagnostic':inputs[-1] if inputs else None,'session95_now':u.get('dynamic-sessions/95'),'lease_record_count':len(renewals),'lease_error_count':len(lease_errors),'last_lease_errors':lease_errors[-5:],'lease_state':doc(out/'lease-state.json'),'postdeploy_final':doc(obs/'final.json')},default=str,ensure_ascii=False))
'''
raw=c['call'](code,label='incident')
with (R/'incident.json').open('xb') as f:f.write(raw)
print(raw.decode())
