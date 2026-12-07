"""Two fixed unauthenticated quotation GETs; keep timestamps only, never DB writes."""
import datetime as dt,hashlib,json,pathlib,urllib.request
R=pathlib.Path(__file__).resolve().parent
if __name__=='__main__':
    results=[]
    for tf,url,period in [('H4','https://api.upbit.com/v1/candles/minutes/240?market=KRW-BTC&count=2',14400),
                          ('D1','https://api.upbit.com/v1/candles/days?market=KRW-BTC&count=2',86400)]:
        request=urllib.request.Request(url,headers={'Accept':'application/json','User-Agent':'Codex-candle-time-contract-check'})
        try:
            with urllib.request.urlopen(request,timeout=10) as response:raw=response.read(65536);status=response.status
            rows=json.loads(raw)
            if status!=200 or type(rows)is not list or not 1<=len(rows)<=2:raise ValueError('UNEXPECTED_QUOTATION_RESPONSE')
            times=[{'market':v['market'],'utc':v['candle_date_time_utc'],'kst':v['candle_date_time_kst']} for v in rows]
            grid=[int(dt.datetime.fromisoformat(v['utc']).replace(tzinfo=dt.timezone.utc).timestamp())%period==0 for v in times]
            results.append({'timeframe':tf,'url':url,'status':status,'body_sha256':hashlib.sha256(raw).hexdigest(),'timestamps':times,'on_utc_grid':grid})
        except Exception as exc:
            results.append({'timeframe':tf,'url':url,'unconfirmed':True,'category':type(exc).__name__,'retry':False})
    out={'observed_at':dt.datetime.now(dt.timezone.utc).isoformat(),'unauthenticated_gets':2,'account_calls':0,'db_writes':0,
         'scope':'KRW-BTC public samples only, not a universal alignment guarantee','results':results}
    (R/'public-candle-times.json').write_text(json.dumps(out,indent=2)+'\n',encoding='utf-8');print(json.dumps(out,indent=2))
