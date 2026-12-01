import pathlib,json,hashlib,subprocess,shutil
ROOT=pathlib.Path(__file__).resolve().parent;S=ROOT.parent/'data-cleanup-prep-20261201'
rows=[]
for line in (S/'SHA256SUMS').read_text().splitlines():
 if line.strip():
  h,n=line.split(None,1);n=n.strip().lstrip('*');rows.append({'file':n,'match':hashlib.sha256((S/n).read_bytes()).hexdigest()==h})
assert all(x['match'] for x in rows)
files=subprocess.check_output(['git','diff','--name-only','44ab73de','8bba0079']).decode().splitlines()
assert len(files)==5 and all(x.startswith('crypto-trader-frontend/') for x in files)
status=sorted((ROOT.parent/'review-pair-monitor-r2-20261201').glob('status-02*.json'))
status=[p for p in status if not p.name.endswith('-transport.json')][-1]
shutil.copyfile(status,ROOT/'operation-status.json')
v={'checksums':rows,'frontend_files':files,'reviewer_reran_pg_or_browser':False,'operation_source':status.as_posix(),'operation_sha256':hashlib.sha256(status.read_bytes()).hexdigest()}
(ROOT/'source-check.json').write_bytes((json.dumps(v,indent=2)+'\n').encode())
print(json.dumps({'checksums':len(rows),'mismatches':0,'frontend_files':len(files)}))
