"""Read registered pair job, own-session status and native cap. No POST."""
import pathlib,subprocess,shlex,json,hashlib,datetime
ROOT=pathlib.Path(__file__).resolve().parent
code="""import pathlib,sys,json,datetime,os
r=pathlib.Path.home()/'work-batches/pair94-20261201-r1';sys.path.insert(0,str(r));import pair_monitor as m
def load(p):return json.loads(p.read_text()) if p.is_file() else None
phase=load(r/'01-DYNAMIC-94/phase.json');out=r/'01-DYNAMIC-94/observer-output'
s=m.read(datetime.datetime.now(datetime.timezone.utc).isoformat());t=s['target'];l=s['live203']
v={'at':m.utc(),'runner_final':load(r/'final.json'),'runner_error':load(r/'error.json'),'phase':phase,'observer_final':load(out/'final.json'),'observer_error':load(out/'error.json'),'armed':load(out/'armed.json'),'heartbeat':load(out/'heartbeat.json'),'watchdog_ready':load(pathlib.Path(str(out)+'.watchdog-ready.json')),'watchdog_fired':load(out/'watchdog-fired.json'),'start_sent':(r/'01-DYNAMIC-94/sent-start').exists(),'stop_sent':(out/'sent-stop').exists(),'dyn94':{'status':t['status'],'started_epoch':t['started_epoch'],'orders':len(t['orders']),'buys':sum(x['side']=='BUY' for x in t['orders']),'sells':sum(x['side']=='SELL' for x in t['orders']),'open_positions':t['open_positions'],'decisions':t['decision_count'],'signals':[x['signal'] for x in t['decisions']],'latest_decisions':[{k:x.get(k) for k in ['coin_pair','signal','was_executed','blocked_reason']} for x in t['decisions']]},'live203':{'status':l['status'],'orders':len(l['orders']),'open_positions':len(l['open_positions'])},'cap':m.read_cap(),'blocked':[p.name for p in (pathlib.Path.home()/'work-batches/pair94-20261201-blocks').glob('BLOCKED-*')]}
v['processes']={}
for label,pid in [('runner',int((r/'pid.txt').read_text()))]+[(k,phase[k]) for k in ['observer_pid','watchdog_pid'] if phase and k in phase]:
 try:cmd=pathlib.Path('/proc/%d/cmdline'%pid).read_bytes();alive=str(r).encode() in cmd
 except FileNotFoundError:alive=False
 v['processes'][label]={'pid':pid,'alive_matches_batch':alive}
print(json.dumps(v,default=str))
"""
ssh=[r'C:/Windows/System32/OpenSSH/ssh.exe','-F',r'C:/Users/SangJoon_Lee/.ssh/config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod']
p=subprocess.run(ssh+['python3 -c '+shlex.quote(code)],capture_output=True)
stamp=datetime.datetime.now(datetime.timezone.utc).strftime('%H%M%S%f')
(ROOT/('status-'+stamp+'.json')).write_bytes(p.stdout)
(ROOT/('status-'+stamp+'-transport.json')).write_bytes(json.dumps({'rc':p.returncode,'stderr_bytes':len(p.stderr),'stderr_sha256':hashlib.sha256(p.stderr).hexdigest()}).encode())
if p.returncode or p.stderr:raise SystemExit('STATUS_NOT_CONFIRMED_NO_RETRY')
print(p.stdout.decode())
