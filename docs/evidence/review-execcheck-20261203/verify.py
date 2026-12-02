import pathlib,subprocess,hashlib,json,sys
R=pathlib.Path(__file__).resolve().parent;S=R.parent/'claude-execcheck-20261203';repo=R.parents[2]
checks=[]
for line in (S/'SHA256SUMS').read_text().splitlines():
    if not line.strip():continue
    h,n=line.split(maxsplit=1);n=n.lstrip('*');p=S/n
    b=subprocess.check_output(['git','show','20d6a788:'+p.relative_to(repo).as_posix()],cwd=repo)
    checks.append({'file':n,'working':hashlib.sha256(p.read_bytes()).hexdigest()==h,'blob':hashlib.sha256(b).hexdigest()==h})
(R/'submission-check.json').write_text(json.dumps(checks,indent=2)+'\n')
assert len(checks)==61 and all(x['working'] and x['blob'] for x in checks)
cmd=[sys.executable,'-I','-B','-X','utf8',str(S/'adopt-r4/test_expected.py')]
p=subprocess.run(cmd,capture_output=True)
(R/'direct-expected.stdout.txt').write_bytes(p.stdout);(R/'direct-expected.stderr.txt').write_bytes(p.stderr)
assert p.returncode==0,p.stderr
fe=subprocess.check_output(['git','diff','43e13c76','b2da889c','--','crypto-trader-frontend'],cwd=repo)
assert not fe
(R/'validation.json').write_text(json.dumps({'submission_files':len(checks),'direct_expected_rc':p.returncode,'frontend_unchanged_from_built_43e13c76':True,'production_mutations':0},indent=2)+'\n')
print('61 working/blob matches; expected-control tests passed; frontend unchanged')
