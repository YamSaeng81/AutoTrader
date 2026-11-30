"""Build frontend from committed tracked source only; preserve env and backend."""
import hashlib,json,pathlib,shlex,subprocess
ROOT=pathlib.Path(__file__).resolve().parent;OUT=ROOT/'frontend-rollout-r2';OUT.mkdir()
cfg=json.loads((ROOT/'activation-r1/result.json').read_text());assert cfg['status']=='BACKEND_ACTIVATED_API_RESPONDS'
remote=r'''import datetime,hashlib,io,json,os,pathlib,subprocess,sys,tarfile,time,urllib.request
c=json.load(sys.stdin);app=pathlib.Path.home()/'crypto_trader/AutoTrader';r=pathlib.Path.home()/'work-batches/readapi-frontend-20261130-r2'
sys.path.insert(0,str(pathlib.Path.home()/'work-batches/live-dynamic-20261129-r1'));import monitor as m
def run(a,stderr=False):
 p=subprocess.run(a,cwd=app,capture_output=True)
 if p.returncode or (p.stderr and not stderr):raise RuntimeError('COMMAND_FAILED_'+a[0])
 return p.stdout
def info(n):
 x=json.loads(run(['docker','inspect',n]))[0];return dict(image=x['Image'],started=x['State']['StartedAt'],running=x['State']['Running'],restarts=x['RestartCount'])
def save(n,v):
 with (r/n).open('x') as f:json.dump(v,f);f.flush();os.fsync(f.fileno())
def get(path):
 q=urllib.request.Request('http://127.0.0.1:8080/api/v1/'+path,headers={'Authorization':'Bearer '+m.token()})
 with urllib.request.urlopen(q,timeout=15) as z:v=json.load(z)
 if v.get('success') is not True:raise RuntimeError('API_FAILED')
 return v['data']
if info('autotrader-backend-1')!=c['backend']:raise SystemExit('BACKEND_CHANGED')
if run(['git','rev-parse','HEAD']).decode().strip()!=c['source']:raise SystemExit('SOURCE_CHANGED')
fe=info('autotrader-frontend-1');env=hashlib.sha256((app/'.env').read_bytes()).hexdigest();r.mkdir(mode=0o700)
try:
 checks={}
 for name,path in [('live','trading/sessions/215/orders?page=0&size=20&sort=createdAt,desc'),('dynamic','dynamic-sessions/94/orders?page=0&size=20&sort=createdAt,desc'),('cap','trading/trial-cost-cap')]:
  v=get(path);save(name+'-response.json',v)
  if name=='cap':checks[name]={'responds':True,'keys':sorted(v)}
  else:
   rows=v.get('content',[])
   if not isinstance(rows,list):raise RuntimeError('ORDERS_SHAPE_INVALID')
   banned={'responseJson','failedReason','exchangeOrderId','intentOwner','clientOrderId'}
   if any(banned.intersection(x) for x in rows):raise RuntimeError('PRIVATE_ORDER_FIELD_EXPOSED')
   checks[name]={'responds':True,'rows':len(rows),'private_fields_absent':True,'keys':sorted(v)}
 save('api-contract.json',checks);save('before.json',{'frontend':fe,'backend':c['backend'],'source':c['source'],'env_sha256':env})
 keep='autotrader-frontend:readapi-base-9d7f123a';target='autotrader-frontend:readapi-44ab73de'
 tags=dict(x.rsplit(' ',1) for x in run(['docker','image','ls','--no-trunc','--format','{{.Repository}}:{{.Tag}} {{.ID}}']).decode().splitlines())
 if keep in tags and tags[keep]!=fe['image']:raise RuntimeError('KEEP_TAG_CONFLICT')
 if keep not in tags:run(['docker','tag',fe['image'],keep])
 if target in tags:raise RuntimeError('TARGET_ALREADY_EXISTS')
 blob=run(['git','archive',c['source'],'crypto-trader-frontend']);ctx=r/'context';ctx.mkdir()
 with tarfile.open(fileobj=io.BytesIO(blob)) as t:
  for x in t.getmembers():
   p=pathlib.PurePosixPath(x.name)
   if p.is_absolute() or '..' in p.parts or x.issym() or x.islnk():raise RuntimeError('ARCHIVE_PATH_INVALID')
   if any(y.startswith('.env') for y in p.parts):raise RuntimeError('ENV_IN_BUILD_CONTEXT')
  t.extractall(ctx)
 (ctx/'crypto-trader-frontend/.dockerignore').write_text((ctx/'crypto-trader-frontend/.dockerignore').read_text()+'\nplaywright.*.config.ts\n')
 save('build-context-correction.json',{'source_unchanged':True,'dockerignore_added':'playwright.*.config.ts','reason':'Exclude test configs consistently with excluded e2e imports'})
 with (r/'build.log').open('xb') as f:p=subprocess.run(['docker','build','--pull=false','--build-arg','INTERNAL_BACKEND_URL=http://backend:8080','-t',target,str(ctx/'crypto-trader-frontend')],stdout=f,stderr=subprocess.STDOUT,cwd=app)
 save('build-exit.json',{'rc':p.returncode})
 if p.returncode:raise RuntimeError('FRONTEND_BUILD_FAILED')
 if info('autotrader-backend-1')!=c['backend'] or info('autotrader-frontend-1')!=fe or hashlib.sha256((app/'.env').read_bytes()).hexdigest()!=env:raise RuntimeError('RUNTIME_CHANGED_DURING_BUILD')
 image=run(['docker','image','inspect','--format','{{.Id}}',target]).decode().strip();run(['docker','tag',image,'autotrader-frontend:latest'])
 save('activation-intent.json',{'image':image,'at':datetime.datetime.now(datetime.timezone.utc).isoformat()})
 run(['docker','compose','-f','docker-compose.prod.yml','up','-d','--no-deps','frontend'],stderr=True)
 end=time.monotonic()+90
 while time.monotonic()<end:
  a=info('autotrader-frontend-1')
  if a['image']!=image or a['restarts']:raise RuntimeError('FRONTEND_RUNTIME_CHANGED')
  try:
   with urllib.request.urlopen('http://127.0.0.1:3000/login',timeout=5) as z:
    if z.status==200:break
  except Exception:pass
  time.sleep(2)
 else:raise RuntimeError('FRONTEND_HTTP_NOT_READY')
 if info('autotrader-backend-1')!=c['backend']:raise RuntimeError('BACKEND_CHANGED_DURING_FRONTEND')
 out={'status':'FRONTEND_ACTIVATED_HTTP_READY','source':c['source'],'frontend':a,'backend_unchanged':True,'api_contract':checks,'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'orders_created':0,'browser_visual_pending':True};save('final.json',out);print(json.dumps(out))
except Exception as e:
 save('error.json',{'category':type(e).__name__,'reason':str(e) if str(e).isupper() else 'WITHHELD','retry':False});raise
'''
ssh=[r'C:/Windows/System32/OpenSSH/ssh.exe','-F',r'C:/Users/SangJoon_Lee/.ssh/config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod']
p=subprocess.run(ssh+['python3 -c '+shlex.quote(remote)],input=json.dumps(cfg).encode(),capture_output=True)
(OUT/'transport.json').write_text(json.dumps(dict(rc=p.returncode,stderr_bytes=len(p.stderr),stderr_sha256=hashlib.sha256(p.stderr).hexdigest())))
(OUT/'result.json').write_bytes(p.stdout)
if p.returncode or p.stderr:raise SystemExit('FRONTEND_ROLLOUT_UNCONFIRMED_INSPECT_FIRST')
print(p.stdout.decode())
