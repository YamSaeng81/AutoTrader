import difflib,hashlib,json,os,pathlib,shutil,subprocess,sys,tempfile
R=pathlib.Path(__file__).resolve().parent
E=R.parent
submission=E/'claude-checked-review-20261204'
def sha(b):return hashlib.sha256(b).hexdigest()
before={p.name:sha(p.read_bytes()) for p in submission.iterdir() if p.is_file()}
hashes=[]
repo=E.parents[1]
for line in (submission/'SHA256SUMS').read_text().splitlines():
    h,n=line.split(None,1);n=n.lstrip('* ');p=submission/n
    blob=subprocess.check_output(['git','show','1715027c:'+p.relative_to(repo).as_posix()],cwd=repo)
    assert sha(blob)==h,n
    hashes.append({'name':n,'blob_matches':True,'work_matches':sha(p.read_bytes())==h})
results=[]
def run(name,cmd,cwd,env=None):
    p=subprocess.run(cmd,cwd=cwd,env=env,capture_output=True,timeout=60)
    out=p.stdout+p.stderr;(R/(name+'.txt')).write_bytes(out)
    results.append({'name':name,'rc':p.returncode,'tail':out.decode('utf-8','replace')[-150:]})
    assert p.returncode==0,name
py=[sys.executable,'-I','-B','-X','utf8']
run('claude-original-review',py+['test_review.py'],submission)
run('watched-boundaries',py+['test_watched.py'],R)
code="""import importlib.util,pathlib,runpy,unittest,sys
p=pathlib.Path(sys.argv[1]);s=importlib.util.spec_from_file_location('review',p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
m.NEW=runpy.run_path(sys.argv[2])
suite=unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromTestCase(c) for c in (m.A_ParserShapes,m.B_CorruptedInputs))
result=unittest.TextTestRunner(verbosity=2).run(suite)
raise SystemExit(not result.wasSuccessful())
"""
# Use classes discovered from source so a renamed review class is not silently omitted.
text=(submission/'test_review.py').read_text(encoding='utf-8')
import ast
classes=[n.name for n in ast.parse(text).body if isinstance(n,ast.ClassDef) and n.name.startswith(('A_','B_'))]
assert len(classes)==2
code=code.replace('m.A_ParserShapes,m.B_CorruptedInputs',','.join('m.'+n for n in classes))
run('actual-parser-and-corruption-on-v2',py+['-c',code,str(submission/'test_review.py'),str(R/'segments_checked_v2.py')],R)
with tempfile.TemporaryDirectory() as t:
    temp=pathlib.Path(t);src=E/'claude-ops-next-20261204/cause-r9';fixed=temp/'fixed'
    shutil.copytree(src,fixed);shutil.copyfile(R/'segments_checked_v2.py',fixed/'segments.py')
    for n in ('test_segments_r9.py','test_segments_r8.py','test_segments_r7.py','test_segments_r6.py','test_segments.py','test_cause.py'):
        run('related-'+n,py+[n],src,dict(os.environ,CAUSE_CODE_DIR=str(fixed)))
    history=[]
    for n in ('sources-20261201.json','sources-20261202.json','sources-20261203.json','sources-20261203-r5.json','sources-20261204.json'):
        outputs=[]
        for label,c in [('before',src),('after',fixed)]:
            target=temp/(label+n)
            p=subprocess.run(py+[str(c/'cause_summary.py'),str(src/n),str(target)],capture_output=True)
            assert p.returncode==0
            outputs.append({p.name:p.read_bytes() for p in target.iterdir() if p.is_file()})
        assert outputs[0]==outputs[1],n
        history.append({'source':n,'bytes_unchanged':True})
assert before=={p.name:sha(p.read_bytes()) for p in submission.iterdir() if p.is_file()}
old=(E/'review-ops-next-20261204/segments_checked.py').read_text(encoding='utf-8')
new=(R/'segments_checked_v2.py').read_text(encoding='utf-8')
(R/'source.diff').write_text(''.join(difflib.unified_diff(old.splitlines(True),new.splitlines(True),fromfile='accepted-v1',tofile='codex-v2')),encoding='utf-8')
(R/'validation.json').write_text(json.dumps({'submission_hashes':hashes,'submission_work_preserved':True,'tests':results,'history':history,'production_calls':0},indent=1),encoding='utf-8')
print(json.dumps({'tests':results,'historical_outputs_unchanged':len(history),'submission_hashes':hashes}))
