import pathlib,hashlib
R=pathlib.Path(__file__).resolve().parent
reads=R.parent/'review-runner-lease-20261202'
latest=max((p for p in reads.glob('final-read-*.json') if not p.name.endswith('-transport.json')),key=lambda p:p.stat().st_mtime)
(R/'status-1523.json').write_bytes(latest.read_bytes())
paths=sorted(p for p in R.rglob('*') if p.is_file() and p.name!='SHA256SUMS')
(R/'SHA256SUMS').write_text(''.join(hashlib.sha256(p.read_bytes()).hexdigest()+'  '+p.relative_to(R).as_posix()+'\n' for p in paths),encoding='ascii')
print('Sealed',len(paths),'files')
