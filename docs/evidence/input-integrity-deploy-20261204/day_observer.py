"""Finite read-only current-state observations and two existing daily report captures."""
import datetime as dt,hashlib,json,os,pathlib,re,subprocess,sys,time
ROOT=pathlib.Path(__file__).resolve().parent
PREV=pathlib.Path.home()/'work-batches/dec-ui-adopt-observe-20261202-r1'
if hashlib.sha256((PREV/'observe.py').read_bytes()).hexdigest()!='49961e06bee7a7871a39d4a9fddc75de2780a7b3cdd730d8066327771929e397':raise RuntimeError('PREVIOUS_OBSERVER_SOURCE_CHANGED')
sys.path.insert(0,str(PREV));import observe as previous
w=previous.w
END=dt.datetime(2026,12,4,23,40,tzinfo=dt.timezone.utc).timestamp()
REPORTS=[('20261204-2200',dt.datetime(2026,12,4,13,14,tzinfo=dt.timezone.utc).timestamp())]
def save(name,value):
    p=ROOT/name;t=ROOT/(name+'.uncommitted')
    with t.open('x') as f:json.dump(value,f,default=str);f.flush();os.fsync(f.fileno())
    if p.exists():raise RuntimeError('RECORD_EXISTS')
    os.rename(t,p)
def timestamp(s):return dt.datetime.fromisoformat(re.sub(r'(\.\d{6})\d+',r'\1',s.replace('Z','+00:00'))).timestamp()
def input_logs(backend):
    p=subprocess.run(['docker','logs','--timestamps','--since',backend['started'],'autotrader-backend-1'],capture_output=True,timeout=35)
    if p.returncode:raise RuntimeError('INPUT_LOG_READ_FAILED')
    raw=p.stdout+b'\n'+p.stderr
    if len(raw)>64*1024*1024:raise RuntimeError('INPUT_LOG_WINDOW_TOO_LARGE')
    lines=sorted((s for s in raw.decode('utf-8','replace').splitlines() if s.strip()),key=lambda s:s.split()[0])
    start=timestamp(backend['started'])
    try:complete=bool(lines) and timestamp(lines[0].split()[0])-start<=90
    except (ValueError,IndexError):complete=False
    items={}
    for line in lines:
        if 'CandleFreshnessGuard - ' not in line:continue
        m=re.search(r'\[캔들 최신성\] (\S+) (판정 불가|판정 재개)',line)
        if m:items[m[1]]={'state':'OPEN_AT_LAST_LOG' if m[2]=='판정 불가' else 'RECOVERED_AT_LAST_LOG','logged_at':line.split()[0]}
        m=re.search(r'\[캔들 최신성\] BTC 급락 관문 (\S+) (판정 불가|판정 재개)',line)
        if m:items['BTC_GATE:'+m[1]]={'state':'OPEN_AT_LAST_LOG' if m[2]=='판정 불가' else 'RECOVERED_AT_LAST_LOG','logged_at':line.split()[0]}
    return {'source':'CURRENT_CONTAINER_LOG','since':backend['started'],'first_available_at':lines[0].split()[0] if lines else None,
            'history_complete_by_start_check':complete,'bytes_read':len(raw),'items':items,'note':'Absence of a new ERROR is not recovery; last log is not a live per-coin assertion.'}
