"""Check builder syntax and reviewed canonical comparator on preserved old jar."""
import ast,hashlib,json,pathlib,subprocess,sys
R=pathlib.Path(__file__).resolve().parent;ROOT=R.parents[2]
for n in ('continue.py','build_lf.py','publish_results.py'):ast.parse((R/n).read_bytes())
p=R.parent/'d81b-exp1-src-20261125/jarcmp/jarm_u1.py'
blob=subprocess.check_output(['git','show','HEAD:'+p.relative_to(ROOT).as_posix()],cwd=ROOT)
assert blob==p.read_bytes()
jar=pathlib.Path('D:/tmp/cat-input-integrity-20261203/web-api/build/libs/web-api-0.1.0.jar')
code="import runpy,sys;sys.stdout.reconfigure(encoding='utf-8',newline='\\n');sys.argv=sys.argv[1:];runpy.run_path(sys.argv[0],run_name='__main__')"
x=subprocess.run([sys.executable,'-I','-B','-X','utf8','-c',code,str(p),str(jar)],capture_output=True,timeout=45)
assert x.returncode==0 and not x.stderr
v=dict(builder_ast=True,tool_matches_committed_blob=True,tool_sha256=hashlib.sha256(blob).hexdigest(),
       baseline_JARM=hashlib.sha256(x.stdout).hexdigest(),baseline_JARN=len(x.stdout.splitlines()))
assert v['baseline_JARM']=='dcab6379f3dca24d91dfd00802cf0077601c61a50cb517277786548c6b902f91' and v['baseline_JARN']==936
(R/'builder-verification.json').write_text(json.dumps(v,indent=2)+'\n',encoding='utf-8')
print(json.dumps(v))
