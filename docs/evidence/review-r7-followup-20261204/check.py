"""Independent local review. Does not overwrite submission evidence."""
import hashlib,json,pathlib,subprocess,sys,os,runpy
R=pathlib.Path(__file__).resolve().parent
S=R.parent/'claude-r7-followup-20261204'
repo=R.parents[2]
rows=[]
for line in (S/'SHA256SUMS').read_text().splitlines():
    h,n=line.split(maxsplit=1);n=n.lstrip('*')
    p=S/n
    blob=subprocess.check_output(['git','show','e1015f41:'+p.relative_to(repo).as_posix()],cwd=repo)
    assert hashlib.sha256(p.read_bytes()).hexdigest()==h
    assert hashlib.sha256(blob).hexdigest()==h
    rows.append(n)
(R/'hash-check.json').write_text(json.dumps({'commit':'e1015f41','count':len(rows),'mismatches':0}),encoding='utf-8')
tests=[('cause-r8',n) for n in ['test_segments_r8.py','test_segments_r7.py','test_segments_r6.py','test_segments_r5.py','test_segments.py','test_cause.py']]
tests += [('recovery-r10',n) for n in ['test_classify_r10.py','test_classify.py','test_classify_r9sim.py']]
tests += [('scan-read11','test_scan11.py')]
results=[]
for folder,n in tests:
    p=subprocess.run([sys.executable,'-I','-B','-X','utf8',n],cwd=S/folder,capture_output=True)
    (R/(folder+'-'+n+'.txt')).write_bytes(p.stdout+p.stderr)
    results.append({'folder':folder,'test':n,'rc':p.returncode,'tail':(p.stdout+p.stderr).decode('utf-8','replace')[-450:]})
(R/'tests.json').write_text(json.dumps(results,ensure_ascii=False,indent=1),encoding='utf-8')
# Import the actual launcher with -I semantics. A successful import never calls SSH.
p=subprocess.run([sys.executable,'-I','-B','-X','utf8','-c',
    'import runpy; runpy.run_path('+repr(str(S/'scan-read11/read11.py'))+',run_name="review_import")'],capture_output=True)
(R/'launcher-import.txt').write_bytes(p.stdout+p.stderr)
assert p.returncode!=0 and b"No module named 'control'" in p.stderr
print(json.dumps({'hashes':len(rows),'tests':results,'launcher_import_rc':p.returncode},ensure_ascii=False))