def snapshot():
    final=json.loads((pathlib.Path.home()/'work-batches/input-integrity-deploy-20261204-r1/final.json').read_text())
    be=w.info('autotrader-backend-1');fe=w.info('autotrader-frontend-1');db=json.loads(w.m.sql_query(previous.SQL))
    cap=w.get('trading/trial-cost-cap');w.cap_check(cap,exact=False)
    lease=w.get('trading/supervision-lease');health=w.get('trading/health/exchange');inputs=input_logs(be)
    alerts=[]
    if be!=final['backend'] or fe!=final['frontend']:alerts.append('RUNTIME_PIN_CHANGED')
    if w.run(['git','rev-parse','HEAD']).decode().strip()!=final['source']:alerts.append('SOURCE_CHANGED')
    if health.get('status')!='UP':alerts.append('EXCHANGE_HEALTH_NOT_UP')
    if db['live203']!='RUNNING' or db['dyn94'] not in ('RUNNING','STOPPED') or db['foreign_running'] or db['foreign_positions'] or db['unknown_orders'] or db['cleanup']:alerts.append('SESSION_OR_SETTLEMENT_REQUIRES_REVIEW')
    if db['dyn94']=='RUNNING' and not any(t.get('target')=='DYNAMIC:94' and t.get('valid') is True for t in lease.get('targets',[])):alerts.append('DYN94_RUNNING_WITHOUT_VALID_LEASE')
    if not inputs['history_complete_by_start_check']:alerts.append('INPUT_LOG_HISTORY_INCOMPLETE')
    if any(v['state']=='OPEN_AT_LAST_LOG' for v in inputs['items'].values()):alerts.append('INPUT_GUARD_OPEN_AT_LAST_LOG')
    return {'at':w.now(),'backend':be,'frontend':fe,'db':db,'cap_usage':cap['usage'],'lease':lease,
            'health':{k:health.get(k) for k in ['status','lastCheckedAt']},'inputs':inputs,'alerts':alerts,'read_only':True}
def capture(tag):
    src=pathlib.Path.home()/'daily-check';out=ROOT/('report-'+tag);out.mkdir();files={}
    for n in [tag+'.txt',tag+'.txt.msg',tag+'.txt.raw','last_send']:
        p=src/n
        if not p.is_file() or p.is_symlink():raise RuntimeError('REPORT_NOT_AVAILABLE')
        b=p.read_bytes()
        if not b:raise RuntimeError('REPORT_EMPTY')
        (out/n).write_bytes(b);files[n]={'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()}
    p=pathlib.Path.home()/'sid203-ledger'/('%s.txt'%tag[:8])
    if not p.is_file() or p.is_symlink():raise RuntimeError('LEDGER_NOT_AVAILABLE')
    b=p.read_bytes()
    if not b:raise RuntimeError('LEDGER_EMPTY')
    n='sid203-ledger-%s.txt'%tag[:8];(out/n).write_bytes(b);files[n]={'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()}
    save('capture-'+tag+'.json',{'status':'CAPTURED_REQUIRES_REVIEW','at':w.now(),'files':files,'regenerated':False,'resent':False})
def main():
    os.umask(0o077)
    if time.time()>=END:raise RuntimeError('WINDOW_EXPIRED')
    with (ROOT/'run-once').open('x') as f:f.write(str(os.getpid()))
    count=errors=alerts=0;last=None;attempted=[]
    while time.time()<END:
        if last is None or time.monotonic()-last>=300:
            count+=1
            try:
                v=snapshot();save('sample-%04d.json'%count,v);alerts+=bool(v['alerts'])
            except Exception as e:
                errors+=1;save('sample-%04d-error.json'%count,{'at':w.now(),'category':type(e).__name__,'reason':str(e) if str(e).isupper() else 'WITHHELD','values_not_assumed_zero':True})
            last=time.monotonic()
        for tag,at in REPORTS:
            if time.time()>=at and tag not in attempted:
                attempted.append(tag)
                try:capture(tag)
                except Exception as e:errors+=1;save('capture-'+tag+'-error.json',{'at':w.now(),'category':type(e).__name__,'retry':False})
        p=ROOT/'state.tmp';p.write_text(json.dumps({'at':w.now(),'pid':os.getpid(),'samples':count,'read_errors':errors,'alert_samples':alerts,
            'report_attempted':attempted,'end_utc':dt.datetime.fromtimestamp(END,dt.timezone.utc).isoformat(),'read_only':True,'reboot_resume':False}));os.replace(p,ROOT/'state.json')
        time.sleep(15)
    save('final.json',{'status':'OBSERVATIONS_FINISHED_REQUIRES_REVIEW','at':w.now(),'samples':count,'read_errors':errors,'alert_samples':alerts,'report_attempted':attempted,'trading_controls':0})
if __name__=='__main__':
    try:main()
    except Exception as e:
        save('error.json',{'at':w.now(),'category':type(e).__name__,'reason':str(e) if str(e).isupper() else 'WITHHELD','retry':False});raise
