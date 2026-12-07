"""Correct only local logger extraction; preserve the first collection unchanged."""
import collections,json,pathlib,runpy,hashlib
R=pathlib.Path(__file__).resolve().parent
m=runpy.run_path(str(R/'classify_errors.py'),run_name='detail_import');c=m['c']
remote=m['REMOTE']
old="logger=re.search(r' ERROR .*? ([A-Za-z0-9_.$]+) - ',line)\n name=logger.group(1).split('.')[-1] if logger else 'UNPARSED'"
new="names=('UpbitWebSocketClient','LiveTradingService','DynamicTradingService','UpbitNoticeSource','CryptoPanicSource','RssNewsSource','CoinGeckoTrendingSource','CandleFreshnessGuard','UpbitCandleCollector','MarketDataSyncService','UpbitOrderClient','WatchlistFilterService','TelegramNotificationService','ClaudeProvider')\n found=[n for n in names if n in line]\n name=found[0] if len(found)==1 else 'UNPARSED'"
assert remote.count(old)==1
remote=remote.replace(old,new).replace("'Connection reset' in line","'connection reset' in line.lower()")
if __name__=='__main__':
    if (R/'classification-details.json').exists():raise SystemExit('ALREADY_COLLECTED_NO_RETRY')
    first=json.loads((R/'classification.json').read_bytes())
    raw=c.call(remote,json.dumps({'patterns':m['patterns'],'classifier_source_sha256':hashlib.sha256(m['source'].read_bytes()).hexdigest()}).encode(),label='n03-details')
    (R/'classification-details.json').write_bytes(raw);v=json.loads(raw)
    if collections.Counter(x['line_sha256'] for x in v['rows'])!=collections.Counter(x['line_sha256'] for x in first['rows']):raise SystemExit('SNAPSHOT_CHANGED_UNCONFIRMED')
    groups=collections.Counter((x['logger'],x['fixed_detail']) for x in v['rows'] if x['installed_category']=='UNCLASSIFIED')
    print(json.dumps({'same_error_line_hashes':True,'error_lines':v['error_lines'],'counts':v['counts'],
                      'unclassified_groups':[{'logger':k[0],'detail':k[1],'count':n} for k,n in groups.items()]},ensure_ascii=False,indent=2))
