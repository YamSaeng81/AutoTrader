import base64
import json
import pathlib
import subprocess

ROOT=pathlib.Path(__file__).parent
out=ROOT/'first-observed.json'
if out.exists():raise SystemExit('EXISTING_RESULT')
remote="import json,pathlib; p=pathlib.Path.home()/'work-batches/ops-boundaries-20261129/results.json'; print(json.dumps({'source':'first runtime run, unchanged','results':json.loads(p.read_text()),'reexecuted':False}))"
b=base64.b64encode(remote.encode()).decode()
p=subprocess.run([r'C:\Windows\System32\OpenSSH\ssh.exe','-F',r'C:\Users\SangJoon_Lee\.ssh\config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod',"printf '%s' '"+b+"' | base64 -d | python3 -"],capture_output=True)
if p.returncode or p.stderr:raise SystemExit('READ_FAILED')
out.write_bytes(p.stdout)
print(p.stdout.decode())
