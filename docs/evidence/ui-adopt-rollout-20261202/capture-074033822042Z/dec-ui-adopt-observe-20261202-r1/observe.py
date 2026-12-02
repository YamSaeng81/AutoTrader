"""Finite server observations to Dec 2 08:00 KST; no order/session/restart controls."""
import datetime as dt,hashlib,json,os,pathlib,subprocess,sys,time,urllib.request
from decimal import Decimal as D
ROOT=pathlib.Path(__file__).resolve().parent
DEPLOY=pathlib.Path.home()/'work-batches/ui-adopt-rollout-20261202-r1'
sys.path.insert(0,str(DEPLOY))
import ui_worker as w
END=dt.datetime(2026,12,2,23,40,tzinfo=dt.timezone.utc).timestamp()
REPORT=dt.datetime(2026,12,2,13,14,tzinfo=dt.timezone.utc).timestamp()
SQL="""SELECT json_build_object(
 'live203',(SELECT status FROM live_trading_session WHERE id=203 AND session_type='REAL'),
 'live203_orders',(SELECT count(*) FROM "order" WHERE session_kind='LIVE' AND session_id=203),
 'live203_positions',(SELECT count(*) FROM position WHERE session_kind='LIVE' AND session_id=203 AND status IN('OPEN','CLOSING')),
 'dyn94',(SELECT status FROM dynamic_session WHERE id=94 AND trading_mode='REAL'),
 'dyn94_orders',(SELECT count(*) FROM "order" WHERE session_kind='DYNAMIC' AND session_id=94),
 'dyn94_positions',(SELECT count(*) FROM position WHERE session_kind='DYNAMIC' AND session_id=94 AND status IN('OPEN','CLOSING')),
 'foreign_running',(SELECT count(*) FROM live_trading_session WHERE session_type='REAL' AND status IN('RUNNING','PAUSED') AND id<>203)+(SELECT count(*) FROM dynamic_session WHERE trading_mode='REAL' AND status IN('RUNNING','PAUSED') AND id<>94),
 'foreign_positions',(SELECT count(*) FROM position WHERE status IN('OPEN','CLOSING') AND session_kind IN('LIVE','DYNAMIC') AND ((session_kind='LIVE' AND session_id=203) OR (session_kind='DYNAMIC' AND session_id=94)) IS NOT TRUE),
 'unknown_orders',(SELECT count(*) FROM "order" WHERE session_kind IN('LIVE','DYNAMIC') AND state='UNKNOWN'),
 'cleanup',(SELECT count(*) FROM position_cleanup WHERE done_at IS NULL));"""
def save(name,value):
    p=ROOT/name;tmp=ROOT/(name+'.uncommitted')
    with tmp.open('x') as f:json.dump(value,f,default=str);f.flush();os.fsync(f.fileno())
    if p.exists():raise RuntimeError('RECORD_EXISTS')
    os.rename(tmp,p)
def snapshot():
    final=json.loads((DEPLOY/'final.json').read_text())
    be=w.info('autotrader-backend-1');fe=w.info('autotrader-frontend-1')
    cap=w.get('trading/trial-cost-cap');w.cap_check(cap,exact=False)
    db=json.loads(w.m.sql_query(SQL));health=w.get('trading/health/exchange')
    alerts=[]
    for name,v,pin in [('backend',be,final['backend']),('frontend',fe,final['frontend'])]:
        if v!=pin:alerts.append(name.upper()+'_RUNTIME_CHANGED')
    if db['live203']!='RUNNING' or db['dyn94'] not in ('STOPPED','RUNNING') or (db['dyn94']=='STOPPED' and db['dyn94_positions']) or db['foreign_running'] or db['foreign_positions'] or db['unknown_orders'] or db['cleanup']:alerts.append('SESSION_OR_SETTLEMENT_REQUIRES_REVIEW')
    if health.get('status')!='UP':alerts.append('EXCHANGE_HEALTH_NOT_UP')
    p=subprocess.run(['docker','logs','--since',be['started'],'--tail','20000','autotrader-backend-1'],capture_output=True,timeout=30)
    if p.returncode:raise RuntimeError('INPUT_GUARD_LOG_READ_FAILED')
    loglines=(p.stdout+p.stderr).decode('utf-8','replace').splitlines()
    events=[s for s in loglines if 'CandleFreshnessGuard - ' in s and 'KRW-BLEND:H1' in s]
    input_guard={'market':'KRW-BLEND','timeframe':'H1','status':'UNKNOWN','log_tail_limit':20000,'tail_may_be_truncated':len(loglines)>=20000}
    if events and len(loglines)<20000:
        input_guard['status']='RECOVERED' if '판정 재개' in events[-1] else 'OPEN' if '판정 불가' in events[-1] else 'UNKNOWN'
    if input_guard['status']!='RECOVERED':alerts.append('BLEND_H1_INPUT_GUARD_'+input_guard['status'])
    lease=w.get('trading/supervision-lease')
    if db['dyn94']=='RUNNING' and not any(t.get('target')=='DYNAMIC:94' and t.get('valid') is True for t in lease.get('targets',[])):alerts.append('DYN94_RUNNING_WITHOUT_VALID_LEASE')
    if w.run(['git','rev-parse','HEAD']).decode().strip()!=w.NEW:alerts.append('SOURCE_CHANGED')
    return dict(at=w.now(),backend=be,frontend=fe,db=db,cap_usage=cap['usage'],health={k:health.get(k) for k in ['status','lastCheckedAt']},alerts=alerts,input_guard=input_guard,live203_trading_is_expected=True)
