"""Pinned historical snapshot only; never a current admission/lease decision."""
import hashlib
import importlib.util
import json
from pathlib import Path

SOURCE = Path(__file__).resolve().parent.parent / 'maintenance-history-read-20261207'
SOURCE_SHA = 'c4b52c4f4ac5d0094f3eb9fa54e652ef7c71d084b1befc3df50467f760c2fb5a'
MANIFEST_SHA = '07b325ccd779cd826a270dc368d096ad5395da56a7d8f5e7f4a1c58d5007d9af'
path = SOURCE / 'history_bytes.py'
if hashlib.sha256(path.read_bytes()).hexdigest() != SOURCE_SHA:
    raise ValueError('HISTORICAL_COMPONENT_CHANGED')
spec = importlib.util.spec_from_file_location('pinned_history_component', path)
old = importlib.util.module_from_spec(spec)
spec.loader.exec_module(old)
Refused = old.Refused
CURRENT, PREVIOUS, ORIGIN, BLOCKS = old.CURRENT, old.PREVIOUS, old.ORIGIN, old.BLOCKS
strict = old.strict


def marker_links(s):
    rec = s.doc(CURRENT + '/transition-record.json')
    used = s.doc(CURRENT + '/transition-approval.used.json')
    consumed = s.doc(CURRENT + '/transition-consumed.json')
    sha = hashlib.sha256(s.raw(CURRENT + '/transition-approval.used.json')).hexdigest()
    names = [f'TRANSITION-{PREVIOUS}-DYNAMIC-94-{rec["execution"]["started_epoch"]}',
             'TRANSITION-APPROVAL-' + sha]
    old.need(consumed['markers'] == names, 'MARKER_NAMES_NOT_LINKED')
    old.need(used['predecessor_batch'] == PREVIOUS and used['successor_batch'] == CURRENT,
             'APPROVAL_BATCH_NOT_LINKED')
    begin, end = old.epoch(used['approved_at_kst']), old.epoch(used['expires_at_kst'])
    old.need(old.epoch(rec['hold']['at']) <= begin < end and end - begin <= 3600,
             'APPROVAL_TIME_NOT_LINKED')
    bodies = [s.raw(BLOCKS + '/' + n) for n in names]
    old.need(bodies[0] == bodies[1], 'MARKER_BODIES_DIFFER')
    body = strict(bodies[0])
    old.need(body['approval_sha256'] == sha and body['record_sha256'] == old.RECORD_SHA
             and body['batch'] == CURRENT and body['from_batch'] == PREVIOUS
             and body['origin_batch'] == ORIGIN and body['mode'] == 'transition'
             and body['started_epoch'] == rec['execution']['started_epoch']
             and body['from_run_lock_sha256'] == rec['block_dir']['RUN-LOCK']
             and type(body['pid']) is int and body['pid'] > 0
             and begin <= old.epoch(body['at']) <= old.epoch(consumed['at']) < end,
             'MARKER_BODY_NOT_LINKED')
    return names


def audit(root, manifest):
    old.need(type(manifest) is dict and all(type(k) is str and type(v) is str for k, v in manifest.items()),
             'MANIFEST_INVALID')
    raw = json.dumps(manifest, sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode()
    old.need(hashlib.sha256(raw).hexdigest() == MANIFEST_SHA, 'MANIFEST_PIN_CHANGED')
    root = Path(root)
    actual = set()
    for path in root.rglob('*'):
        old.need(not path.is_symlink(), 'SOURCE_SYMLINK')
        if path.is_file():
            actual.add(path.relative_to(root).as_posix())
    old.need(actual == set(manifest), 'SOURCE_INVENTORY_CHANGED')
    # Reuse the preserved component's narrower checks without editing its source.
    old.audit(root, manifest)
    names = marker_links(old.Sources(root, manifest))
    partial = sorted([CURRENT + '/' + n for n in (
        'transition-record.json', 'transition-approval.used.json', 'transition-consumed.json',
        'run-config.json', '01-DYNAMIC-94/observer-config.json',
        '01-DYNAMIC-94/observer-output/lease-granted.json')]
        + [BLOCKS + '/' + n for n in names])
    return {
        'status': 'PINNED_HISTORICAL_SNAPSHOT_NOT_ADMISSION',
        'manifest_sha256': MANIFEST_SHA,
        'hash_verified_files': len(manifest),
        'partial_relation_checked_files': partial,
        'hash_only_files': sorted(set(manifest) - set(partial)),
        'first_grant_record_linked_within_pinned_snapshot': True,
        'full_historical_semantics': 'NOT_CHECKED',
        'current_lease': 'NOT_CHECKED', 'current_processes': 'NOT_CHECKED',
        'current_db': 'NOT_CHECKED', 'planned_hold': 'NOT_CHECKED',
        'admission_authorized': False,
    }
