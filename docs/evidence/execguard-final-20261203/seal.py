import pathlib,hashlib
R=pathlib.Path(__file__).resolve().parent
files=sorted(p for p in R.rglob('*') if p.is_file() and p.name!='SHA256SUMS' and p.relative_to(R).as_posix()!='run1/test-results.zip')
(R/'SHA256SUMS').write_text(''.join(hashlib.sha256(p.read_bytes()).hexdigest()+'  '+p.relative_to(R).as_posix()+'\n' for p in files),encoding='ascii')
print('Sealed',len(files),'files')
