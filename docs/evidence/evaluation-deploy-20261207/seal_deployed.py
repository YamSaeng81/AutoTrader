"""Seal completed deployment evidence; no production calls or repeated builds."""
import datetime,hashlib,json,pathlib
R=pathlib.Path(__file__).resolve().parent
latest=sorted(p for p in R.glob('status95-*.json') if not p.name.endswith('-transport.json'))[-1]
v=json.loads(latest.read_bytes())
assert v['source']=='581994e630a84910d8409d9388114c87774482f1'
assert v['new_session']['id']==95 and v['new_session']['status']=='RUNNING'
assert v['db']['old94']=='STOPPED' and v['db']['old_order_ids']==[12341,12344]
assert v['db']['live203']=='RUNNING' and v['db']['v97']==1 and v['db']['failed']==0
assert v['processes']=={'primary':True,'watchdog':True}
assert v['phase']['phase']=='OBSERVING' and v['hold'] is v['observer_error'] is v['runner_error'] is None
assert v['lease']['targets'][0]['valid'] is True and v['lease']['targets'][0]['consecutiveFailures']==0
assert v['cap']['capKrw']==50000 and v['cap']['usage']['boundKrw']==15467.93210375
assert {(m['kind'],m['id']) for m in v['cap']['members']}=={('LIVE',203),('LIVE',215),('DYNAMIC',94),('DYNAMIC',95)}
counts={'test_cont-95-r2.txt':34,'test_lease_keeper-95-r2.txt':13,'test_r1_quiescent-95-r1.txt':7,'test_start_pregrant-95-r1.txt':3,'test_fresh95-95-r3.txt':12}
for n,count in counts.items():
    raw=(R/n).read_bytes().replace(b'\r',b'')
    assert ('Ran '+str(count)+' tests').encode() in raw and raw.rstrip().endswith(b'OK'),n
mon=R/'monitor95-r2';raw=(mon/'policy-manifest.json').read_bytes()
assert hashlib.sha256(raw).hexdigest()=='baf287c60af4c554d471df30aff299e31665627a2e6f349bc8b5b0d0c6f2bd41'
for name,digest in json.loads(raw)['sources'].items():assert hashlib.sha256((mon/name).read_bytes()).hexdigest()==digest
receipt=dict(status='DEPLOYED_AND_FRESH95_RUNNING',sealed_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),
    runtime_evidence=latest.name,observed_at=v['at'],source=v['source'],backend=v['backend'],frontend=v['frontend'],
    old_id=94,new_id=95,lease=v['lease'],cap_usage=v['cap']['usage'],monitor_tests=sum(counts.values()),
    full_suite=dict(source='9c056d605e6cb01f46581ea514c28e155880dbb9',tests=2140,failures=0,errors=0,skipped=167),
    compose_only_deployment_delta=True,restarts=v['backend']['restarts'],
    finite_observer=json.loads((R/'postdeploy-status.json').read_bytes()),
    forced_buy_requests=0,history_deleted=False)
(R/'DEPLOYED.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf-8')
entries=[]
for p in sorted(R.rglob('*')):
    if p.is_file() and p.name!='SHA256SUMS-deployed' and '__pycache__' not in p.parts:
        assert p.suffix.lower()!='.jar'
        entries.append(hashlib.sha256(p.read_bytes()).hexdigest()+'  '+p.relative_to(R).as_posix())
(R/'SHA256SUMS-deployed').write_text('\n'.join(entries)+'\n',encoding='utf-8')
print(json.dumps({'status':receipt['status'],'observed_at':v['at'],'checksums':len(entries),'monitor_tests':sum(counts.values())}))
