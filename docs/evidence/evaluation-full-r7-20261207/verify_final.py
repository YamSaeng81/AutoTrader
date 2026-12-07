"""Verify final evidence against both local bytes and committed Git blobs."""
import hashlib,json,pathlib,subprocess,zipfile
R=pathlib.Path(__file__).resolve().parent;ROOT=R.parents[2]
folders=('evaluation-attempt-r5-20261207','evaluation-owner-r6-20261207','n03-read-20261207-1000','evaluation-full-r7-20261207','protection-integration-preview-20261207')
counts={}
cat=subprocess.Popen(['git','cat-file','--batch'],cwd=ROOT,stdin=subprocess.PIPE,stdout=subprocess.PIPE)
try:
 for folder in folders:
  d=R.parent/folder;n=0
  for line in (d/'SHA256SUMS').read_text(encoding='utf-8').splitlines():
   h,name=line.split('  ',1);p=d/name
   assert hashlib.sha256(p.read_bytes()).hexdigest()==h,(folder,name,'local')
   request='HEAD:'+p.relative_to(ROOT).as_posix();cat.stdin.write(request.encode()+b'\n');cat.stdin.flush()
   header=cat.stdout.readline().split();assert len(header)==3 and header[1]==b'blob',(folder,name,'missing')
   raw=cat.stdout.read(int(header[2]));assert cat.stdout.read(1)==b'\n'
   assert hashlib.sha256(raw).hexdigest()==h,(folder,name,'blob');n+=1
  counts[folder]=n
finally:cat.stdin.close();cat.wait(timeout=10)
jar=json.loads((R/'lf-jar-result.json').read_bytes());p=pathlib.Path(jar['jar'])
assert hashlib.sha256(p.read_bytes()).hexdigest()==jar['jar_sha256']
with zipfile.ZipFile(p) as z:
 for item in jar['resources']:
  name='BOOT-INF/classes/'+item['path'].split('/src/main/resources/',1)[1]
  assert hashlib.sha256(z.read(name)).hexdigest()==item['sha256'],name
value=dict(evidence_files=counts,local_mismatches=0,committed_blob_mismatches=0,jar_matches=True,jar_resource_blobs_checked=len(jar['resources']),deployment=0)
(R/'final-verification.json').write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8');print(json.dumps(value))
