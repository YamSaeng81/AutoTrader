"""One-shot authorized #94 stop and new CREATED session. Never start or delete."""
import datetime, hashlib, json, os, pathlib, sys, time, urllib.parse, urllib.request
from decimal import Decimal as D
ROOT=pathlib.Path(__file__).resolve().parent
HELPER=pathlib.Path.home()/'work-batches/ui-adopt-rollout-20261202-r1'
if hashlib.sha256((HELPER/'ui_worker.py').read_bytes()).hexdigest()!='17c3f1d1aa1d5f820702bb7b346b8e14e5e5c90c910f4e14b582e8a1990521f4':raise RuntimeError('HELPER_CHANGED')
sys.path.insert(0,str(HELPER));import ui_worker as w
OLD='bf2514f5a6cf79196c5ad65de667baf5ebd27497'
BE='sha256:f6ef5ba9e1c923eb35b0ff356b040d440566ab01fa70fd32d2e5f07601674194'
def save(n,v):
    with (ROOT/n).open('x') as f:json.dump(v,f,default=str,indent=2);f.flush();os.fsync(f.fileno())
def post(path,body=None):
    token=w.m.token()
    req=urllib.request.Request('http://127.0.0.1:8080/api/v1/'+path,
        data=json.dumps(body).encode() if body is not None else b'',
        headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'},method='POST')
    with urllib.request.urlopen(req,timeout=45) as z:v=json.load(z)
    if v.get('success') is not True or type(v.get('data')) is not dict:raise RuntimeError('POST_UNCONFIRMED_NO_RETRY')
    return v['data']
def main():
    os.umask(0o077);save('run-once.json',{'pid':os.getpid(),'at':w.now()})
    if w.run(['git','rev-parse','HEAD']).decode().strip()!=OLD or w.info('autotrader-backend-1')['image']!=BE:raise RuntimeError('PRODUCT_CHANGED')
    before=w.state();save('before.json',before)
    if before['dyn94']!='RUNNING' or before['started_epoch']!='1796182967.594155' or any(before[k]!=0 for k in ('positions','active','pending','cleanup','foreign_running')):raise RuntimeError('NOT_EMPTY_SAME_EXECUTION')
    cap=w.get('trading/trial-cost-cap');w.cap_check(cap);save('cap-before.json',cap)
    sql='''SELECT json_build_object('strategyType',strategy_type,'timeframe',timeframe,'tradingMode',trading_mode,
      'initialCapital',initial_capital,'investRatio',invest_ratio,'stopLossPct',stop_loss_pct,
      'maxCandidateSize',max_candidate_size,'targetWatchSize',target_watch_size,'minAtrPct',min_atr_pct,
      'maxSpreadPct',max_spread_pct,'watchlistRefreshMin',watchlist_refresh_min,'maxHoldHours',max_hold_hours,
      'strategyParams',strategy_params) FROM dynamic_session WHERE id=94;'''
    body=json.loads(w.m.sql_query(sql));save('source-config.json',body)
    if body['strategyType']!='COMPOSITE_MOMENTUM_ICHIMOKU_V2' or body['timeframe']!='H1' or body['tradingMode']!='REAL' or D(str(body['initialCapital']))!=10000:raise RuntimeError('SOURCE_CONFIG_CHANGED')
    if body.get('strategyParams') is None:raise RuntimeError('SOURCE_PARAMS_MISSING')
    reg=json.loads((pathlib.Path.home()/'work-batches/pair94-cont-20261202-r2/adopt-registration.json').read_bytes())
    if D(reg['started_epoch'])!=D(before['started_epoch']):raise RuntimeError('REGISTRATION_CHANGED')
    query=urllib.parse.urlencode({'expectedStartedAt':reg['started_at_kst']})
    save('stop-sent.json',{'id':94,'expectedStartedAt':reg['started_at_kst'],'at':w.now()})
    stopped=post('dynamic-sessions/94/stop?'+query);save('stop-response.json',stopped)
    end=time.monotonic()+60
    while True:
        after=w.state()
        if after['dyn94']=='STOPPED':break
        if time.monotonic()>end:raise RuntimeError('STOP_UNCONFIRMED_NO_CREATE')
        time.sleep(2)
    save('after-stop.json',after)
    if any(after[k]!=0 for k in ('positions','active','pending','cleanup','foreign_running')) or after['live203']!=before['live203'] or after['dyn_orders']!=before['dyn_orders'] or after['live_orders']!=before['live_orders']:raise RuntimeError('POST_STOP_NOT_QUIET')
    old_orders=json.loads(w.m.sql_query('SELECT COALESCE(json_agg(id ORDER BY id),\'[]\'::json) FROM "order" WHERE session_kind=\'DYNAMIC\' AND session_id=94;'))
    save('old-orders-preserved.json',old_orders)
    save('create-request.json',body);save('create-sent.json',{'at':w.now()})
    created=post('dynamic-sessions',body);save('create-response.json',created)
    sid=created.get('id')
    if type(sid) is not int or sid<=94 or created.get('status')!='CREATED' or created.get('tradingMode')!='REAL':raise RuntimeError('CREATE_IDENTITY_UNCONFIRMED')
    row=json.loads(w.m.sql_query('SELECT json_build_object(\'id\',id,\'status\',status,\'mode\',trading_mode,\'capital\',initial_capital,\'params\',strategy_params,\'started_at\',started_at) FROM dynamic_session WHERE id='+str(sid)+';'))
    if row['status']!='CREATED' or row['mode']!='REAL' or D(str(row['capital']))!=10000 or row['params']!=body['strategyParams'] or row['started_at'] is not None:raise RuntimeError('CREATED_STORED_MISMATCH')
    save('final.json',{'status':'OLD_STOPPED_NEW_CREATED_NOT_STARTED','at':w.now(),'old_id':94,'new_id':sid,'stored':row,'old_order_ids':old_orders,'old_history_deleted':False,'start_requests':0,'order_requests':0})
if __name__=='__main__':
    try:main()
    except BaseException as ex:
        save('error.json',{'category':type(ex).__name__,'reason':str(ex) if isinstance(ex,RuntimeError) else 'WITHHELD','retry':False,'at':w.now()})
        raise SystemExit(1)
