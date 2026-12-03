"""r5 원천 목록 생성 — r4 의 sources-20261203.json 에 Codex 회수 원천을 더한다. 파일 해시는 지금 저장된 바이트로 계산한다.

python -I -X utf8 runs/make_sources_r5.py  (claude-cause-r5-20261203 폴더에서)
"""
import hashlib
import json
import pathlib

HERE = pathlib.Path(__file__).resolve().parent.parent
EVID = HERE.parent
R4 = HERE / 'cause-r5' / 'sources-20261203.json'      # r4 사본(바이트 동일, runs/r4-copy.sha256)
OUT = HERE / 'cause-r5' / 'sources-20261203-r5.json'


def sha(rel):
    return hashlib.sha256((EVID / rel).read_bytes()).hexdigest()


COUNTS = 'postlaunch-diagnosis-20261203/counts-and-lease.json'
DETAILS = 'postlaunch-diagnosis-20261203/details-read-051653413558Z.json'
SCANS = 'input-sl-review-20261203/input-sl-read-052204576113Z.json'

src = json.loads(R4.read_text(encoding='utf-8'))
tl = src['timeline']
for job in ('pair94-cont-20261202-r2', 'pair94-cont-20261203-r1'):
    tl['sources'].append({'path': COUNTS, 'sha256': sha(COUNTS), 'shape': 'lease_rows', 'job': job, 'clock': 'server',
                          'note': 'Codex 회수 선택 필드. 행 선택 조건 at >= 1796269680(12-03 12:48:00 KST) — read.py'})
tl['sources'].append({'path': SCANS, 'sha256': sha(SCANS), 'shape': 'scan_read', 'clock': 'server',
                      'note': '13:10:17 기동 이후 로그(13:10:18~14:21:34)의 #94 스캔 회차·입력 경보 마지막 기록, 14:22:05 DB 세션 상태'})
tl['lease_log_hint'] = '그 시각에 돌던 감시기 observer-output/lease.jsonl 의 at·ok·first_grant·code·remaining_seconds(감시기가 없던 시각이면 임대 GET 관측)'
tl['renew_rule']['basis'] += ('; r5 행 규칙: monitor-r8a cont_monitor(순차 루프, at=반복 시작 벽시계)·lease_keeper(POST 응답 '
                              'remainingMillis=TTL·boot 검증 뒤 ok 기록) + b2da889c SupervisionLease(운영 코드에 임대 비우기 없음)')
tl['alive_cut'] = True
tl['needed_per_range'] = True
tl['decisions'] = {
    'counts': {'path': COUNTS, 'sha256': sha(COUNTS)},
    'details': {'path': DETAILS, 'sha256': sha(DETAILS)},
    'sessions': ['DYNAMIC:94', 'LIVE:203'],
    'day_start': '2026-12-03T00:00:00+09:00',
    'split': {'at': '2026-12-03T13:20:14.359592+09:00', 'label': '사용자 최초 임대 뒤', 'session': 'DYNAMIC:94'},
    'signals': ['BUY', 'SELL', 'HOLD'],
    'retention_basis': ('b2da889c web-api main 에 public strategy_log DELETE 문 0(DbResetService 실거래 초기화 비활성, 종전 SQL 은 44ab73de 이력). '
                        'DB 직접 수정은 이 근거 밖'),
}
src['label'] = 'r5 — r4 원천 + Codex 회수 임대 행·스캔 로그·strategy_log/order 집계'
OUT.write_text(json.dumps(src, ensure_ascii=False, indent=1) + '\n', encoding='utf-8', newline='\n')
print(OUT.name, hashlib.sha256(OUT.read_bytes()).hexdigest())
