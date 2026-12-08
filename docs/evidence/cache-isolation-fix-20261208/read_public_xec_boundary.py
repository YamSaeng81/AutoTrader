"""Three bounded unauthenticated historical candle GETs, no account/order endpoint."""
import pathlib,runpy
R=pathlib.Path(__file__).resolve().parent
c=runpy.run_path(str(R.parent/'ui-adopt-rollout-20261202/control.py'),run_name='public_xec_diagnostic')
c['call'].__globals__['ROOT']=R
code='''import datetime,decimal,json,time,urllib.request,urllib.parse
cursor='2026-12-07T11:00:49';rows=[];pages=[]
for i in range(3):
 url='https://api.upbit.com/v1/candles/minutes/60?'+urllib.parse.urlencode({'market':'KRW-XEC','count':200,'to':cursor})
 with urllib.request.urlopen(url,timeout=10) as r:raw=r.read(2000000)
 page=json.loads(raw,parse_float=decimal.Decimal);assert isinstance(page,list)
 pages.append({'rows':len(page),'cursor':cursor})
 rows+=page
 if not page:break
 cursor=page[-1]['candle_date_time_utc'];time.sleep(.2)
fields=['opening_price','high_price','low_price','trade_price','candle_acc_trade_volume']
seen={x['candle_date_time_utc']:x for x in rows};rows=list(seen.values())
print(json.dumps({'requests':len(pages),'pages':pages,'rows':len(rows),'window_first':min(seen) if seen else None,'window_last':max(seen) if seen else None,'maxima':{k:str(max(decimal.Decimal(str(x[k])) for x in rows)) if rows else None for k in fields},'overflow_rows':[{k:str(x[k]) for k in ['candle_date_time_utc',*fields]} for x in rows if any(abs(decimal.Decimal(str(x[k])))>=decimal.Decimal('1000000000000') for k in fields)],'account_or_order_calls':0,'limit':'Historical response is read now; it does not prove the exact payload received during the incident.'}))
'''
if __name__=='__main__':
    raw=c['call'](code,label='public-xec-boundary')
    (R/'public-xec-boundary.json').write_bytes(raw);print(raw.decode())
