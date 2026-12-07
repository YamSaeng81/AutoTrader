"""Check recovered immutable observations; no server calls or zero-filled gaps."""
import datetime as dt,hashlib,json,pathlib,runpy,subprocess
R=pathlib.Path(__file__).resolve().parent;E=R.parent
v=json.loads((R/'recovered.json').read_bytes());obs=v['observer'];facts=v['facts']
assert obs['final']['status']=='OBSERVATIONS_FINISHED' and obs['final']['read_errors']==0
samples=obs['samples'];assert len(samples)==obs['final']['samples']==63
times=[dt.datetime.fromisoformat(s['at']).timestamp() for s in samples]
assert all(b>a for a,b in zip(times,times[1:]))
W=pathlib.Path('C:/Users/SangJoon_Lee/orca/workspaces/crypto-auto-trader/cat-eval-attempt-1207')
new='581994e630a84910d8409d9388114c87774482f1';old='14c8d600b062aac5471a4932e2b7951a9dd33894'
path='web-api/src/main/java/com/cryptoautotrader/api/service/DynamicTradingService.java'
def source(sha,p):return subprocess.check_output(['git','show',sha+':'+p],cwd=W)
assert source(new,path).splitlines()[:2050]==source(old,path).splitlines()[:2050]
gate='web-api/src/main/java/com/cryptoautotrader/api/service/EvaluationAttemptGate.java'
assert source(new,gate)==source(old,gate)
parser=E/'claude-eval-ledger-column-20261207/scan12.py';raw=parser.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='fe7549447c6d6ee31451b62c7f64f066a8086ce97f7080795e520a556d88b94a'
m=runpy.run_path(str(parser),run_name='analyze_scan12');fields=m['FIELDS12']
groups={'before_1600':dict(rows=0,metrics={k:0 for k in fields}),'after_1600':dict(rows=0,metrics={k:0 for k in fields})}
for line in v['scan_source']['lines']:
    kind,row=m['scan12_parse_line'](line,95)
    assert kind=='ROW' and row['line_status']=='COMPLETE'
    assert 'watched_defect' not in row
    for key,empty in (('metric_defects',{}),('unknown_tokens',[])):
        if key in row:assert type(row[key]) is type(empty) and row[key]==empty
    assert type(row['watched']) is int and row['watched']>=0
    assert set(row['metrics'])==set(fields)
    assert all(type(value) is int and value>=0 for value in row['metrics'].values())
    assert sum(row['metrics'].values())==row['watched']
    group=groups['before_1600' if dt.datetime.fromisoformat(row['at'])<dt.datetime(2026,12,7,7,tzinfo=dt.timezone.utc) else 'after_1600']
    group['rows']+=1
    for key,value in row['metrics'].items():group['metrics'][key]+=value
decisions={r['signal']:r['count'] for r in facts['decisions95']}
assert decisions=={'HOLD':5} and len(facts['claims95'])==len(facts['details95'])==5
assert {r['coin_pair'] for r in facts['claims95']}=={r['coin_pair'] for r in facts['details95']}
assert all(r['closed_candle_time']=='2026-12-07T06:00:00+00:00' for r in facts['claims95'])
result=dict(observed_at=v['at'],observer_final=obs['final'],first_sample=samples[0]['at'],last_sample=samples[-1]['at'],
    max_sample_gap_seconds=max(b-a for a,b in zip(times,times[1:])),
    all_sampled_leases_valid=all(s['lease']['targets'][0]['valid'] is True for s in samples),
    all_sampled_lease_failures_zero=all(s['lease']['targets'][0]['consecutiveFailures']==0 for s in samples),
    decisions95=decisions,evaluation_claims95=5,new_orders95=facts['new_orders95'],new_orders203=facts['new_orders203'],
    lease_now=v['lease_now'],scan_groups=groups,
    scope='63 point observations; scan counters are repeated coin events, not independent trade opportunities',
    source_schema_verified_against=old,parser_sha256=hashlib.sha256(raw).hexdigest(),input_details=json.loads((R/'input-details.json').read_bytes()))
(R/'summary.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print(json.dumps({k:result[k] for k in ('observer_final','max_sample_gap_seconds','decisions95','evaluation_claims95','new_orders95','scan_groups')},ensure_ascii=False))
