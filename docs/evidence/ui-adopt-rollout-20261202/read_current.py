"""Read current deployment, observer and staged adoption; never execute a control."""
import pathlib,sys
ROOT=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT));import control
remote='''import pathlib,json,sys
h=pathlib.Path.home()/'work-batches';d=h/'ui-adopt-rollout-20261202-r1';sys.path.insert(0,str(d));import ui_worker as w
r=h/'dec-ui-adopt-observe-20261202-r1';v={'at':w.now(),'source':w.run(['git','rev-parse','HEAD']).decode().strip(),'backend':w.info('autotrader-backend-1'),'frontend':w.info('autotrader-frontend-1'),'lease':w.get('trading/supervision-lease'),'cap':w.get('trading/trial-cost-cap'),'db':w.state()}
for name in ['launch.json','state.json','final.json','error.json','report-capture.json','report-error.json']:
 p=r/name;v['observer_'+name]=json.loads(p.read_text()) if p.is_file() else None
launch=v['observer_launch.json']
if launch:
 p=pathlib.Path('/proc/%s/cmdline'%launch['pid']);v['observer_process_matches']=p.exists() and str(r/'observe.py').encode() in p.read_bytes()
s=h/'pair94-cont-20261202-r2'
v['adopt_staged']=(s/'staging.json').is_file();v['adopt_run_once']=(s/'run-once').exists();v['adopt_pid_exists']=(s/'pid.txt').exists()
print(json.dumps(v))
'''
if __name__=='__main__':print(control.call(remote,label='current').decode())
