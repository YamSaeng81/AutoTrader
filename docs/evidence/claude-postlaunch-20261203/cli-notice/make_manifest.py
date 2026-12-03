"""CLI 후보 사본의 policy-manifest.json 재생성(이전 회차와 같은 방식: cont_runner.policy_manifest). python -I -X utf8 -B make_manifest.py"""
import hashlib
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent / 'monitor-r8a-cli'
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True
import cont_monitor as cm  # noqa: E402
import cont_runner as cr  # noqa: E402


def sha(b):
    return hashlib.sha256(b).hexdigest()


raw = cr.manifest_bytes(cr.policy_manifest(cm.PRODUCT, {n: sha((HERE / n).read_bytes()) for n in cr.SOURCES}))
old = (HERE / 'policy-manifest.json').read_bytes()
print('old', sha(old))
print('new', sha(raw))
print('PRODUCT', cm.PRODUCT, 'SOURCES', len(cr.SOURCES))
(HERE / 'policy-manifest.json').write_bytes(raw)
