"""정책 manifest 생성 — python -I -B make_policy_manifest.py

monitor/ 의 실행 파일(cont_runner.SOURCES) 해시와 cont_monitor.PRODUCT·임대 정책으로 policy/policy-manifest.json 을 쓰고
review-pin(= 그 파일 바이트의 SHA-256)을 출력한다. manifest 에는 자기 해시·배포 뒤 값(이미지·기동 시각·boot)을 넣지 않는다.
같은 입력이면 같은 바이트가 나온다(키 정렬·ASCII·LF).
"""
import hashlib
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
MON = HERE / 'monitor'
sys.path.insert(0, str(MON))
sys.dont_write_bytecode = True

import cont_runner as cr  # noqa: E402
import cont_monitor as cm  # noqa: E402

sources = {n: hashlib.sha256((MON / n).read_bytes()).hexdigest() for n in cr.SOURCES}
manifest = cr.policy_manifest(cm.PRODUCT, sources)
raw = cr.manifest_bytes(manifest)
out = HERE / 'policy'
out.mkdir(exist_ok=True)
(out / cr.MANIFEST).write_bytes(raw)
pin = hashlib.sha256(raw).hexdigest()
print(json.dumps({'manifest': 'policy/' + cr.MANIFEST, 'bytes': len(raw), 'review_pin': pin, 'product_commit': cm.PRODUCT,
                  'sources': len(sources)}, indent=1))
