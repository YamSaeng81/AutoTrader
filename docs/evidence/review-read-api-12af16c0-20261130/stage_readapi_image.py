"""Stage a backend image from the validated jar and pinned existing runtime; never restart."""
import base64,hashlib,json,pathlib,shlex,subprocess
ROOT=pathlib.Path(__file__).resolve().parent
OUT=ROOT/'server-stage-r1'
JAR=ROOT/'jar-after-network-review-r1/final.json'
if not JAR.is_file():raise SystemExit('LOCAL_JAR_NOT_VALIDATED')
cfg=json.loads(JAR.read_text())
if cfg['status']!='BUILT_WITH_DOCUMENTED_TEST_ISOLATION_FAILURE' or cfg['head']!='1144e00f27b0ba3773dfa59460ebf9b181bcbc05':raise SystemExit('LOCAL_PIN_MISMATCH')
jar=pathlib.Path(cfg['jar_path']);payload=jar.read_bytes()
if hashlib.sha256(payload).hexdigest()!=cfg['jar_sha256']:raise SystemExit('ARTIFACT_CHANGED')
OUT.mkdir()
SSH=[r'C:\Windows\System32\OpenSSH\ssh.exe','-F',r'C:\Users\SangJoon_Lee\.ssh\config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod']
upload="umask 077; mkdir -p ~/work-batches; mkdir ~/work-batches/readapi-image-20261130-r1 && cat > ~/work-batches/readapi-image-20261130-r1/candidate.jar"
p=subprocess.run(SSH+[upload],input=payload,capture_output=True)
(OUT/'upload-transport.json').write_text(json.dumps({'rc':p.returncode,'stderr_bytes':len(p.stderr),'stderr_sha256':hashlib.sha256(p.stderr).hexdigest()})+'\n')
if p.returncode or p.stderr:raise SystemExit('UPLOAD_UNCONFIRMED_NO_RETRY')
cfg['compare_b64']=base64.b64encode((ROOT.parent/'dec-final-abc-20261119/jar-d81c3f2f/jarm_u1.py').read_bytes()).decode()
remote=r'''import base64,datetime,hashlib,json,os,pathlib,re,subprocess,sys
c=json.load(sys.stdin);r=pathlib.Path.home()/'work-batches/readapi-image-20261130-r1';app=pathlib.Path.home()/'crypto_trader/AutoTrader'
OLD='sha256:0368f867d748699123db363932154c4c3ebdeec58db29f9f36eff190d5a99abb'
def record(n,v):
 with (r/n).open('x') as f:json.dump(v,f);f.flush();os.fsync(f.fileno())
def run(args,**kwargs):
 p=subprocess.run(args,capture_output=True,**kwargs)
 if p.returncode or p.stderr:raise RuntimeError('COMMAND_FAILED_'+args[0])
 return p.stdout
def container(name):
 x=json.loads(run(['docker','inspect',name]))[0]
 return {'image':x['Image'],'started':x['State']['StartedAt'],'running':x['State']['Running'],'restarts':x['RestartCount']}
try:
 before=container('autotrader-backend-1');fe=container('autotrader-frontend-1')
 if before!={'image':OLD,'started':'2026-11-29T10:12:26.294023086Z','running':True,'restarts':0}:raise RuntimeError('RUNTIME_MISMATCH')
 if run(['git','rev-parse','HEAD'],cwd=app).decode().strip()!='7afb5df5ef29e3ace6dcff57173422bacab25436':raise RuntimeError('SOURCE_MISMATCH')
 if hashlib.sha256((r/'candidate.jar').read_bytes()).hexdigest()!=c['jar_sha256']:raise RuntimeError('UPLOAD_HASH_MISMATCH')
 record('before.json',{'backend':before,'frontend':fe,'candidate':{k:v for k,v in c.items() if k!='compare_b64'}})
 tags=run(['docker','image','ls','--no-trunc','--format','{{.Repository}}:{{.Tag}} {{.ID}}']).decode().splitlines()
 tagmap=dict(x.rsplit(' ',1) for x in tags)
 keep='autotrader-backend:readapi-base-7afb5df5'
 if keep in tagmap and tagmap[keep]!=OLD:raise RuntimeError('BASE_TAG_CONFLICT')
 if keep not in tagmap:run(['docker','tag',OLD,keep])
 target='autotrader-backend:readapi-12af16c0'
 if target in tagmap:raise RuntimeError('TARGET_TAG_EXISTS_NO_REBUILD')
 (r/'Dockerfile').write_text('FROM '+keep+'\nCOPY candidate.jar /app/app.jar\n')
 (r/'.dockerignore').write_text('*\n!Dockerfile\n!candidate.jar\n')
 env=dict(os.environ,DOCKER_BUILDKIT='0')
 with (r/'image-build.log').open('xb') as log:
  p=subprocess.run(['docker','build','--pull=false','--network=none','-t',target,str(r)],stdout=log,stderr=subprocess.STDOUT,env=env)
 record('build-exit.json',{'rc':p.returncode})
 if p.returncode:raise RuntimeError('IMAGE_BUILD_FAILED')
 old=json.loads(run(['docker','image','inspect',OLD]))[0];new=json.loads(run(['docker','image','inspect',target]))[0]
 for key in ['Entrypoint','Cmd','WorkingDir','User','ExposedPorts','Env']:
  if new['Config'].get(key)!=old['Config'].get(key):raise RuntimeError('RUNTIME_CONFIG_CHANGED')
 if new['RootFS']['Layers'][:len(old['RootFS']['Layers'])]!=old['RootFS']['Layers']:raise RuntimeError('RUNTIME_BASE_CHANGED')
 cid=run(['docker','create',new['Id']]).decode().strip()
 if not re.fullmatch('[0-9a-f]{64}',cid):raise RuntimeError('CONTAINER_ID_INVALID')
 try:run(['docker','cp',cid+':/app/app.jar',str(r/'image.jar')])
 finally:run(['docker','rm',cid])
 if hashlib.sha256((r/'image.jar').read_bytes()).hexdigest()!=c['jar_sha256']:raise RuntimeError('IMAGE_JAR_CHANGED')
 (r/'jarm.py').write_bytes(base64.b64decode(c['compare_b64']))
 m=run([sys.executable,str(r/'jarm.py'),str(r/'image.jar')]).replace(b'\r\n',b'\n')
 (r/'jar-manifest.txt').write_bytes(m)
 if hashlib.sha256(m).hexdigest()!=c['jarm']:raise RuntimeError('IMAGE_JARM_MISMATCH')
 if container('autotrader-backend-1')!=before or container('autotrader-frontend-1')!=fe:raise RuntimeError('RUNNING_SERVICE_CHANGED')
 result={'status':'IMAGE_STAGED_NOT_DEPLOYED','image':new['Id'],'tag':target,'base':OLD,'jar_sha256':c['jar_sha256'],'jarm':c['jarm'],'jarn':c['jarn'],'backend_unchanged':True,'frontend_unchanged':True,'restart_performed':False,'at':datetime.datetime.now(datetime.timezone.utc).isoformat()}
 record('stage-final.json',result);print(json.dumps(result))
except Exception as e:
 record('stage-error.json',{'category':type(e).__name__,'reason':str(e) if str(e).isupper() else 'WITHHELD','retry':False})
 print(json.dumps({'status':'STAGING_FAILED_NO_RESTART','category':type(e).__name__}));raise SystemExit(1)
'''
p=subprocess.run(SSH+['python3 -c '+shlex.quote(remote)],input=json.dumps(cfg).encode(),capture_output=True)
(OUT/'transport.json').write_text(json.dumps({'rc':p.returncode,'stderr_bytes':len(p.stderr),'stderr_sha256':hashlib.sha256(p.stderr).hexdigest()})+'\n')
(OUT/'result.json').write_bytes(p.stdout)
if p.returncode or p.stderr:raise SystemExit('STAGING_UNCONFIRMED_NO_RETRY')
print(p.stdout.decode())
