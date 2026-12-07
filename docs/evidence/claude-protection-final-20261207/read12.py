"""read12 — claude-r7-followup-20261204/scan-read11/read11.py 의 새 사본(원본 불변). 바뀐 것은 파서 선택·핀뿐이다.
- 파서는 --product-sha(전체 40자)로만 고른다. 표에 없는 SHA·접두사·대문자는 거절한다(SSH 전).
- 파서 파일과 SSH 진입점(control.py)의 실제 바이트 해시가 고정값과 다르면 거절한다(SSH 전).
- 원격은 git HEAD 가 --product-sha 와 같을 때만 읽는다. 출력에 product_sha·scan_parser_sha256·entry 해시를 붙인다.
- 실행은 총괄(Codex) 몫이다. 이 사본은 로컬에서 대역으로만 시험했다. 운영 호출 0.
  python -I -B -X utf8 read12.py --product-sha <40자> [--check-only]
Read existing current-container logs and count-only session metadata; no outbound exchange calls."""
import argparse, hashlib, json, pathlib, re, sys
R = pathlib.Path(__file__).resolve().parent
E = R.parent
SCAN11_PATH = E / 'claude-r7-followup-20261204' / 'scan-read11' / 'scan11.py'
SCAN12_PATH = E / 'claude-eval-ledger-column-20261207' / 'scan12.py'
READ11_PATH = E / 'claude-r7-followup-20261204' / 'scan-read11' / 'read11.py'
CONTROL_PATH = E / 'ui-adopt-rollout-20261202' / 'control.py'
PINS = {'scan11/1': ('373fc882c8bcee504a5c8e34105b811eb9acec0d1380c41bc8db40e54b817e3e', SCAN11_PATH, 'scan11_collect'),
        'scan12/1': ('fe7549447c6d6ee31451b62c7f64f066a8086ce97f7080795e520a556d88b94a', SCAN12_PATH, 'scan12_collect')}
CONTROL_SHA256 = '69b6ee4ea48c09ddbb1e71e3eacbffc9e0c394ea6211981a7a712499c7f5850b'
READ11_SHA256 = '1701068fd832aead3cf014c5d9166ef39acf5a14b41c187caeccf987bb43a599'   # REMOTE 본문을 옮겨 온 원본
PRODUCTS = {'bf2514f5a6cf79196c5ad65de667baf5ebd27497': 'scan11/1',
            '709cfd4d4e0401deca62a7560057cf828eecdab3': 'scan12/1',
            '14c8d600b062aac5471a4932e2b7951a9dd33894': 'scan12/1',
            '5ba31072ed7602be573338ba9ba3691fb3ca55c7': 'scan12/1'}
SHA_RE = re.compile(r'[0-9a-f]{40}')


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def pinned(path, want, why):
    raw = path.read_bytes()
    if sha256(raw) != want:
        raise SystemExit(why)
    return raw


def select(product_sha):
    """→ (파서 판, 파서 원문, 수집 함수 이름). 정확한 전체 SHA 만."""
    if not isinstance(product_sha, str) or not SHA_RE.fullmatch(product_sha) or product_sha not in PRODUCTS:
        raise SystemExit('PRODUCT_SHA_UNTRUSTED')
    ver = PRODUCTS[product_sha]
    want, path, fn = PINS[ver]
    return ver, pinned(path, want, 'PARSER_SHA256_MISMATCH').decode('utf-8'), fn


