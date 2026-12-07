"""After accepted ledger build, validate protection overlay in a disposable copy.
No branch/index changes, production actions, orders or artifact promotion.
"""
import datetime,hashlib,json,os,pathlib,shutil,subprocess,tempfile,time,xml.etree.ElementTree as ET,zipfile
R=pathlib.Path(__file__).resolve().parent;P=R.parent/'evaluation-full-r7-20261207'
def save(n,v):(R/n).write_text(json.dumps(v,indent=2)+'\n',encoding='utf-8')
def state(s,**kw):save('state.json',dict(status=s,at=datetime.datetime.now(datetime.timezone.utc).isoformat(),deployment=0,**kw))
def main():
 with (R/'run-once').open('x') as f:f.write(str(os.getpid()))
 state('WAITING_LEDGER_FULL_AND_JAR');deadline=time.monotonic()+3200
 while True:
  s=json.loads((P/'state.json').read_bytes())['status']
  if s=='JAR_READY_FOR_REVIEW':break
  if s in ('STOPPED_UNCONFIRMED','JAR_BUILD_FAILED'):raise RuntimeError('LEDGER_VALIDATION_NOT_ACCEPTED')
  if time.monotonic()>deadline:raise RuntimeError('LEDGER_RESULT_UNCONFIRMED')
  time.sleep(3)
 receipt=json.loads((P/'lf-jar-result.json').read_bytes());proof=json.loads((P/'validation-matrix.json').read_bytes())
 if receipt['source']!=proof['final_source'] or not proof['final_source'].startswith('709cfd4d') or not proof['full_suite_on_final_source']:raise RuntimeError('LEDGER_SOURCE_UNCONFIRMED')
 diff=json.loads((P/'jar-comparison.json').read_bytes())
 if diff['unexpected'] or diff['deleted']:raise RuntimeError('LEDGER_JAR_NOT_ACCEPTED')
 overlay=json.loads((R/'lf-result.json').read_bytes())
 if not overlay['clean_merge'] or overlay['candidate']!=receipt['source']:raise RuntimeError('OVERLAY_SOURCE_UNCONFIRMED')
 src=pathlib.Path(receipt['scratch']);dst=pathlib.Path(tempfile.mkdtemp(prefix='protection-709-validate-'))
 for n in ('web-api','core-engine','strategy-lib','exchange-adapter','gradle'):
  shutil.copytree(src/n,dst/n,ignore=shutil.ignore_patterns('build','.gradle'))
 for n in ('build.gradle','settings.gradle','gradle.properties','gradlew','gradlew.bat','docker-compose.prod.yml'):
  if (src/n).exists():shutil.copyfile(src/n,dst/n)
 for row in overlay['rows']:
  b=(R/'merged-source-lf'/row['path']).read_bytes()
  if hashlib.sha256(b).hexdigest()!=row['sha256']:raise RuntimeError('OVERLAY_CHANGED')
  p=dst/row['path'];p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b)
 state('INTEGRATION_TESTS_RUNNING',scratch=str(dst),ledger_source=receipt['source'])
 cmd=[str(dst/'gradlew.bat'),'--offline',':web-api:test']
 for c in ('WeekendNewPositionInvalidationProbeTest','RealtimeProtectionFairnessTest','RealtimeProtectionSaturationTest','RealtimeProtectLinesTest','RealtimeThrottleCrossingTest','StaleRealtimeExitTest','EvaluationAttemptProtectionTest','EvaluationAttemptGateTest'):
  cmd+=['--tests','com.cryptoautotrader.api.service.'+c]
 cmd+=['--no-daemon']
 env=dict(os.environ,JAVA_HOME='C:/Program Files/Java/jdk-17',TEST_NET_GUARD='on');env.pop('EVAL_LEDGER_PG_URL',None)
 with (R/'integration-build.txt').open('xb') as f:p=subprocess.run(cmd,cwd=dst,env=env,stdout=f,stderr=subprocess.STDOUT,timeout=600)
 totals=dict(tests=0,failures=0,errors=0,skipped=0)
 with zipfile.ZipFile(R/'integration-results.zip','x',zipfile.ZIP_DEFLATED) as z:
  for f in (dst/'web-api/build/test-results/test').glob('TEST-*.xml'):
   b=f.read_bytes();x=ET.fromstring(b);z.writestr(f.name,b)
   for k in totals:totals[k]+=int(x.get(k,'0'))
 guard=(dst/'web-api/build/test-results/test/NET-GUARD-summary.txt').read_bytes();(R/'integration-network-guard.txt').write_bytes(guard)
 fields=dict(l.split('=',1) for l in guard.decode().splitlines() if '=' in l)
 valid=p.returncode==0 and totals['tests']>30 and totals['failures']==totals['errors']==0 and fields.get('blocked_external_attempts')=='0' and fields.get('installed_during_run')=='true'
 save('integration-result.json',dict(ledger_source=receipt['source'],overlay_rows=overlay['rows'],rc=p.returncode,totals=totals,scratch=str(dst),
  network_guard=fields,full_suite_on_overlay=False,jar_built_on_overlay=False,production_calls=0))
 state('INTEGRATION_TARGETED_PASS_REVIEW_REQUIRED' if valid else 'INTEGRATION_FAILED',totals=totals)
if __name__=='__main__':
 try:main()
 except BaseException as ex:
  state('STOPPED_UNCONFIRMED',category=type(ex).__name__,reason=str(ex) if str(ex).isupper() else 'WITHHELD');raise
