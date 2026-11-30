"""Fresh limited December readiness read. No session/config/trade mutations."""
import base64,hashlib,json,pathlib,subprocess
ROOT=pathlib.Path(__file__).resolve().parent
remote=r'''import datetime,json,pathlib,subprocess,sys,urllib.request
from decimal import Decimal as D
sys.path.insert(0,str(pathlib.Path.home()/'work-batches/live-dynamic-20261129-r1'));import monitor as m,ledger as l
def get(p):
 assert p in ['/api/v1/trading/trial-cost-cap','/api/v1/settings/upbit/order-chance?market=KRW-BTC']
 q=urllib.request.Request('http://127.0.0.1:8080'+p,headers={'Authorization':'Bearer '+m.token()})
 with urllib.request.urlopen(q,timeout=25) as z:v=json.load(z,parse_float=D)
 assert v.get('success') is True and isinstance(v.get('data'),dict) and 'error' not in v['data']
 return v['data']
def inspect(n):
 p=subprocess.run(['docker','inspect',n],capture_output=True);assert p.returncode==0 and not p.stderr
 x=json.loads(p.stdout)[0];return {'image':x['Image'],'running':x['State']['Running'],'started':x['State']['StartedAt'],'restarts':x['RestartCount']}
be=inspect('autotrader-backend-1');fe=inspect('autotrader-frontend-1')
assert be['image']=='sha256:7b936521a30cb23e379e904f29e9b331b5b09e3372dd187a0e76233c2ce8351d'
assert fe['image']=='sha256:710131b51c4f5200d53208d50c76b2b19c01d22c7338e9610f402938ae177752'
sql="""BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL statement_timeout='15s'; SET LOCAL lock_timeout='2s';
SELECT json_build_object('db_clock',clock_timestamp(),
 'sid203',(SELECT json_build_object('id',id,'mode',session_type,'status',status,'strategy',strategy_type,'coin',coin_pair,'timeframe',timeframe,'initial',initial_capital,'available',available_krw,'assets',total_asset_krw,'invest_ratio',invest_ratio,'max_investment',max_investment,'stop_loss_pct',stop_loss_pct,'max_hold_hours',max_hold_hours,'params',strategy_params,'created_at',created_at,'started_at',started_at,'orders',(SELECT count(*) FROM "order" WHERE session_kind='LIVE' AND session_id=203),'positions',(SELECT count(*) FROM position WHERE session_kind='LIVE' AND session_id=203)) FROM live_trading_session WHERE id=203),
 'created_real_live',(SELECT COALESCE(json_agg(json_build_object('id',id,'status',status,'initial',initial_capital,'available',available_krw) ORDER BY id),'[]'::json) FROM live_trading_session WHERE session_type='REAL' AND status IN('CREATED','RUNNING','PAUSED')),
 'created_real_dynamic',(SELECT COALESCE(json_agg(json_build_object('id',id,'status',status,'initial',initial_capital,'available',available_krw) ORDER BY id),'[]'::json) FROM dynamic_session WHERE trading_mode='REAL' AND status IN('CREATED','RUNNING','PAUSED')),
 'active_real_orders',(SELECT count(*) FROM "order" WHERE session_kind IN('LIVE','DYNAMIC') AND state IN('PENDING','INTENT_READY','SUBMITTING','UNKNOWN','SUBMITTED','PARTIAL_FILLED')),
 'open_real_positions',(SELECT count(*) FROM position WHERE session_kind IN('LIVE','DYNAMIC') AND status IN('OPEN','CLOSING')),
 'cleanup',(SELECT count(*) FROM position_cleanup WHERE done_at IS NULL),
 'unknown_active_owner',(SELECT count(*) FROM "order" WHERE (session_kind IS NULL OR session_kind NOT IN('LIVE','DYNAMIC','PAPER','DYN_PAPER') OR session_id IS NULL) AND state IN('PENDING','INTENT_READY','SUBMITTING','UNKNOWN','SUBMITTED','PARTIAL_FILLED')),
 'schema',(SELECT json_build_object('version',version,'success',success,'checksum',checksum) FROM flyway_schema_history WHERE success ORDER BY installed_rank DESC LIMIT 1));
ROLLBACK;"""
pre=datetime.datetime.now(datetime.timezone.utc).isoformat();db=json.loads(m.sql_query(sql),parse_float=D);post=datetime.datetime.now(datetime.timezone.utc).isoformat()
cap=get('/api/v1/trading/trial-cost-cap')
chance_pre=datetime.datetime.now(datetime.timezone.utc).isoformat();chance=get('/api/v1/settings/upbit/order-chance?market=KRW-BTC');chance_post=datetime.datetime.now(datetime.timezone.utc).isoformat()
assert chance['market']['id']=='KRW-BTC' and chance['bid_account']['currency']=='KRW'
krw={k:str(chance['bid_account'][k]) for k in ['balance','locked']}
lv=json.loads(m.sql_query(l.LEDGER_SQL),parse_float=D);cost=l.summarize(lv['rows'])
earliest=db['sid203']['created_at'];assert earliest and db['sid203']['orders']==0 and db['sid203']['positions']==0
live_alloc=sum(D(str(x['available'])) for x in db['created_real_live']);dyn_alloc=sum(D(str(x['available'])) for x in db['created_real_dynamic'])
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'backend':be,'frontend':fe,'db_read_collector_server_interval':[pre,post],'db':db,'cap':cap,'exact_krw':krw,'account_read_server_interval':[chance_pre,chance_post],'cost':cost,'active_created_available_sum':str(live_alloc+dyn_alloc),'cash_exceeds_active_created_available':D(krw['balance'])>=live_alloc+dyn_alloc,'same_snapshot_account_db':False,'unchanged_between_reads_proven':False,'a3_sufficient':False,'sid203_guard_change_proposal':{'members':'LIVE:203,LIVE:215,DYNAMIC:94','epoch':earliest,'keep_prior':'9954.18210375','keep_cap':'50000','keep_non_members':'REJECT','requires_restart':True,'configuration_not_applied':True},'started_sessions':0,'writes':0}
print(json.dumps(out,default=str))
'''
b=base64.b64encode(remote.encode()).decode();ssh=[r'C:/Windows/System32/OpenSSH/ssh.exe','-F',r'C:/Users/SangJoon_Lee/.ssh/config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod']
p=subprocess.run(ssh+["printf '%s' '"+b+"' | base64 -d | python3 -I -"],capture_output=True)
(ROOT/'read-r2-transport.json').write_text(json.dumps({'rc':p.returncode,'stderr_bytes':len(p.stderr),'stderr_sha256':hashlib.sha256(p.stderr).hexdigest()}))
(ROOT/'read-r2-result.json').write_bytes(p.stdout)
if p.returncode or p.stderr:raise SystemExit('READ_UNCONFIRMED')
print(p.stdout.decode())
