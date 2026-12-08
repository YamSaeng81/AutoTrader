"""Read-only: attribute #95 claim/log gap per scan tick from existing morning-check evidence. No server calls."""
import json,pathlib,re,sys,datetime as dt,collections
src=pathlib.Path(sys.argv[1]);d=json.loads((src/'gate-diagnostics.json').read_bytes())
P=lambda s:dt.datetime.fromisoformat(s[:26].rstrip('Z')+'+00:00')
fails=[P(x['at']) for x in d['save_or_engine_failures']]
rows=[]
for l in d['scan_lines']:
    t=P(l.split()[0]);m=dict((k,int(v)) for k,v in re.findall(r'(HOLD|SELL|캔들부족|캔들미갱신|평가원장차단)=(\d+)',l))
    failed=any(0<=(f-t).total_seconds()<=2 for f in fails)
    rows.append(dict(at=t.isoformat(),failed=failed,**m))
ev=[r for r in rows if r['HOLD']+r['SELL']>0]
hour=lambda r:r['at'][:13]
lost=collections.Counter();kept=collections.Counter()
for r in ev:(lost if r['failed'] else kept)[hour(r)]+=r['HOLD']+r['SELL']
h=d['hourly'];C={x['hour'][:13]:x['count'] for x in h['claims_by_hour']};L={x['hour'][:13]:x['count'] for x in h['logs_by_hour']}
table=[dict(hour_utc=k,claims=C[k],logs=L.get(k,0),gap=C[k]-L.get(k,0),scan_decisions_committed=kept[k],scan_decisions_in_failed_tick=lost[k],
            failed_ticks=sum(1 for r in rows if hour(r)==k and r['failed']),scan_ticks=sum(1 for r in rows if hour(r)==k)) for k in sorted(C)]
out=dict(source=str(src.name),scan_lines=len(rows),failures=len(fails),failures_matched_to_scan=sum(r['failed'] for r in rows),
         evaluating_ticks=[r for r in ev],by_hour=table,
         totals=dict(claims=sum(C.values()),logs=sum(L.values()),gap=sum(C.values())-sum(L.values()),
                     in_failed_tick=sum(lost.values()),committed=sum(kept.values())))
print(json.dumps(out,ensure_ascii=False,indent=1))
