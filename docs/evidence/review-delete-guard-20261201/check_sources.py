import pathlib,json,hashlib,subprocess,shutil
ROOT=pathlib.Path(__file__).resolve().parent;S=ROOT.parent/'delete-guard-20261201';rows=[]
for line in (S/'SHA256SUMS').read_text().splitlines():
 if line.strip():
  h,n=line.split(None,1);n=n.strip().lstrip('*');rows.append({'file':n,'match':hashlib.sha256((S/n).read_bytes()).hexdigest()==h})
assert all(x['match'] for x in rows)
files=subprocess.check_output(['git','diff','--name-only','44ab73de','5ab4c7b6']).decode().splitlines()
assert len(files)==23 and not any('/migration/' in x or x.endswith('docker-compose.prod.yml') for x in files)
src=sorted(p for p in (ROOT.parent/'review-pair-monitor-r2-20261201').glob('status-02*.json') if not p.name.endswith('-transport.json'))[-1]
shutil.copyfile(src,ROOT/'operation-status.json')
v={'checksum_rows':rows,'candidate_files':files,'operation_source':src.as_posix(),'operation_sha256':hashlib.sha256(src.read_bytes()).hexdigest(),'reviewer_test_reruns':0,'production_writes':0}
(ROOT/'source-check.json').write_bytes((json.dumps(v,indent=2)+'\n').encode())
print(json.dumps({'checksums':len(rows),'mismatches':0,'candidate_files':len(files)}))