# read11 의 REMOTE 와 같은 본문. 바뀐 곳: 스캔 줄 판정을 파서 이름과 무관한 원문 표지로, 수집 함수를 COLLECT 로.
REMOTE = r'''import collections,hashlib,json,pathlib,re,subprocess,sys
h=pathlib.Path.home()/'work-batches';sys.path.insert(0,str(h/'ui-adopt-rollout-20261202-r1'));import ui_worker as w
if w.run(['git','rev-parse','HEAD']).decode().strip()!=EXPECTED_HEAD:raise RuntimeError('SOURCE_CHANGED')
be=w.info('autotrader-backend-1')
p=subprocess.run(['docker','logs','--timestamps','--since',be['started'],'autotrader-backend-1'],capture_output=True,timeout=35)
if p.returncode:raise RuntimeError('LOG_READ_FAILED')
raw=p.stdout+b'\n'+p.stderr
if len(raw)>64*1024*1024:raise RuntimeError('LOG_LIMIT_EXCEEDED')
lines=sorted([x for x in raw.decode('utf-8','replace').splitlines() if x.strip()],key=lambda x:x.split()[0])
guard={};guard_events=[];scan_lines=[];protection=[];counts=collections.Counter()
for line in lines:
 at=line.split()[0]
 if 'CandleFreshnessGuard - ' in line:
  m=re.search(r'\[캔들 최신성\] (\S+) (판정 불가|판정 재개)',line)
  if m:
   problem='MISSING_SLOTS' if re.search(r'결측 \d+칸',line) else 'LATEST_CLOSED_MISSING' if '최신 완료 봉 없음' in line else 'OTHER'
   slots=re.search(r'결측 (\d+)칸\(허용 (\d+)\)',line)
   e={'at':at,'key':m[1],'state':'OPEN_AT_LAST_LOG' if m[2]=='판정 불가' else 'RECOVERED_AT_LAST_LOG','problem':problem}
   if slots:e.update(missing=int(slots[1]),allowed=int(slots[2]))
   guard_events.append(e);guard[m[1]]=e
 if 'DynamicTradingService - ' in line and '[Dynamic] SCANNING 완료:' in line:scan_lines.append(line)
 if 'LiveTradingService - ' in line and '[§9]' in line:
  kind=None
  for fragment,code in [('REST ticker fallback 활성화','FALLBACK_ENABLED'),('REST ticker fallback 비활성화','FALLBACK_DISABLED_WS_RESUMED'),('REST ticker fallback 실패','FALLBACK_FETCH_FAILED'),('SL 미점검 경고','LIVE_SL_STALE'),('REST 강제 시세 갱신 실패','LIVE_FORCE_REFRESH_FAILED')]:
   if fragment in line:kind=code;break
  if kind:protection.append({'at':at,'kind':kind});counts[kind]+=1
 if 'DynamicTradingService - ' in line and '[Dynamic][§9]' in line:
  m=re.search(r'sessionId=(\d+)',line)
  if m and m[1]=='94':
   e={'at':at,'kind':'DYNAMIC_SL_STALE','session_id':94,'rest_success':None,'subscribed':None}
   e['rest_success']=True if 'REST강제갱신=성공' in line else False if 'REST강제갱신=실패' in line else None
   e['subscribed']=True if 'WS구독=있음' in line else False if 'WS구독=없음' in line else None
   protection.append(e);counts[e['kind']]+=1
scan=COLLECT(scan_lines,94)
sql="""SELECT json_build_object('at',clock_timestamp(),'session',(SELECT json_build_object('id',id,'status',status,'mode',trading_mode,'scan_state',scan_state,'watchlist_json',watchlist_json,'watchlist_refreshed_at',watchlist_refreshed_at) FROM dynamic_session WHERE id=94),'open_positions',(SELECT count(*) FROM position WHERE status IN ('OPEN','CLOSING') AND ((session_kind='LIVE' AND session_id=203) OR (session_kind='DYNAMIC' AND session_id=94))));"""
print(json.dumps({'at':w.now(),'backend':be,'log_window':{'since':be['started'],'first':lines[0].split()[0] if lines else None,'last':lines[-1].split()[0] if lines else None,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'capture_scope':'current container only'},'guards':guard,'guard_events':guard_events,'dyn94_scans':scan['dyn94_scans'],'scan_collection':scan['scan_collection'],'protection_events':protection,'protection_counts':dict(counts),'db':json.loads(w.m.sql_query(sql)),'health':w.get('trading/health/exchange')}))
'''


def build(product_sha):
    ver, parser, fn = select(product_sha)
    code = parser + '\nEXPECTED_HEAD=%r\nCOLLECT=%s\n' % (product_sha, fn) + REMOTE
    compile(code, 'readonly-scan12', 'exec')
    return ver, parser, code


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--product-sha', required=True)
    ap.add_argument('--check-only', action='store_true', help='핀 검사·원격 코드 조립만 하고 SSH 를 부르지 않는다')
    a = ap.parse_args(argv)
    ver, parser, code = build(a.product_sha)
    pinned(READ11_PATH, READ11_SHA256, 'READ11_SHA256_MISMATCH')
    pinned(CONTROL_PATH, CONTROL_SHA256, 'CONTROL_SHA256_MISMATCH')
    meta = {'product_sha': a.product_sha, 'parser': ver, 'scan_parser_sha256': sha256(parser.encode('utf-8')),
            'control_sha256': CONTROL_SHA256, 'read12_sha256': sha256(pathlib.Path(__file__).read_bytes()),
            'remote_code_sha256': sha256(code.encode('utf-8'))}
    if a.check_only:
        print(json.dumps(dict(meta, ssh_called=False), ensure_ascii=False))
        return
    sys.path.insert(0, str(CONTROL_PATH.parent))
    import control
    control.ROOT = R
    raw = control.call("import json,sys;exec(compile(json.load(sys.stdin)['code'],'readonly-input-sl','exec'))",
                       json.dumps({'code': code}).encode(), label='scan-read12')
    v = json.loads(raw)
    v.update(meta)
    print(json.dumps(v, ensure_ascii=False))


if __name__ == '__main__':
    main(sys.argv[1:])
