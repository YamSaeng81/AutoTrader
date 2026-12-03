"""r7 policy-manifest.json 재생성(로컬 파일만). python -I -B make_manifest.py"""
import hashlib, pathlib, sys
sys.dont_write_bytecode = True
R7 = pathlib.Path(__file__).resolve().parent / 'monitor-r7'
sys.path.insert(0, str(R7))
import cont_runner as cr, cont_monitor as cm
raw = cr.manifest_bytes(cr.policy_manifest(cm.PRODUCT, {n: hashlib.sha256((R7 / n).read_bytes()).hexdigest() for n in cr.SOURCES}))
(R7 / cr.MANIFEST).write_bytes(raw)
print(hashlib.sha256(raw).hexdigest())
