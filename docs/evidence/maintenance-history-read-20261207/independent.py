"""Reproduce only this new file component from committed bytes with networking blocked."""
import hashlib,json,pathlib,subprocess,sys,tempfile,datetime
R=pathlib.Path(__file__).resolve().parent;ROOT=R.parents[2]
if __name__=='__main__':
 if (R/'independent-result.json').exists():raise SystemExit('INDEPENDENT_RESULT_EXISTS')
 pin=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip();prefix=R.relative_to(ROOT).as_posix()+'/'
 names=subprocess.check_output(['git','ls-tree','-r','--name-only',pin,'--',prefix],cwd=ROOT,text=True).splitlines()
 dst=pathlib.Path(tempfile.mkdtemp(prefix='maintenance-history-repro-'))
 for name in names:
  rel=name.removeprefix(prefix);raw=subprocess.check_output(['git','show',pin+':'+name],cwd=ROOT)
  p=dst/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw)
 script=dst/'run_isolated.py'
 script.write_text("import runpy,sys,pathlib\ndef guard(event,args):\n if event.startswith('socket.') or event in ('subprocess.Popen','os.system','os.exec'):raise RuntimeError('EXTERNAL_OPERATION_BLOCKED')\nsys.addaudithook(guard)\np=pathlib.Path(__file__).parent/'test_history_bytes.py'\nsys.argv=[str(p)]\nrunpy.run_path(str(p),run_name='__main__')\n",encoding='utf-8')
 p=subprocess.run([sys.executable,'-I','-B','-X','utf8',str(script)],capture_output=True,timeout=45)
 (R/'independent.stdout.txt').write_bytes(p.stdout);(R/'independent.stderr.txt').write_bytes(p.stderr)
 value=dict(source=pin,rc=p.returncode,tests=5 if p.returncode==0 and b'Ran 5 tests' in p.stderr else None,
            audit_blocked_operations=['socket.*','subprocess.Popen','os.system','os.exec'],fresh_committed_copy=True,
            scratch=str(dst),admission_authorized=False)
 (R/'independent-result.json').write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8');print(json.dumps(value))
 if p.returncode:raise SystemExit(p.returncode)
