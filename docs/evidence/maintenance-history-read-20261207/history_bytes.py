"""Read-only historical linkage component. Does not decide current admission."""
import datetime,decimal,hashlib,json,pathlib
D=decimal.Decimal
CURRENT='pair94-cont-20261204-r1';PREVIOUS='pair94-cont-20261203-r1';ORIGIN='pair94-cont-20261202-r2';BLOCKS='pair94-continuous-blocks'
RECORD_SHA='d6eff42dc635c11f7c236d5f79f8bb3deb8b1751f8f4f08bf07592d6e5380656'
CONSUMED_SHA='7cd34322cdc1481f6d7d5a225bd7ffe49c4a86c402ece5c9661658f4da7f3df7'
class Refused(ValueError):pass
def need(ok,reason):
 if ok is not True:raise Refused(reason)
def strict(raw):
 def pairs(rows):
  out={}
  for k,v in rows:
   need(k not in out,'DUPLICATE_JSON_KEY');out[k]=v
  return out
 def bad(x):raise Refused('NONFINITE_JSON')
 return json.loads(raw,object_pairs_hook=pairs,parse_float=D,parse_constant=bad)
def epoch(value):
 dt=datetime.datetime.fromisoformat(value.replace('Z','+00:00'));need(dt.tzinfo is not None,'NAIVE_TIME')
 delta=dt.astimezone(datetime.timezone.utc)-datetime.datetime(1970,1,1,tzinfo=datetime.timezone.utc)
 return D(delta.days*86400+delta.seconds)+D(delta.microseconds)/1000000
class Sources:
 def __init__(self,root,manifest):self.root=pathlib.Path(root);self.manifest=dict(manifest)
 def raw(self,name):
  path=pathlib.PurePosixPath(name)
  need(not path.is_absolute() and '..' not in path.parts and name in self.manifest,'UNREGISTERED_SOURCE')
  p=self.root.joinpath(*path.parts)
  for part in (p,*p.parents):
   need(not part.is_symlink(),'SOURCE_SYMLINK')
   if part==self.root:break
  need(p.is_file(),'SOURCE_MISSING');raw=p.read_bytes()
  need(hashlib.sha256(raw).hexdigest()==self.manifest[name],'SOURCE_HASH_CHANGED')
  return raw
 def doc(self,name):return strict(self.raw(name))
 def bound(self,name,h):need(hashlib.sha256(self.raw(name)).hexdigest()==h,'REFERENCE_HASH_CHANGED')
def audit(root,manifest):
 s=Sources(root,manifest)
 for name in manifest:s.raw(name)
 s.bound(CURRENT+'/transition-record.json',RECORD_SHA)
 s.bound(PREVIOUS+'/handover-consumed.json',CONSUMED_SHA)
 rec=s.doc(CURRENT+'/transition-record.json');pred=rec['predecessor'];origin=rec['origin']
 need(pred['batch']==PREVIOUS and origin['batch']==ORIGIN,'BATCH_CHANGED')
 refs={PREVIOUS+'/run-config.json':pred['run_config_sha256'],
       PREVIOUS+'/handover-record.json':pred['handover_record_sha256'],
       PREVIOUS+'/handover-approval.used.json':pred['handover_approval_sha256'],
       PREVIOUS+'/handover-consumed.json':pred['handover_consumed_sha256'],
       PREVIOUS+'/01-DYNAMIC-94/observer-config.json':pred['observer_config_sha256'],
       ORIGIN+'/run-config.json':origin['run_config_sha256']}
 for name,h in refs.items():s.bound(name,h)
 used=s.doc(CURRENT+'/transition-approval.used.json');consumed=s.doc(CURRENT+'/transition-consumed.json');spec=consumed['spec']
 approval_sha=hashlib.sha256(s.raw(CURRENT+'/transition-approval.used.json')).hexdigest()
 need(spec['record_sha256']==RECORD_SHA and spec['approval_sha256']==approval_sha
      and used['transition_record_sha256']==RECORD_SHA,'APPROVAL_NOT_LINKED')
 need(type(consumed['markers']) is list and len(consumed['markers'])==2 and len(set(consumed['markers']))==2,'MARKER_LIST_INVALID')
 expected=dict(rec['block_dir'])
 for name in consumed['markers']:
  need('/' not in name and '\\' not in name,'MARKER_PATH_INVALID')
  s.bound(BLOCKS+'/'+name,consumed['marker_sha256']);expected[name]=consumed['marker_sha256']
 actual={name[len(BLOCKS)+1:]:h for name,h in manifest.items() if name.startswith(BLOCKS+'/')}
 need(actual==expected==spec['block_dir_expected'],'MARKER_INVENTORY_CHANGED')
 cfg=s.doc(CURRENT+'/run-config.json');obs=s.doc(CURRENT+'/01-DYNAMIC-94/observer-config.json')
 need(obs['transition']==spec and obs['lease']==cfg['lease'],'OBSERVER_NOT_LINKED')
 need(D(str(obs['baseline_started_epoch']))==D(rec['execution']['started_epoch'])
      and obs['adopt_expected_started_at']==rec['execution']['started_at_kst'],'EXECUTION_NOT_LINKED')
 grant=s.doc(CURRENT+'/01-DYNAMIC-94/observer-output/lease-granted.json')
 need(set(grant)=={'at','first_grant','product_boot_id','target','ttl_seconds'} and grant['first_grant'] is True
      and grant['target']=='DYNAMIC:94' and type(grant['ttl_seconds']) is int and grant['ttl_seconds']==90
      and grant['product_boot_id']==cfg['lease']['accepted_product_boot_id'],'FIRST_GRANT_INVALID')
 need(isinstance(grant['at'],(int,D)) and type(grant['at']) is not bool and D(grant['at']).is_finite()
      and epoch(consumed['at'])<=D(grant['at']),'FIRST_GRANT_TIME_UNLINKED')
 return {'status':'HISTORICAL_BYTES_LINKED_NOT_ADMISSION','files_checked':len(manifest),'fixed_references':len(refs)+2,
         'block_markers_checked':len(actual),'first_grant_evidence':True,'current_lease':'NOT_CHECKED',
         'current_processes':'NOT_CHECKED','current_db':'NOT_CHECKED','planned_hold':'NOT_CHECKED','admission_authorized':False}
if __name__=='__main__':
 r=pathlib.Path(__file__).resolve().parent
 value=audit(r/'raw',strict((r/'raw-manifest.json').read_bytes()))
 (r/'history-result.json').write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8');print(json.dumps(value))
