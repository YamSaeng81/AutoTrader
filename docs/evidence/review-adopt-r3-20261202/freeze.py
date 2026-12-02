"""Freeze accepted monitor with accepted UI product SHA. Local files only; no deployment/launch."""
import pathlib,json,hashlib,subprocess,sys,shutil
R=pathlib.Path(__file__).resolve().parent
S=R.parent/'adopt-exec-guard-20261202/adopt-r3'
repo=R.parents[2]
new=subprocess.check_output(['git','rev-parse','43e13c76'],cwd=repo).decode().strip()
old=subprocess.check_output(['git','rev-parse','48f44109'],cwd=repo).decode().strip()
changed=subprocess.check_output(['git','diff','--name-only',old,new],cwd=repo).decode().splitlines()
assert changed and all(n.startswith('crypto-trader-frontend/') for n in changed),changed
dst=R/'release-package'
dst.mkdir(exist_ok=False)
names=('cont_runner.py','cont_monitor.py','pair_monitor.py','pair_ledger.py','safe_api.py','lease_api.py','lease_keeper.py','dyn_gate_check.py','gate-dynamic.sql')
for name in names:
    raw=(S/name).read_bytes()
    if name=='cont_monitor.py':
        needle=("PRODUCT = '"+old+"'").encode();assert raw.count(needle)==1
        raw=raw.replace(needle,("PRODUCT = '"+new+"'").encode())
    (dst/name).write_bytes(raw)
sys.path.insert(0,str(dst))
import cont_runner as cr
hashes={n:hashlib.sha256((dst/n).read_bytes()).hexdigest() for n in names}
manifest=cr.manifest_bytes(cr.policy_manifest(new,hashes))
(dst/'policy-manifest.json').write_bytes(manifest)
pin=hashlib.sha256(manifest).hexdigest()
prior=hashlib.sha256((S/'policy-manifest.json').read_bytes()).hexdigest()
(dst/'templates').mkdir()
for p in (S/'templates').iterdir():
    raw=p.read_bytes()
    if p.name=='run-config.adopt.TEMPLATE.json':
        assert raw.count(prior.encode())==1
        raw=raw.replace(prior.encode(),pin.encode())
    (dst/'templates'/p.name).write_bytes(raw)
cr.check_manifest(dst,{'lease':{'review_pin':pin}})
info={'product_commit':new,'backend_code_identical_to':old,'frontend_diff_paths':changed,
      'accepted_monitor_submission':'a12dbc52','submission_pin':prior,'final_combined_review_pin':pin,
      'runtime_source_changes_from_submission':{'cont_monitor.py':'PRODUCT SHA only'},
      'native_backend_build_reused':True,'ui_final_build':'../review-adopt-r2-20261202/build-result.json',
      'manifest_check':'PASS','runtime_configuration':'UNFILLED','server_staged':False,
      'deployed':False,'lease_grants':0,'session_controls':0}
(R/'release-lock.json').write_text(json.dumps(info,indent=2)+'\n')
print(json.dumps(info))
