"""Recover finite observer files and fresh decision/ledger/log facts; read-only."""
import json,pathlib,runpy
R=pathlib.Path(__file__).resolve().parent;E=R.parent
c=runpy.run_path(str(E/'ui-adopt-rollout-20261202/control.py'),run_name='postdeploy_result_transport')
c['call'].__globals__['ROOT']=R
code='''import hashlib,json,pathlib,subprocess,sys,time
h=pathlib.Path.home()/'work-batches';helper=h/'ui-adopt-rollout-20261202-r1'
if hashlib.sha256((helper/'ui_worker.py').read_bytes()).hexdigest()!='17c3f1d1aa1d5f820702bb7b346b8e14e5e5c90c910f4e14b582e8a1990521f4':raise RuntimeError('HELPER_CHANGED')
sys.path.insert(0,str(helper));import ui_worker as u
if u.run(['git','rev-parse','HEAD']).decode().strip()!='581994e630a84910d8409d9388114c87774482f1':raise RuntimeError('SOURCE_CHANGED')
b=u.info('autotrader-backend-1')
if b['image']!='sha256:60c5da7d71441998150d943d1db89b3806bdf9593fd7000292d1487c9ec24c52' or b['restarts']!=0:raise RuntimeError('IMAGE_CHANGED')
r=h/'postdeploy95-observe-20261207-r1'
def doc(p):return json.loads(p.read_bytes()) if p.is_file() else None
samples=[json.loads(s) for s in (r/'samples.jsonl').read_text().splitlines()]
SQL="""SELECT json_build_object(
 'decisions95',(SELECT COALESCE(json_agg(x),'[]'::json) FROM (SELECT signal,count(*) AS count FROM strategy_log WHERE session_type='DYNAMIC' AND session_id=95 GROUP BY signal) x),
 'decisions203',(SELECT COALESCE(json_agg(x),'[]'::json) FROM (SELECT signal,count(*) AS count FROM strategy_log WHERE session_type='LIVE' AND session_id=203 AND created_at>=TIMESTAMPTZ '2026-12-07T06:34:07.824558Z' GROUP BY signal) x),
 'details95',(SELECT COALESCE(json_agg(x),'[]'::json) FROM (SELECT id,created_at,coin_pair,signal,was_executed,blocked_reason,left(reason,400) AS reason,ruleset_hash FROM strategy_log WHERE session_type='DYNAMIC' AND session_id=95 ORDER BY id DESC LIMIT 30) x),
 'claims95',(SELECT COALESCE(json_agg(x),'[]'::json) FROM (SELECT engine,session_id,coin_pair,timeframe,closed_candle_time,claimed_at,ruleset_hash FROM evaluation_attempt WHERE engine='DYNAMIC' AND session_id=95 ORDER BY claimed_at,coin_pair) x),
 'new_orders95',(SELECT count(*) FROM \\\"order\\\" WHERE session_kind='DYNAMIC' AND session_id=95),
 'new_orders203',(SELECT count(*) FROM \\\"order\\\" WHERE session_kind='LIVE' AND session_id=203 AND created_at>=TIMESTAMPTZ '2026-12-07T06:34:07.824558Z'));
"""
facts=json.loads(u.m.sql_query(SQL))
logs=subprocess.run(['docker','logs','--timestamps','--since',b['started'],'autotrader-backend-1'],capture_output=True,timeout=30)
if logs.returncode:raise RuntimeError('LOG_READ_FAILED')
lines=(logs.stdout+logs.stderr).decode(errors='replace').splitlines()
scans=[s for s in lines if '[Dynamic] SCANNING 완료:' in s and '(id=95,' in s]
warnings=[s for s in lines if ('Evaluation attempt unconfirmed:' in s or '판정 불가' in s or '판정 재개' in s or 'SCANNING' in s and 'ERROR' in s)]
errors=[s for s in lines if ' ERROR ' in s]
print(json.dumps({'at':u.now(),'backend':b,'observer':{'launch':doc(r/'launch.json'),'state':doc(r/'state.json'),'final':doc(r/'final.json'),'samples':samples,'errors':(r/'read-errors.jsonl').read_text() if (r/'read-errors.jsonl').is_file() else None},'facts':facts,'scan_source':{'product_sha':'581994e630a84910d8409d9388114c87774482f1','sid':95,'since':b['started'],'until':u.now(),'command_rc':logs.returncode,'lines':scans,'input_or_ledger_warnings':warnings,'error_count':len(errors),'error_logger_prefixes':[s.split(' - ',1)[0] for s in errors]},'lease_now':u.get('trading/supervision-lease'),'session_now':u.get('dynamic-sessions/95')},default=str))
'''
raw=c['call'](code,label='recovered')
with (R/'recovered.json').open('xb') as f:f.write(raw)
v=json.loads(raw)
print(json.dumps({'at':v['at'],'observer_final':v['observer']['final'],'sample_count':len(v['observer']['samples']),
    'facts':v['facts'],'scan_count':len(v['scan_source']['lines']),'warnings':v['scan_source']['input_or_ledger_warnings'],
    'error_count':v['scan_source']['error_count'],'lease_now':v['lease_now']},ensure_ascii=False))
