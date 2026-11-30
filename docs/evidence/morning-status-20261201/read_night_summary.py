"""Read all existing overnight sample files and sanitized post-22:00 log counters."""
import base64,hashlib,json,pathlib,subprocess,zipfile,io
ROOT=pathlib.Path(__file__).resolve().parent
remote=r'''import pathlib,json,hashlib,base64,subprocess,datetime,re
from decimal import Decimal as D
r=pathlib.Path.home()/'work-batches/dec-observe-20261130-r1';files=sorted(r.glob('sample-*.json'));rows=[];bundle={};gaps=[]
for f in files:
 b=f.read_bytes();v=json.loads(b);rows.append(v);bundle[f.name]={'data':base64.b64encode(b).decode(),'sha256':hashlib.sha256(b).hexdigest()}
for a,b in zip(rows,rows[1:]):
 gap=(datetime.datetime.fromisoformat(b['interval_server_utc'][0])-datetime.datetime.fromisoformat(a['interval_server_utc'][0])).total_seconds()
 if gap>390:gaps.append({'from':a['interval_server_utc'][0],'to':b['interval_server_utc'][0],'seconds':gap})
tot={'samples':len(rows),'health_up':sum(x['health_up'] is True for x in rows),'spend_unchanged':sum(D(str(x['cap_usage']['boundKrw']))==D('9954.18210375') for x in rows),'created_and_idle':sum(x['db']=={'sid203_status':'CREATED','sid203_orders':0,'running':0,'active':0,'positions':0,'cleanup':0} for x in rows),'gaps_above_390_seconds':gaps,'first_interval':rows[0]['interval_server_utc'] if rows else None,'last_interval':rows[-1]['interval_server_utc'] if rows else None}
p=subprocess.run(['docker','logs','--since','2026-11-30T13:00:00Z','autotrader-backend-1'],capture_output=True);assert p.returncode==0
raw=p.stdout+p.stderr;lines=raw.decode(errors='replace').splitlines();errs=[x for x in lines if ' ERROR ' in x];loggers={}
for line in errs:
 m=re.search(r'\b(?:c\.c\.|com\.cryptoautotrader\.)[\w.$]+',line);k=m.group() if m else 'LOGGER_NOT_EXTRACTED';loggers[k]=loggers.get(k,0)+1
counts={'from_utc':'2026-11-30T13:00:00Z','read_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'error_lines':len(errs),'error_loggers':loggers,'db_acquire_timeout':sum('Connection is not available' in x or 'Connection acquisition timed out' in x for x in lines),'raw_log_sha256':hashlib.sha256(raw).hexdigest(),'raw_exported':False,'continuous_human_watch':False}
print(json.dumps({'summary':tot,'log_counts':counts,'samples':bundle}))
'''
b=base64.b64encode(remote.encode()).decode();p=subprocess.run([r'C:/Windows/System32/OpenSSH/ssh.exe','-F',r'C:/Users/SangJoon_Lee/.ssh/config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod',"printf '%s' '"+b+"' | base64 -d | python3 -I -"],capture_output=True)
(ROOT/'night-summary-transport.json').write_bytes((json.dumps({'rc':p.returncode,'stderr_bytes':len(p.stderr),'stderr_sha256':hashlib.sha256(p.stderr).hexdigest()})+'\n').encode())
if p.returncode or p.stderr:raise SystemExit('NIGHT_READ_UNCONFIRMED')
v=json.loads(p.stdout);samples=v.pop('samples');manifest=[]
with zipfile.ZipFile(ROOT/'night-samples.zip','x',zipfile.ZIP_DEFLATED) as z:
 for n,x in samples.items():
  data=base64.b64decode(x['data']);assert hashlib.sha256(data).hexdigest()==x['sha256'];z.writestr(n,data);manifest.append({'name':n,'sha256':x['sha256']})
(ROOT/'night-samples-manifest.json').write_bytes((json.dumps(manifest,indent=2)+'\n').encode());(ROOT/'night-summary.json').write_bytes((json.dumps(v,indent=2)+'\n').encode());print(json.dumps(v))
