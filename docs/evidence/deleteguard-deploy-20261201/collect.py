"""Collect allowlisted public evidence; never export env/auth backups or jars."""
import datetime,hashlib,io,json,pathlib,shlex,subprocess,zipfile
ROOT=pathlib.Path(__file__).resolve().parent
code="""import hashlib,io,json,pathlib,sys,zipfile
base=pathlib.Path.home()/'work-batches';buf=io.BytesIO();manifest={}
names=['launch.json','worker.sha256','before.json','backend-build.log','backend-build.log.exit.json','frontend-build.log','frontend-build.log.exit.json','stage-final.json','activation-intent.json','final.json','error.json','rollback.json','rollback-hold.json','acceptance.json']
with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as z:
 for name in names:
  p=base/'deleteguard-rollout-20261201-r1'/name
  if p.is_file() and not p.is_symlink():
   b=p.read_bytes();n='deployment/'+name;manifest[n]=hashlib.sha256(b).hexdigest();z.writestr(n,b)
 obs=base/'dec-observe-20261201-r1'
 for p in sorted(obs.rglob('*')):
  rel=p.relative_to(obs)
  permitted=(len(rel.parts)==1 and (p.suffix=='.json' or p.name in ['source.sha256','observe.py'])) or (len(rel.parts)==2 and rel.parts[0]=='report-20261201-2200' and p.name in ['20261201-2200.txt','20261201-2200.txt.msg','20261201-2200.txt.raw','last_send'])
  if permitted and p.is_file() and not p.is_symlink():
   b=p.read_bytes();n='observation/'+rel.as_posix();manifest[n]=hashlib.sha256(b).hexdigest();z.writestr(n,b)
 z.writestr('SERVER_SHA256SUMS.json',json.dumps(manifest,indent=2))
sys.stdout.buffer.write(buf.getvalue())
"""
ssh=[r'C:/Windows/System32/OpenSSH/ssh.exe','-F',r'C:/Users/SangJoon_Lee/.ssh/config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod']
p=subprocess.run(ssh+['python3 -c '+shlex.quote(code)],capture_output=True)
out=ROOT/('capture-'+datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'));out.mkdir()
(out/'transport.json').write_text(json.dumps(dict(rc=p.returncode,stderr_bytes=len(p.stderr),stderr_sha256=hashlib.sha256(p.stderr).hexdigest())))
if p.returncode or p.stderr:raise SystemExit('CAPTURE_NOT_CONFIRMED')
(out/'server.zip').write_bytes(p.stdout)
with zipfile.ZipFile(io.BytesIO(p.stdout)) as z:
    manifest=json.loads(z.read('SERVER_SHA256SUMS.json'))
    if set(z.namelist())!=set(manifest)|{'SERVER_SHA256SUMS.json'}:raise SystemExit('MANIFEST_SET_CHANGED')
    for n,h in manifest.items():
        q=pathlib.PurePosixPath(n)
        if q.is_absolute() or '..' in q.parts:raise SystemExit('PATH_INVALID')
        if hashlib.sha256(z.read(n)).hexdigest()!=h:raise SystemExit('HASH_MISMATCH')
    z.extractall(out/'files')
(out/'verified.json').write_text(json.dumps(dict(files=len(manifest),mismatches=0,zip_sha256=hashlib.sha256(p.stdout).hexdigest(),private_material_excluded=True)))
print(json.dumps(dict(path=str(out),files=len(manifest),mismatches=0)))
