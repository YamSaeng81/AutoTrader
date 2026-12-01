"""Actual SQL Decimal -> record(default=str) -> observer load_config boundary."""
import pathlib,sys,tempfile,json
from decimal import Decimal
ROOT=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'execution'))
import pair_monitor as m
base=Decimal('1795947825.173954')
cfg=json.loads((ROOT/'execution/run-config.json').read_text())
cfg.update({'kind':'DYNAMIC','sid':94,'baseline_started_epoch':base,'output':'unused','block_dir':'unused'})
cfg.pop('batch_name')
results=[]
with tempfile.TemporaryDirectory() as d:
 p=pathlib.Path(d)/'old.json';m.record(p,cfg)
 try:m.load_config(p)
 except RuntimeError as e:results.append({'case':'candidate Decimal serialized as string','result':str(e),'expected':'BASELINE_REJECTED'})
 else:raise AssertionError('BASELINE_TYPE_FAILURE_NOT_REPRODUCED')
 cfg['baseline_started_epoch']=float(base)
 p=pathlib.Path(d)/'new.json';m.record(p,cfg)
 loaded,_,_=m.load_config(p)
 assert isinstance(loaded['baseline_started_epoch'],float)
 results.append({'case':'execution copy converts epoch to float','result':'PASS','epoch':loaded['baseline_started_epoch']})
original=(ROOT.parent/'dynamic-pair-monitor-r2-20261201/pair_runner.py').read_bytes()
actual=(ROOT/'execution/pair_runner.py').read_bytes()
assert actual==original.replace(b"base = hist['previous_interval']['started_epoch']",b"base = float(hist['previous_interval']['started_epoch'])")
(ROOT/'epoch-transport-results.json').write_bytes((json.dumps(results,indent=2)+'\n').encode())
print(json.dumps(results))
