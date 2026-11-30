import pathlib,json,base64,hashlib,os,subprocess,datetime,sys
os.umask(0o077);r=pathlib.Path.home()/'work-batches/f1-203-44ab-recordsafe-20261130';r.mkdir();v=json.load(sys.stdin);data=v['files'];want=v['hashes']
for n,x in data.items():
 b=base64.b64decode(x);assert hashlib.sha256(b).hexdigest()==want[n];(r/n).write_bytes(b)
for n in ['F-variables-44ab.sh','F1-44ab.sh','F2-unchanged.sh']:
 p=subprocess.run(['bash','-n',str(r/n)],capture_output=True);assert p.returncode==0 and not p.stderr
out={'status':'FILES_STAGED_NOT_EXECUTED','path':str(r),'sha256':want,'bash_syntax':3,'F1_executed':False,'F2_executed':False,'at':datetime.datetime.now(datetime.timezone.utc).isoformat()};(r/'stage.json').write_text(json.dumps(out));print(json.dumps(out))
