import pathlib,json,hashlib,base64,subprocess,shlex
ROOT=pathlib.Path(__file__).resolve().parent
b=(ROOT/'f2_once.py').read_bytes();payload={'source':base64.b64encode(b).decode(),'sha256':hashlib.sha256(b).hexdigest()}
code=(ROOT/'launch_f2_remote.py').read_text(encoding='utf8')
p=subprocess.run([r'C:/Windows/System32/OpenSSH/ssh.exe','-F',r'C:/Users/SangJoon_Lee/.ssh/config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod','python3 -c '+shlex.quote(code)],input=json.dumps(payload).encode(),capture_output=True)
(ROOT/'f2-launch-r2-transport.json').write_bytes((json.dumps({'rc':p.returncode,'stderr_bytes':len(p.stderr),'stderr_sha256':hashlib.sha256(p.stderr).hexdigest()})+'\n').encode());(ROOT/'f2-launch-r2.json').write_bytes(p.stdout)
if p.returncode or p.stderr:raise SystemExit('F2_REGISTRATION_UNCONFIRMED')
print(p.stdout.decode())
