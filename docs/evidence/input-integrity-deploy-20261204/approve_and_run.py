"""User-only one-shot approval + runner. Uploading or --check never grants a lease."""
import datetime
import hashlib
import json
import os
import pathlib
import re
import sys
import uuid

ROOT = pathlib.Path(__file__).resolve().parent
PIN = 'c9cf1cfe7576e1418a87b04d940682c76e7ca7e9a8cbd8f9aa7edc7f0607433c'

def verify(expected):
    if not re.fullmatch('[0-9a-f]{64}', expected):
        raise SystemExit('RECORD_HASH_ARGUMENT_REJECTED')
    raw = (ROOT / 'transition-record.json').read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise SystemExit('HANDOVER_RECORD_CHANGED')
    cfg = json.loads((ROOT / 'run-config.json').read_bytes())
    if cfg['mode'] != 'transition' or cfg['batch_name'] != ROOT.name or cfg['transition']['record_sha256'] != expected:
        raise SystemExit('CONFIG_RECORD_BINDING_CHANGED')
    manifest = (ROOT / 'policy-manifest.json').read_bytes()
    if hashlib.sha256(manifest).hexdigest() != PIN or cfg['lease']['review_pin'] != PIN:
        raise SystemExit('MONITOR_PIN_CHANGED')
    for name, digest in json.loads(manifest)['sources'].items():
        if pathlib.Path(name).name != name or hashlib.sha256((ROOT / name).read_bytes()).hexdigest() != digest:
            raise SystemExit('MONITOR_SOURCE_CHANGED')
    if (ROOT / 'run-once').exists() or (ROOT / 'operator-approval.json').exists():
        raise SystemExit('ALREADY_REQUESTED_DO_NOT_RERUN')
    return cfg

if len(sys.argv) != 3 or sys.argv[1] not in ('--check', '--approve-and-run'):
    raise SystemExit('USE --check RECORD_SHA OR --approve-and-run RECORD_SHA')
cfg = verify(sys.argv[2])
if sys.argv[1] == '--check':
    print(json.dumps({'status': 'SOURCE_READY_NOT_STARTED', 'batch': str(ROOT), 'record_sha256': sys.argv[2], 'lease_granted': False}))
    raise SystemExit(0)
os.umask(0o077)
at = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))
approval = {
    'schema': 'pair94-transition-operator-approval/1', 'transition_record_sha256': sys.argv[2],
    'predecessor_batch': cfg['predecessor'], 'successor_batch': ROOT.name,
    'approver_statement': '사용자가 이 명령을 직접 실행하여 고정된 인계 기록의 1회 승계를 승인함',
    'approved_at_kst': at.isoformat(timespec='microseconds'),
    'expires_at_kst': (at + datetime.timedelta(minutes=60)).isoformat(timespec='microseconds'), 'nonce': uuid.uuid4().hex,
}
path = ROOT / 'operator-approval.json'
with path.open('x') as f:
    json.dump(approval, f, ensure_ascii=True, sort_keys=True, indent=1)
    f.flush()
    os.fsync(f.fileno())
print('인계 1회 실행: 확인을 통과하면 감시 임대를 부여합니다. 같은 명령을 다시 실행하지 마세요.', flush=True)
os.execv(sys.executable, [sys.executable, '-I', '-B', str(ROOT / 'cont_runner.py'), '--transition-approval', str(path)])
