"""Verify copied report hashes, then preserve this checkpoint's exact files."""
import hashlib,json,pathlib,re
base=pathlib.Path(__file__).resolve().parents[1]
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
for name,stamp in [('n03-1128-2200','20261128-2200'),('n03-1129-1000','20261129-1000')]:
 d=base/name
 expected={m[1]:m[0] for m in re.findall(r'^([0-9a-f]{64})  (.+)$',(d/'server-files.txt').read_text(encoding='utf-8'),re.M)}
 checks={n:sha(d/n)==expected[n] for n in [stamp+'.txt',stamp+'.txt.msg',stamp+'.txt.raw','last_send']}
 if stamp=='20261129-1000':
  s=(d/'ledger-files.txt').read_text(encoding='utf-8')
  checks['ledger']=sha(d/'ledger-20261129.txt')==re.search(r'^([0-9a-f]{64})  20261129.txt$',s,re.M)[1]
 tokens=(d/'token-check.txt').read_text(encoding='utf-8').splitlines()
 checks['token_check_zero']=all(x=='0' or x.rsplit(':',1)[-1]=='0' for x in tokens if x)
 checks['stderr_empty']=(d/'read-stderr.txt').stat().st_size==0
 if not all(checks.values()):raise SystemExit(json.dumps(checks))
 (d/'verification.json').write_text(json.dumps(checks,indent=2)+'\n',encoding='utf-8')
for name in ['n03-1128-2200','n03-1129-1000','connectivity-recovery-20261129']:
 d=base/name
 p=d/'SHA256SUMS'
 if p.exists():raise SystemExit('existing manifest')
 files=sorted(x for x in d.rglob('*') if x.is_file() and '__pycache__' not in x.parts)
 p.write_text(''.join(sha(x)+'  '+x.relative_to(d).as_posix()+'\n' for x in files),encoding='utf-8')
d=base/'eth-strategy-coldstart-20261129'
old={x.split('  ',1)[1] for x in (d/'SHA256SUMS').read_text().splitlines() if x}
files=sorted(x for x in d.iterdir() if x.is_file() and x.name not in old and not x.name.startswith('SHA256SUMS'))
(d/'SHA256SUMS-started').write_text(''.join(sha(x)+'  '+x.name+'\n' for x in files),encoding='utf-8')
print('report hash and token checks PASS; checkpoint manifests created')
