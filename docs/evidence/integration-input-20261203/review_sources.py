"""Verify submission checksums and clean cherry-pick equivalence, without production access."""
import hashlib,json,pathlib,subprocess
R=pathlib.Path(__file__).resolve().parent
repo=R.parents[2]
def git(*a):return subprocess.check_output(['git','-C',str(repo),*a])
def patchid(sha):
 p=subprocess.run(['git','patch-id','--stable'],input=git('show',sha),capture_output=True,check=True)
 return p.stdout.decode().split()[0]
if __name__=='__main__':
 folder=R.parent/'reserved-input-guard-20261203';checks=[]
 for line in (folder/'SHA256SUMS').read_text().splitlines():
  expected,name=line.split(maxsplit=1);name=name.lstrip('*')
  raw=(folder/name).read_bytes();blob=git('show','6ec9aa4c:'+str((folder/name).relative_to(repo)).replace(chr(92),'/'))
  checks.append({'path':name,'working_matches':hashlib.sha256(raw).hexdigest()==expected,'blob_matches':hashlib.sha256(blob).hexdigest()==expected})
 pairs=[('b7abcc51','a45a0f2ad'),('b8957b9a','7fb7e7af4'),('87f9aaad','bf2514f5a')]
 patches=[{'submitted':a,'integrated':b,'patch_id_equal':patchid(a)==patchid(b)} for a,b in pairs]
 paths=git('diff','--name-only','b2da889c','bf2514f5a').decode().splitlines()
 out={'source':'bf2514f5a6cf79196c5ad65de667baf5ebd27497','submission':checks,'patches':patches,'changed_paths':paths,
      'frontend_compose_migration_changed':any(p.startswith('crypto-trader-frontend/') or p=='docker-compose.prod.yml' or '/db/migration/' in p for p in paths)}
 (R/'source-review.json').write_text(json.dumps(out,indent=2)+'\n',encoding='utf-8',newline='\n')
 assert all(c['working_matches'] and c['blob_matches'] for c in checks)
 assert all(p['patch_id_equal'] for p in patches)
 assert not out['frontend_compose_migration_changed']
 print(json.dumps({'checksums':len(checks),'patches':len(patches),'paths':len(paths),'all_match':True}))
