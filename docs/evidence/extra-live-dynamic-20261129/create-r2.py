"""One-shot creation of exactly two user-authorized CREATED sessions; no start path."""
import base64,hashlib,json,pathlib,subprocess
ROOT=pathlib.Path(__file__).resolve().parent
remote=r'''import sys,pathlib,json,os,datetime,urllib.request,subprocess
from decimal import Decimal as D
base=pathlib.Path.home()/'work-batches/eth-strategy-coldstart-20261129'
sys.path.insert(0,str(base));import observer,plan
r=pathlib.Path.home()/'work-batches/extra-live-dynamic-20261129'
r=r.with_name(r.name+'-r2');r.mkdir(mode=0o700)
def save(n,v):
 with (r/n).open('x') as f:json.dump(v,f,default=str);f.flush();os.fsync(f.fileno())
try:
 sha=subprocess.check_output(['git','rev-parse','HEAD'],cwd=observer.APP,text=True).strip()
 image=subprocess.check_output(['docker','inspect','--format','{{.Image}}','autotrader-backend-1'],text=True).strip()
 if sha!=plan.PRODUCT or image!=plan.IMAGE:raise RuntimeError('INSTALL_PIN_MISMATCH')
 flag=json.loads(observer.sql_query("SELECT json_build_object('enabled',(SELECT is_active FROM strategy_type_enabled WHERE strategy_name='COMPOSITE_MOMENTUM_ICHIMOKU_V2'),'h1',(SELECT is_active FROM strategy_timeframe_enabled WHERE strategy_name='COMPOSITE_MOMENTUM_ICHIMOKU_V2' AND timeframe='H1'));"))
 if any(v is not None and v is not True for v in flag.values()):raise RuntimeError('STRATEGY_DISABLED')
 tokens=[x.split('=',1)[1].strip() for x in (observer.APP/'.env').read_text().splitlines() if x.startswith('API_AUTH_TOKEN=')]
 if len(tokens)!=1 or not tokens[0]:raise RuntimeError('AUTH_UNAVAILABLE')
 common={'strategyType':'COMPOSITE_MOMENTUM_ICHIMOKU_V2','timeframe':'H1','initialCapital':10000,'investRatio':0.55,'stopLossPct':5,'maxHoldHours':0}
 live=dict(common,coinPair='KRW-BTC',maxInvestment=5500,strategyParams={'maxEntries':1},allowExperimentalLive=False)
 dyn=dict(common,tradingMode='REAL',maxCandidateSize=30,targetWatchSize=10,minAtrPct=0.5,maxSpreadPct=0.1,watchlistRefreshMin=60,strategyParams={'maxOrderKrw':5500,'excludeCoins':['KRW-BTC','KRW-ETH']})
 result={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'product':sha,'started':False,'order_submissions':0,'created':[]}
 for kind,path,body in [('LIVE','/api/v1/trading/sessions',live),('DYNAMIC','/api/v1/dynamic-sessions',dyn)]:
  save(kind+'-request.json',body);save(kind+'-sent.json',{'sent':True})
  req=urllib.request.Request('http://127.0.0.1:8080'+path,data=json.dumps(body).encode(),headers={'Authorization':'Bearer '+tokens[0],'Content-Type':'application/json'},method='POST')
  with urllib.request.urlopen(req,timeout=30) as response:
   data=json.loads(response.read())
  save(kind+'-response.json',data)
  if data.get('success') is not True or not isinstance(data.get('data'),dict):raise RuntimeError('CREATE_REJECTED_'+kind)
  value=data['data'];sid=value.get('id')
  if type(sid) is not int or sid<=0:raise RuntimeError('INVALID_ID')
  table='live_trading_session' if kind=='LIVE' else 'dynamic_session'
  mode='session_type' if kind=='LIVE' else 'trading_mode'
  sql=f"SELECT json_build_object('id',id,'strategy',strategy_type,'timeframe',timeframe,'mode',{mode},'status',status,'capital',initial_capital,'available',available_krw,'ratio',invest_ratio,'stop_loss',stop_loss_pct,'hold',max_hold_hours,'params',strategy_params,'orders',(SELECT count(*) FROM \"order\" WHERE session_kind='{kind}' AND session_id={sid}),'positions',(SELECT count(*) FROM position WHERE session_kind='{kind}' AND session_id={sid})) FROM {table} WHERE id={sid};"
  row=json.loads(observer.sql_query(sql))
  extra_sql=(f"SELECT json_build_object('coinPair',coin_pair,'maxInvestment',max_investment) FROM {table} WHERE id={sid};" if kind=='LIVE' else f"SELECT json_build_object('maxCandidateSize',max_candidate_size,'targetWatchSize',target_watch_size,'minAtrPct',min_atr_pct,'maxSpreadPct',max_spread_pct,'watchlistRefreshMin',watchlist_refresh_min) FROM {table} WHERE id={sid};")
  extra=json.loads(observer.sql_query(extra_sql));row['configuration']=extra;save(kind+'-stored.json',row)
  if any(extra[k]!=body[k] for k in extra):raise RuntimeError('CONFIGURATION_MISMATCH_'+kind)
  checks=[row['mode']=='REAL',row['status']=='CREATED',row['strategy']==body['strategyType'],row['timeframe']=='H1',D(str(row['capital']))==10000,D(str(row['available']))==10000,D(str(row['ratio']))==D('0.55'),D(str(row['stop_loss']))==5,row['hold']==0,row['params']==body['strategyParams'],row['orders']==0,row['positions']==0,value.get('status')=='CREATED',value.get('sessionType' if kind=='LIVE' else 'tradingMode')=='REAL',D(str(value.get('initialCapital')))==10000]
  if not all(checks):raise RuntimeError('STORED_CONTRACT_MISMATCH_'+kind)
  result['created'].append({'kind':kind,'id':sid,'request':body,'stored':row,'verified':True})
  save(kind+'-verified.json',result['created'][-1])
 save('result.json',result);print(json.dumps(result))
except Exception as e:
 save('error.json',{'category':type(e).__name__,'retry':False,'inspect_existing_records_before_further_action':True})
 print(json.dumps({'status':'FAILED_NO_RETRY','category':type(e).__name__}));raise SystemExit(1)
'''
if (ROOT/'r2-transport.json').exists():raise SystemExit('LOCAL_ATTEMPT_EXISTS')
b=base64.b64encode(remote.encode()).decode()
p=subprocess.run([r'C:\Windows\System32\OpenSSH\ssh.exe','-F',r'C:\Users\SangJoon_Lee\.ssh\config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod',"printf '%s' '"+b+"' | base64 -d | python3 -"],capture_output=True)
(ROOT/'r2-transport.json').write_text(json.dumps({'rc':p.returncode,'stderr_bytes':len(p.stderr),'stderr_sha256':hashlib.sha256(p.stderr).hexdigest()})+'\n')
(ROOT/'r2-result.json').write_bytes(p.stdout)
if p.returncode or p.stderr:raise SystemExit('CREATE_ATTEMPT_FAILED_NO_RETRY')
print(p.stdout.decode())
