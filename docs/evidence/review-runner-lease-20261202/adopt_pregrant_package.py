"""Seal the corrected monitor copy and bind deployment to its new policy hash."""
import hashlib,json,pathlib,shutil,sys
ROOT=pathlib.Path(__file__).resolve().parent;MON=ROOT/'monitor-r2'
old=json.loads((ROOT/'runtime-package.json').read_bytes());old_pin=old['review_pin']
shutil.copyfile(ROOT/'runtime-package.json',ROOT/'runtime-package-before-pregrant.json')
shutil.copytree(ROOT/'policy',ROOT/'policy-before-pregrant')
sys.path.insert(0,str(MON));sys.dont_write_bytecode=True
import cont_runner as cr
import cont_monitor as cm
assert cm.PRODUCT==old['product']
raw=cr.manifest_bytes(cr.policy_manifest(cm.PRODUCT,{n:hashlib.sha256((MON/n).read_bytes()).hexdigest() for n in cr.SOURCES}))
pin=hashlib.sha256(raw).hexdigest();(MON/'policy-manifest.json').write_bytes(raw)
for p in (ROOT/'policy').iterdir():
    if p.is_file():p.write_bytes(p.read_bytes().replace(old_pin.encode(),pin.encode()))
cfg=json.loads((ROOT/'policy/run-config-template.json').read_bytes());cr.check_manifest(MON,cfg)
p=ROOT/'rollout_worker.py';b=p.read_bytes();assert b.count(old_pin.encode())==1
p.write_bytes(b.replace(old_pin.encode(),pin.encode()))
out=dict(old,review_pin=pin,previous_review_pin=old_pin,monitor_directory='monitor-r2',
         changes_to_monitor=['cont_monitor.py PRODUCT pin','pre-admission start/exception/watchdog HOLD without liquidation'],
         pregrant_before_failed=3,pregrant_after_passed=3,admission_after_passed=25)
(ROOT/'runtime-package.json').write_text(json.dumps(out,indent=2)+'\n')
print(json.dumps({'review_pin':pin,'product':cm.PRODUCT,'sources':len(cr.SOURCES)}))
