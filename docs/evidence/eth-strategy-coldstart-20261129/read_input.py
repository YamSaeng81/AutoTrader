"""Observe native ETH cache preparation, no candle values or account payloads."""
import base64
import datetime
import json
import pathlib
import subprocess

ROOT=pathlib.Path(__file__).parent
remote=r'''import datetime,json,pathlib,subprocess,sys
r=pathlib.Path.home()/'work-batches/eth-strategy-coldstart-20261129'
sys.path.insert(0,str(r));import observer
sql="""SELECT json_build_object('count',count(*),'oldest',min(time),'latest',max(time),'latest_closed',max(time) FILTER(WHERE time+interval '1 hour'<=now())) FROM market_data_cache WHERE coin_pair='KRW-ETH' AND timeframe='H1' AND time>=now()-interval '520 hours' AND time<=now();"""
cache=json.loads(observer.sql_query(sql))
logs=subprocess.run(['docker','logs','--since','2026-11-29T05:27:00Z','autotrader-backend-1'],capture_output=True)
if logs.returncode:raise SystemExit('LOG_READ_FAILED')
lines=(logs.stdout+logs.stderr).decode('utf-8').splitlines()
errors=[x for x in lines if 'MarketDataSyncService' in x and 'KRW-ETH' in x and 'ERROR' in x]
absence=[x for x in lines if 'CandleGapBackfillService' in x and 'KRW-ETH:H1' in x and '\uac70\ub798\uc18c\uc5d0\ub3c4 \ubd09\uc774 \uc5c6\ub2e4' in x]
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'eth_cache':cache,'native_eth_sync_error_count':len(errors),'native_eth_absence_log_count':len(absence),'raw_log_or_price_exported':False}))
'''
b=base64.b64encode(remote.encode()).decode()
p=subprocess.run([r'C:\Windows\System32\OpenSSH\ssh.exe','-F',r'C:\Users\SangJoon_Lee\.ssh\config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod',"printf '%s' '"+b+"' | base64 -d | python3 -"],capture_output=True)
if p.returncode or p.stderr:raise SystemExit('INPUT_READ_FAILED')
out=ROOT/('input-'+datetime.datetime.now(datetime.timezone.utc).strftime('%H%M%S%f')+'.json')
out.write_bytes(p.stdout);print(p.stdout.decode())
