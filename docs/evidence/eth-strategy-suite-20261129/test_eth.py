import copy
import json
import pathlib
import sys
from decimal import Decimal as D

ROOT=pathlib.Path(__file__).parent
sys.path.append(str(ROOT.parent/'strategy-live-suite-r2-20261128'))
import plan
import batch
import observer
import safe_api

base={'trial_chance':{'market_id':'KRW-ETH','asset':'ETH','market_state':'active','asset_available':'0','asset_locked':'0','krw_locked':'0','krw_available':'40000','bid_types':['price'],'ask_types':['market'],'bid_min_total':'5000','ask_min_total':'5000','bid_fee':'0.0005'},'trial_input':{'ready':True,'count':495,'missing':5,'covered_missing':5,'runtime_absence_proof':True}}
results=[]
def check(name,value):results.append({'case':name,'pass':bool(value)})
check('valid_eth',plan.trial_preflight_ok(base))
for name,section,key,value in [('wrong_market','trial_chance','market_id','KRW-BTC'),('wrong_asset','trial_chance','asset','BTC'),('existing_eth','trial_chance','asset_available','0.0001'),('eth_locked','trial_chance','asset_locked','0.0001'),('krw_locked','trial_chance','krw_locked','1'),('insufficient_cash','trial_chance','krw_available','30199.99'),('minimum_too_large','trial_chance','bid_min_total','5501'),('sell_minimum_too_large','trial_chance','ask_min_total','5501'),('old_input','trial_input','ready',False),('short_input','trial_input','count',479),('uncovered_gaps','trial_input','missing',8),('absence_not_confirmed','trial_input','runtime_absence_proof',False)]:
    data=copy.deepcopy(base);data[section][key]=value
    check(name,not plan.trial_preflight_ok(data))
no_gap=copy.deepcopy(base);no_gap['trial_input'].update(missing=0,covered_missing=0,runtime_absence_proof=False)
check('no_gap_requires_no_exemption',plan.trial_preflight_ok(no_gap))
check('four_reservations_under_budget',plan.PRIOR+4*plan.RESERVE==D('32354.18210375')<plan.TOTAL)
check('no_recycling',not plan.can_reserve('44400.01','0.0005'))
check('fee_limit',not plan.can_reserve(plan.PRIOR,'0.02'))
check('thirty_minutes',plan.OBSERVE_SECONDS==1800)
for strategy in plan.STRATEGIES:
    body=plan.request_body(strategy);response=dict(body,status='CREATED',sessionType='REAL')
    try:batch.verify_response(response,body);passed=True
    except RuntimeError:passed=False
    check('eth_contract_'+strategy,passed and body['coinPair']=='KRW-ETH')
body=plan.request_body(plan.STRATEGIES[0]);bad=dict(body,status='CREATED',sessionType='REAL',coinPair='KRW-BTC')
try:batch.verify_response(bad,body);passed=False
except RuntimeError:passed=True
check('btc_response_not_accepted_as_eth',passed)
class FakeResponse:
    status=200
    def __enter__(self):return self
    def __exit__(self,*args):pass
    def read(self):return b'{"success":true,"data":{}}'
def fake(*args,**kwargs):return FakeResponse()
check('eth_chance_whitelisted',safe_api.request('GET','/api/v1/settings/upbit/order-chance?market=KRW-ETH','','FAKE_TOKEN',opener=fake)=={'success':True,'data':{}})
try:safe_api.request('GET','/api/v1/settings/upbit/order-chance?market=KRW-SOL','','FAKE_TOKEN',opener=fake);passed=False
except ValueError:passed=True
check('unregistered_market_blocked',passed)
observer.CASE={'exit_policy':'NATURAL_UNTIL_DEADLINE'}
state={'contract_ok':True,'status':'RUNNING','buys':[{'state':'FILLED','funds':'5500','fee':'2.75','pending':False}],'sells':[],'open_positions':1,'active_orders':0}
check('natural_exit_not_forced_at_fill',observer.decide(state,2000,100) is None)
check('natural_exit_still_forces_deadline',observer.decide(state,2000,2000)=='OBSERVATION_DEADLINE')
out=ROOT/'test-results.json'
if out.exists():raise SystemExit('EXISTING_RESULT')
out.write_text(json.dumps(results,indent=2)+'\n',encoding='utf-8')
print(sum(x['pass'] for x in results),'/',len(results),'ETH boundaries; no actual network/SSH/DB/order calls')
raise SystemExit(0 if all(x['pass'] for x in results) else 1)
