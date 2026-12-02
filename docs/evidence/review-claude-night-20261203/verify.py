import hashlib,json,pathlib,subprocess,sys
R=pathlib.Path(__file__).resolve().parent;S=R.parent/'claude-night-20261203';repo=R.parents[2]
ref=sys.argv[1] if len(sys.argv)>1 else 'aa50b67e'
rows=[]
for line in (S/'SHA256SUMS').read_text().splitlines():
    if not line.strip():continue
    h,n=line.split(maxsplit=1);n=n.lstrip('*');p=S/n
    blob=subprocess.check_output(['git','show',ref+':'+p.relative_to(repo).as_posix()],cwd=repo)
    rows.append({'file':n,'working':hashlib.sha256(p.read_bytes()).hexdigest()==h,'commit':hashlib.sha256(blob).hexdigest()==h})
(R/('submission-check.json' if ref=='aa50b67e' else 'submission-restored-check.json')).write_text(json.dumps(rows,indent=2)+'\n')
assert all(x['working'] and x['commit'] for x in rows)
p=subprocess.run([sys.executable,'-I','-B','-X','utf8',str(S/'cause-r2/test_cause.py')],capture_output=True)
(R/'cause-tests.stdout.txt').write_bytes(p.stdout);(R/'cause-tests.stderr.txt').write_bytes(p.stderr)
assert p.returncode==0,p.stderr
print('Submission matches',len(rows),'working and committed files; cause tests passed')
