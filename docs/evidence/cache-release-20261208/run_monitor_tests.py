import json,pathlib,subprocess,sys
R=pathlib.Path(__file__).resolve().parent;W=R/'monitor95-restart-r1'
results=[]
for name in ['test_restart95.py','test_admission.py','test_lease_keeper.py','test_r1_quiescent.py','test_start_pregrant.py']:
    with (R/(name+'.r2.txt')).open('xb') as f:p=subprocess.run([sys.executable,'-I','-B','-X','utf8',str(W/name)],stdout=f,stderr=subprocess.STDOUT,timeout=150)
    results.append(dict(test=name,rc=p.returncode))
(R/'monitor-tests.json').write_text(json.dumps(results,indent=2)+'\n');print(json.dumps(results))
if any(x['rc'] for x in results):raise SystemExit(1)
