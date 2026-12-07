"""Launch approved stop/create worker once, or read its receipts."""
import hashlib,json,pathlib,runpy,sys
R=pathlib.Path(__file__).resolve().parent
c=runpy.run_path(str(R.parent/'ui-adopt-rollout-20261202/control.py'),run_name='replace_transport')
c['call'].__globals__['ROOT']=R
JOB='fresh-dynamic-replacement-20261207-r1'
if sys.argv[1:]==['launch']:
    assert not (R/'replace-launch.json').exists()
    raw=(R/'replace_session_worker.py').read_bytes();compile(raw,'replace_session_worker.py','exec')
    code='''import hashlib,json,os,pathlib,subprocess,sys
p=json.load(sys.stdin);raw=p['source'].encode()
if hashlib.sha256(raw).hexdigest()!=p['sha256']:raise RuntimeError('TRANSFER_CHANGED')
os.umask(0o077);r=pathlib.Path.home()/'work-batches'/JOB;r.mkdir(mode=0o700)
with (r/'replace_session_worker.py').open('xb') as f:f.write(raw)
with (r/'worker.log').open('xb') as log:
 child=subprocess.Popen([sys.executable,'-I','-B',str(r/'replace_session_worker.py')],stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True,cwd=r)
v={'pid':child.pid,'job':str(r),'source_sha256':p['sha256']}
with (r/'launch.json').open('x') as f:json.dump(v,f)
print(json.dumps(v))
'''.replace('JOB',repr(JOB))
    out=c['call'](code,json.dumps({'source':raw.decode(),'sha256':hashlib.sha256(raw).hexdigest()}).encode(),label='replace-launch')
    (R/'replace-launch.json').write_bytes(out);print(out.decode())
elif sys.argv[1:]==['status']:
    code='''import json,pathlib
r=pathlib.Path.home()/'work-batches'/JOB
v={n:json.loads((r/n).read_bytes()) if (r/n).is_file() else None for n in ('launch.json','before.json','source-config.json','stop-sent.json','stop-response.json','after-stop.json','old-orders-preserved.json','create-sent.json','create-response.json','final.json','error.json')}
print(json.dumps(v))
'''.replace('JOB',repr(JOB))
    out=c['call'](code,label='replace-status');(R/'replace-status.json').write_bytes(out);print(out.decode())
else:raise SystemExit('USE launch OR status')
