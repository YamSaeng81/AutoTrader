"""r4 집계 재현 경계 확인 — 독립 체크아웃에서 소켓·하위 프로세스·SSH 없이 실행한다.

사용: python -I -X utf8 repro_check.py <체크아웃 루트> <출력 폴더>
1) 원천 목록 3개의 모든 path·sha256 이 체크아웃 안에서 git 추적 파일과 일치하는지(파일 바이트 해시로) 확인
2) test_segments.py 의 R3Parity·RealFiles 만 실행(전체 재반복 아님)
3) sources-20261203.json 으로 cause_summary 를 다시 돌려 커밋된 cause-r4-out 과 바이트 비교
외부 호출을 시도하면 즉시 실패한다.
"""
import hashlib
import io
import json
import os
import pathlib
import socket
import subprocess
import sys
import unittest


def _forbidden(*a, **k):
    raise AssertionError('EXTERNAL_CALL_ATTEMPTED')


for _n in ('socket', 'create_connection', 'getaddrinfo'):
    setattr(socket, _n, _forbidden)
subprocess.run = subprocess.Popen = subprocess.call = subprocess.check_output = os.system = _forbidden
os.environ['PATH'] = ''   # ssh 등 실행 파일을 찾을 수 없게 한다

root = pathlib.Path(sys.argv[1]).resolve()
out = pathlib.Path(sys.argv[2]).resolve()
out.mkdir(parents=True, exist_ok=True)
pkg = root / 'docs/evidence/claude-postlaunch-20261203'
cr4 = pkg / 'cause-r4'
sys.path.insert(0, str(cr4))
report = {'checkout_root_name': root.name, 'sources': {}, 'tests': {}, 'outputs': {}}


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def walk(o, acc):
    if isinstance(o, dict):
        if 'path' in o and 'sha256' in o:
            acc.append((o['path'], o['sha256']))
        for v in o.values():
            walk(v, acc)
    elif isinstance(o, list):
        for v in o:
            walk(v, acc)


for day in ('20261201', '20261202', '20261203'):
    src = cr4 / ('sources-%s.json' % day)
    s = json.loads(src.read_text(encoding='utf-8'))
    base = (src.parent / s['base']).resolve()
    acc = []
    walk(s, acc)
    rows = []
    for p, h in acc:
        f = base / p
        rows.append({'path': p, 'exists': f.is_file(), 'sha256_ok': f.is_file() and sha(f) == h})
    report['sources'][day] = {'n': len(rows), 'all_ok': all(r['exists'] and r['sha256_ok'] for r in rows), 'rows': rows}

import test_segments as ts  # noqa: E402  (모듈 자체도 subprocess·소켓을 막는다)

buf = io.StringIO()
suite = unittest.TestSuite()
loader = unittest.defaultTestLoader
suite.addTests(loader.loadTestsFromTestCase(ts.R3Parity))
suite.addTests(loader.loadTestsFromTestCase(ts.RealFiles))
res = unittest.TextTestRunner(stream=buf, verbosity=2).run(suite)
(out / 'tests.log').write_text(buf.getvalue(), encoding='utf-8')
report['tests'] = {'run': res.testsRun, 'failures': len(res.failures), 'errors': len(res.errors), 'ok': res.wasSuccessful()}

import cause_summary as cs  # noqa: E402

regen = out / 'regen'
cs.main(['cause_summary.py', str(cr4 / 'sources-20261203.json'), str(regen)])
for name in ('summary-20261203.json', 'summary-20261203.md'):
    a, b = regen / name, pkg / 'cause-r4-out' / name
    report['outputs'][name] = {'regen_sha256': sha(a), 'committed_sha256': sha(b), 'identical': a.read_bytes() == b.read_bytes()}

ok = all(v['all_ok'] for v in report['sources'].values()) and report['tests']['ok'] and all(
    v['identical'] for v in report['outputs'].values())
report['verdict'] = 'REPRODUCED' if ok else 'NOT_REPRODUCED'
(out / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
print(report['verdict'], report['tests'], {k: v['identical'] for k, v in report['outputs'].items()},
      {d: (v['n'], v['all_ok']) for d, v in report['sources'].items()})
sys.exit(0 if ok else 1)
