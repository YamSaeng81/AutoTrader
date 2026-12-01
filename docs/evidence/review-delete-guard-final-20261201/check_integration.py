import pathlib,subprocess,json,hashlib
ROOT=pathlib.Path(__file__).resolve().parent;WORK=pathlib.Path('D:/tmp/deleteguard-final-lf-20261201');SOURCE=ROOT.parent/'delete-guard-final-20261201'
def git(*a):return subprocess.check_output(['git','-c','safe.directory='+str(WORK),'-C',str(WORK),*a]).decode().strip()
checks=[]
for line in (SOURCE/'SHA256SUMS').read_text().splitlines():
 if line.strip():
  h,n=line.split(None,1);n=n.strip().lstrip('*');b=subprocess.check_output(['git','show','c7c7df0d:'+(SOURCE/n).relative_to(ROOT.parent.parent.parent).as_posix()])
  checks.append({'file':n,'committed_match':hashlib.sha256(b).hexdigest()==h})
assert all(x['committed_match'] for x in checks)
resources=[]
for name in git('ls-files').splitlines():
 if '/src/main/resources/' in name:
  b=(WORK/name).read_bytes();blob=subprocess.check_output(['git','-c','safe.directory='+str(WORK),'-C',str(WORK),'show','HEAD:'+name]);resources.append({'file':name,'matches_blob':b==blob,'crlf':b'\r\n' in b})
assert all(x['matches_blob'] and not x['crlf'] for x in resources)
v={'head':git('rev-parse','HEAD'),'candidate':'c346b585cb13216ee46f154fa22a32e501b34ea3','main_java_diff':git('diff','c346b585','HEAD','--','*/src/main/java'),'integration_commits':git('log','--oneline','c346b585..HEAD').splitlines(),'evidence_checks':checks,'evidence_correction_commit':'c7c7df0d','lf_resources':resources,'git_dirty':git('status','--porcelain')}
(ROOT/'integration-source.json').write_bytes((json.dumps(v,indent=2)+'\n').encode())
print(json.dumps({'source':v['head'],'evidence':len(checks),'lf_resources':len(resources),'dirty':v['git_dirty']}))
