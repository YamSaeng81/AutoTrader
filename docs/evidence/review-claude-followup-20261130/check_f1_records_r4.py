import importlib.util,json,pathlib,sys
R=pathlib.Path(__file__).resolve().parent
src=R.parent/'f1-source-44ab73de-20261130'
sys.argv=[str(src/'test_f1_44ab.py'),str(R/'f1-direct-record-tests-r4')]
spec=importlib.util.spec_from_file_location('f1tests',src/'test_f1_44ab.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
real_run=m.subprocess.run
def pinned_bash(args,**kw):
 if args[0]=='bash':
  args=list(args);kw["env"]["LC_ALL"]="C";args[2]="export PATH='/d/Claude Code/projects/crypto-auto-trader/docs/evidence/review-claude-followup-20261130/python-bin':\"$PATH\"; "+args[2];args=[r'C:/Program Files/Git/bin/bash.exe']+args[1:]
 return real_run(args,**kw)
m.subprocess.run=pinned_bash
out=m.OUT;rows=[]
for mode,root in [('old',src),('fixed',R/'f1-record-safe')]:
 m.ROOT=root
 for n in [None,'eg-f1.txt','live1-f1.txt','keep-f1.txt','base-f1.txt','s-f1.txt']:
  r=m.run(mode+'-'+str(n),pre=(lambda p,n=n:(p/n).mkdir()) if n else None)
  expected=0 if n is None or (mode=='old' and n!='s-f1.txt') else 1
  okay=m.rc(r)==0 if expected==0 else m.failed(r)
  assert 'FORBIDDEN' not in r['log']
  (out/(mode+'-'+str(n)+'.json')).write_text(json.dumps(r,ensure_ascii=True),encoding='utf8')
  rows.append({'mode':mode,'file':n,'rc':m.rc(r),'pass':okay,'ssh':0})
(out/'summary.json').write_text(json.dumps(rows,indent=2));print(json.dumps({'cases':len(rows),'passed':sum(x['pass'] for x in rows)}));assert all(x['pass'] for x in rows)
