import pathlib,subprocess,sys,json
R=pathlib.Path(__file__).resolve().parent;S=R.parent/'claude-execcheck-r5-20261203'
C=R.parent/'review-claude-night-20261203/capture-230014992973Z'
cmds=[('cause-22',[sys.executable,'-I','-B','-X','utf8',str(S/'cause-r3/test_cause.py')]),
      ('cause-scope-9',[sys.executable,'-I','-B','-X','utf8',str(S/'cause-check/check_cause_r3.py'),str(S/'cause-r3'),
       str(R.parent/'claude-night-20261203/cause-r2'),str(C/'report-20261202-2200/20261202-2200.txt'),str(C)])]
rows=[]
for name,cmd in cmds:
    p=subprocess.run(cmd,capture_output=True);(R/(name+'.stdout.txt')).write_bytes(p.stdout);(R/(name+'.stderr.txt')).write_bytes(p.stderr)
    assert p.returncode==0,p.stderr
    if name.endswith('-9'):assert json.loads(p.stdout)['fail']==0
    rows.append({'test':name,'rc':p.returncode})
(R/'cause-validation.json').write_text(json.dumps(rows,indent=2)+'\n');print(json.dumps(rows))
