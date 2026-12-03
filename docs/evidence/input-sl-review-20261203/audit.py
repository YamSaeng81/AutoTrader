"""Derive a bounded current-input report; reuse pinned regression evidence, never run trading code."""
import hashlib,json,pathlib,subprocess,zipfile,xml.etree.ElementTree as ET
R=pathlib.Path(__file__).resolve().parent
v=json.loads((R/'input-sl-read-052204576113Z.json').read_bytes())
session=v['db']['session'];watch=json.loads(session['watchlist_json'])
scans=v['dyn94_scans'];last=scans[-1];evaluated=[s for s in scans if s['metrics'].get('HOLD',0)+s['metrics'].get('SELL',0)>0]
guards=list(v['guards'].values())
result={'at':v['at'],'window':v['log_window'],'watchlist_as_recorded':watch,'latest_scan':last,
 'scans_with_new_evaluations':evaluated,
 'open_guard_in_current_stored_watchlist':[g for g in guards if g['state']=='OPEN_AT_LAST_LOG' and g['key'].split(':')[0] in watch],
 'open_guard_outside_current_stored_watchlist':[g for g in guards if g['state']=='OPEN_AT_LAST_LOG' and g['key'].split(':')[0] not in watch],
 'protection_events':v['protection_events'],'open_positions':v['db']['open_positions'],'health':v['health'],
 'notes':['guard entries describe last logs, not per-tick assertions','unchanged candles skip duplicate evaluation, not necessarily missing market data','empty protection events with no positions do not prove exercised stop-loss control']}
base=R.parent/'execguard-final-20261203/run1'
manifest=json.loads((base/'test-results-manifest.json').read_bytes())
expected={x['path']:x['sha256'] for x in manifest}
classes=['SlWatchdogFreshnessTest','LiveTradingSlWatchdogRecoveryTest','DynamicTradingSlWatchdogRecoveryTest','DynamicSlWatchdogNoiseTest']
evidence=[]
with zipfile.ZipFile(base/'test-results.zip') as z:
 for cls in classes:
  name='web-api/TEST-com.cryptoautotrader.api.service.'+cls+'.xml'
  raw=z.read(name)
  assert hashlib.sha256(raw).hexdigest()==expected[name],name
  x=ET.fromstring(raw)
  evidence.append({'class':cls,'sha256':expected[name],**{k:x.attrib[k] for k in ['tests','failures','errors','skipped']},'cases':[c.get('name') for c in x.findall('testcase')]})
result['previously_accepted_b2_regression']=evidence
source_paths=['web-api/src/main/java/com/cryptoautotrader/api/service/LiveTradingService.java','web-api/src/main/java/com/cryptoautotrader/api/service/DynamicTradingService.java']
result['source_checks']=[]
for path in source_paths:
 raw=subprocess.check_output(['git','show','b2da889c:'+path]);s=raw.decode('utf-8')
 part=s.split('private void doOnRealtimePriceEvent(RealtimePriceEvent event)',1)[1]
 result['source_checks'].append({'path':path,'sha256':hashlib.sha256(raw).hexdigest(),
  'stale_rejection_before_check_record':part.index('markPriceBook.isStale')<part.index('recordSlCheck('),
  'invalid_price_rejection_before_check_record':part.index('MarkPriceBook.isPrice')<part.index('recordSlCheck('),
  'distinguishes_publish_from_completed_check':'ForceRefreshResult refresh = forceRefreshPrice' in s})
out=R/'audit-result.json';out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8',newline='\n')
print(json.dumps(result,ensure_ascii=False))
