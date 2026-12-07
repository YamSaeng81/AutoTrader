"""Apply pinned protection patches to their exact base, then three-way preview.
Never touches a product worktree, index, operating server or candidate under test.
"""
import hashlib,json,pathlib,subprocess,tempfile
R=pathlib.Path(__file__).resolve().parent;ROOT=R.parents[2]
P=R/'patches'
BASE='bf2514f5a6cf79196c5ad65de667baf5ebd27497';NEW='709cfd4d4e0401deca62a7560057cf828eecdab3'
PATCHES={'new-position-cache-invalidation.patch':'e23aa6ddd1859a391c5b8e60c91d80d1215440f44988d9f6dfc5bc90ef2ade78',
 'rollback-protection-live.patch':'38e338a77fc961a0d1f855676ce06ad053cd0b814935242ae33b19326df1755b',
 'rollback-protection-dynamic-bounded.patch':'08367f33cc1bdb393a9ee672e336a9a50962f02f7648f58de97915b02cb02119'}
def blob(sha,path):
 p=subprocess.run(['git','show',sha+':'+path],cwd=ROOT,capture_output=True)
 if p.returncode:return None
 return p.stdout
if __name__=='__main__':
 if (R/'result.json').exists():raise SystemExit('PREVIEW_ALREADY_CREATED')
 scratch=pathlib.Path(tempfile.mkdtemp(prefix='protection-709-preview-'));paths=set()
 for n,h in PATCHES.items():
  raw=(P/n).read_bytes();assert hashlib.sha256(raw).hexdigest()==h
  for line in raw.decode('utf-8').splitlines():
   if line.startswith('+++ b/'):
    name=line[6:];assert name.startswith('web-api/src/') and '..' not in pathlib.PurePosixPath(name).parts
    paths.add(name)
 for path in paths:
  b=blob(BASE,path)
  if b is not None:
   p=scratch/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b)
 for n in PATCHES:
  subprocess.run(['git','apply','--unidiff-zero','--',str(P/n)],cwd=scratch,check=True)
 merged=R/'merged-source';rows=[]
 for path in sorted(paths):
  base=blob(BASE,path);current=blob(NEW,path);theirs=(scratch/path).read_bytes()
  if base is None:
   if current not in (None,theirs):raise RuntimeError('ADDED_FILE_CONFLICT')
   result=theirs;rc=0
  else:
   assert current is not None
   a=scratch/'current.tmp';b=scratch/'base.tmp';c=scratch/'patched.tmp'
   a.write_bytes(current);b.write_bytes(base);c.write_bytes(theirs)
   p=subprocess.run(['git','merge-file','-p',str(a),str(b),str(c)],capture_output=True)
   result=p.stdout;rc=p.returncode
  target=merged/path;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(result)
  rows.append({'path':path,'merge_rc':rc,'candidate_changed_since_base':current!=base,'sha256':hashlib.sha256(result).hexdigest()})
 value=dict(base=BASE,candidate=NEW,patches=PATCHES,scratch=str(scratch),rows=rows,
  clean_merge=all(x['merge_rc']==0 for x in rows),compiled=False,tests_run=0,product_worktree_changed=False,deployment=0)
 (R/'result.json').write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8')
 print(json.dumps(value,indent=2))
