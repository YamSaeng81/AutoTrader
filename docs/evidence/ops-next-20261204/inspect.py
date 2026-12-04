"""Read current runtime and phase-file metadata; no control or lease calls."""
import json,pathlib,runpy,sys
R=pathlib.Path(__file__).resolve().parent
E=R.parent
m=runpy.run_path(str(E/'input-integrity-deploy-20261204/read_current.py'),run_name='runtime_import')
remote=m['remote']
needle="print(json.dumps({'at':w.now()"
extra="""def metadata(p):
 try:
  s=p.lstat()
 except FileNotFoundError:return {'exists':False}
 return {'exists':True,'size':s.st_size,'mtime_ns':s.st_mtime_ns,'mode':s.st_mode}
phase_metadata={n:metadata(f/n) for n in ['phase.json','phase.json.uncommitted']}
"""
assert remote.count(needle)==1
remote=remote.replace(needle,extra+"print(json.dumps({'phase_metadata':phase_metadata,'at':w.now()")
remote=remote.replace("approval.get('handover_record_sha256') if approval else None", "(approval.get('transition_record_sha256') or approval.get('handover_record_sha256')) if approval else None")
m['control'].ROOT=R
if __name__=='__main__':
 raw=m['control'].call(remote,label='runtime-phase')
 (R/'runtime.json').write_bytes(raw)
 v=json.loads(raw)
 print(json.dumps({k:v[k] for k in ['at','phase_metadata','processes','heartbeat_age_seconds','lease','phase','runner_error','observer_error','day']},ensure_ascii=False))
