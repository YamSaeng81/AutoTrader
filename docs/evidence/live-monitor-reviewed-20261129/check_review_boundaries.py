"""Only new review boundaries; no network, database, full regression, or broker calls."""
import ast,hashlib,json,os,pathlib,sys,tempfile,types
from unittest.mock import patch
ROOT=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
import monitor as m,runner as r,ledger as l
results=[]
def check(name,condition):
 results.append({'name':name,'pass':bool(condition)})
 if not condition:raise AssertionError(name)
with tempfile.TemporaryDirectory() as t:
 with patch.object(m,'record',side_effect=OSError('disk')):
  try:m.beat(pathlib.Path(t));raised=False
  except OSError:raised=True
 check('heartbeat_record_failure_propagates',raised)
with tempfile.TemporaryDirectory() as t:
 o=pathlib.Path(t);(o/'armed.json').write_text('{}');os.utime(o/'armed.json',(800,800))
 cfg={'output':str(o),'observe_seconds':600,'allow_emergency_escalation':True,'ledger_dir':str(o)}
 with patch.object(m,'load_config',return_value=(cfg,'LIVE',l.RESERVE)),patch.object(m.time,'time',return_value=1000),patch.object(m,'read',return_value={'target':{'status':'RUNNING'}}),patch.object(m,'stop_once') as stop,patch.object(m,'block_entries'):
  m.watchdog('unused');check('watchdog_missing_first_heartbeat_stops',stop.call_count==1)
with tempfile.TemporaryDirectory() as t:
 o=pathlib.Path(t);cfg={'output':str(o),'observe_seconds':600,'allow_emergency_escalation':False,'ledger_dir':str(o)}
 with patch.object(m,'load_config',return_value=(cfg,'LIVE',l.RESERVE)),patch.object(m.time,'time',side_effect=[1000,99999]),patch.object(m,'read',return_value={'target':{'status':'RUNNING'}}),patch.object(m,'stop_once') as stop,patch.object(m,'block_entries'):
  m.watchdog('unused');check('watchdog_hard_limit_stops',stop.call_count==1)
tree=ast.parse((ROOT/'monitor.py').read_text(encoding='utf-8'))
expr=next(v for d in ast.walk(tree) if isinstance(d,ast.Dict) for k,v in zip(d.keys,d.values) if isinstance(k,ast.Constant) and k.value=='gate_pass')
for rc,stderr,expected in [(0,b'',True),(1,b'',False),(0,b'bad',False)]:
 value=eval(compile(ast.Expression(expr),'<gate>','eval'),{'p':types.SimpleNamespace(returncode=rc,stderr=stderr),'verdict':'PASS'})
 check('gate_rc_%d_stderr_%d'%(rc,len(stderr)),value is expected)
def closure(name,mutate=None,expected=True):
 with tempfile.TemporaryDirectory() as td:
  root=pathlib.Path(td);pred=root/'pred';pred.mkdir();run=root/'run';run.mkdir();owner=root/'ledger'
  err={'category':'RuntimeError','http_status':None,'reason':'PREFLIGHT_REJECTED','status':'UNCONFIRMED_STOPPED_BATCH'}
  (pred/'error.json').write_text(json.dumps(err));(pred/'pid.txt').write_text('1')
  (pred/'results.json').write_text(json.dumps([{'sid':214,'gate':'PASS','cash_order_match':True,'buy_total_cost':'0'}]))
  (pred/'budget.json').write_text(json.dumps({'cap':'50000','spent_confirmed':str(l.PRIOR),'reserved_unresolved':'0'}))
  cfg={'closed_predecessor_error_sha256':hashlib.sha256((pred/'error.json').read_bytes()).hexdigest()}
  lv={'rows':[],'foreign_buys':0,'real_running':[],'db_now':'test'}
  if mutate:mutate(pred,cfg,lv)
  (run/'run-config.json').write_text(json.dumps(cfg))
  with patch.object(r,'ROOT',run),patch.object(r,'PREDECESSOR',pred),patch.object(r,'LEDGER_DIR',owner),patch.object(r,'pid_alive',return_value=False),patch.object(m,'sql_query',return_value=json.dumps(lv)):
   try:value=r.handoff();ok=value==l.PRIOR
   except RuntimeError:ok=False
  check(name,ok is expected)
closure('explicit_closed_abort_handoff')
closure('wrong_error_hash_rejected',lambda p,c,v:c.update(closed_predecessor_error_sha256='bad'),False)
closure('foreign_running_rejected',lambda p,c,v:v.update(real_running=[{'kind':'LIVE','id':999,'status':'RUNNING'}]),False)
closure('new_buy_cost_mismatch_rejected',lambda p,c,v:v.update(rows=[{'id':1,'kind':'LIVE','sid':214,'state':'FILLED','funds':'5500','fee':'2.75','pending':False,'volume':'1'}]),False)
def unknown(p,c,v):
 d=p/'02-case';d.mkdir();(d/'sent-create').write_text('sent')
closure('unconfirmed_creation_rejected',unknown,False)
cfg={'cases':[{'kind':'DYNAMIC','sid':94,'observe_seconds':600,'no_decision_grace_seconds':480,'session_budget':'5600'}],'not_after_epoch':2000,'backend_started_at':'test','allow_emergency_escalation':True}
try:r.validate_config(cfg,1000);rejected=False
except RuntimeError:rejected=True
check('dynamic_start_config_rejected',rejected)
(ROOT/'review-boundaries.json').write_text(json.dumps({'results':results,'passed':len(results),'network_calls':0},indent=2)+'\n')
print('PASS',len(results))
