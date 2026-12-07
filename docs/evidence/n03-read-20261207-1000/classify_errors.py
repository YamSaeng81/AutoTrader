"""One bounded read of the exact report window; no checker execution or message send."""
import json,pathlib,re,runpy,hashlib
R=pathlib.Path(__file__).resolve().parent
m=runpy.run_path(str(R.parent/'monday-resume-20261207/read_runtime.py'),run_name='n03_classify_import')
c=m['control'];c.ROOT=R
source=R.parent/'n03-cryptopanic-class-20261130/daily_check.c669ccdc.sh'
text=source.read_text(encoding='utf-8')
patterns=dict(re.findall(r"^  (P_[A-Z0-9_]+)='([^'\n]+)'$",text,re.M))
assert set(patterns)=={'P_POOL','P_CANDLE','P_404','P_IO','P_NEWS','P_BLAST'}
REMOTE=r'''
import collections,datetime,hashlib,json,pathlib,re,subprocess,sys
sys.path.insert(0,str(pathlib.Path.home()/'work-batches/ui-adopt-rollout-20261202-r1'));import ui_worker as w
cfg=json.load(sys.stdin);before=w.info('autotrader-backend-1')
if w.run(['git','rev-parse','HEAD']).decode().strip()!='bf2514f5a6cf79196c5ad65de667baf5ebd27497':raise RuntimeError('SOURCE_PIN_CHANGED')
if before['image']!='sha256:f6ef5ba9e1c923eb35b0ff356b040d440566ab01fa70fd32d2e5f07601674194':raise RuntimeError('IMAGE_PIN_CHANGED')
p=subprocess.run(['docker','logs','--timestamps','--since','2026-12-06T13:00:00Z','--until','2026-12-07T01:00:00Z','autotrader-backend-1'],capture_output=True,timeout=35)
if p.returncode:raise RuntimeError('LOG_COLLECTION_FAILED')
raw=p.stdout+p.stderr
if len(raw)>64*1024*1024:raise RuntimeError('LOG_SIZE_UNCONFIRMED')
patterns={k:re.compile(v) for k,v in cfg['patterns'].items()};rows=[];counts=collections.Counter()
for b in raw.splitlines():
 line=b.decode('utf-8',errors='strict')
 if ' ERROR ' not in line:continue
 matches=[k for k,v in patterns.items() if v.search(line)];category='|'.join(matches) if matches else 'UNCLASSIFIED'
 counts[category]+=1
 logger=re.search(r' ERROR .*? ([A-Za-z0-9_.$]+) - ',line)
 name=logger.group(1).split('.')[-1] if logger else 'UNPARSED'
 kind='OTHER_REQUIRES_REVIEW'
 if '§9 REST ticker fallback 실패: request timed out' in line or ('REST ticker' in line and 'request timed out' in line):kind='REST_TICKER_FALLBACK_TIMEOUT'
 elif name=='UpbitWebSocketClient' and 'Connection reset' in line:kind='WS_CONNECTION_RESET'
 elif name in ('UpbitNoticeSource','CryptoPanicSource','RssNewsSource','CoinGeckoTrendingSource') and '수집 실패' in line:
  kind='NEWS_COLLECTION_CONNECTION_RESET' if 'Connection reset' in line else 'NEWS_COLLECTION_NULL' if line.endswith(': null') else 'NEWS_COLLECTION_OTHER'
 rows.append({'at':line.split(' ',1)[0],'logger':name,'installed_category':category,'fixed_detail':kind,'line_sha256':hashlib.sha256(b).hexdigest()})
if w.info('autotrader-backend-1')!=before:raise RuntimeError('RUNTIME_CHANGED')
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'window_utc':['2026-12-06T13:00:00Z','2026-12-07T01:00:00Z'],
 'source':cfg['classifier_source_sha256'],'backend':before,'log_bytes':len(raw),'log_sha256':hashlib.sha256(raw).hexdigest(),
 'error_lines':len(rows),'counts':dict(counts),'rows':rows,'raw_messages_exported':False,'report_red_unchanged':True}))
'''
if __name__=='__main__':
    if (R/'classification.json').exists():raise SystemExit('ALREADY_COLLECTED_NO_RETRY')
    raw=c.call(REMOTE,json.dumps({'patterns':patterns,'classifier_source_sha256':hashlib.sha256(source.read_bytes()).hexdigest()}).encode(),label='n03-errors')
    (R/'classification.json').write_bytes(raw)
    v=json.loads(raw);print(json.dumps(v,ensure_ascii=False,indent=2))
