import hashlib,json,pathlib,subprocess
r=pathlib.Path(__file__).resolve().parent
repo=r.parents[2]
src=repo/'docs/evidence/claude-followup-20261202'
rows=[]
for line in (src/'SHA256SUMS').read_text().splitlines():
    if not line.strip():continue
    sha,name=line.split(maxsplit=1);name=name.lstrip('*')
    p=src/name;rel=p.relative_to(repo).as_posix()
    blob=subprocess.check_output(['git','show','fd58187d:'+rel],cwd=repo)
    rows.append(dict(path=name,work=hashlib.sha256(p.read_bytes()).hexdigest()==sha,blob=hashlib.sha256(blob).hexdigest()==sha))
out=dict(source='fd58187d',files=len(rows),mismatches=[x for x in rows if not x['work'] or not x['blob']],rows=rows)
(r/'source-check.json').write_text(json.dumps(out,indent=2),encoding='utf-8')
print(json.dumps({k:v for k,v in out.items() if k!='rows'}))
if out['mismatches']:raise SystemExit(1)
