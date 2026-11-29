"""Retrieve only collector metadata and sanitized trial/ledger summaries; no raw reports or secrets."""
import base64
import datetime
import hashlib
import json
import pathlib
import subprocess

ROOT=pathlib.Path(__file__).parent
remote=r'''import hashlib,json,pathlib
r=pathlib.Path.home()/'work-batches/overnight-evidence-20261129-r1'
out={}
for name in ['launch.json','state.json','initial-ledger.json','initial-ledger-error.json','report-capture.json','report-capture-error.json','trial-result.json','trial-result-error.json','after-trial-ledger.json','after-trial-ledger-error.json','morning-ledger.json','morning-ledger-error.json','final.json','collector-error.json']:
 p=r/name
 if p.is_file():out[name]=json.loads(p.read_text())
pid=out.get('launch.json',{}).get('pid')
cmd=pathlib.Path('/proc')/str(pid)/'cmdline'
alive=cmd.is_file() and str(r/'collector.py').encode() in cmd.read_bytes()
print(json.dumps({'collector_process_alive':alive,'source_sha256':hashlib.sha256((r/'collector.py').read_bytes()).hexdigest(),'files':out,'raw_reports_exported':False}))
'''
b=base64.b64encode(remote.encode()).decode()
p=subprocess.run([r'C:\Windows\System32\OpenSSH\ssh.exe','-F',r'C:\Users\SangJoon_Lee\.ssh\config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod',"printf '%s' '"+b+"' | base64 -d | python3 -I -"],capture_output=True)
stamp='collected-'+datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
(ROOT/(stamp+'-transport.json')).write_text(json.dumps({'rc':p.returncode,'stderr_bytes':len(p.stderr),'stderr_sha256':hashlib.sha256(p.stderr).hexdigest()})+'\n')
if p.returncode or p.stderr:raise SystemExit('READ_FAILED_NO_RETRY')
(ROOT/(stamp+'.json')).write_bytes(p.stdout)
print(p.stdout.decode())
