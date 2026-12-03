"""sources-20261203.json 생성기 — 보존 파일의 해시만 계산한다(외부 호출 없음). python -I -X utf8 runs/make_sources.py"""
import hashlib
import json
import pathlib

HERE = pathlib.Path(__file__).resolve().parent
EV = HERE.parent.parent          # docs/evidence
OUT = HERE.parent / 'cause-r4' / 'sources-20261203.json'


def sha(p):
    return hashlib.sha256((EV / p).read_bytes()).hexdigest()


def listing(d, g):
    files = sorted((EV / d).glob(g))
    text = ''.join('%s %s\n' % (f.name, hashlib.sha256(f.read_bytes()).hexdigest()) for f in files)
    return {'dir': d, 'glob': g, 'count': len(files), 'listing_sha256': hashlib.sha256(text.encode()).hexdigest()}


HANDOVER = 'handover-user-execution-20261203/user-handover-read-042125705008Z.json'
reads = ['adopt-user-execution-20261203/read-232417411402Z.json', 'adopt-user-execution-20261203/read-233913785198Z.json',
         'execguard-final-20261203/runtime-final-005051159166Z.json', 'execguard-final-20261203/runtime-final-014802844596Z.json',
         'execguard-resume-20261203/read-040259618107Z.json', 'execguard-resume-20261203/read-040409052024Z.json', HANDOVER]
deploys = ['execguard-activate-20261203/status.json', 'execguard-resume-20261203/status.json', 'handover-legacy-r3-20261203/status.json']
src = {
    'day': '20261203',
    'base': '../..',
    'inputs': [
        {'label': 'DYNAMIC94 12-02 실행 승계(12-03 13:20 새 감시)', 'adapter': 'dynamic_points', 'target': 'DYNAMIC:94',
         'picks': ['current_status'], 'paths': [HANDOVER], 'sha256': [sha(HANDOVER)]},
        {'label': 'LIVE203 12-03', 'adapter': 'live_points', 'target': 'LIVE:203', 'picks': ['current_status'],
         'paths': [HANDOVER], 'sha256': [sha(HANDOVER)]},
    ],
    'timeline': {
        'target': 'DYNAMIC:94',
        'window': ['2026-12-03T00:00:00+09:00', '2026-12-04T00:00:00+09:00'],
        'renew_rule': {'ttl_seconds': 90, 'renew_min_spacing_seconds': 30,
                       'basis': 'b2da889c SupervisionLease.renew(만료 뒤 재부여는 renewCount 0, 기동마다 새 boot·임대 없음) + '
                                'monitor-r8a/lease_keeper.py RENEW_SECONDS=30·TTL_SECONDS=90(같은 감시기 PID 일 때만)'},
        'intent_max_lead_seconds': 120,
        'order_rows_retained_basis': 'b2da889c web-api main 에서 실자금 "order" 테이블 저장소 delete 호출 0건(git grep), 삭제 SQL 은 '
                                     'paper_trading 스키마만. DB 직접 수정은 이 근거 밖이다',
        'lease_log_hint': '해당 감시기 observer-output/lease.jsonl 의 at·ok·first_grant·code(구간 범위만), 또는 같은 구간 임대 GET 관측',
        'sources': ([dict(listing('review-claude-night-20261203/capture-230014992973Z', 'sample-*.json'), shape='night_sample', clock='server')]
                    + [{'path': p, 'sha256': sha(p), 'shape': 'read', 'clock': 'server'} for p in reads]
                    + [{'path': p, 'sha256': sha(p), 'shape': 'deploy_status', 'clock': 'server'} for p in deploys]),
    },
}
OUT.write_text(json.dumps(src, ensure_ascii=False, indent=1) + '\n', encoding='utf-8', newline='\n')
print(OUT, len(src['timeline']['sources']))
