"""Read predecessor records and current REAL metadata; never start or stop."""
import base64,hashlib,json,pathlib,subprocess
root=pathlib.Path(__file__).parent
remote=r'''import pathlib,sys,json,datetime
r=pathlib.Path.home()/'work-batches/eth-strategy-coldstart-20261129'
sys.path.insert(0,str(r));import observer
def load(p):return json.loads(p.read_text()) if p.exists() else None
def alive(pid):
 try:return b'python' in (pathlib.Path('/proc')/str(pid)/'cmdline').read_bytes()
 except FileNotFoundError:return False
phase=load(r/'phase.json') or {}
pid=int((r/'pid.txt').read_text())
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'master_alive':alive(pid),'observer_alive':alive(phase.get('observer_pid',0)),'error':load(r/'error.json'),'final':load(r/'final.json'),'budget':load(r/'budget.json'),'results':load(r/'results.json'),'preflight':[]}
for d in sorted(r.glob('[0-9][0-9]-*')):
 p=load(d/'preflight.json')
 if p:
  db=p['db'];out['preflight'].append({'case':d.name,'real_live_states':db['real_live_states'],'real_dynamic_states':db['real_dynamic_states'],'live_alloc':db['live_alloc'],'dynamic_alloc':db['dynamic_alloc'],'sid203_ok':db['sid203_ok']})
sql="""SELECT json_build_object('live',(SELECT json_agg(json_build_object('id',id,'status',status)) FROM live_trading_session WHERE session_type='REAL' AND status IN('CREATED','RUNNING','PAUSED')),'dynamic',(SELECT coalesce(json_agg(json_build_object('id',id,'status',status)),'[]'::json) FROM dynamic_session WHERE trading_mode='REAL' AND status IN('CREATED','RUNNING','PAUSED')),'active_orders',(SELECT count(*) FROM \"order\" WHERE state IN('PENDING','INTENT_READY','SUBMITTING','UNKNOWN','SUBMITTED','PARTIAL_FILLED') AND session_kind IN('LIVE','DYNAMIC')),'open_positions',(SELECT count(*) FROM position WHERE status IN('OPEN','CLOSING') AND session_kind IN('LIVE','DYNAMIC')),'cleanup',(SELECT count(*) FROM position_cleanup WHERE done_at IS NULL));"""
out['current']=json.loads(observer.sql_query(sql));print(json.dumps(out))
'''
b=base64.b64encode(remote.encode()).decode()
if (root/'handoff-status.json').exists():raise SystemExit('EXISTING_READ')
p=subprocess.run([r'C:\Windows\System32\OpenSSH\ssh.exe','-F',r'C:\Users\SangJoon_Lee\.ssh\config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod',"printf '%s' '"+b+"' | base64 -d | python3 -"],capture_output=True)
(root/'transport.json').write_text(json.dumps({'rc':p.returncode,'stderr_bytes':len(p.stderr),'stderr_sha256':hashlib.sha256(p.stderr).hexdigest()}))
if p.returncode or p.stderr:raise SystemExit('READ_FAILED')
(root/'handoff-status.json').write_bytes(p.stdout);print(p.stdout.decode())
