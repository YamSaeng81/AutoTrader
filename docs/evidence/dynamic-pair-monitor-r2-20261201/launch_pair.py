"""서버 전송·읽기 전용 점검·러너 1회 분리 시작. 기본은 dry-run(패키지 해시만 출력, 네트워크 없음).

실제 전송은 운영 실행자(Codex)가 검토 후 run-config.json 에 승인값을 넣고 `python -I launch_pair.py --send` 로 1회만 한다.
승인값 미입력·범위 밖이면 SSH 호출 전에 거절한다. 같은 배치 폴더·배치 간 잠금·차단 표지가 있으면 서버에서 거절한다.
"""
import base64
import hashlib
import json
import pathlib
import re
import shlex
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent
NAMES = ('pair_ledger.py', 'pair_monitor.py', 'pair_runner.py', 'safe_api.py', 'gate-dynamic.sql', 'dyn_gate_check.py')
PINNED = {  # 11-29 DYNAMIC 게이트와 같은 바이트(dynamic-guarded-20261129)
    'gate-dynamic.sql': '8b0c7f98ac3c5d0bae974d2bfe56d7fce45344a32cb4ce8d5f96cc04636d6785',
    'dyn_gate_check.py': '6498fe8ef87cc1b39a1a87682ccf82894938bdf16c7a569534a97d30e8978d89',
}
NAME_RE = r'pair94-20261201-r[0-9]{1,2}'
SSH = [r'C:\Windows\System32\OpenSSH\ssh.exe', '-F', r'C:\Users\SangJoon_Lee\.ssh\config', '-o', 'BatchMode=yes',
       '-o', 'StrictHostKeyChecking=yes', '-o', 'ConnectTimeout=10', '-o', 'ConnectionAttempts=1', '-T', 'cat-prod']
RUN = subprocess.run     # 시험에서 바꾸는 IO 지점


def package(root=ROOT):
    files = {}
    for n in NAMES:
        b = (root / n).read_bytes()
        if b'\r' in b:
            raise SystemExit('CR_IN_SOURCE_' + n)
        h = hashlib.sha256(b).hexdigest()
        if n in PINNED and h != PINNED[n]:
            raise SystemExit('PINNED_COPY_MISMATCH_' + n)
        files[n] = {'sha256': h, 'b64': base64.b64encode(b).decode()}
    return files


