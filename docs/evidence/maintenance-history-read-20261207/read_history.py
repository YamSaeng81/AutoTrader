"""Historical file evidence for maintenance implementation; never an admission gate."""
import base64,hashlib,json,pathlib,runpy
R=pathlib.Path(__file__).resolve().parent
m=runpy.run_path(str(R.parent/'monday-resume-20261207/read_runtime.py'),run_name='history_import');c=m['control'];c.ROOT=R
REMOTE=r'''
import base64,datetime,hashlib,json,pathlib,re,stat,sys
sys.path.insert(0,str(pathlib.Path.home()/'work-batches/ui-adopt-rollout-20261202-r1'));import ui_worker as w
h=pathlib.Path.home()/'work-batches';before=w.info('autotrader-backend-1')
if w.run(['git','rev-parse','HEAD']).decode().strip()!='bf2514f5a6cf79196c5ad65de667baf5ebd27497':raise RuntimeError('SOURCE_PIN_CHANGED')
if before['image']!='sha256:f6ef5ba9e1c923eb35b0ff356b040d440566ab01fa70fd32d2e5f07601674194':raise RuntimeError('IMAGE_PIN_CHANGED')
roots=['pair94-cont-20261202-r2','pair94-cont-20261203-r1','pair94-cont-20261204-r1','pair94-continuous-blocks']
fixed={'run-config.json','pid.txt','adopt-registration.json','handover-record.json','handover-approval.used.json','handover-consumed.json','transition-record.json','transition-approval.used.json','transition-consumed.json',
       'observer-config.json','phase.json','lease-granted.json','hold.json','error.json','watchdog-held.json','runner-exit.json'}
sensitive=re.compile(r'password|secret|api.?key|access.?key|authorization|jwt|private.?key|auth.?token',re.I)
def check_keys(obj):
 if isinstance(obj,dict):return any(sensitive.search(k) or check_keys(v) for k,v in obj.items())
 if isinstance(obj,list):return any(check_keys(v) for v in obj)
 return False
result={};complete=True
for name in roots:
 root=h/name;items={};listing=[]
 if root.is_symlink() or not root.is_dir():result[name]={'available':False};complete=False;continue
 paths=list(root.rglob('*'))
 if len(paths)>3000:raise RuntimeError('HISTORY_SCOPE_EXCEEDED')
 for p in sorted(paths):
  rel=p.relative_to(root).as_posix();s=p.lstat()
  if stat.S_ISLNK(s.st_mode):listing.append({'path':rel,'type':'symlink'});complete=False;continue
  if not stat.S_ISREG(s.st_mode):continue
  listing.append({'path':rel,'bytes':s.st_size,'mtime_ns':s.st_mtime_ns})
  if name!='pair94-continuous-blocks' and p.name not in fixed:continue
  try:
   if s.st_size>262144:items[rel]={'available':False,'reason':'SIZE_UNCONFIRMED'};complete=False;continue
   raw=p.read_bytes();after=p.stat()
   if (s.st_size,s.st_mtime_ns)!=(after.st_size,after.st_mtime_ns):items[rel]={'available':False,'reason':'CHANGED_DURING_READ'};complete=False;continue
   value=None
   if p.name!='pid.txt':
    try:value=json.loads(raw)
    except (ValueError,UnicodeDecodeError):items[rel]={'available':False,'reason':'JSON_UNCONFIRMED','sha256':hashlib.sha256(raw).hexdigest()};complete=False;continue
   if check_keys(value):items[rel]={'available':False,'reason':'SENSITIVE_KEYS_NOT_EXPORTED','sha256':hashlib.sha256(raw).hexdigest()};complete=False;continue
   items[rel]={'available':True,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'base64':base64.b64encode(raw).decode()}
  except OSError as ex:items[rel]={'available':False,'reason':type(ex).__name__};complete=False
 result[name]={'available':True,'listing':listing,'raw_files':items}
if w.info('autotrader-backend-1')!=before:raise RuntimeError('RUNTIME_CHANGED')
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'backend':before,'roots':result,'read_scope_complete':complete,
 'historical_files_only':True,'atomic_runtime_snapshot':False,'admission_authorized':False}))
'''
if __name__=='__main__':
 if (R/'collection.json').exists():raise SystemExit('HISTORY_ALREADY_COLLECTED_NO_RETRY')
 raw=c.call(REMOTE,label='maintenance-history');(R/'collection.json').write_bytes(raw);v=json.loads(raw)
 out=R/'raw';out.mkdir(exist_ok=False);manifest={};unavailable=[]
 for name,root in v['roots'].items():
  for rel,item in root.get('raw_files',{}).items():
   if not item['available']:unavailable.append({'path':name+'/'+rel,'reason':item['reason']});continue
   parts=pathlib.PurePosixPath(rel).parts
   if '..' in parts or pathlib.PurePosixPath(rel).is_absolute():raise RuntimeError('UNSAFE_RELATIVE_PATH')
   b=base64.b64decode(item['base64'],validate=True)
   if hashlib.sha256(b).hexdigest()!=item['sha256']:raise RuntimeError('TRANSFER_CHANGED')
   p=out/name/pathlib.Path(*parts);p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b);manifest[name+'/'+rel]=item['sha256']
 (R/'raw-manifest.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')
 print(json.dumps({'at':v['at'],'historical_files_only':True,'files_preserved':len(manifest),'unavailable':unavailable,
  'listings':{k:len(x.get('listing',[])) for k,x in v['roots'].items()},'admission_authorized':False},ensure_ascii=False,indent=2))
