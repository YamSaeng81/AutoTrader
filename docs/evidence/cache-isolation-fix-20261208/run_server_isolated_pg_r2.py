"""Actual JDBC/PG tests in a disposable, resource-limited container; production DB is never opened."""
import json,os,pathlib,runpy,socket,subprocess,time,xml.etree.ElementTree as ET
R=pathlib.Path(__file__).resolve().parent
W=R.parents[2]/'output/cache-isolation-581994e6'
transport=runpy.run_path(str(R.parent/'ui-adopt-rollout-20261202/control.py'),run_name='isolated_cache_pg_transport')
transport['call'].__globals__['ROOT']=R
NAME='codex-cache-boundary-20261208-r2'
label='cache-boundary-20261208-r2'
create='''import json,subprocess,time
name="codex-cache-boundary-20261208-r2"
def d(*a):
 p=subprocess.run(['docker',*a],capture_output=True,timeout=30)
 if p.returncode:raise RuntimeError('ISOLATED_PG_STEP_FAILED:'+a[0])
 return p.stdout.decode().strip()
if d('ps','-a','--filter','name=^/'+name+'$','--format','{{.ID}}'):raise RuntimeError('ISOLATED_PG_ALREADY_EXISTS')
image=d('image','inspect','timescale/timescaledb:latest-pg15','--format','{{.Id}}')
cid=d('run','-d','--pull','never','--name',name,'--label','codex.cache-boundary=cache-boundary-20261208-r2','--cpus','0.5','--memory','384m','--pids-limit','128','-p','127.0.0.1::5432','-e','POSTGRES_HOST_AUTH_METHOD=trust','-e','TIMESCALEDB_TELEMETRY=off','-e','NO_TS_TUNE=true',image,'postgres','-c','shared_preload_libraries=timescaledb','-c','timescaledb.telemetry_level=off','-c','max_connections=20','-c','shared_buffers=32MB')
for _ in range(30):
 p=subprocess.run(['docker','exec',name,'pg_isready','-U','postgres'],capture_output=True,timeout=5)
 if p.returncode==0:break
 time.sleep(.5)
else:raise RuntimeError('ISOLATED_PG_NOT_READY')
ep=d('port',name,'5432/tcp')
if not ep.startswith('127.0.0.1:') or not ep.split(':')[1].isdigit():raise RuntimeError('BAD_BIND')
print(json.dumps({'name':name,'id':cid,'image':image,'endpoint':ep,'version':d('exec',name,'psql','-U','postgres','-Atqc','SHOW server_version'),'production_db_access':False}))
'''
cleanup='''import json,subprocess
name="codex-cache-boundary-20261208-r2"
p=subprocess.run(['docker','inspect',name,'--format','{{index .Config.Labels "codex.cache-boundary"}}'],capture_output=True,timeout=15)
if p.returncode or p.stdout.decode().strip()!='cache-boundary-20261208-r2':raise RuntimeError('CLEANUP_OWNER_MISMATCH')
p=subprocess.run(['docker','rm','-f','-v',name],capture_output=True,timeout=30)
if p.returncode:raise RuntimeError('CLEANUP_FAILED')
p=subprocess.run(['docker','ps','-a','--filter','name=^/'+name+'$','--format','{{.ID}}'],capture_output=True,timeout=10)
if p.returncode or p.stdout.strip():raise RuntimeError('CLEANUP_NOT_CONFIRMED')
print(json.dumps({'name':name,'removed':True,'production_db_access':False}))
'''
def main():
    (R/'pg2-run-once').open('x').close()
    receipt={'scope':'local Java -> SSH loopback tunnel -> disposable PG only','production_db_access':False}
    tunnel=None;created=False
    try:
        raw=transport['call'](create,label='isolated-pg2-create');info=json.loads(raw);created=True;receipt['container']=info
        with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
        args=transport['SSH'][:-2]+['-o','ExitOnForwardFailure=yes','-N','-L',f'127.0.0.1:{port}:{info["endpoint"]}','cat-prod']
        # No remote shell, no password on the command line, tunnel bound only to loopback.
        with (R/'pg2-tunnel.txt').open('xb') as log:
            tunnel=subprocess.Popen(args,stdout=log,stderr=log)
            for _ in range(30):
                if tunnel.poll() is not None:raise RuntimeError('TUNNEL_EXITED')
                try:
                    with socket.create_connection(('127.0.0.1',port),timeout=.2):break
                except OSError:time.sleep(.1)
            else:raise RuntimeError('TUNNEL_NOT_READY')
            env=dict(os.environ,JAVA_HOME='C:/Program Files/Java/jdk-17',TEST_NET_GUARD='on',CACHE_TEST_PG_URL=f'jdbc:postgresql://127.0.0.1:{port}/postgres')
            with (R/'pg2-java-build.txt').open('xb') as f:
                p=subprocess.run([str(W/'gradlew.bat'),'--offline',':web-api:test','--no-daemon','--tests','com.cryptoautotrader.api.service.MarketDataCacheTransactionBoundaryTest'],cwd=W,env=env,stdout=f,stderr=subprocess.STDOUT,timeout=600)
            receipt['rc']=p.returncode
            xml=W/'web-api/build/test-results/test/TEST-com.cryptoautotrader.api.service.MarketDataCacheTransactionBoundaryTest.xml'
            raw=xml.read_bytes();(R/'pg2-tests.xml').write_bytes(raw);t=ET.fromstring(raw)
            receipt['tests']={k:int(t.get(k)) for k in ('tests','failures','errors','skipped')}
    finally:
        if tunnel is not None:
            tunnel.terminate();tunnel.wait(timeout=15)
        if created:receipt['cleanup']=json.loads(transport['call'](cleanup,label='isolated-pg2-cleanup'))
        (R/'pg2-result.json').write_text(json.dumps(receipt,indent=2)+'\n')
    print(json.dumps(receipt))
if __name__=='__main__':main()
