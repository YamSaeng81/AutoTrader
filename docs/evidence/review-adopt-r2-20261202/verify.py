"""Preserve independent reproducer outputs; never execute production code paths with real IO."""
import pathlib,subprocess,sys,os,json,hashlib,shutil
R=pathlib.Path(__file__).resolve().parent
S=R.parent/'adopt-boundary-20261202'
(R/'repro').mkdir(exist_ok=True)
results=[]
for name in ['repro_adopt.py','repro_ui.cjs']:
    shutil.copyfile(S/'repro'/name,R/'repro'/name)
env=dict(os.environ,REPRO_SUB='adopt-boundary-20261202/adopt-r2',REPRO_LABEL='root-r2',UI_LABEL='root-r2')
for label,cmd in [('python-four',[sys.executable,'-I','-B','-X','utf8',str(R/'repro/repro_adopt.py')]),
                  ('ui-functions',['C:/Program Files/nodejs/node.exe',str(R/'repro/repro_ui.cjs')])]:
    p=subprocess.run(cmd,capture_output=True,env=env)
    (R/(label+'.stdout.txt')).write_bytes(p.stdout)
    (R/(label+'.stderr.txt')).write_bytes(p.stderr)
    results.append({'name':label,'rc':p.returncode})
(R/'independent-results.json').write_text(json.dumps(results,indent=2)+'\n')
print(json.dumps(results))
