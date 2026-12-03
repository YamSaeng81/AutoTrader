import os,pathlib,subprocess,sys,json
R=pathlib.Path(__file__).resolve().parent;S=R/'monitor-r6'
env=dict(os.environ,MONITOR_SRC=str(S),RESULT_NAME='record-after-r6.json')
commands=[('record-r6',[sys.executable,'-I','-B','-X','utf8',str(R/'test_error_record.py')])]
commands += [(n,[sys.executable,'-I','-B','-X','utf8',str(S/(n+'.py'))]) for n in ['test_expected','test_adopt','test_existing_refuse','test_admission','test_cont','test_lease_keeper','test_r1_quiescent','test_start_pregrant']]
rows=[]
for n,cmd in commands:
    p=subprocess.run(cmd,env=env,capture_output=True)
    (R/(n+'.stdout.txt')).write_bytes(p.stdout);(R/(n+'.stderr.txt')).write_bytes(p.stderr)
    rows.append({'name':n,'rc':p.returncode})
    if p.returncode:break
(R/'monitor-r6-tests.json').write_text(json.dumps(rows,indent=2)+'\n')
assert all(x['rc']==0 for x in rows),rows
print(json.dumps(rows))
