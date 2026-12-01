"""Collect one existing 10:00 report/ledger with the fixed read.sh; never regenerate."""
import pathlib,subprocess,json,hashlib,datetime,re
ROOT=pathlib.Path(__file__).resolve().parent;REPO=ROOT.parent.parent.parent
source=ROOT.parent/'n03-1124-1000/read.sh';raw=source.read_bytes();h=hashlib.sha256(raw).hexdigest()
assert h.startswith('41e4f337'),h
dest=ROOT.parent/'n03-1201-1000'
if dest.exists():raise SystemExit('REPORT_ALREADY_HAS_LOCAL_PATH_NO_RETRY')
dest.mkdir();(dest/'.gitattributes').write_bytes(b'* -text\n')
before=datetime.datetime.now(datetime.timezone.utc).isoformat()
with (dest/'read.stdout').open('xb') as out,(dest/'read-stderr.txt').open('xb') as err:
 p=subprocess.run([r'C:/Program Files/Git/bin/bash.exe',str(source),'20261201-1000','docs/evidence/n03-1201-1000','20261201'],cwd=REPO,stdout=out,stderr=err)
hashes={}
for fn in ['server-files.txt','ledger-files.txt']:
 text=(dest/fn).read_text(encoding='utf8',errors='replace') if (dest/fn).exists() else ''
 for digest,name in re.findall(r'^([0-9a-f]{64})\s+\*?(\S+)\s*$',text,re.M):hashes[name]=digest
checks=[]
for n in ['20261201-1000.txt','20261201-1000.txt.msg','20261201-1000.txt.raw','last_send','ledger-20261201.txt']:
 key='20261201.txt' if n.startswith('ledger-') else n;f=dest/n
 checks.append({'file':n,'present':f.is_file(),'server_hash_known':key in hashes,'hash_matches':f.is_file() and key in hashes and hashlib.sha256(f.read_bytes()).hexdigest()==hashes[key]})
v={'rc':p.returncode,'source_sha256':h,'pc_before_utc':before,'pc_after_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'stderr_bytes':(dest/'read-stderr.txt').stat().st_size,'server_hash_checks':checks,'retries':0,'regenerated':False}
(dest/'collection.json').write_bytes((json.dumps(v,indent=2)+'\n').encode());print(json.dumps(v))
