"""Read saved observations and exact historical consume bytes. No remote mutation."""
import json, pathlib, runpy
ROOT = pathlib.Path(__file__).resolve().parent
m = runpy.run_path(str(ROOT.parent/'weekend-20261204/read_status.py'), run_name='saved_read_import')
control = m['m']['m']['control']
control.ROOT = ROOT
REMOTE = r'''
import base64,collections,datetime,hashlib,json,pathlib
h=pathlib.Path.home()/'work-batches'
r=h/'dec-weekend-observe-20261204-r1'
counts=collections.Counter(); health=collections.Counter(); inputs={}; issues=[]; samples=[]
paths=sorted(r.glob('sample-*.json'))
if len(paths)>500:raise RuntimeError('SAMPLE_SCOPE_EXCEEDED')
for p in paths:
 v=json.loads(p.read_bytes()); samples.append(v)
 for a in v['alerts']:counts[a]+=1
 health[str(v.get('health',{}).get('status'))]+=1
 for k,x in v.get('inputs',{}).get('items',{}).items():inputs[k]=x
 if any(a!='INPUT_GUARD_OPEN_AT_LAST_LOG' for a in v['alerts']):
  issues.append({'file':p.name,'at':v.get('at'),'alerts':v['alerts']})
files={}; listings={}
for name in ('pair94-cont-20261203-r1','pair94-cont-20261204-r1'):
 b=h/name
 listings[name]=sorted(str(p.relative_to(b)) for p in b.rglob('*') if p.is_file())
 for rel in ('handover-consumed.json','transition-consumed.json','transition-record.json'):
  p=b/rel; key=name+'/'+rel
  if not p.exists():files[key]={'exists':False};continue
  if p.is_symlink() or not p.is_file():raise RuntimeError('RAW_FILE_TYPE_REJECTED')
  raw=p.read_bytes()
  if len(raw)>1048576:raise RuntimeError('RAW_FILE_SIZE_REJECTED')
  files[key]={'exists':True,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'base64':base64.b64encode(raw).decode()}
reports={}
for d in sorted(r.glob('report-*')):
 reports[d.name]={p.name:{'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()} for p in d.iterdir() if p.is_file()}
def doc(p):return json.loads(p.read_bytes()) if p.is_file() else None
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'samples':len(samples),'alerts':dict(counts),'health':dict(health),'other_alert_samples':issues,
 'first':samples[0] if samples else None,'last':samples[-1] if samples else None,
 'last_input_records':inputs,'state':doc(r/'state.json'),'final':doc(r/'final.json'),
 'error':doc(r/'error.json'),'reports':reports,'listings':listings,'raw_files':files}))
'''
if __name__ == '__main__':
    raw = control.call(REMOTE, label='weekend-saved')
    (ROOT/'weekend-saved.json').write_bytes(raw)
    v=json.loads(raw)
    print(json.dumps({k:v[k] for k in ('at','samples','alerts','health','other_alert_samples','state','final','error')},ensure_ascii=False))
    print(json.dumps({'raw_files':{k:{n:x[n] for n in x if n!='base64'} for k,x in v['raw_files'].items()},'reports':list(v['reports'])}))
