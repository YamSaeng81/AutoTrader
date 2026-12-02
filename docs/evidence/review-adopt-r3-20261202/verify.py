"""Review submitted r3 with synthetic IO only; preserve independent output outside submission."""
import pathlib,hashlib,json,subprocess,sys,shutil,os
R=pathlib.Path(__file__).resolve().parent
S=R.parent/'adopt-exec-guard-20261202'
repo=R.parents[2]
checks=[]
for line in (S/'SHA256SUMS').read_text().splitlines():
    if not line.strip():continue
    h,n=line.split(maxsplit=1);n=n.lstrip('*');p=S/n
    raw=subprocess.check_output(['git','show','a12dbc52:'+p.relative_to(repo).as_posix()],cwd=repo)
    checks.append({'file':n,'working_match':hashlib.sha256(p.read_bytes()).hexdigest()==h,
                   'blob_match':hashlib.sha256(raw).hexdigest()==h})
(R/'submission-check.json').write_text(json.dumps(checks,indent=2)+'\n')
assert len(checks)==43 and all(x['working_match'] and x['blob_match'] for x in checks)
original=R.parent/'review-adopt-r2-20261202/check.py'
assert original.read_bytes()==(S/'repro/check_reviewer_original.py').read_bytes()
(R/'repro').mkdir(exist_ok=True)
shutil.copyfile(S/'repro/check_r3.py',R/'repro/check_r3.py')
env=dict(os.environ,ADOPT_SRC=str(S/'adopt-r3'),OUT_NAME='escalation-root.json')
commands=[('reviewer-repro',[sys.executable,'-I','-B','-X','utf8',str(R/'repro/check_r3.py')]),
          ('direct-14',[sys.executable,'-I','-B','-X','utf8','-c',
           'import sys,unittest;sys.path.insert(0,'+repr(str(S/'adopt-r3'))+');import test_adopt;unittest.main(module=test_adopt,defaultTest="AdoptControlGuard",verbosity=2)'])]
rows=[]
for label,cmd in commands:
    p=subprocess.run(cmd,env=env,capture_output=True)
    (R/(label+'.stdout.txt')).write_bytes(p.stdout);(R/(label+'.stderr.txt')).write_bytes(p.stderr)
    rows.append({'case':label,'rc':p.returncode})
(R/'results.json').write_text(json.dumps(rows,indent=2)+'\n')
assert all(x['rc']==0 for x in rows),rows
print('43 working/blob matches; original reproducer unchanged; independent repro and 14 direct tests passed')
