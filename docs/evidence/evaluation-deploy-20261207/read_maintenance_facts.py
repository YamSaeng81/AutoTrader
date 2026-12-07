"""Exercise the new read-only facts collector and proc adapter on production."""
import hashlib, json, pathlib, runpy
R=pathlib.Path(__file__).resolve().parent
E=R.parent
c=runpy.run_path(str(E/'ui-adopt-rollout-20261202/control.py'),run_name='facts_transport')
c['call'].__globals__['ROOT']=R
sources={n:(E/'maintenance-runtime-adapter-20261207'/n).read_text(encoding='utf-8')
         for n in ('facts_reader.py','runtime_observer.py')}
payload=json.dumps({'sources':sources,'hashes':{n:hashlib.sha256(v.encode()).hexdigest() for n,v in sources.items()}}).encode()
code='''import hashlib,json,pathlib,sys,time
p=json.load(sys.stdin)
for n,raw in p['sources'].items():
 if hashlib.sha256(raw.encode()).hexdigest()!=p['hashes'][n]:raise RuntimeError('READ_SOURCE_CHANGED')
root=pathlib.Path.home()/'work-batches';helper=root/'ui-adopt-rollout-20261202-r1/ui_worker.py'
if hashlib.sha256(helper.read_bytes()).hexdigest()!='17c3f1d1aa1d5f820702bb7b346b8e14e5e5c90c910f4e14b582e8a1990521f4':raise RuntimeError('HELPER_CHANGED')
sys.path.insert(0,str(helper.parent));import ui_worker as w
fr={'__name__':'facts_reader'};ro={'__name__':'runtime_observer'}
exec(compile(p['sources']['facts_reader.py'],'facts_reader.py','exec'),fr)
exec(compile(p['sources']['runtime_observer.py'],'runtime_observer.py','exec'),ro)
batch='pair94-cont-20261204-r1';r=root/batch
phase=json.loads((r/'01-DYNAMIC-94/phase.json').read_bytes())
pids=[int((r/'pid.txt').read_text()),phase['observer_pid'],phase['watchdog_pid']]
kernel=pathlib.Path('/proc/sys/kernel/random/boot_id').read_text().strip()
proc=ro['ProcReader']('/proc',kernel,('cont_runner.py','cont_monitor.py','approve_and_run.py'))
observe=ro['RuntimeObserver'](fr['FactsReader'](w,batch),proc,pids,time.time)
try:
 facts=observe()
 print(json.dumps({'status':'READ_CONFIRMED_NOT_ADMISSION','facts':facts,'sources':p['hashes'],'writes':0}))
except Exception as ex:
 reason=str(ex)
 if not reason or any(ch not in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ_:' for ch in reason):reason='READ_UNCONFIRMED'
 print(json.dumps({'status':'READ_REFUSED_NOT_ADMISSION','category':type(ex).__name__,'reason':reason,'sources':p['hashes'],'writes':0}))
'''
raw=c['call'](code,payload,label='maintenance-facts')
with (R/'maintenance-facts.json').open('xb') as f:f.write(raw)
print(raw.decode())
