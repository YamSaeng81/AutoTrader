"""User helper read-only check and approval schema contract; no SSH/POST."""
import ast,datetime,hashlib,json,pathlib,shutil,subprocess,sys,tempfile,uuid
ROOT=pathlib.Path(__file__).resolve().parent
SRC=ROOT.parent/'review-transition-r9-20261204/monitor-bf'
sys.path.insert(0,str(SRC));import transition
with tempfile.TemporaryDirectory() as td:
 root=pathlib.Path(td)/'pair94-cont-20261204-r1';root.mkdir()
 manifest=json.loads((SRC/'policy-manifest.json').read_bytes())
 for n in list(manifest['sources'])+['policy-manifest.json']:
  shutil.copyfile(SRC/n,root/n)
 shutil.copyfile(ROOT/'approve_and_run.py',root/'approve_and_run.py')
 raw=b'{"read_only_test_record":true}\n';digest=hashlib.sha256(raw).hexdigest()
 (root/'transition-record.json').write_bytes(raw)
 cfg={'mode':'transition','batch_name':root.name,'predecessor':'pair94-cont-20261203-r1','transition':{'record_sha256':digest},
      'lease':{'review_pin':hashlib.sha256((SRC/'policy-manifest.json').read_bytes()).hexdigest()}}
 (root/'run-config.json').write_text(json.dumps(cfg))
 def call(arg):return subprocess.run([sys.executable,'-I','-B',str(root/'approve_and_run.py'),'--check',arg],capture_output=True)
 before={p.name:p.read_bytes() for p in root.iterdir()}
 assert call(digest).returncode==0
 assert before=={p.name:p.read_bytes() for p in root.iterdir()}
 assert call('0'*64).returncode!=0
 (root/'operator-approval.json').write_text('{}');assert call(digest).returncode!=0
 # Evaluate only the literal approval assignment, never the top-level execv.
 tree=ast.parse((ROOT/'approve_and_run.py').read_bytes())
 node=next(n for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='approval' for t in n.targets))
 scope={'cfg':cfg,'ROOT':root,'sys':type('Arg',(),{'argv':['helper','--approve-and-run',digest]})(),
        'at':datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))), 'datetime':datetime,'uuid':uuid}
 exec(compile(ast.Module(body=[node],type_ignores=[]),'approval-schema','exec'),scope)
 transition.validate_approval(scope['approval'])
 result={'read_only_check':True,'check_bytes_unchanged':True,'bad_hash_refused':True,'prior_request_refused':True,'approval_schema_valid':True,'network_calls':0}
 (ROOT/'helper-validation.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
