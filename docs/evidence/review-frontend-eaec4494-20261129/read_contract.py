"""Read only the two trial session API shapes; never export tokens or raw payloads."""
import base64, datetime, hashlib, json, pathlib, subprocess
ROOT = pathlib.Path(__file__).parent
remote = r'''
import datetime,json,pathlib,sys,urllib.request
r=pathlib.Path.home()/'work-batches/live-dynamic-20261129-r2'
sys.path.insert(0,str(r));import monitor as m
paths=['/trading/sessions/215','/trading/sessions/215/positions','/dynamic-sessions/94','/dynamic-sessions/94/positions']
out=[]
for path in paths:
 req=urllib.request.Request('http://127.0.0.1:8080/api/v1'+path,headers={'Authorization':'Bearer '+m.token()},method='GET')
 with urllib.request.urlopen(req,timeout=10) as res:d=json.loads(res.read())
 if d.get('success') is not True:raise RuntimeError('API_ENVELOPE_REJECTED')
 data=d.get('data')
 row={'path':path,'success':True,'data_type':type(data).__name__}
 if isinstance(data,dict):
  row['fields']={k:type(v).__name__ for k,v in data.items()}
  row['identity']={k:data[k] for k in ['id','status','sessionType','tradingMode','scanState'] if k in data}
 elif isinstance(data,list):
  row['count']=len(data);row['row_field_types']=[{k:type(v).__name__ for k,v in x.items()} for x in data if isinstance(x,dict)]
 else:raise RuntimeError('DATA_TYPE_REJECTED')
 out.append(row)
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'method':'GET','raw_exported':False,'results':out}))
'''
b = base64.b64encode(remote.encode()).decode()
p = subprocess.run([r'C:\Windows\System32\OpenSSH\ssh.exe','-F',r'C:\Users\SangJoon_Lee\.ssh\config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod',"printf '%s' '"+b+"' | base64 -d | python3 -I -"],capture_output=True)
(ROOT/'contract-transport.json').write_text(json.dumps({'rc':p.returncode,'stderr_bytes':len(p.stderr),'stderr_sha256':hashlib.sha256(p.stderr).hexdigest()})+'\n')
if p.returncode or p.stderr:raise SystemExit('CONTRACT_READ_FAILED')
(ROOT/'contract-shape.json').write_bytes(p.stdout)
print(p.stdout.decode())
