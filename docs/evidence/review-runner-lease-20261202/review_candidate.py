"""Independent local review; preserve Claude's uncommitted submission and run logs."""
import ast, hashlib, json, os, pathlib, subprocess, sys

ROOT = pathlib.Path(__file__).resolve().parent
REPO = ROOT.parents[2]
SUB = ROOT.parent / 'claude-runner-lease-20261202'
MON = SUB / 'monitor'
SHA = '434aba54e0812b4b64d541a8a2359539cc0cbccb'

def git(*args):
    return subprocess.check_output(['git', *args], cwd=REPO).decode().strip()

rows = []
for line in (SUB / 'SHA256SUMS').read_text().splitlines():
    expected, name = line.split('  ', 1)
    p = SUB / name
    rows.append({'path': name, 'matches': hashlib.sha256(p.read_bytes()).hexdigest() == expected})
assert rows and all(x['matches'] for x in rows)
sys.path.insert(0, str(MON))
sys.dont_write_bytecode = True
import cont_runner as cr
import cont_monitor as cm
raw = (SUB / 'policy/policy-manifest.json').read_bytes()
manifest = json.loads(raw)
assert manifest['product_commit'] == cm.PRODUCT == SHA
assert manifest == cr.policy_manifest(SHA, manifest['sources'])
assert all(hashlib.sha256((MON/n).read_bytes()).hexdigest() == h for n,h in manifest['sources'].items())
cfg = json.loads((SUB / 'policy/run-config-template.json').read_bytes())
assert cfg['lease']['review_pin'] == hashlib.sha256(raw).hexdigest()
try:
    cr.validate_run_config(cfg)
    raise AssertionError('TEMPLATE_ACCEPTED')
except RuntimeError as e:
    assert str(e) == 'CONFIG_PLACEHOLDER_UNFILLED'
assert git('rev-parse', 'integration/supervised-dynamic-r2-db064fbd') == SHA
(ROOT/'submission-review.json').write_text(json.dumps({'source':SHA,'submitted_files':rows,
    'review_pin':hashlib.sha256(raw).hexdigest(),'manifest_matches':True,
    'candidate_diff':git('diff','--stat','db064fbd',SHA),'submission_was_uncommitted':True},indent=2)+'\n')
out=ROOT/'direct-monitor';out.mkdir()
env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1',PYTHONUTF8='1')
results=[]
for name in ['test_admission.py','test_lease_keeper.py','test_cont.py','test_r1_quiescent.py']:
    with (out/(name+'.log')).open('xb') as log:
        p=subprocess.run([sys.executable,'-I','-B','-X','utf8',str(MON/name)],cwd=MON,env=env,stdout=log,stderr=subprocess.STDOUT)
    results.append({'test':name,'rc':p.returncode})
    (out/'results.json').write_text(json.dumps(results,indent=2)+'\n')
    if p.returncode:raise SystemExit('DIRECT_MONITOR_FAILED')
print(json.dumps({'source':SHA,'submission_files':len(rows),'mismatches':0,'tests':results}))
