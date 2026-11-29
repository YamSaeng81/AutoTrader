"""Preserve BTC/global checks; add separate ETH ownership, fees and actual input checks."""
import json
import pathlib
import subprocess
import sys
import decimal
import importlib.util

HERE=pathlib.Path(__file__).parent
_spec=importlib.util.spec_from_file_location("base_preflight",HERE/"base_preflight.py")
base=importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(base)


def main():
    p=subprocess.run([sys.executable,'-I',str(HERE/'base_preflight.py')],capture_output=True)
    if p.returncode or p.stderr:raise RuntimeError('BASE_PREFLIGHT_FAILED')
    data=json.loads(p.stdout,parse_float=decimal.Decimal)
    values=[x.split('=',1)[1].strip() for x in (base.ROOT/'.env').read_text().splitlines() if x.startswith('API_AUTH_TOKEN=')]
    if len(values)!=1:raise RuntimeError('AUTH_NOT_CONFIGURED')
    c,when=base.api('/api/v1/settings/upbit/order-chance?market=KRW-ETH',values[0])
    if c['market']['id']!='KRW-ETH' or c['bid_account']['currency']!='KRW' or c['ask_account']['currency']!='ETH':raise RuntimeError('ETH_MARKET_MISMATCH')
    data['trial_chance']={'market_id':c['market']['id'],'asset':c['ask_account']['currency'],'market_state':c['market']['state'],'bid_types':c['market']['bid_types'],'ask_types':c['market']['ask_types'],'krw_available':base.number(c['bid_account']['balance']),'krw_locked':base.number(c['bid_account']['locked']),'asset_available':base.number(c['ask_account']['balance']),'asset_locked':base.number(c['ask_account']['locked']),'bid_fee':base.number(c['bid_fee']),'ask_fee':base.number(c['ask_fee']),'bid_min_total':base.number(c['market']['bid']['min_total']),'ask_min_total':base.number(c['market']['ask']['min_total'])}
    data['trial_chance_time']=when
    sql="""BEGIN READ ONLY; SET LOCAL statement_timeout='15s';SET LOCAL lock_timeout='2s';
WITH have AS(SELECT time FROM market_data_cache WHERE coin_pair='KRW-ETH' AND timeframe='H1' AND time>=now()-interval '500 hours' AND time+interval '1 hour'<=now()),
 slots AS(SELECT generate_series(min(time),max(time),interval '1 hour') AS time FROM have)
SELECT json_build_object(
 'ready',(SELECT coalesce(max(time)>=date_trunc('hour',now()-interval '2 minutes')-interval '1 hour',false) FROM have),
 'count',(SELECT count(*) FROM market_data_cache WHERE coin_pair='KRW-ETH' AND timeframe='H1' AND time>=now()-interval '500 hours' AND time<=now()),
 'missing',(SELECT coalesce((extract(epoch from max(time)-min(time))/3600)::bigint+1-count(*),999999) FROM have),
 'covered_missing',(SELECT count(*) FROM slots s LEFT JOIN have h ON h.time=s.time JOIN exchange_maintenance_window w ON w.id=2 AND w.exchange='UPBIT' AND w.scope='ALL_MARKETS' AND w.starts_at=TIMESTAMPTZ '2026-11-08T17:00Z' AND w.ends_at=TIMESTAMPTZ '2026-11-08T22:00Z' AND w.starts_at<=s.time AND s.time+interval '1 hour'<=w.ends_at AND w.ends_at<=now() WHERE h.time IS NULL));
ROLLBACK;"""
    raw=base.run(['docker','compose','-f','docker-compose.prod.yml','exec','-T','-e','PGOPTIONS=-c default_transaction_read_only=on -c statement_timeout=15000 -c lock_timeout=2000','db','psql','-X','-qAt','-v','ON_ERROR_STOP=1','-U','trader','-d','crypto_auto_trader'],input=sql.encode())
    inputs=json.loads(raw)
    inputs['runtime_absence_proof']=False
    if inputs['covered_missing']:
        logs=subprocess.run(['docker','logs','--since','2026-11-28T03:10:38Z','autotrader-backend-1'],capture_output=True)
        if logs.returncode:raise RuntimeError('GAP_PROOF_READ_FAILED')
        lines=(logs.stdout+logs.stderr).decode('utf-8').splitlines()
        inputs['runtime_absence_proof']=any('CandleGapBackfillService' in x and 'KRW-ETH:H1' in x and '2026-11-08T17:00:00Z' in x and '2026-11-08T21:00:00Z' in x and '\uac70\ub798\uc18c\uc5d0\ub3c4 \ubd09\uc774 \uc5c6\ub2e4' in x for x in lines)
    data['trial_input']=inputs
    data['trial_market']='KRW-ETH'
    print(json.dumps(data,default=str))


if __name__=='__main__':
    try:main()
    except Exception as exc:
        print(json.dumps({'status':'READ_FAILED','reason':type(exc).__name__}))
        raise SystemExit(1)
