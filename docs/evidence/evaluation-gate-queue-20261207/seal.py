import pathlib,hashlib,json,subprocess,sys
R=pathlib.Path(__file__).resolve().parent
E=R.parent
out=subprocess.run([sys.executable,'-I','-B','-X','utf8',str(E/'claude-eval-ledger-column-20261207/test_scan12.py')],capture_output=True)
(R/'parser-tests.txt').write_bytes(out.stdout+out.stderr)
assert out.returncode==0
checks=[]
for d in ('claude-eval-ledger-column-20261207','claude-gate-review-20261207'):
    p=E/d
    for line in (p/'SHA256SUMS').read_text().splitlines():
        h,n=line.split(None,1)
        checks.append(dict(path=str((p/n.strip()).relative_to(E)),ok=hashlib.sha256((p/n.strip()).read_bytes()).hexdigest()==h))
assert len(checks)==8 and all(x['ok'] for x in checks)
(R/'submission-hashes.json').write_text(json.dumps(checks,indent=2)+'\n',encoding='utf-8',newline='\n')
(R/'SHA256SUMS').write_text(''.join(hashlib.sha256(p.read_bytes()).hexdigest()+'  '+p.name+'\n' for p in sorted(R.iterdir()) if p.is_file() and p.name!='SHA256SUMS'),encoding='utf-8',newline='\n')
print('submission checks:',len(checks),'all match')
