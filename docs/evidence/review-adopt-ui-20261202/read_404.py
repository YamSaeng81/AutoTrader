"""Bounded startup log provenance only. No DB/account/market calls or raw log export."""
import pathlib,subprocess,shlex,json,hashlib
ROOT=pathlib.Path(__file__).resolve().parent
remote='''import pathlib,sys,subprocess,json,re,datetime
r=pathlib.Path.home()/'work-batches/supervised-rollout-20261202-r1';sys.path.insert(0,str(r));import rollout_worker as w
f=json.loads((r/'final.json').read_text())
if w.info('autotrader-backend-1')!=f['backend']:raise SystemExit('RUNTIME_CHANGED')
p=subprocess.run(['docker','logs','--timestamps','--since','2026-12-02T02:12:07Z','--until','2026-12-02T02:17:00Z','autotrader-backend-1'],capture_output=True,timeout=30)
if p.returncode:raise SystemExit('LOG_READ_FAILED')
rows=[]
for line in (p.stdout+p.stderr).decode('utf-8','replace').splitlines():
 event=None
 if '[SignalQuality] 시작 Catchup 시작' in line:event='CATCHUP_BEGIN'
 elif '[SignalQuality] 시작 Catchup 완료' in line:event='CATCHUP_END'
 elif '[SignalQuality]' in line and '거래소에 없다(404)' in line:event='SIGNAL_QUALITY_MARKET_404'
 elif ' ERROR ' in line and 'UpbitRestClient' in line and '404' in line and 'Code not found' in line:event='REST_MARKET_404'
 if event:
  thread=re.search(r'\[([^\]]+)\]',line)
  rows.append(dict(at=line.split()[0],thread=thread.group(1) if thread else None,event=event,markets=sorted(set(re.findall(r'KRW-[A-Z0-9]+',line)))))
rows.sort(key=lambda x:x['at'])
print(json.dumps(dict(at=w.now(),window=['2026-12-02T02:12:07Z','2026-12-02T02:17:00Z'],events=rows,raw_logs_exported=False,db_queries=0)))
'''
ssh=['C:/Windows/System32/OpenSSH/ssh.exe','-F','C:/Users/SangJoon_Lee/.ssh/config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod']
p=subprocess.run(ssh+['python3 -c '+shlex.quote(remote)],capture_output=True)
(ROOT/'market404-provenance.json').write_bytes(p.stdout)
(ROOT/'market404-transport.json').write_text(json.dumps({'rc':p.returncode,'stderr_bytes':len(p.stderr),'stderr_sha256':hashlib.sha256(p.stderr).hexdigest()}))
if p.returncode or p.stderr:raise SystemExit('PROVENANCE_READ_UNCONFIRMED')
print(p.stdout.decode())
