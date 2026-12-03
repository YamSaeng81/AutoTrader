"""Publish bounded suite metadata; keep unreviewed full logs/XML local."""
import hashlib,json,pathlib,xml.etree.ElementTree as ET
R=pathlib.Path(__file__).resolve().parent
out=R/'affected-r1'
result=json.loads((out/'result.json').read_bytes())
rows=[]
for row in result['results']:
 p=out/('TEST-com.cryptoautotrader.api.service.'+row['class']+'.xml');raw=p.read_bytes()
 assert hashlib.sha256(raw).hexdigest()==row['sha256']
 x=ET.fromstring(raw)
 rows.append({**row,'cases':[{'name':c.get('name'),'status':'failed' if c.find('failure') is not None or c.find('error') is not None else 'skipped' if c.find('skipped') is not None else 'passed'} for c in x.findall('testcase')]})
guard=pathlib.Path('D:/tmp/cat-input-integrity-20261203/web-api/build/test-results/test/NET-GUARD-summary.txt').read_bytes()
assert b'installed_during_run=true' in guard and b'blocked_external_attempts=0' in guard
(out/'network-guard.txt').write_bytes(guard)
public={'source':result['source'],'tests':sum(r['tests'] for r in rows),'failures':sum(r['failures'] for r in rows),'errors':sum(r['errors'] for r in rows),'skipped':sum(r['skipped'] for r in rows),'suites':rows,'raw_xml_kept_local':True,'raw_gradle_kept_local':True,'gradle_sha256':hashlib.sha256((out/'gradle.txt').read_bytes()).hexdigest()}
assert public['tests']==91 and not (public['failures'] or public['errors'] or public['skipped'])
(out/'case-results.json').write_text(json.dumps(public,ensure_ascii=False,indent=2)+'\n',encoding='utf-8',newline='\n')
files=sorted(p for p in R.rglob('*') if p.is_file() and p.name!='SHA256SUMS' and p.suffix!='.xml' and p.name!='gradle.txt')
(R/'SHA256SUMS').write_text(''.join(hashlib.sha256(p.read_bytes()).hexdigest()+'  '+p.relative_to(R).as_posix()+'\n' for p in files),encoding='ascii',newline='\n')
print(json.dumps({'published_files':len(files),'tests':public['tests']}))
