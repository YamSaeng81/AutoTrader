"""Create a new reviewed monitor copy; preserve Claude source and manifests."""
import hashlib,json,pathlib,shutil,sys
ROOT=pathlib.Path(__file__).resolve().parent
SUB=ROOT.parent/'claude-runner-lease-20261202'
OLD='434aba54e0812b4b64d541a8a2359539cc0cbccb'
NEW='48f441098fbb09ac4a0998113b5ff6cb4a9ce3cf'
MON=ROOT/'monitor';MON.mkdir()
names=['cont_runner.py','cont_monitor.py','pair_monitor.py','pair_ledger.py','safe_api.py','lease_api.py','lease_keeper.py','dyn_gate_check.py','gate-dynamic.sql']
for n in names:
    b=(SUB/'monitor'/n).read_bytes()
    if n=='cont_monitor.py':
        assert b.count(OLD.encode())==1
        b=b.replace(OLD.encode(),NEW.encode())
    (MON/n).write_bytes(b)
sys.path.insert(0,str(MON));sys.dont_write_bytecode=True
import cont_runner as cr
import cont_monitor as cm
assert cm.PRODUCT==NEW
raw=cr.manifest_bytes(cr.policy_manifest(NEW,{n:hashlib.sha256((MON/n).read_bytes()).hexdigest() for n in cr.SOURCES}))
pin=hashlib.sha256(raw).hexdigest()
(MON/'policy-manifest.json').write_bytes(raw)
POL=ROOT/'policy';POL.mkdir()
old_pin=json.loads((SUB/'policy/run-config-template.json').read_bytes())['lease']['review_pin']
for name in ['run-config-template.json','deploy-acceptance-template.json']:
    b=(SUB/'policy'/name).read_bytes().replace(OLD.encode(),NEW.encode()).replace(old_pin.encode(),pin.encode())
    (POL/name).write_bytes(b)
cfg=json.loads((POL/'run-config-template.json').read_bytes())
cr.check_manifest(MON,cfg)
try:cr.validate_run_config(cfg)
except RuntimeError as e:assert str(e)=='CONFIG_PLACEHOLDER_UNFILLED'
else:raise AssertionError('UNFILLED_TEMPLATE_ACCEPTED')
(ROOT/'runtime-package.json').write_text(json.dumps({'product':NEW,'review_pin':pin,
    'previous_product':OLD,'changes_to_monitor':['cont_monitor.py PRODUCT only'],'manifest_checks_passed':True,
    'backtest_ruleset_version':5,'server_runtime_values_not_filled':True},indent=2)+'\n')
print(json.dumps({'product':NEW,'review_pin':pin,'sources':len(cr.SOURCES)}))
