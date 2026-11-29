"""Run only the new environment-binding boundary in the unchanged candidate worktree."""
import datetime,hashlib,json,pathlib,subprocess
root=pathlib.Path(__file__).parent
work=pathlib.Path('D:/tmp/trialcap-1b719645')
out=root/'binding-run2';out.mkdir()
def git(*args):return subprocess.check_output(['git','-c','safe.directory='+str(work),'-C',str(work),*args]).decode().strip()
head=git('rev-parse','HEAD');dirty=git('status','--porcelain')
if not head.startswith('7afb5df5') or dirty:raise SystemExit('CANDIDATE_NOT_CLEAN')
cmd=[r'C:\Program Files\Git\bin\bash.exe','./gradlew','--offline','-I',str((root/'binding.init.gradle').resolve()),':web-api:test','--tests','com.cryptoautotrader.api.service.TrialCostCapEnvironmentBindingTest']
(out/'command.json').write_text(json.dumps(cmd)+'\n')
start=datetime.datetime.now(datetime.timezone.utc).isoformat()
with (out/'gradle.log').open('xb') as log:p=subprocess.run(cmd,cwd=work,stdout=log,stderr=subprocess.STDOUT)
(out/'execution.json').write_text(json.dumps({'head':head,'start':start,'end':datetime.datetime.now(datetime.timezone.utc).isoformat(),'rc':p.returncode,'after_head':git('rev-parse','HEAD'),'after_dirty':git('status','--porcelain')})+'\n')
xml=work/'web-api/build/test-results/test/TEST-com.cryptoautotrader.api.service.TrialCostCapEnvironmentBindingTest.xml'
if xml.exists():(out/'result.xml').write_bytes(xml.read_bytes())
print('binding rc',p.returncode)
raise SystemExit(p.returncode)
