"""When the existing regression finishes, immediately build once and verify. No production."""
import datetime,json,pathlib,subprocess,sys,time
ROOT=pathlib.Path(__file__).resolve().parent
OUT=ROOT/'pipeline';OUT.mkdir()
start=time.monotonic();deadline=start+3600
while not (ROOT/'full-regression-r2/final.json').is_file():
    exitfile=ROOT/'full-regression-r2/regression-exit.json'
    if exitfile.is_file() and json.loads(exitfile.read_bytes())['rc']:
        (OUT/'error.json').write_text(json.dumps({'reason':'REGRESSION_FAILED_NO_BUILD'}));raise SystemExit(1)
    if time.monotonic()>deadline:
        (OUT/'error.json').write_text(json.dumps({'reason':'REGRESSION_COMPLETION_UNCONFIRMED_NO_BUILD'}));raise SystemExit(1)
    time.sleep(5)
for name in ['build_jar_once.py','finalize_validation.py']:
    with (OUT/(name+'.log')).open('xb') as log:
        p=subprocess.run([sys.executable,'-I','-B','-X','utf8',str(ROOT/name)],stdout=log,stderr=subprocess.STDOUT)
    if p.returncode:
        (OUT/'error.json').write_text(json.dumps({'reason':name+'_FAILED','rc':p.returncode}));raise SystemExit(p.returncode)
(OUT/'final.json').write_text(json.dumps({'status':'VALIDATED_NOT_DEPLOYED','at':datetime.datetime.now(datetime.timezone.utc).isoformat()}))
print('VALIDATED_NOT_DEPLOYED')
