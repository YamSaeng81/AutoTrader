"""Reuse committed read-only runtime collection; keep deployment evidence separate."""
import hashlib, json, pathlib, runpy, subprocess
R=pathlib.Path(__file__).resolve().parent
E=R.parent
repo=E.parents[1]
names=('monday-resume-20261207/read_runtime.py','weekend-20261204/read_status.py',
       'ops-next-20261204/inspect.py','input-integrity-deploy-20261204/read_current.py',
       'ui-adopt-rollout-20261202/control.py')
hashes={}
for name in names:
    p=E/name;raw=p.read_bytes()
    committed=subprocess.check_output(['git','show','HEAD:'+p.relative_to(repo).as_posix()],cwd=repo)
    assert raw.replace(b'\r\n',b'\n')==committed.replace(b'\r\n',b'\n'),name
    hashes[name]=hashlib.sha256(raw).hexdigest()
m=runpy.run_path(str(E/names[0]),run_name='preflight_read_only')
c=m['control'];c.ROOT=R
raw=c.call(m['module']['remote'],label='deployment-preflight')
with (R/'runtime.json').open('xb') as f:f.write(raw)
(R/'read-source-hashes.json').write_text(json.dumps(hashes,indent=2)+'\n',encoding='utf-8')
v=json.loads(raw)
print(json.dumps({k:v.get(k) for k in ('at','source','backend','frontend','db','lease','processes','hold','cap_usage')},ensure_ascii=False))
