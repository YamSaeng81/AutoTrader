import json,pathlib,runpy
R=pathlib.Path(__file__).resolve().parent
m=runpy.run_path(str(R.parent/'monday-resume-20261207/read_runtime.py'),run_name='final_runtime_import');c=m['control'];c.ROOT=R
if __name__=='__main__':
 if (R/'runtime-final.json').exists():raise SystemExit('ALREADY_READ_NO_RETRY')
 raw=c.call(m['module']['remote'],label='development-final-runtime');(R/'runtime-final.json').write_bytes(raw);v=json.loads(raw)
 print(json.dumps({k:v.get(k) for k in ('at','source','backend','db','lease','processes','hold')},ensure_ascii=False))
