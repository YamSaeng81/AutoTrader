"""Launch a finite server-side read-only post-deploy observer once."""
import hashlib,json,pathlib,runpy
R=pathlib.Path(__file__).resolve().parent
c=runpy.run_path(str(R.parent/'ui-adopt-rollout-20261202/control.py'),run_name='postdeploy_transport')
c['call'].__globals__['ROOT']=R
raw=(R/'postdeploy_observer.py').read_bytes();compile(raw,'postdeploy_observer.py','exec')
assert not (R/'postdeploy-launch.json').exists()
code='''import hashlib,json,os,pathlib,subprocess,sys
p=json.load(sys.stdin);raw=p['source'].encode()
if hashlib.sha256(raw).hexdigest()!=p['sha256']:raise RuntimeError('TRANSFER_CHANGED')
os.umask(0o077);r=pathlib.Path.home()/'work-batches/postdeploy95-observe-20261207-r1';r.mkdir(mode=0o700)
with (r/'postdeploy_observer.py').open('xb') as f:f.write(raw)
with (r/'worker.log').open('xb') as log:
 child=subprocess.Popen([sys.executable,'-I','-B','-u',str(r/'postdeploy_observer.py')],stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True,cwd=r)
v={'pid':child.pid,'job':str(r),'sha256':p['sha256'],'read_only':True,'end_utc':'2026-12-07T07:15:00Z'}
with (r/'launch.json').open('x') as f:json.dump(v,f)
print(json.dumps(v))
'''
out=c['call'](code,json.dumps({'source':raw.decode(),'sha256':hashlib.sha256(raw).hexdigest()}).encode(),label='postdeploy-launch')
(R/'postdeploy-launch.json').write_bytes(out);print(out.decode())
