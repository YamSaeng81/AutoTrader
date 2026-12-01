import pathlib, subprocess, os, json, datetime, hashlib
ROOT=pathlib.Path(__file__).resolve().parent
WORK=pathlib.Path('D:/Claude Code/projects/cat-paper-history-ui')
OUT=ROOT/'build'
def git(*a):
    return subprocess.check_output(['git','-c','safe.directory='+str(WORK),'-C',str(WORK),*a]).decode().strip()
head=git('rev-parse','HEAD')
if not head.startswith('46e78907') or git('status','--porcelain'):
    raise SystemExit('SOURCE_NOT_CLEAN_OR_WRONG')
OUT.mkdir()
env=dict(os.environ)
for key in list(env):
    if key.startswith(('UPBIT_','TELEGRAM_','API_AUTH_')): env.pop(key)
env.update(NEXT_TELEMETRY_DISABLED='1',BACKEND_URL='http://127.0.0.1:9',API_AUTH_TOKEN='local-build-only',NEXT_PUBLIC_API_BASE_URL='http://127.0.0.1:9',NEXT_PUBLIC_USE_MOCK='false')
cmd=['C:/Program Files/nodejs/node.exe','node_modules/next/dist/bin/next','build']
def write(name,value): (OUT/name).write_text(json.dumps(value,indent=2),encoding='utf-8',newline='\n')
write('before.json',dict(head=head,at=datetime.datetime.now(datetime.timezone.utc).isoformat(),command=cmd))
with (OUT/'build.log').open('xb') as log:
    result=subprocess.run(cmd,cwd=WORK/'crypto-trader-frontend',env=env,stdout=log,stderr=subprocess.STDOUT)
write('result.json',dict(rc=result.returncode,head_after=git('rev-parse','HEAD'),dirty=git('status','--porcelain'),at=datetime.datetime.now(datetime.timezone.utc).isoformat()))
print(json.dumps(dict(rc=result.returncode)))
raise SystemExit(result.returncode)
