"""서버 전송·읽기 전용 SQL 점검·runner 1회 분리 시작 초안. 기본은 --dry-run(패키지 해시만 출력, 네트워크 없음).

실제 전송은 운영 실행자(Codex)가 run-config.json 을 승인값으로 쓰고 기존 ETH 순차 시험의 final.json COMPLETE 를
확인한 뒤 `python -I launch.py --send` 로 1회만 한다. 같은 batch_name 폴더가 있으면 서버에서 거절한다(재실행 금지).
"""
import base64
import hashlib
import json
import pathlib
import re
import shlex
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent
NAMES = ('ledger.py', 'monitor.py', 'runner.py', 'safe_api.py', 'gate-dynamic.sql', 'dyn_gate_check.py', 'gate_check.py', 'recovery-gate-v4.sql')
PINNED = {  # 기존 고정 사본과 같은 바이트여야 한다(strategy-live-suite-r2-20261128/SHA256SUMS)
    'gate_check.py': 'feaef6a8d1377d3ced1333bac4958df7504e4d2b5df4341550fa79b2f9b0c9f6',
    'recovery-gate-v4.sql': 'ecc0faa38176c7de290a51240c3320f984263cea41c6e3c630323f5f05d0528a',
}


def package():
    files = {}
    for n in NAMES:
        b = (ROOT / n).read_bytes()
        if b'\r\n' in b:
            raise SystemExit('CRLF_IN_SOURCE_' + n)
        h = hashlib.sha256(b).hexdigest()
        if n in PINNED and h != PINNED[n]:
            raise SystemExit('PINNED_COPY_MISMATCH_' + n)
        files[n] = {'sha256': h, 'b64': base64.b64encode(b).decode()}
    return files


REMOTE = r'''import base64,datetime,hashlib,json,pathlib,re,subprocess,sys,time
p=json.load(sys.stdin)
name=p['batch_name']
if not re.fullmatch(r'live-dynamic-20261129-r[0-9]{1,2}',name):raise SystemExit('BAD_BATCH_NAME')
r=pathlib.Path.home()/'work-batches'/name
if r.exists():raise SystemExit('EXISTING_PATH_NO_RETRY')
pred=pathlib.Path.home()/'work-batches/eth-strategy-coldstart-20261129'
approved=p['config'].get('closed_predecessor_error_sha256')
if (pred/'error.json').exists():
 if not approved or hashlib.sha256((pred/'error.json').read_bytes()).hexdigest()!=approved:raise SystemExit('PREDECESSOR_CLOSURE_NOT_APPROVED')
elif not (pred/'final.json').is_file():raise SystemExit('PREDECESSOR_NOT_FINAL_NO_LAUNCH')
if any(c.get('kind')!='LIVE' for c in p['config'].get('cases',[])):raise SystemExit('LIVE_ONLY_REVIEW_SCOPE')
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
# 읽기 전용 점검: 두 대상 CREATED·계약 일치, 집계/사전 읽기/판단 요약 SQL 파싱. 쓰기·POST 0.
probe="""import json,monitor as m,ledger as l,runner as rn
o={}
for k in ('LIVE','DYNAMIC'):
 s=m.read(k);t=s['target'];o[k]={'status':t['status'],'contract_ok':t['contract_ok'],'orders':len(t['orders'])}
 json.loads(m.sql_query(m.decision_summary_sql(k)))
lv=json.loads(m.sql_query(l.LEDGER_SQL),parse_float=l.D);sm=l.summarize(lv['rows'])
json.loads(m.sql_query(rn.PREFLIGHT_SQL))
print(json.dumps({'targets':o,'ledger_rows':len(lv['rows']),'confirmed_total':str(sm['confirmed_total']),'unresolved':sm['unresolved'],'foreign_buys':lv['foreign_buys'],'real_running':lv['real_running'],'writes':0}))"""
q=subprocess.run([sys.executable,'-I','-c','import sys;sys.path.insert(0,%r);'%str(r)+probe],capture_output=True)
(r/'sql-probe.json').write_bytes(q.stdout)
if q.returncode or q.stderr:raise SystemExit('SQL_PROBE_FAILED_NO_RUN')
pr=json.loads(q.stdout)
if any(v!={'status':'CREATED','contract_ok':True,'orders':0} for v in pr['targets'].values()):raise SystemExit('TARGETS_NOT_CREATED_EMPTY_NO_RUN')
with (r/'runner.log').open('xb') as log:
 child=subprocess.Popen([sys.executable,'-I','-u',str(r/'runner.py')],cwd=r,stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True)
(r/'pid.txt').write_text(str(child.pid)+'\n')
time.sleep(3)
def load(n):return json.loads((r/n).read_text()) if (r/n).is_file() else None
print(json.dumps({'directory':str(r),'pid':child.pid,'child_rc':child.poll(),'source_hashes':json.loads((r/'manifest.json').read_text()),'probe':pr,'handoff':load('handoff.json'),'error':load('error.json'),'at':datetime.datetime.now(datetime.timezone.utc).isoformat()}))
'''


def main():
    files = package()
    if sys.argv[1:] != ['--send']:
        print(json.dumps({'dry_run': True, 'files': {n: v['sha256'] for n, v in files.items()}}, indent=1))
        return
    cfg = json.loads((ROOT / 'run-config.json').read_text(encoding='utf-8'))
    name = cfg.pop('batch_name', None)
    if not isinstance(name, str) or not re.fullmatch(r'live-dynamic-20261129-r[0-9]{1,2}', name):
        raise SystemExit('BATCH_NAME_REQUIRED')
    out = ROOT / ('launch-%s-result.json' % name)
    if out.exists():
        raise SystemExit('EXISTING_LAUNCH_RESULT_NO_RETRY')
    payload = json.dumps({'batch_name': name, 'files': files, 'config': cfg}).encode()
    p = subprocess.run([r'C:\Windows\System32\OpenSSH\ssh.exe', '-F', r'C:\Users\SangJoon_Lee\.ssh\config', '-o', 'BatchMode=yes',
                        '-o', 'StrictHostKeyChecking=yes', '-o', 'ConnectTimeout=10', '-o', 'ConnectionAttempts=1', '-T', 'cat-prod',
                        'python3 -c ' + shlex.quote(REMOTE)], input=payload, capture_output=True)
    out.write_bytes(p.stdout)
    (ROOT / ('launch-%s-transport.json' % name)).write_text(json.dumps({'rc': p.returncode, 'stderr_bytes': len(p.stderr),
                                                                       'stderr_sha256': hashlib.sha256(p.stderr).hexdigest()}) + '\n')
    if p.returncode or p.stderr:
        raise SystemExit('LAUNCH_UNCONFIRMED_NO_RETRY')
    result = json.loads(p.stdout)
    if result['source_hashes'] != {n: v['sha256'] for n, v in files.items()}:
        raise SystemExit('HASH_MISMATCH')
    print(json.dumps({k: v for k, v in result.items() if k != 'source_hashes'}))


if __name__ == '__main__':
    main()
