"""Keep raw preview; merge LF-normalized Java texts to separate EOL from conflicts."""
import hashlib,json,pathlib,subprocess,tempfile
R=pathlib.Path(__file__).resolve().parent
m=__import__('runpy').run_path(str(R/'preview.py'),run_name='preview_import')
old=json.loads((R/'result.json').read_bytes());scratch=pathlib.Path(old['scratch'])
if (R/'lf-result.json').exists():raise SystemExit('LF_PREVIEW_EXISTS')
rows=[];out=R/'merged-source-lf'
for row in old['rows']:
 path=row['path'];base=m['blob'](m['BASE'],path);current=m['blob'](m['NEW'],path);theirs=(scratch/path).read_bytes()
 if base is None:result=theirs.replace(b'\r\n',b'\n');rc=0
 else:
  files=[]
  for n,b in [('ours',current),('base',base),('theirs',theirs)]:
   p=scratch/(n+'.lf');p.write_bytes(b.replace(b'\r\n',b'\n'));files.append(str(p))
  p=subprocess.run(['git','merge-file','-p',*files],capture_output=True);result=p.stdout;rc=p.returncode
 p=out/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(result)
 rows.append({'path':path,'merge_rc':rc,'sha256':hashlib.sha256(result).hexdigest(),
              'base_crlf':base.count(b'\r\n') if base else 0,'current_crlf':current.count(b'\r\n') if current else 0,'patched_base_crlf':theirs.count(b'\r\n')})
v=dict(base=m['BASE'],candidate=m['NEW'],rows=rows,clean_merge=all(r['merge_rc']==0 for r in rows),
       normalized_crlf_only=True,raw_preview_preserved=True,compiled=False,tests_run=0,product_worktree_changed=False,deployment=0)
(R/'lf-result.json').write_text(json.dumps(v,indent=2)+'\n',encoding='utf-8')
print(json.dumps(v,indent=2))
