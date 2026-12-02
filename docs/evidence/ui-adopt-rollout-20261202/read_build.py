import pathlib,sys
R=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(R));import control
print(control.call('''import pathlib,json
p=pathlib.Path.home()/'work-batches/ui-adopt-rollout-20261202-r1/frontend-build.log'
t=p.read_text(errors='replace')
print(json.dumps({'bytes':p.stat().st_size,'tail':t.splitlines()[-12:]}))
''',label='build-progress').decode())
