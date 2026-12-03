"""Read only: diagnose the handover record preparation after backend acceptance."""
import json
import pathlib
import sys
ROOT = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / 'ui-adopt-rollout-20261202'))
import control
control.ROOT = ROOT
remote = '''import hashlib,json,pathlib,sys
h=pathlib.Path.home()/'work-batches'
sys.path.insert(0,str(h/'ui-adopt-rollout-20261202-r1'));import ui_worker as u
r=h/'pair94-cont-20261202-r2';folder=r/'01-DYNAMIC-94';oc=json.loads((folder/'observer-config.json').read_bytes())
out=folder/'observer-output';next_root=h/'pair94-cont-20261203-r1'
print(json.dumps({'at':u.now(),'source':u.run(['git','rev-parse','HEAD']).decode().strip(),'backend':u.info('autotrader-backend-1'),
 'frontend':u.info('autotrader-frontend-1'),'state':u.state(),'lease':u.get('trading/supervision-lease'),'cap':u.get('trading/trial-cost-cap'),
 'observer_config_keys':sorted(oc),'observer_execution_fields':{k:v for k,v in oc.items() if 'started' in k or 'epoch' in k or k in ['mode','handover']},
 'phase':json.loads((folder/'phase.json').read_bytes()),'hold':json.loads((out/'hold.json').read_bytes()),
 'successor_exists':next_root.exists(),'successor_files':sorted(p.name for p in next_root.iterdir()) if next_root.exists() else [],
 'predecessor_output_names':sorted(p.name for p in out.iterdir()),
 'registration':{k:v for k,v in json.loads((r/'adopt-registration.json').read_bytes()).items() if k in ['schema','session','started_at_kst','started_epoch','product_commit']},
 'registration_hash_matches_config':hashlib.sha256((r/'adopt-registration.json').read_bytes()).hexdigest()==json.loads((r/'run-config.json').read_bytes())['adopt']['registration_sha256'],
 'old_manifest_sha256':hashlib.sha256((r/'policy-manifest.json').read_bytes()).hexdigest()}))
'''
data = control.call(remote)
(ROOT / 'diagnosis.json').write_bytes(data)
print(data.decode())
