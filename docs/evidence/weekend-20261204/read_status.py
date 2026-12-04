"""Read runtime and independent weekend collector status without controls."""
import pathlib,runpy,json
R=pathlib.Path(__file__).resolve().parent
m=runpy.run_path(str(R.parent/'ops-next-20261204/inspect.py'),run_name='weekend_read_import')
remote=m['remote']
needle="print(json.dumps({'phase_metadata':phase_metadata,'at':w.now()"
extra="""wk=h/'dec-weekend-observe-20261204-r1';wl=doc(wk/'launch.json');wa=None
if isinstance(wl,dict) and type(wl.get('pid')) is int:
 try:wa=str(wk/'weekend_observer.py').encode() in (pathlib.Path('/proc')/str(wl['pid'])/'cmdline').read_bytes()
 except (FileNotFoundError,ProcessLookupError):wa=False
weekend={'launch':wl,'alive_matching':wa,'state':doc(wk/'state.json'),'error':doc(wk/'error.json'),'final':doc(wk/'final.json'),
 'worker_sha256':hashlib.sha256((wk/'weekend_observer.py').read_bytes()).hexdigest()}
"""
assert remote.count(needle)==1
remote=remote.replace(needle,extra+"print(json.dumps({'weekend':weekend,'phase_metadata':phase_metadata,'at':w.now()")

if __name__=='__main__':
    m['m']['control'].ROOT=R
    raw=m['m']['control'].call(remote,label='weekend-status')
    (R/'runtime-status.json').write_bytes(raw)
    v=json.loads(raw)
    print(json.dumps({k:v[k] for k in ['at','weekend','db','lease','processes','day']},ensure_ascii=False))
