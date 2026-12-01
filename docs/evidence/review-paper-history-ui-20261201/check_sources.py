import pathlib,json,hashlib,subprocess,shutil
ROOT=pathlib.Path(__file__).resolve().parent;S=ROOT.parent/'paper-history-ui-20261201';checks=[]
for line in (S/'SHA256SUMS').read_text().splitlines():
 if line.strip():
  h,n=line.split(None,1);n=n.strip().lstrip('*');checks.append({'file':n,'match':hashlib.sha256((S/n).read_bytes()).hexdigest()==h})
assert all(x['match'] for x in checks)
names=subprocess.check_output(['git','diff','--name-only','4af5bf6c','1cf01b83']).decode().splitlines()
assert len(names)==6 and all(x.startswith('crypto-trader-frontend/') for x in names)
src=sorted(p for p in (ROOT.parent/'review-pair-monitor-r2-20261201').glob('status-04*.json') if not p.name.endswith('-transport.json'))[-1]
shutil.copyfile(src,ROOT/'operation-status.json')
(ROOT/'source-check.json').write_bytes((json.dumps({'checksums':checks,'candidate_files':names,'ops_source':src.as_posix(),'reviewer_browser_reruns':0},indent=2)+'\n').encode())
print(json.dumps({'checksums':len(checks),'mismatches':0,'candidate_files':len(names)}))
