"""Current read-only check after reviewing the historical RED report."""
import json,pathlib,runpy
R=pathlib.Path(__file__).resolve().parent
m=runpy.run_path(str(R.parent/'monday-resume-20261207/read_runtime.py'),run_name='after_n03_import')
c=m['control'];c.ROOT=R
if __name__=='__main__':
    if (R/'runtime-after.json').exists():raise SystemExit('ALREADY_READ_NO_RETRY')
    raw=c.call(m['module']['remote'],label='n03-current-runtime');(R/'runtime-after.json').write_bytes(raw)
    v=json.loads(raw);print(json.dumps({k:v.get(k) for k in ('at','source','backend','db','lease','processes','heartbeat_age_seconds','hold')},ensure_ascii=False,indent=2))
