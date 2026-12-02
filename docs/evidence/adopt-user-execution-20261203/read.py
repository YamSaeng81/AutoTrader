"""Inspect user-launched adoption after terminal Ctrl+C. Read only; no restart, lease or control requests."""
import pathlib,sys
ROOT=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent/'ui-adopt-rollout-20261202'));import control
control.ROOT=ROOT
remote='''import pathlib,sys,json,time
h=pathlib.Path.home()/'work-batches';d=h/'ui-adopt-rollout-20261202-r1';sys.path.insert(0,str(d));import ui_worker as w
r=h/'pair94-cont-20261202-r2';f=r/'01-DYNAMIC-94';out=f/'observer-output'
v={'at':w.now(),'source':w.run(['git','rev-parse','HEAD']).decode().strip(),'backend':w.info('autotrader-backend-1'),'frontend':w.info('autotrader-frontend-1'),
 'lease':w.get('trading/supervision-lease'),'cap':w.get('trading/trial-cost-cap'),'db':w.state()}
for key,p in {'phase':f/'phase.json','armed':out/'armed.json','lease_granted':out/'lease-granted.json','lease_state':out/'lease-state.json',
 'heartbeat':out/'heartbeat.json','watchdog_heartbeat':out/'watchdog-heartbeat.json','hold':out/'hold.json','observer_error':out/'error.json','observer_final':out/'final.json',
 'runner_final':r/'final.json','runner_error':r/'error.json','run_lock':h/'pair94-continuous-blocks/RUN-LOCK'}.items():
 v[key]=json.loads(p.read_text()) if p.is_file() else None
phase=v['phase'] or {};pids={'runner':int((r/'pid.txt').read_text()) if (r/'pid.txt').is_file() else None,'observer':phase.get('observer_pid'),'watchdog':phase.get('watchdog_pid')}
v['processes']={}
for key,pid in pids.items():
 p=pathlib.Path('/proc/%s/cmdline'%pid);raw=p.read_bytes() if p.is_file() else b''
 v['processes'][key]={'pid':pid,'exists':bool(raw),'matches_job':str(r).encode() in raw}
v['heartbeat_age_seconds']={n:time.time()-(out/n).stat().st_mtime for n in ['heartbeat.json','watchdog-heartbeat.json'] if (out/n).is_file()}
v['blocked_markers']=[p.name for p in (h/'pair94-continuous-blocks').glob('BLOCKED-*')]
v['sent_stop']=(out/'sent-stop').exists();v['sent_emergency_stop']=(out/'sent-emergency-stop').exists()
print(json.dumps(v))
'''
if __name__=='__main__':print(control.call(remote,label='read').decode())
