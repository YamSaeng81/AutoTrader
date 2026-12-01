import hashlib,json,pathlib,subprocess
ROOT=pathlib.Path(__file__).resolve().parent
folders=['claude-overnight-20261201','dynamic94-continuous-20261201','cause-summary-20261201','strategy-review-20261201']
out=[]
for name in folders:
    p=ROOT.parent/name
    for line in (p/'SHA256SUMS').read_text(encoding='utf-8').splitlines():
        if not line.strip():continue
        h,n=line.split(' ',1);n=n.lstrip(' *')
        f=p/n
        rel=f.relative_to(ROOT.parents[2]).as_posix()
        blob=subprocess.check_output(['git','show','HEAD:'+rel])
        out.append(dict(file=rel,work_match=hashlib.sha256(f.read_bytes()).hexdigest()==h,blob_match=hashlib.sha256(blob).hexdigest()==h))
(ROOT/'source-check.json').write_text(json.dumps(out,indent=2),encoding='utf-8')
print(json.dumps(dict(checked=len(out),work_mismatch=sum(not x['work_match'] for x in out),blob_mismatch=sum(not x['blob_match'] for x in out))))
