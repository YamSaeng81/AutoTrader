"""Read current deployed runtime and fresh #95 monitor health. No writes on server."""
import pathlib,runpy,json
R=pathlib.Path(__file__).resolve().parent
c=runpy.run_path(str(R.parent/'ui-adopt-rollout-20261202/control.py'),run_name='status95_transport')
c['call'].__globals__['ROOT']=R
code='''import hashlib,json,pathlib,sys,time
h=pathlib.Path.home()/'work-batches';helper=h/'ui-adopt-rollout-20261202-r1'
if hashlib.sha256((helper/'ui_worker.py').read_bytes()).hexdigest()!='17c3f1d1aa1d5f820702bb7b346b8e14e5e5c90c910f4e14b582e8a1990521f4':raise RuntimeError('HELPER_CHANGED')
sys.path.insert(0,str(helper));import ui_worker as u
r=h/'pair95-cont-20261207-r1';f=r/'01-DYNAMIC-95';out=f/'observer-output'
def doc(p):return json.loads(p.read_bytes()) if p.is_file() else None
phase=doc(f/'phase.json');phase=phase if isinstance(phase,dict) else {}
def alive(pid):
 if type(pid)is not int:return None
 try:cmd=(pathlib.Path('/proc')/str(pid)/'cmdline').read_bytes()
 except (FileNotFoundError,ProcessLookupError):return False
 return str(r).encode() in cmd
db=json.loads(u.m.sql_query("SELECT json_build_object('old94',(SELECT status FROM dynamic_session WHERE id=94),'old_order_ids',(SELECT json_agg(id ORDER BY id) FROM \\\"order\\\" WHERE session_kind='DYNAMIC' AND session_id=94),'live203',(SELECT status FROM live_trading_session WHERE id=203),'live_orders',(SELECT count(*) FROM \\\"order\\\" WHERE session_kind='LIVE' AND session_id=203),'new_orders',(SELECT count(*) FROM \\\"order\\\" WHERE session_kind='DYNAMIC' AND session_id=95),'positions',(SELECT count(*) FROM position WHERE session_kind IN('LIVE','DYNAMIC') AND (status='CLOSED') IS NOT TRUE),'active',(SELECT count(*) FROM \\\"order\\\" WHERE session_kind IN('LIVE','DYNAMIC') AND (state IN('FILLED','CANCELLED','FAILED')) IS NOT TRUE),'cleanup',(SELECT count(*) FROM position_cleanup WHERE done_at IS NULL),'v97',(SELECT count(*) FROM flyway_schema_history WHERE version='97' AND success),'failed',(SELECT count(*) FROM flyway_schema_history WHERE NOT success));"))
print(json.dumps({'at':u.now(),'source':u.run(['git','rev-parse','HEAD']).decode().strip(),'backend':u.info('autotrader-backend-1'),'frontend':u.info('autotrader-frontend-1'),'db':db,'new_session':u.get('dynamic-sessions/95'),'lease':u.get('trading/supervision-lease'),'cap':u.get('trading/trial-cost-cap'),'phase':phase,'processes':{n:alive(phase.get(k)) for n,k in [('primary','observer_pid'),('watchdog','watchdog_pid')]},'heartbeat_age_seconds':{n:time.time()-(out/n).stat().st_mtime if (out/n).is_file() else None for n in ('heartbeat.json','watchdog-heartbeat.json')},'hold':doc(out/'hold.json'),'observer_error':doc(out/'error.json'),'runner_error':doc(r/'error.json'),'first_grant':doc(out/'lease-granted.json'),'start_response':doc(f/'start-response.json'),'runner_final':doc(r/'final.json')},default=str))
'''
raw=c['call'](code,label='status95');v=json.loads(raw)
print(json.dumps({k:v[k] for k in ('at','source','db','lease','phase','processes','heartbeat_age_seconds','hold','observer_error','runner_error','start_response')},ensure_ascii=False))
