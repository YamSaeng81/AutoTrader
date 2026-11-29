"""Retrieve the already captured N03 files once; do not regenerate, resend or query DB."""
import base64,datetime,hashlib,json,pathlib,re,subprocess
ROOT=pathlib.Path(__file__).parent
dest=ROOT/'n03-1129-2200'
if dest.exists():raise SystemExit('OUTPUT_EXISTS_NO_RETRY')
remote=r'''import base64,hashlib,json,pathlib
r=pathlib.Path.home()/'work-batches/overnight-evidence-20261129-r1'
meta=json.loads((r/'report-capture.json').read_text())
out={}
for name in ['20261129-2200.txt','20261129-2200.txt.msg','20261129-2200.txt.raw','last_send']:
 b=(r/'n03-20261129-2200'/name).read_bytes()
 h=hashlib.sha256(b).hexdigest()
 if h!=meta['files'][name]['sha256']:raise RuntimeError('PRESERVED_REPORT_HASH_MISMATCH')
 out[name]={'sha256':h,'base64':base64.b64encode(b).decode()}
print(json.dumps({'files':out,'capture_at':meta['at']}))
'''
b=base64.b64encode(remote.encode()).decode()
p=subprocess.run([r'C:\Windows\System32\OpenSSH\ssh.exe','-F',r'C:\Users\SangJoon_Lee\.ssh\config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod',"printf '%s' '"+b+"' | base64 -d | python3 -I -"],capture_output=True)
(ROOT/'report-transport.json').write_text(json.dumps({'rc':p.returncode,'stderr_bytes':len(p.stderr),'stderr_sha256':hashlib.sha256(p.stderr).hexdigest(),'read_at':datetime.datetime.now(datetime.timezone.utc).isoformat()})+'\n')
if p.returncode or p.stderr:raise SystemExit('REPORT_READ_FAILED_NO_RETRY')
v=json.loads(p.stdout);files={k:base64.b64decode(x['base64']) for k,x in v['files'].items()}
for name,raw in files.items():
 if hashlib.sha256(raw).hexdigest()!=v['files'][name]['sha256']:raise SystemExit('LOCAL_HASH_MISMATCH')
 if re.search(rb'\b\d{8,12}:[A-Za-z0-9_-]{30,}',raw) or re.search(rb'Bearer\s+[A-Za-z0-9_.-]{20,}',raw):raise SystemExit('TOKEN_PATTERN_EXPORT_BLOCKED')
dest.mkdir()
for name,raw in files.items():(dest/name).write_bytes(raw)
(dest/'verification.json').write_text(json.dumps({'capture_at':v['capture_at'],'files':{k:hashlib.sha256(raw).hexdigest() for k,raw in files.items()},'token_patterns':0,'regenerated':False,'resent':False},indent=2)+'\n')
print(files['20261129-2200.txt'].decode('utf-8'))
