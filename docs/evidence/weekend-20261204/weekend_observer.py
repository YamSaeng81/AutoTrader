"""Finite read-only weekend successor; existing observer must finish first."""
import datetime as dt,hashlib,importlib.util,json,os,pathlib,time
ROOT=pathlib.Path(__file__).resolve().parent
OLD_NAME='dec-day-observe-20261204-r1'
BASE_SHA='ee40cc4bca8355c9d93bd9e8dac1ff612aa3bdc69ea286ff6071e1f27acee7e2'
START=dt.datetime(2026,12,4,23,40,tzinfo=dt.timezone.utc).timestamp()
END=dt.datetime(2026,12,6,23,10,tzinfo=dt.timezone.utc).timestamp()
REPORTS=[('%s-%s'%(day,slot),dt.datetime(2026,12,int(day[-2:]),hour,14,tzinfo=dt.timezone.utc).timestamp())
         for day in ('20261205','20261206') for slot,hour in [('1000',1),('2200',13)]]

def previous_ready(final,matching_process):
    return isinstance(final,dict) and final.get('status')=='OBSERVATIONS_FINISHED_REQUIRES_REVIEW' and matching_process is False

def read_json(p):
    return json.loads(p.read_bytes()) if p.is_file() else None

def alive(old):
    launch=read_json(old/'launch.json')
    if not isinstance(launch,dict) or type(launch.get('pid')) is not int:
        raise RuntimeError('PREVIOUS_PID_UNCONFIRMED')
    try:cmd=(pathlib.Path('/proc')/str(launch['pid'])/'cmdline').read_bytes()
    except (FileNotFoundError,ProcessLookupError):return False
    return str(old/'day_observer.py').encode() in cmd

def save_state(v):
    p=ROOT/'state.tmp'
    p.write_text(json.dumps(v),encoding='utf-8')
    os.replace(p,ROOT/'state.json')

def load_base(old):
    p=old/'day_observer.py'
    if hashlib.sha256(p.read_bytes()).hexdigest()!=BASE_SHA:raise RuntimeError('BASE_OBSERVER_SOURCE_CHANGED')
    spec=importlib.util.spec_from_file_location('reviewed_day_observer',p)
    base=importlib.util.module_from_spec(spec);spec.loader.exec_module(base)
    if base.END!=START:raise RuntimeError('PREVIOUS_END_CHANGED')
    base.ROOT=ROOT;base.END=END;base.REPORTS=REPORTS
    return base

def install_main(base,source):
    needle='time.monotonic()-last>=300'
    if source.count(needle)!=1:raise RuntimeError('SAMPLE_INTERVAL_SOURCE_CHANGED')
    import ast
    tree=ast.parse(source.replace(needle,'time.monotonic()-last>=600'))
    node=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='main')
    exec(compile(ast.Module(body=[node],type_ignores=[]),'reviewed-weekend-main','exec'),base.__dict__)

def main():
    os.umask(0o077)
    if time.time()>=END:raise RuntimeError('WEEKEND_WINDOW_EXPIRED')
    with (ROOT/'wrapper-run-once').open('x') as f:f.write(str(os.getpid()))
    old=pathlib.Path.home()/'work-batches'/OLD_NAME
    base=load_base(old)
    while True:
        now=time.time()
        if now>=END:raise RuntimeError('WEEKEND_WINDOW_EXPIRED')
        if now>=START and previous_ready(read_json(old/'final.json'),alive(old)):break
        if now>START+300:raise RuntimeError('PREVIOUS_READER_NOT_FINISHED')
        save_state({'status':'WAITING_PREVIOUS_READER','at':dt.datetime.now(dt.timezone.utc).isoformat(),
                    'pid':os.getpid(),'start_utc':dt.datetime.fromtimestamp(START,dt.timezone.utc).isoformat(),
                    'end_utc':dt.datetime.fromtimestamp(END,dt.timezone.utc).isoformat(),
                    'read_only':True,'reboot_resume':False,'trading_controls':0})
        time.sleep(15)
    # Reuse reviewed snapshot/capture/error behavior. No lease/control code is added.
    # Only sample spacing changes from 5 to 10 minutes in the separately pinned source below.
    source=(old/'day_observer.py').read_text(encoding='utf-8')
    install_main(base,source)
    base.main()

if __name__=='__main__':
    try:main()
    except Exception as exc:
        v={'at':dt.datetime.now(dt.timezone.utc).isoformat(),'category':type(exc).__name__,
           'reason':str(exc) if str(exc).isupper() else 'WITHHELD','read_only':True,'retry':False}
        with (ROOT/'error.json').open('x') as f:json.dump(v,f)
        raise
