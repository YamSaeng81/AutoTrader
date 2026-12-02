import pathlib,json,datetime,collections
R=pathlib.Path(__file__).resolve().parent
C=next(R.glob('capture-*'))
samples=[json.loads(p.read_text()) for p in sorted(C.glob('sample-[0-9][0-9][0-9][0-9].json'))]
ts=[datetime.datetime.fromisoformat(s['at']).timestamp() for s in samples]
v={'status':'OBSERVATIONS_IN_PROGRESS_NOT_FINAL','sample_count':len(samples),'first':samples[0]['at'],'last':samples[-1]['at'],
 'max_interval_seconds':max(b-a for a,b in zip(ts,ts[1:])),
 'health':dict(collections.Counter(s.get('health',{}).get('status','MISSING') for s in samples)),
 'alerts':dict(collections.Counter(a for s in samples for a in s['alerts'])),
 'input_guard_states':dict(collections.Counter(s.get('input_guard',{}).get('status','MISSING') for s in samples)),
 'source_runtime_changes':sum(s['backend']!=samples[0]['backend'] or s['frontend']!=samples[0]['frontend'] for s in samples),
 'order_counts':sorted(set((s['db']['live203_orders'],s['db']['dyn94_orders']) for s in samples)),
 'nonzero_holdings_samples':sum(s['db']['live203_positions'] or s['db']['dyn94_positions'] for s in samples),
 'error_records':len(list(C.glob('sample-*-error.json'))),'report_capture':json.loads((C/'report-capture.json').read_text()),
 'note':'184 points are periodic samples, not proof of uninterrupted market observation; guard UNKNOWN is not recovery.'}
(R/'night-summary.json').write_text(json.dumps(v,indent=2)+'\n');print(json.dumps(v))
