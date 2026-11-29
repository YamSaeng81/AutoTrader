"""New successor/actual-setting boundaries only; all database/API/process calls replaced."""
import json,pathlib,sys,tempfile,types
from unittest.mock import patch
ROOT=pathlib.Path(__file__).resolve().parent;sys.path.insert(0,str(ROOT))
import runner as r,monitor as m,ledger as l
results=[]
def check(n,b):
 results.append({'name':n,'pass':bool(b)})
 if not b:raise AssertionError(n)
guard={'TRADING_TRIALCOSTCAP_TRIALID':'live-dynamic-20261129','TRADING_TRIALCOSTCAP_CAPKRW':'50000','TRADING_TRIALCOSTCAP_PRIORKRW':'9954.18210375','TRADING_TRIALCOSTCAP_EPOCH':'2026-11-28T00:00:00+09:00','TRADING_TRIALCOSTCAP_FEERATE':'0.0025','TRADING_TRIALCOSTCAP_MEMBERS':'LIVE:215,DYNAMIC:94','TRADING_TRIALCOSTCAP_NONMEMBERS':'REJECT'}
def pf(name,changed=None,active=True,fee='0.0005',expected=True):
 env=dict(guard);env.update(changed or {})
 def proc(args,**kw):
  if args[:3]==['git','rev-parse','HEAD']:out=m.PRODUCT
  elif args[:3]==['git','status','--porcelain']:out=''
  elif args[:3]==['docker','inspect','--format']:out=m.IMAGE+'|started'
  elif args[:2]==['docker','inspect']:out=json.dumps([{'Config':{'Env':[k+'='+v for k,v in env.items()]}}])
  elif args[:2]==['docker','logs']:out=('시험 누적 매수 원가 한도: trial=live-dynamic-20261129 cap=50000 prior=9954.18210375 nonMembers=REJECT' if active else 'not active')
  else:raise AssertionError(args)
  return types.SimpleNamespace(returncode=0,stderr=b'',stdout=out.encode())
 db={'real_live':[{'id':203,'status':'CREATED','capital':'20200'}],'real_dynamic':[{'id':94,'status':'CREATED','capital':'10000'}],'sid203_ok':True,'active_real_orders':0,'open_real_positions':0,'cleanup_pending':0}
 def sql(s):return json.dumps({'scan_require_uptrend':False,'scan_exclude_crashing':False}) if 'scan_require_uptrend' in s else json.dumps(db)
 def api(method,path):
  assert method=='GET'
  if path=='/api/v1/account/summary':return {'apiKeyConfigured':True,'holdings':[{'currency':'APENFT','balance':'1','locked':'0','evalValue':0}]}
  return {'bid_fee':fee,'market':{'state':'active','bid':{'min_total':'5000'},'ask':{'min_total':'5000'},'bid_types':['price'],'ask_types':['market']},'bid_account':{'balance':'60000','locked':'0'}}
 with patch.object(r.subprocess,'run',side_effect=proc),patch.object(m,'sql_query',side_effect=sql),patch.object(m,'api',side_effect=api):
  try:ok,_=r.preflight({'kind':'DYNAMIC','sid':94},{'backend_started_at':'started'})
  except RuntimeError:ok=False
 check(name,ok is expected)
pf('actual_guard_settings_and_activation_pass')
pf('guard_disabled_env_rejected',{'TRADING_TRIALCOSTCAP_TRIALID':''},expected=False)
pf('wrong_global_cap_rejected',{'TRADING_TRIALCOSTCAP_CAPKRW':'100000'},expected=False)
pf('wrong_members_rejected',{'TRADING_TRIALCOSTCAP_MEMBERS':'DYNAMIC:94'},expected=False)
pf('allow_nonmembers_rejected',{'TRADING_TRIALCOSTCAP_NONMEMBERS':'ALLOW'},expected=False)
pf('activation_log_missing_rejected',active=False,expected=False)
pf('actual_fee_above_guard_bound_rejected',fee='0.003',expected=False)
base={'status':'COMPLETE','confirmed_total':str(l.PRIOR),'cap':'50000','cases':[{'kind':'LIVE','sid':215,'status':'COMPLETE','gate':'PASS','checks':{'cash_order_match':True}}]}
lv={'rows':[],'real_running':[],'foreign_buys':0,'db_now':'fixture'}
check('completed_live_handoff',l.handoff_check(base,False,False,lv)[0])
bad=json.loads(json.dumps(base));bad['cases'][0]['sid']=203
check('wrong_live_handoff_rejected',not l.handoff_check(bad,False,False,lv)[0])
check('live_process_alive_handoff_rejected',not l.handoff_check(base,False,True,lv)[0])
with tempfile.TemporaryDirectory() as t:
 root=pathlib.Path(t);pred=root/'pred';pred.mkdir();run=root/'run';run.mkdir();led=root/'ledger';led.mkdir()
 (pred/'pid.txt').write_text('1');(pred/'phase.json').write_text(json.dumps({'observer_pid':2,'watchdog_pid':3}));(pred/'final.json').write_text(json.dumps(base))
 (led/'OWNER').write_text(json.dumps({'owner':str(pred),'pid':1}))
 old=(led/'OWNER').read_bytes()
 with patch.object(r,'ROOT',run),patch.object(r,'PREDECESSOR',pred),patch.object(r,'LEDGER_DIR',led),patch.object(r,'pid_alive',return_value=False),patch.object(m,'sql_query',return_value=json.dumps(lv)),patch.object(r,'record',side_effect=lambda n,v,folder=None:m.record(run/n,v)):
  v=r.handoff()
 check('cost_owner_transfer_preserves_previous_record',v==l.PRIOR and (led/'OWNER-before-dynamic-20261129-r2').read_bytes()==old and json.loads((led/'OWNER').read_text())['owner']==str(run))
with tempfile.TemporaryDirectory() as t:
 root=pathlib.Path(t);pred=root/'pred';pred.mkdir();run=root/'run';run.mkdir()
 (pred/'pid.txt').write_text('1');(pred/'final.json').write_text(json.dumps(base))
 def still_running(pid,marker):return int(pid)==1 and marker in b'python3 /prior/runner.py'
 with patch.object(r,'ROOT',run),patch.object(r,'PREDECESSOR',pred),patch.object(r,'pid_alive',side_effect=still_running),patch.object(m,'sql_query',return_value=json.dumps(lv)),patch.object(r,'record',side_effect=lambda n,v,folder=None:m.record(run/n,v)):
  try:r.handoff();refused=False
  except RuntimeError as e:refused=str(e)=='HANDOFF_REFUSED_PREDECESSOR_PROCESS_ALIVE'
 check('actual_runner_command_marker_blocks_live_predecessor',refused)
(ROOT/'successor-boundaries.json').write_text(json.dumps({'passed':len(results),'results':results,'network_calls':0,'production_writes':0},indent=2)+'\n')
print('PASS',len(results))
