"""Read-only admission/renewal observation of the user's one-shot handover."""
import pathlib
import sys
ROOT = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / 'ui-adopt-rollout-20261202'))
import control
control.ROOT = ROOT
remote = '''import hashlib,json,pathlib,sys,time
h=pathlib.Path.home()/'work-batches';sys.path.insert(0,str(h/'ui-adopt-rollout-20261202-r1'));import ui_worker as w
r=h/'pair94-cont-20261204-r1';f=r/'01-DYNAMIC-94';out=f/'observer-output'
def doc(p):return json.loads(p.read_bytes()) if p.is_file() else None
def process(pid):
 if type(pid)is not int:return {'pid':pid,'alive_matching':None}
 p=pathlib.Path('/proc')/str(pid)/'cmdline'
 try:cmd=p.read_bytes()
 except (FileNotFoundError,ProcessLookupError):return {'pid':pid,'alive_matching':False}
 return {'pid':pid,'alive_matching':str(r).encode() in cmd and any(s in cmd for s in (b'cont_runner.py',b'cont_monitor.py'))}
phase=doc(f/'phase.json');phase=phase if isinstance(phase,dict) else {}
procs={n:process(phase.get(k)) for n,k in [('primary','observer_pid'),('watchdog','watchdog_pid')]}
if (r/'pid.txt').is_file():procs['runner']=process(int((r/'pid.txt').read_text()))
approval=doc(r/'operator-approval.json')
d=h/'dec-day-observe-20261204-r1';dl=doc(d/'launch.json');dp=pathlib.Path('/proc')/str(dl['pid'])/'cmdline' if dl else None
print(json.dumps({'at':w.now(),'source':w.run(['git','rev-parse','HEAD']).decode().strip(),
 'backend':w.info('autotrader-backend-1'),'frontend':w.info('autotrader-frontend-1'),'db':w.state(),
 'lease':w.get('trading/supervision-lease'),'cap_usage':w.get('trading/trial-cost-cap')['usage'],
 'phase':phase,'processes':procs,'heartbeat_age_seconds':{n:time.time()-(out/n).stat().st_mtime if (out/n).is_file() else None for n in ['heartbeat.json','watchdog-heartbeat.json']},
 'approval_at':approval.get('approved_at_kst') if approval else None,'approval_record_sha256':approval.get('handover_record_sha256') if approval else None,
 'manifest_sha256':hashlib.sha256((r/'policy-manifest.json').read_bytes()).hexdigest(),
 'lease_granted':doc(out/'lease-granted.json'),'lease_state':doc(out/'lease-state.json'),'hold':doc(out/'hold.json'),
 'runner_error':doc(r/'error.json'),'observer_error':doc(out/'error.json'),'runner_final':doc(r/'final.json'),
 'transition_consumed':doc(r/'transition-consumed.json'),
 'day':{'state':doc(d/'state.json'),'alive_matching':dp is not None and dp.exists() and str(d/'day_observer.py').encode() in dp.read_bytes()}}))
'''
if __name__ == '__main__':
    print(control.call(remote, label='user-handover-read').decode())