REMOTE = r'''import base64,datetime,hashlib,json,pathlib,re,subprocess,sys,time
p=json.load(sys.stdin)
name=p['config']['batch_name']
if not re.fullmatch(r'%s',name):raise SystemExit('BAD_BATCH_NAME')
h=pathlib.Path.home()
r=h/'work-batches'/name
if r.exists():raise SystemExit('EXISTING_PATH_NO_RETRY')
blk=h/'work-batches/pair94-20261201-blocks'
if (blk/'RUN-LOCK').exists() or any(blk.glob('BLOCKED-*')):raise SystemExit('PAIR94_LOCK_OR_BLOCK_EXISTS_NO_LAUNCH')
pred=h/'work-batches/live-dynamic-20261129-r2'
if not (pred/'final.json').is_file() or (pred/'error.json').exists():raise SystemExit('PREDECESSOR_NOT_FINAL_NO_LAUNCH')
data={}
for n,v in p['files'].items():
 if pathlib.Path(n).name!=n:raise SystemExit('BAD_PATH')
 b=base64.b64decode(v['b64'],validate=True)
 if hashlib.sha256(b).hexdigest()!=v['sha256']:raise SystemExit('BAD_HASH')
 data[n]=b
r.mkdir(mode=0o700)
for n,b in data.items():
 with (r/n).open('xb') as f:f.write(b)
(r/'manifest.json').write_text(json.dumps({n:hashlib.sha256((r/n).read_bytes()).hexdigest() for n in data}))
(r/'run-config.json').write_text(json.dumps(p['config']))
probe="""import json,datetime,pair_monitor as m,pair_ledger as l,pair_runner as rn
m.check_pins()
s=m.read(datetime.datetime.now(datetime.timezone.utc).isoformat());t=s['target'];v=s['live203']
h=json.loads(m.sql_query(rn.HISTORY_SQL))
pr,u=l.check_cap_view(m.read_cap())
print(json.dumps({'dyn94':{'status':t['status'],'contract_ok':t['contract_ok'],'orders':len(t['orders'])},'live203':{'status':v['status'],'orders':len(v['orders']),'quiescent':m.quiescent(s)},'real_running':s['real_running'],'foreign_active':s['foreign_active'],'cap_problem':pr,'cap_remaining':str(u['remaining']) if u else None,'history':h,'writes':0}))"""
q=subprocess.run([sys.executable,'-I','-c','import sys;sys.path.insert(0,%%r);'%%str(r)+probe],capture_output=True)
(r/'probe.json').write_bytes(q.stdout)
if q.returncode or q.stderr:raise SystemExit('PROBE_FAILED_NO_RUN')
pr=json.loads(q.stdout)
if pr['dyn94']!={'status':'STOPPED','contract_ok':True,'orders':0} or pr['cap_problem'] is not None:raise SystemExit('DYN94_OR_CAP_NOT_READY_NO_RUN')
with (r/'runner.log').open('xb') as log:
 child=subprocess.Popen([sys.executable,'-I','-u',str(r/'pair_runner.py')],cwd=r,stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True)
(r/'pid.txt').write_text(str(child.pid)+'\n')
time.sleep(3)
def load(n):return json.loads((r/n).read_text()) if (r/n).is_file() else None
print(json.dumps({'directory':str(r),'pid':child.pid,'child_rc':child.poll(),'source_hashes':json.loads((r/'manifest.json').read_text()),'probe':pr,'error':load('error.json'),'at':datetime.datetime.now(datetime.timezone.utc).isoformat()}))
''' % NAME_RE


def main(argv=None, root=ROOT):
    argv = sys.argv[1:] if argv is None else argv
    files = package(root)
    if argv != ['--send']:
        print(json.dumps({'dry_run': True, 'files': {n: v['sha256'] for n, v in files.items()}}, indent=1))
        return 'DRY_RUN'
    sys.path.insert(0, str(root))
    import pair_runner  # noqa: E402  (로컬 검증만 — 서버 호출 없음)
    cfg = json.loads((root / 'run-config.json').read_text(encoding='utf-8'))
    if not isinstance(cfg.get('batch_name'), str) or not re.fullmatch(NAME_RE, cfg['batch_name']):
        raise SystemExit('BATCH_NAME_REQUIRED')
    try:
        pair_runner.validate_config(cfg, time.time())
    except Exception as exc:
        raise SystemExit('CONFIG_REJECTED_' + str(exc))
    name = cfg['batch_name']
    out = root / ('launch-%s-result.json' % name)
    if out.exists():
        raise SystemExit('EXISTING_LAUNCH_RESULT_NO_RETRY')
    payload = json.dumps({'files': files, 'config': cfg}).encode()
    p = RUN(SSH + ['python3 -c ' + shlex.quote(REMOTE)], input=payload, capture_output=True)
    out.write_bytes(p.stdout)
    (root / ('launch-%s-transport.json' % name)).write_text(json.dumps({'rc': p.returncode, 'stderr_bytes': len(p.stderr),
                                                                       'stderr_sha256': hashlib.sha256(p.stderr).hexdigest()}) + '\n')
    if p.returncode or p.stderr:
        raise SystemExit('LAUNCH_UNCONFIRMED_NO_RETRY')
    result = json.loads(p.stdout)
    if result['source_hashes'] != {n: v['sha256'] for n, v in files.items()}:
        raise SystemExit('HASH_MISMATCH')
    print(json.dumps({k: v for k, v in result.items() if k != 'source_hashes'}))
    return 'SENT'


if __name__ == '__main__':
    main()
