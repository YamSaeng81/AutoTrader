"""Make a separate r8; preserve r7 and actual r3 history."""
import ast
import hashlib
import pathlib
import shutil
import sys

ROOT = pathlib.Path(__file__).resolve().parent
DEST = ROOT / 'monitor-r8a'
shutil.copytree(ROOT.parent / 'handover-r7-20261203/monitor-r7', DEST)
p = DEST / 'handover.py'
code = p.read_text(encoding='utf-8')
helper = '''
LEGACY_R3_REVIEW_PIN = 'a1d5895c8a6ab856bcafd10fbc8d8ff89ad9c89055d5b83b8483f03d16cf2522'
LEGACY_R3_PRODUCT = '43e13c767ed63e83ba46cfc97c2ab344bc03fcaf'

def predecessor_execution_matches(pred, oc, ex):
    """Normal r4+ uses its explicit field; only the exact accepted r3 may use its original registration."""
    if 'adopt_expected_started_at' in oc:
        return oc['adopt_expected_started_at'] == ex['started_at_kst']
    raw = read_file(pred / 'policy-manifest.json')
    if sha(raw) != LEGACY_R3_REVIEW_PIN or oc['lease']['review_pin'] != LEGACY_R3_REVIEW_PIN:
        return False
    manifest = strict_json(raw)
    if manifest['product_commit'] != LEGACY_R3_PRODUCT:
        return False
    for name, digest in manifest['sources'].items():
        if pathlib.Path(name).name != name or sha(read_file(pred / name)) != digest:
            return False
    cfg = strict_json(read_file(pred / 'run-config.json'))
    reg_raw = read_file(pred / 'adopt-registration.json')
    if cfg.get('mode') != 'adopt' or cfg['lease']['review_pin'] != LEGACY_R3_REVIEW_PIN \
            or sha(reg_raw) != cfg['adopt']['registration_sha256']:
        return False
    reg = strict_json(reg_raw)
    return (reg['schema'] == 'pair94-user-start-adoption/1' and reg['user_started'] is True
            and reg['session'] == {'kind': 'DYNAMIC', 'id': 94, 'trading_mode': 'REAL'}
            and type(reg['session']['id']) is int and reg['product_commit'] == LEGACY_R3_PRODUCT
            and reg['started_at_kst'] == ex['started_at_kst']
            and kst_exact(reg['started_at_kst']) == exact_epoch(reg['started_epoch']) == exact_epoch(ex['started_epoch']))

'''
needle = 'def predecessor_checks(rec, pred, block_dir, new_cfg):'
assert code.count(needle) == 1
code = code.replace(needle, helper + needle)
needle = "oc.get('adopt_expected_started_at') != ex['started_at_kst']"
assert code.count(needle) == 1
code = code.replace(needle, 'not predecessor_execution_matches(pred, oc, ex)')
ast.parse(code)
p.write_text(code, encoding='utf-8', newline='\n')
p = DEST / 'cont_runner.py'
code = p.read_text(encoding='utf-8')
needle = "'flat_only': True, 'control_posts': 0, 'monitor_mode': 'adopt', 'pregrant_recheck': True,"
assert code.count(needle) == 1
code = code.replace(needle, needle + "\n                         'legacy_predecessor_review_pin': handover.LEGACY_R3_REVIEW_PIN,")
ast.parse(code)
p.write_text(code, encoding='utf-8', newline='\n')
sys.path.insert(0, str(DEST))
import cont_runner as cr
import cont_monitor as cm
raw = cr.manifest_bytes(cr.policy_manifest(cm.PRODUCT, {n: hashlib.sha256((DEST / n).read_bytes()).hexdigest() for n in cr.SOURCES}))
(DEST / cr.MANIFEST).write_bytes(raw)
print(hashlib.sha256(raw).hexdigest())
