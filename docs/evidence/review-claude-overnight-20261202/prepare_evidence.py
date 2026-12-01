import datetime as dt,hashlib,json,pathlib,shutil
ROOT=pathlib.Path(__file__).resolve().parent
DEP=ROOT.parent/'deleteguard-deploy-20261201'
CAP=DEP/'capture-20261201T230430725478Z'
dest=ROOT/'night';dest.mkdir()
for n in ['server.zip','verified.json','transport.json']:shutil.copyfile(CAP/n,dest/n)
shutil.copyfile(CAP/'files/SERVER_SHA256SUMS.json',dest/'SERVER_SHA256SUMS.json')
obs=CAP/'files/observation'
for n in ['final.json','state.json','report-capture.json']:shutil.copyfile(obs/n,dest/n)
rows=[json.loads(p.read_text()) for p in sorted(obs.glob('sample-*.json')) if not p.name.endswith('-error.json')]
alerts=[dict(index=i,at=x['at'],health=x['health'],alerts=x['alerts'],next_sample=dict(at=rows[i+1]['at'],health=rows[i+1]['health']) if i+1<len(rows) else None) for i,x in enumerate(rows) if x['alerts']]
gaps=[(dt.datetime.fromisoformat(b['at'])-dt.datetime.fromisoformat(a['at'])).total_seconds() for a,b in zip(rows,rows[1:])]
(dest/'summary.json').write_text(json.dumps(dict(samples=len(rows),first=rows[0]['at'],last=rows[-1]['at'],max_sample_interval_seconds=max(gaps),alerts=alerts,report_verdict='INDETERMINATE_LOG_GAP'),indent=2),encoding='utf-8')
for p in (obs/'report-20261201-2200').iterdir():
    if p.is_file():shutil.copyfile(p,dest/p.name)
latest=max([p for p in DEP.glob('night-*.json') if not p.name.endswith('-transport.json')],key=lambda p:p.stat().st_mtime)
shutil.copyfile(latest,dest/'morning-status.json')
(ROOT/'SHA256SUMS').write_text(''.join(hashlib.sha256(p.read_bytes()).hexdigest()+' *'+p.relative_to(ROOT).as_posix()+'\n' for p in sorted(ROOT.rglob('*')) if p.is_file() and p.name!='SHA256SUMS'),encoding='utf-8')
print(json.dumps(dict(evidence_files=len([p for p in ROOT.rglob('*') if p.is_file()]),archive_server_files=json.loads((CAP/'verified.json').read_text())['files'])))
