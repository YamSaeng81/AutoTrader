import copy
import json
import pathlib
import sys
ROOT=pathlib.Path(__file__).parent
sys.path.append(str(ROOT.parent/'strategy-live-suite-r2-20261128'))
import plan
import observer

base={'trial_chance':{'market_id':'KRW-ETH','asset':'ETH','market_state':'active','asset_available':'0','asset_locked':'0','krw_available':'40000','krw_locked':'0','bid_types':['price'],'ask_types':['market'],'bid_min_total':'5000','ask_min_total':'5000'},'trial_input':{'count':0,'ready':False,'missing':999999,'covered_missing':0,'runtime_absence_proof':False}}
results=[]
def check(n,v):results.append({'case':n,'pass':bool(v)})
check('known_empty_can_start_native_warmup',plan.cold_start_allowed(base))
check('empty_not_relabeled_ready',base['trial_input']['ready'] is False and not plan.trial_preflight_ok(base))
for n,section,key,value in [('stale_nonempty','trial_input','count',100),('unknown_count','trial_input','count',None),('bool_count','trial_input','count',False),('not_empty_sentinel','trial_input','missing',5),('existing_eth','trial_chance','asset_available','0.1'),('eth_locked','trial_chance','asset_locked','0.1'),('cash_locked','trial_chance','krw_locked','1'),('cash_short','trial_chance','krw_available','30200'[:-1]),('wrong_market','trial_chance','market_id','KRW-BTC'),('wrong_currency','trial_chance','asset','BTC'),('minimum_larger','trial_chance','bid_min_total','5501')]:
    d=copy.deepcopy(base);d[section][key]=value;check(n,not plan.cold_start_allowed(d))
observer.CASE={'no_decision_grace_seconds':480}
s={'contract_ok':True,'status':'RUNNING','buys':[],'sells':[],'active_orders':0,'last_signal':None,'started_epoch':100}
check('warmup_waits_beyond_two_minutes',observer.decide(s,2000,221) is None)
check('warmup_finite_eight_minutes',observer.decide(s,2000,581)=='NO_DECISION_WITHIN_REGISTERED_GRACE')
bad=copy.deepcopy(s);bad['buys']=[{'state':'UNKNOWN','funds':None,'fee':None,'pending':True}]
check('unknown_stops_during_warmup',observer.decide(bad,2000,110)=='ORDER_UNKNOWN')
check('budget_unchanged',plan.PRIOR+4*plan.RESERVE<plan.TOTAL)
out=ROOT/'test-results.json'
if out.exists():raise SystemExit('EXISTING_RESULT')
out.write_text(json.dumps(results,indent=2)+'\n',encoding='utf-8')
print(sum(x['pass'] for x in results),'/',len(results),'cold-start boundaries; no network, DB or orders')
raise SystemExit(0 if all(x['pass'] for x in results) else 1)
