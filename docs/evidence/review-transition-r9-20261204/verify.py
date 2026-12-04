"""Local-only review and exact product-pin adaptation; no operational calls."""
import hashlib,json,pathlib,subprocess,sys
ROOT=pathlib.Path(__file__).resolve().parent
REPO=ROOT.parents[2]
SRC=ROOT.parent/'transition-r9-20261203'
sha=lambda b:hashlib.sha256(b).hexdigest()
checks=[]
for line in (SRC/'SHA256SUMS').read_text().splitlines():
    digest,name=line.split(' ',1);name=name.lstrip(' *')
    local=(SRC/name).read_bytes()
    blob=subprocess.check_output(['git','show','b84f1000:'+str((SRC/name).relative_to(REPO)).replace('\\','/')],cwd=REPO)
    assert sha(local)==digest==sha(blob),name
    checks.append(name)
sys.path.insert(0,str(SRC/'monitor-r9'))
import cont_runner as cr
old=(SRC/'monitor-r9/policy-manifest.json').read_bytes()
assert sha(old)=='4f65e9b281b97ae4c6e520337bd24aef626a804c74bdb396f09b273cdf003dd8'
cr.check_manifest(SRC/'monitor-r9',{'lease':{'review_pin':sha(old)}})
dest=ROOT/'monitor-bf'
dest.mkdir(exist_ok=True)
product='bf2514f5a6cf79196c5ad65de667baf5ebd27497'
old_product=cr.cm.PRODUCT
diff=[]
for name in cr.SOURCES:
    data=(SRC/'monitor-r9'/name).read_bytes()
    if name=='cont_monitor.py':
        assert data.count(old_product.encode())==1
        data=data.replace(old_product.encode(),product.encode())
        diff.append(name)
    (dest/name).write_bytes(data)
sources={n:sha((dest/n).read_bytes()) for n in cr.SOURCES}
manifest=cr.manifest_bytes(cr.policy_manifest(product,sources))
(dest/'policy-manifest.json').write_bytes(manifest)
cr.cm.PRODUCT=product
cr.check_manifest(dest,{'lease':{'review_pin':sha(manifest)}})
rejected=False
try:cr.check_manifest(dest,{'lease':{'review_pin':sha(old)}})
except RuntimeError:rejected=True
assert rejected
result={'submission_entries':len(checks),'submission_local_and_commit_match':True,
        'old_manifest_valid':True,'product':product,'source_changes_only':diff,
        'review_pin':sha(manifest),'new_manifest_valid':True,'old_pin_rejected':True,
        'operational_calls':0}
(ROOT/'validation.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps(result))
