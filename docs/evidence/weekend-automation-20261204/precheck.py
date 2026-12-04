"""Fail-closed, finite scheduled development admission; never controls trading."""
import datetime as dt,json,pathlib,subprocess,sys,runpy
R=pathlib.Path(__file__).resolve().parent
END=dt.datetime(2026,12,6,23,0,tzinfo=dt.timezone.utc)
ORCA='C:/Users/SangJoon_Lee/AppData/Local/Programs/orca/resources/bin/orca.exe'

def admit(now,agents,workspace_id,done=False):
    if now.tzinfo is None or now>=END:return False
    if done:return False
    if not isinstance(agents,list):return False
    for a in agents:
        if not isinstance(a,dict):return False
        if a.get('worktreeId')==workspace_id and a.get('state') not in ('done','idle'):
            return False
    return True

def main(role):
    cfg=json.loads((R/'config.json').read_bytes())
    target=cfg[role];now=dt.datetime.now(dt.timezone.utc)
    if now>=END:print('WEEKEND_ENDED');return 1
    recovery=target.get('quota_recovery')
    if recovery and now<dt.datetime.fromisoformat(recovery['retry_after_utc']):
        print('QUOTA_WAIT_UNTIL_18_49_KST');return 1
    p=subprocess.run([ORCA,'agent','list','--json'],capture_output=True,timeout=12)
    if p.returncode:return 1
    data=json.loads(p.stdout)
    if data.get('ok') is not True:return 1
    if data.get('result',{}).get('truncated') is True:return 1
    agents=data['result']['agents']
    done=(pathlib.Path(target['path'])/'WEEKEND_DONE.json').is_file()
    normal=admit(now,agents,target['workspace_id'],done)
    if not normal:
        recovered=False
        if recovery and not done:
            helper=runpy.run_path(str(R/'quota_recovery.py'))
            recovered=helper['admit_once'](R,ORCA,target,agents,recovery,now)
        if not recovered:print('BUSY_UNKNOWN_OR_DONE');return 1
    if role=='review':
        p=subprocess.run(['git','rev-parse',cfg['core']['branch']],cwd=target['path'],capture_output=True,timeout=8)
        if p.returncode:return 1
        head=p.stdout.decode().strip()
        progress=pathlib.Path(target['path'])/'docs/evidence/weekend-auto-review-20261204/progress.json'
        if progress.is_file() and json.loads(progress.read_bytes()).get('core_sha')==head:
            print('NO_NEW_CORE_COMMIT');return 1
    print('READY:'+role);return 0

if __name__=='__main__':
    try:
        if len(sys.argv)!=2 or sys.argv[1] not in ('core','review'):raise ValueError('ROLE')
        raise SystemExit(main(sys.argv[1]))
    except Exception:
        print('PRECHECK_UNCONFIRMED');raise SystemExit(1)
