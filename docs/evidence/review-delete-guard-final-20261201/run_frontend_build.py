import pathlib,os,json,subprocess,datetime
ROOT=pathlib.Path(__file__).resolve().parent;WORK=pathlib.Path('D:/Claude Code/projects/cat-session-history');OUT=ROOT/'frontend-build';OUT.mkdir()
def git(*args):return subprocess.check_output(['git','-c','safe.directory='+str(WORK),'-C',str(WORK),*args]).decode().strip()
if git('rev-parse','HEAD')!='c346b585cb13216ee46f154fa22a32e501b34ea3' or git('status','--porcelain'):raise SystemExit('FRONTEND_SOURCE_NOT_CLEAN')
env=dict(os.environ)
for k in list(env):
 if k.startswith(('UPBIT_','TELEGRAM_','API_AUTH_')):env.pop(k)
env.update({'NEXT_TELEMETRY_DISABLED':'1','BACKEND_URL':'http://127.0.0.1:9','API_AUTH_TOKEN':'local-build-only','NEXT_PUBLIC_API_BASE_URL':'http://127.0.0.1:9','NEXT_PUBLIC_USE_MOCK':'false'})
cmd=[r'C:/Program Files/nodejs/node.exe','node_modules/next/dist/bin/next','build']
(OUT/'before.json').write_bytes(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'head':git('rev-parse','HEAD'),'command':cmd,'production_calls':0}).encode())
with (OUT/'build.log').open('xb') as log:p=subprocess.run(cmd,cwd=WORK/'crypto-trader-frontend',env=env,stdout=log,stderr=subprocess.STDOUT)
(OUT/'exit.json').write_bytes(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'rc':p.returncode,'dirty':git('status','--porcelain')}).encode())
print(json.dumps({'frontend_build_rc':p.returncode}))
