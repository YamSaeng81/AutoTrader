"""Read actual post-restart state, without starting or granting anything."""
import json,pathlib,runpy
R=pathlib.Path(__file__).resolve().parent
c=runpy.run_path(str(R.parent/'ui-adopt-rollout-20261202/control.py'),run_name='inspect95_transport')
c['call'].__globals__['ROOT']=R
code='''import hashlib,json,pathlib,subprocess,sys
h=pathlib.Path.home()/'work-batches/ui-adopt-rollout-20261202-r1'
if hashlib.sha256((h/'ui_worker.py').read_bytes()).hexdigest()!='17c3f1d1aa1d5f820702bb7b346b8e14e5e5c90c910f4e14b582e8a1990521f4':raise RuntimeError('HELPER_CHANGED')
sys.path.insert(0,str(h));import ui_worker as u
b=u.info('autotrader-backend-1')
log=subprocess.run(['docker','logs','--since',b['started'],'autotrader-backend-1'],capture_output=True,timeout=20)
lines=(log.stdout+log.stderr).decode(errors='replace').splitlines()
sql="SELECT json_build_object('v97',(SELECT count(*) FROM flyway_schema_history WHERE version='97' AND success),'failed',(SELECT count(*) FROM flyway_schema_history WHERE NOT success),'new_orders',(SELECT count(*) FROM \\\"order\\\" WHERE session_kind='DYNAMIC' AND session_id=95));"
print(json.dumps({'at':u.now(),'source':u.run(['git','rev-parse','HEAD']).decode().strip(),'backend':b,'frontend':u.info('autotrader-frontend-1'),'db':u.state(),'new_session':u.get('dynamic-sessions/95'),'lease':u.get('trading/supervision-lease'),'cap':u.get('trading/trial-cost-cap'),'migration':json.loads(u.m.sql_query(sql)),'guard_log':[s for s in lines if 'Evaluation attempt guard:' in s]},default=str))
'''
raw=c['call'](code,label='inspect95')
print(raw.decode())
