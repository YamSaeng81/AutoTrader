"""New file-only missing-field and unknown-position boundaries."""
import importlib.util,json,pathlib,sys
ROOT=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent/'cause-summary-20261201'))
import cause_summary as c
out={
 'missing_settlement_fields':dict(input=[dict(id=1,side='SELL',state='FILLED',fee='1')],actual=c.orders([dict(id=1,side='SELL',state='FILLED',fee='1')]),expected='unsettled must not be confirmed zero when pending/sell_applied are absent'),
 'unknown_position_status':dict(input=[dict(status='UNKNOWN',realized_pnl='1')],actual=c.money([dict(status='UNKNOWN',realized_pnl='1')],None),expected='stored_realized_pnl must not be confirmed zero with an unknown position status'),
 'external_calls':0
}
(ROOT/'summary-repro.json').write_text(json.dumps(out,indent=2,ensure_ascii=False),encoding='utf-8')
print(json.dumps(out,ensure_ascii=False))
