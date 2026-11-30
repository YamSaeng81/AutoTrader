"""Read stored trial DYNAMIC settings and allowed scan/universe inputs only."""
import base64,hashlib,json,pathlib,subprocess
ROOT=pathlib.Path(__file__).resolve().parent
remote=r'''import pathlib,sys,json,subprocess,datetime
sys.path.insert(0,str(pathlib.Path.home()/'work-batches/live-dynamic-20261129-r1'));import monitor as m
sql="""SELECT json_build_object('at',clock_timestamp(),
 'dynamic94',(SELECT json_build_object('id',id,'strategy',strategy_type,'timeframe',timeframe,'mode',trading_mode,'status',status,'initial',initial_capital,'available',available_krw,'ratio',invest_ratio,'stop_loss_pct',stop_loss_pct,'max_hold_hours',max_hold_hours,'params',strategy_params,'max_candidate_size',max_candidate_size,'target_watch_size',target_watch_size,'min_atr_pct',min_atr_pct,'max_spread_pct',max_spread_pct,'watchlist_refresh_min',watchlist_refresh_min,'created',created_at,'started',started_at,'orders',(SELECT count(*) FROM "order" WHERE session_kind='DYNAMIC' AND session_id=94),'open_positions',(SELECT count(*) FROM position WHERE session_kind='DYNAMIC' AND session_id=94 AND status IN('OPEN','CLOSING'))) FROM dynamic_session WHERE id=94),
 'scan',(SELECT json_build_object('max_candidate_size',scan_max_candidate_size,'min_atr_pct',scan_min_atr_pct,'max_spread_pct',scan_max_spread_pct,'min_trade_value_krw',scan_min_trade_value_krw,'max_atr_pct',scan_max_atr_pct,'require_uptrend',scan_require_uptrend,'exclude_crashing',scan_exclude_crashing) FROM risk_config ORDER BY id DESC LIMIT 1),
 'eligibility',(SELECT json_agg(json_build_object('strategy',s,'enabled',(SELECT is_active FROM strategy_type_enabled WHERE strategy_name=s),'h1',(SELECT is_active FROM strategy_timeframe_enabled WHERE strategy_name=s AND timeframe='H1'))) FROM (VALUES('COMPOSITE_BREAKOUT'),('COMPOSITE_MOMENTUM_ICHIMOKU_V2')) AS t(s)),
 'other_created_dynamic',(SELECT COALESCE(json_agg(json_build_object('id',id,'status',status,'capital',initial_capital)),'[]'::json) FROM dynamic_session WHERE trading_mode='REAL' AND status IN('CREATED','RUNNING','PAUSED')));
"""
v=json.loads(m.sql_query(sql));p=subprocess.run(['docker','inspect','autotrader-backend-1'],capture_output=True);assert p.returncode==0 and not p.stderr
x=json.loads(p.stdout)[0];env=dict(s.split('=',1) for s in x['Config']['Env']);keys=['SHARED_UNIVERSE_ENABLED','SHARED_UNIVERSE_TIMEFRAME','SHARED_UNIVERSE_REFRESH_MIN']
v['universe_env']={k:{'present':k in env,'value':env.get(k)} for k in keys};v['backend_image']=x['Image'];v['mutations']=0;print(json.dumps(v))
'''
b=base64.b64encode(remote.encode()).decode();p=subprocess.run([r'C:/Windows/System32/OpenSSH/ssh.exe','-F',r'C:/Users/SangJoon_Lee/.ssh/config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod',"printf '%s' '"+b+"' | base64 -d | python3 -I -"],capture_output=True)
(ROOT/'configuration-transport.json').write_bytes((json.dumps({'rc':p.returncode,'stderr_bytes':len(p.stderr),'stderr_sha256':hashlib.sha256(p.stderr).hexdigest()})+'\n').encode());(ROOT/'configuration.json').write_bytes(p.stdout)
if p.returncode or p.stderr:raise SystemExit('CONFIGURATION_READ_UNCONFIRMED')
print(p.stdout.decode())
