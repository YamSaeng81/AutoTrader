"""배치 폴더용 manifest.json 생성(로컬·서버 공용, 외부 호출 없음). python3 -I make_manifest.py <폴더>"""
import hashlib
import json
import pathlib
import sys

FILES = ('cont_runner.py', 'cont_monitor.py', 'pair_monitor.py', 'pair_ledger.py', 'safe_api.py', 'gate-dynamic.sql', 'dyn_gate_check.py')
root = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else '.')
m = {n: hashlib.sha256((root / n).read_bytes()).hexdigest() for n in FILES}
(root / 'manifest.json').write_text(json.dumps(m, indent=2, sort_keys=True) + '\n')
print(json.dumps(m, indent=2, sort_keys=True))
