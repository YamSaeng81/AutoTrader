"""Publish only reviewed count records and the two reviewed text artifacts."""
import base64,hashlib,json,pathlib
R=pathlib.Path(__file__).resolve().parent
v=json.loads((R/'diagnosis-r3-read-051525315311Z.json').read_bytes())
public={k:v[k] for k in ['at','db','lease_records','hold','day_state','report_capture']}
public['reports']={k:{x:r[x] for x in ['sha256','bytes']} for k,r in v['reports'].items()}
p=R/'counts-and-lease.json';p.write_text(json.dumps(public,ensure_ascii=False,indent=2)+'\n',encoding='utf-8',newline='\n')
for name in ['20261203-1000.txt','sid203-ledger-20261203.txt']:
    r=v['reports'][name];b=base64.b64decode(r['base64'],validate=True)
    assert hashlib.sha256(b).hexdigest()==r['sha256']
    (R/name).write_bytes(b)
files=['read.py','details.py','analyze.py','seal.py','counts-and-lease.json','20261203-1000.txt','sid203-ledger-20261203.txt','details-read-051653404158Z.json']
# Details file name is selected by its actual server timestamp, not assumed from the local launch.
files=files[:-1]
matches=[]
for p in R.glob('details-read-*.json'):
    if p.name.endswith('-transport.json'):continue
    if json.loads(p.read_bytes()).get('db',{}).get('at')=='2026-12-03T05:16:54.34791+00:00':matches.append(p)
assert len(matches)==1
files.append(matches[0].name)
(R/'SHA256SUMS').write_text(''.join(hashlib.sha256((R/n).read_bytes()).hexdigest()+'  '+n+'\n' for n in files),encoding='ascii',newline='\n')
print(json.dumps({'sealed_files':files,'count':len(files)}))
