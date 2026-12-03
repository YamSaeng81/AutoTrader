"""Add bounded historical rows to a new r5 input; preserve originals and refuse disagreeing duplicates."""
import hashlib,json,pathlib,sys
R=pathlib.Path(__file__).resolve().parent;E=R.parent
source=E/'claude-cause-r5-20261203/cause-r5'
sys.path.insert(0,str(source));import cause_summary as cs
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
if __name__=='__main__':
 old=E/'postlaunch-diagnosis-20261203/counts-and-lease.json'
 hist=R/'history-read-065944138426Z.json'
 doc=json.loads(old.read_bytes());added=json.loads(hist.read_bytes())
 job='pair94-cont-20261202-r2';merged={}
 for row in doc['lease_records'][job]['rows']+added['lease_records'][job]['rows']:
  at=str(row['at'])
  if at in merged and merged[at]!=row:raise RuntimeError('DUPLICATE_ROW_DISAGREES')
  merged[at]=row
 doc['lease_records'][job]={'rows':sorted(merged.values(),key=lambda r:r['at']),
  'derivation':'Union by identical at/fields. Read records came from the same stopped predecessor file; no inferred rows.',
  'original_sources':[{'path':str(p.relative_to(E)).replace(chr(92),'/'),'sha256':sha(p)} for p in [old,hist]]}
 dest=R/'combined-counts-and-lease.json'
 dest.write_text(json.dumps(doc,ensure_ascii=False,indent=2)+'\n',encoding='utf-8',newline='\n')
 spec=json.loads((source/'sources-20261203-r5.json').read_bytes());spec['base']='..'
 def update(x):
  if isinstance(x,dict):
   if x.get('path')=='postlaunch-diagnosis-20261203/counts-and-lease.json':
    x['path']='review-cause-r5-20261203/combined-counts-and-lease.json';x['sha256']=sha(dest)
   for value in x.values():update(value)
  elif isinstance(x,list):
   for value in x:update(value)
 update(spec)
 (R/'sources-extended.json').write_text(json.dumps(spec,ensure_ascii=False,indent=2)+'\n',encoding='utf-8',newline='\n')
 result=cs.build(spec,E)
 out=R/'extended-output';out.mkdir(exist_ok=False)
 (out/'summary-20261203.json').write_text(json.dumps(result,ensure_ascii=False,indent=1,default=str)+'\n',encoding='utf-8',newline='\n')
 (out/'summary-20261203.md').write_text(cs.to_markdown(result),encoding='utf-8',newline='\n')
 print(json.dumps({'historical_rows':len(added['lease_records'][job]['rows']),'union_rows':len(merged),'output':str(out)},ensure_ascii=False))
