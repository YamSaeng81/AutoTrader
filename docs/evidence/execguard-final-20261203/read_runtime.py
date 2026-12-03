import pathlib,sys
R=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(R.parent/'ui-adopt-rollout-20261202'));import control
control.ROOT=R
remote='''import pathlib,json,sys,time
h=pathlib.Path.home()/'work-batches';sys.path.insert(0,str(h/'ui-adopt-rollout-20261202-r1'));import ui_worker as w
r=h/'pair94-cont-20261202-r2';f=r/'01-DYNAMIC-94';out=f/'observer-output'
phase=json.loads((f/'phase.json').read_text());procs={}
for name,pid in [('primary',phase['observer_pid']),('watchdog',phase['watchdog_pid'])]:
 p=pathlib.Path('/proc/%s/cmdline'%pid);procs[name]={'pid':pid,'alive_matching':p.exists() and str(r).encode() in p.read_bytes()}
d=h/'dec-day-observe-20261203-r1';launch=json.loads((d/'launch.json').read_text());p=pathlib.Path('/proc/%s/cmdline'%launch['pid'])
day={'state':json.loads((d/'state.json').read_text()),'alive_matching':p.exists() and str(d/'day_observer.py').encode() in p.read_bytes()}
cap=w.get('trading/trial-cost-cap')
print(json.dumps({'at':w.now(),'source':w.run(['git','rev-parse','HEAD']).decode().strip(),'backend':w.info('autotrader-backend-1'),'frontend':w.info('autotrader-frontend-1'),
 'db':w.state(),'lease':w.get('trading/supervision-lease'),'cap_usage':cap['usage'],'phase':phase,'processes':procs,
 'heartbeat_age_seconds':{n:time.time()-(out/n).stat().st_mtime for n in ['heartbeat.json','watchdog-heartbeat.json']},
 'hold':json.loads((out/'hold.json').read_text()) if (out/'hold.json').is_file() else None,'day':day}))
'''
if __name__=='__main__':print(control.call(remote,label='runtime-final').decode())
