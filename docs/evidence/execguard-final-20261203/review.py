import hashlib,json,pathlib,subprocess,sys
R=pathlib.Path(__file__).resolve().parent;S=R.parent/'claude-execcheck-r5-20261203';repo=R.parents[2]
rows=[]
for line in (S/'SHA256SUMS').read_text().splitlines():
 if not line.strip():continue
 h,n=line.split(maxsplit=1);n=n.lstrip('*');p=S/n
 b=subprocess.check_output(['git','show','a4216409:'+p.relative_to(repo).as_posix()],cwd=repo)
 rows.append({'path':n,'working':hashlib.sha256(p.read_bytes()).hexdigest()==h,'blob':hashlib.sha256(b).hexdigest()==h})
(R/'submission-check.json').write_text(json.dumps(rows,indent=2)+'\n')
assert all(x['working'] and x['blob'] for x in rows)
p=subprocess.run([sys.executable,'-I','-B','-X','utf8',str(S/'adopt-r5/test_expected.py')],capture_output=True)
(R/'monitor-tests.stdout.txt').write_bytes(p.stdout);(R/'monitor-tests.stderr.txt').write_bytes(p.stderr)
assert p.returncode==0,p.stderr
print('Manifest files matched',len(rows),'; monitor direct tests passed')
