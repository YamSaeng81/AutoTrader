"""Create an isolated candidate commit without switching the shared worktree or its index."""
import difflib,json,os,pathlib,subprocess
R=pathlib.Path(__file__).resolve().parent;repo=R.parents[2];W=repo/'output/cache-isolation-581994e6'
BASE='581994e630a84910d8409d9388114c87774482f1'
BRANCH='refs/heads/candidate/cache-isolation-581994e6'
files=[
'web-api/src/main/java/com/cryptoautotrader/api/service/MarketDataSyncService.java',
'web-api/src/main/java/com/cryptoautotrader/api/service/MarketDataUpsertService.java',
'web-api/src/main/java/com/cryptoautotrader/api/entity/MarketDataCacheEntity.java',
'web-api/src/main/resources/db/migration/V98__market_data_cache_volume_capacity.sql',
'web-api/src/test/java/com/cryptoautotrader/api/service/MarketDataCacheTransactionBoundaryTest.java',
'web-api/src/test/java/com/cryptoautotrader/api/service/MarketDataCacheJpaBoundaryTest.java']
env=dict(os.environ,GIT_INDEX_FILE=str(R/'candidate.index'))
def git(*args,input=None):return subprocess.check_output(['git','-c','core.autocrlf=false',*args],cwd=repo,env=env,input=input)
if (R/'candidate.json').exists() or (R/'candidate.index').exists():raise SystemExit('CANDIDATE_ALREADY_FROZEN')
if subprocess.run(['git','show-ref','--verify','--quiet',BRANCH],cwd=repo).returncode!=1:raise SystemExit('BRANCH_ALREADY_EXISTS')
git('read-tree',BASE);patch=[]
for name in files:
    raw=(W/name).read_bytes();assert b'\r' not in raw
    b=git('hash-object','-w','--stdin',input=raw).decode().strip()
    git('update-index','--add','--cacheinfo','100644,'+b+','+name)
    p=subprocess.run(['git','show',BASE+':'+name],cwd=repo,capture_output=True)
    old=p.stdout if p.returncode==0 else b''
    patch+=list(difflib.unified_diff(old.decode().splitlines(True),raw.decode().splitlines(True),fromfile='a/'+name if old else '/dev/null',tofile='b/'+name))
tree=git('write-tree').decode().strip()
sha=git('commit-tree',tree,'-p',BASE,input=b'Isolate candle cache failures from trading ticks and widen cached volume capacity\n').decode().strip()
names=git('diff','--name-only',BASE,sha).decode().splitlines();assert sorted(names)==sorted(files)
git('update-ref',BRANCH,sha,'0'*40)
(R/'candidate.patch').write_text(''.join(patch),encoding='utf-8',newline='\n')
(R/'candidate.json').write_text(json.dumps(dict(source=sha,base=BASE,branch=BRANCH,files=files,tree=tree,shared_worktree_switched=False),indent=2)+'\n')
print(sha)