def capture_report():
    tag='20261202-2200';src=pathlib.Path.home()/'daily-check';out=ROOT/('report-'+tag);out.mkdir()
    files={}
    for name in [tag+'.txt',tag+'.txt.msg',tag+'.txt.raw','last_send']:
        p=src/name
        if not p.is_file() or p.is_symlink():raise RuntimeError('REPORT_NOT_AVAILABLE')
        b=p.read_bytes()
        if not b:raise RuntimeError('REPORT_EMPTY')
        (out/name).write_bytes(b);files[name]=dict(bytes=len(b),sha256=hashlib.sha256(b).hexdigest())
    ledger=pathlib.Path.home()/'sid203-ledger/20261202.txt'
    if not ledger.is_file() or ledger.is_symlink():raise RuntimeError('LEDGER_NOT_AVAILABLE')
    b=ledger.read_bytes()
    if not b:raise RuntimeError('LEDGER_EMPTY')
    (out/'sid203-ledger-20261202.txt').write_bytes(b);files['sid203-ledger-20261202.txt']=dict(bytes=len(b),sha256=hashlib.sha256(b).hexdigest())
    save('report-capture.json',dict(at=w.now(),files=files,status='CAPTURED_REQUIRES_REVIEW',regenerated=False,resent=False))
def main():
    os.umask(0o077)
    if time.time()>=END:raise RuntimeError('WINDOW_EXPIRED')
    if json.loads((DEPLOY/'final.json').read_text()).get('status')!='DEPLOYED_API_ACCEPTED':raise RuntimeError('DEPLOY_NOT_ACCEPTED')
    with (ROOT/'run-once').open('x') as f:f.write(str(os.getpid()))
    count=0;errors=0;alerts=0;report=False;last=0
    while time.time()<END:
        if time.monotonic()-last>=300:
            count+=1
            try:
                v=snapshot();save('sample-%04d.json'%count,v);alerts+=bool(v['alerts'])
            except Exception as e:
                errors+=1;save('sample-%04d-error.json'%count,dict(at=w.now(),category=type(e).__name__,reason=str(e) if str(e).isupper() else 'WITHHELD',values_not_assumed_zero=True))
            last=time.monotonic()
        if time.time()>=REPORT and not report:
            report=True
            try:capture_report()
            except Exception as e:
                errors+=1;save('report-error.json',dict(at=w.now(),category=type(e).__name__,automatic_retry=False))
        tmp=ROOT/'state.tmp';tmp.write_text(json.dumps(dict(at=w.now(),pid=os.getpid(),samples=count,read_errors=errors,alert_samples=alerts,report_attempted=report,end_utc=dt.datetime.fromtimestamp(END,dt.timezone.utc).isoformat(),read_only=True,reboot_resume=False)));os.replace(tmp,ROOT/'state.json')
        time.sleep(15)
    save('final.json',dict(status='OBSERVATIONS_FINISHED_REQUIRES_REVIEW',at=w.now(),samples=count,read_errors=errors,alert_samples=alerts,trading_controls=0,report_attempted=report))
if __name__=='__main__':
    try:main()
    except Exception as e:
        save('error.json',dict(at=w.now(),category=type(e).__name__,reason=str(e) if str(e).isupper() else 'WITHHELD',automatic_retry=False))
        raise SystemExit(1)
