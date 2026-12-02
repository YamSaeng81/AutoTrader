import pathlib,hashlib,subprocess,json
R=pathlib.Path(__file__).resolve().parent
repo=R.parents[2]
reads=R.parent/'review-runner-lease-20261202'
latest=max(reads.glob('final-read-*.json'),key=lambda p:p.stat().st_mtime if not p.name.endswith('-transport.json') else 0)
(R/'status-1456.json').write_bytes(latest.read_bytes())
sub=R.parent/'adopt-boundary-20261202'
blobchecks=[]
for line in (sub/'SHA256SUMS').read_text().splitlines():
    if not line.strip():continue
    h,n=line.split(maxsplit=1);n=n.lstrip('*')
    rel=(sub/n).relative_to(repo).as_posix()
    raw=subprocess.check_output(['git','show','1842d115:'+rel],cwd=repo)
    blobchecks.append({'file':n,'match':hashlib.sha256(raw).hexdigest()==h})
(R/'submission-blob-check.json').write_text(json.dumps(blobchecks,indent=2)+'\n')
assert len(blobchecks)==57 and all(x['match'] for x in blobchecks)
paths=sorted(p for p in R.rglob('*') if p.is_file() and p.name!='SHA256SUMS')
(R/'SHA256SUMS').write_text(''.join(hashlib.sha256(p.read_bytes()).hexdigest()+'  '+p.relative_to(R).as_posix()+'\n' for p in paths),encoding='ascii')
print('Sealed',len(paths),'files; submitted blobs',len(blobchecks),'matched')
