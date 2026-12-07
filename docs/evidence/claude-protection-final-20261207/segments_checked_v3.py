"""r4(12-03, claude-postlaunch-20261203) — 실제 운용 구간 분리. 보존된 파일만 읽는다(네트워크·SSH·DB 호출 없음).

cause_summary.build 가 원천 목록에 'timeline' 이 있을 때만 부른다. 'timeline' 이 없는 12-01·12-02 원천의 결과는 r3 와 같다.

원칙
- 세션 started_epoch(세션 실행의 시작)와 감시 인수·임대 부여 시각은 다른 축이다. 같은 started_epoch 가 이어지면 승계이며 새 세션·새 주문으로 세지 않는다.
- 구간 경계: backend 컨테이너 기동(이미지·productBootId), source 전환 의도, 감시 보류 표지, 사용자 승인·인계 표지 소비, 임대 최초 부여,
  임대 입증 구간의 시작/끝, 마지막 관측점. Docker 자동 재시작 횟수는 계획 재생성을 세지 않으므로 경계 판단에 쓰지 않는다.
- 임대 유효는 '입증된 구간'만 유효 운용으로 센다. 관측점 사이를 이어 붙이는 규칙(제품·감시기 코드 근거):
    * 제품(SupervisionLease): 임대는 메모리에만 있다 → 기동이 바뀌면 임대 없음. 살아 있는 임대의 갱신만 renewCount+1, 만료 뒤 재부여는 0부터.
    * 감시기(lease_keeper): 한 감시기는 RENEW_SECONDS(30초) 이상 간격으로만 POST 한다.
    * 같은 boot 의 유효 관측 a1(t1, 남은 r1, 횟수 c1) → a2(t2, c2): t2 ≤ t1+r1 이면 겹친다. 아니면 그 사이 만료·재부여가 있었다면
      재부여 시각 ≥ t1+r1 이므로 c2 ≤ floor((t2-t1-r1)/30). 따라서 c2 가 그보다 크면 사이에 만료가 없었다 → [t1, t2+r2] 연속.
    * 이 규칙은 한 감시기만 갱신할 때만 쓴다: 두 관측의 주감시 PID 가 같을 때만 잇는다. 아니면 각 관측의 [t, t+r] 만 입증이다.
    * 시계 축: 서버 시계(server)로 기록된 관측만 쓴다. 다른 축·불명이면 입증에 쓰지 않는다.
- 관측점에서 임대가 없었다는 것은 그 시점만 말한다. 점 사이를 '무임대 연속'으로 확정하지 않는다(유효 입증 0초로만 센다).
- 부모 러너의 생존 여부로 주·보조 감시의 종료를 판단하지 않는다. 감시 생존은 주·보조 프로세스 관측만 쓴다.
- 세션 수명 주문 수는 이전 실행 주문을 포함한다. 같은 세션의 두 관측 사이 수명 주문 수 차이만 '그 사이 새 주문 행'으로 쓴다
  (주문 행을 지우지 않는다는 제품 전제 — 원천 목록에 근거를 적은 경우만). 끝점이 없으면 미확정이다.

r5(12-03, claude-cause-r5-20261203) — Codex 회수 원천 연결. r4 의 규칙·출력 칸은 그대로 두고 다음만 더한다.
- lease_rows: 감시기 lease.jsonl 의 선택 필드(at·ok·first_grant·code·remaining_seconds). 입증 규칙(monitor-r8a·b2da889c 코드 근거):
    * at 은 그 반복 시작의 벽시계(time.time)이며 GET·POST 보다 먼저 잰다 → 서버 처리 시각 p_i ≥ at_i.
    * 감시 반복은 한 프로세스의 순차 루프다 → 다음 행의 반복은 이번 POST 응답 뒤 시작한다 → p_i ≤ at_{i+1}.
    * 성공 응답은 remainingMillis=TTL·같은 productBootId 를 검증한 뒤에만 ok 로 쓴다. 서버는 [p_i, p_i+TTL] 동안 임대를 둔다
      (운영 코드에 임대를 비우는 경로 없음 — configure() 는 시험용). 따라서 ok 행 i 다음에 행 i+1 이 있으면 [at_{i+1}, at_i+TTL] 이 입증된다.
    * 이 구간들이 겹치면(at_{i+2} ≤ at_i+TTL) 잇는다. 다음 기동 시각에서 자른다. 마지막 행은 p 의 상한이 없어 단독으로 입증하지 않는다.
    * 한 작업의 행 간격이 renew_min_spacing 보다 짧으면(기록자 둘 이상 의심) 그 작업 행 전체를 입증에 쓰지 않는다.
    * 행에는 PID·boot 가 없다. boot 는 시각이 속한 기동으로 붙이며, ok 행이 이어졌다는 것은 수용된 productBootId 가 그대로였다는 뜻이다.
- hold: 감시 hold.json 의 at·reason → PREVIOUS_MONITOR_HOLD 사건(구간 경계).
- scan_read: 현 기동 로그에서 회수한 #94 스캔 회차(지표 합)와 입력 경보 마지막 기록. 로그 창 밖 구간은 '미수집'이다.
  '캔들부족'은 이력 부족과 최신성·결측 차단이 섞인 기존 지표 그대로 둔다(원인 미분리). '캔들미갱신'은 같은 H1 봉 중복 평가 건너뜀이다.
- decisions: strategy_log·order 집계(서버 읽기 결과). 당일 범위와 사용자 최초 임대 뒤 범위를 분리하고, 차감 값은 조건이 맞을 때만 낸다.

r6(12-03, claude-cause-r6-20261203) — 필수 구역 결측 처리(review-cause-r5 반례3). r5 의 다른 규칙·칸은 그대로.
- counts.decisions/new_orders, details.blocks/after_user_grant: 정상 빈 배열만 0. 누락·null·배열 아님·행 필드 누락/형식 오류
  (종류·ID·건수·시각)·first_at>last_at·중복 집계키는 그 구역을 '미수집(사유)'로 둔다.
- 미수집 구역이 들어가는 차감(인수 전)·행 수 대조·로그 대 DB·단계 판정은 미확정/미수집. 다른 정상 구역은 부분 결과로 낸다.
- counts.snapshot_at·details.at(범위 끝 시각)이 없거나 해석 불가면 RuntimeError(REQUIRED_TIME_INVALID).
- 정상 원천에서는 출력 칸을 더하지 않는다(r5 출력과 바이트 동일). 결측이 있을 때만 required_sections_uncollected 를 더한다.

r7(12-04, claude-cause-r7-20261204) — 스캔 지표 결측(review-transition-r9 CLAUDE_NEXT §1). r6 의 다른 규칙·칸은 그대로.
- r6 까지 scan_read 지표는 `metrics.get(k) or 0` 으로 더했다 → 지표 누락·null 이 0 으로, 시각 불명·비객체 행은 조용히 빠졌고,
  같은 시각 행은 두 번 셌다. 이제 정상 정수 0 만 0 이다.
- 회차 지표 필수 칸 SCAN_METRICS 5개: 제품 로그 줄(DynamicTradingService '스캔 완료')에 항상 찍히고 read.py 정규식이 잡는 칸.
  회차에 칸이 없거나(MISSING) null·정수 아님·bool·음수(INVALID)면 그 회차의 그 칸만 결측이다.
- 행 비객체·시각 불명 행은 어느 구간에 속하는지 모른다 → 그 원천의 로그 창과 겹치는 구간의 회차 수·모든 지표 합·평가 회차 수가 미확정.
- metrics 누락·null·객체 아님 → 회차는 있으나 모든 지표 결측. 같은 시각 행(원천 간 포함) → 그 회차들의 모든 지표 미확정, 회차 수도 미확정.
- dyn94_scans 누락·null·배열 아님 → 그 원천의 로그 창 구간 스캔은 '미수집(사유)'(r6 는 회차 0 으로 그렸다). 빈 배열만 회차 0.
- 결측 칸은 '미확정(부분합 N, ...)' 으로 쓴다. 다른 정상 칸의 부분합은 그대로 정수.
- 평가 회차 판정: 정상 평가 칸(HOLD·SELL·EMA200차단) 중 하나라도 양수면 평가 회차, 셋 다 정상 0 이면 평가 없음, 그 밖은 판정 불가.
- 인수 뒤 로그 대 DB: 범위 안 회차의 HOLD·SELL 결측, 같은 시각 중복, 시각 불명 행, 로그 창이 범위를 다 덮지 않음, 구역 결측이면
  그 쪽 합은 미확정이고 '일치/불일치'를 판정하지 않는다.
- 결함이 없으면 출력 칸·값은 r6 와 바이트 동일하다. 결함이 있을 때만 scan_defects 칸을 더한다.

r8(12-04, claude-r7-followup-20261204) — 로그 창 합집합(review-cause-r7 반례1). r7 의 다른 규칙·칸은 그대로.
- r7 까지 로그 창 포함 여부는 창들의 min(first)~max(last) 만 봤다 → 두 창 사이 공백이 있어도 '전체 덮음'·'일치'였다.
- 이제 유효 창(first·last 해석 가능, first ≤ last, dyn94_scans 구역 정상)만 정렬해 겹침·경계 접촉(앞 창 last = 뒤 창 first)을
  잇는 실제 합집합으로 요청 구간 [a, b] 의 연속 포함을 확인한다. 1초라도 떨어지면 공백이다.
- 시각 결함 창은 합집합에서 빼고 사유를 구분해 적는다: FIRST/LAST_MISSING(키 없음)·_NULL·_INVALID(해석 불가·시간대 없음),
  LOG_WINDOW_NOT_OBJECT, REVERSED(first > last). 다른 유효 창이 구간을 다 덮으면 판정은 하되 결함은 scan_defects 에 남긴다.
- 인수 뒤 로그 대 DB: 창 사이 공백('로그 창 사이 공백 시각~시각')·가장자리 미포함('로그 창이 범위 일부만 덮음')이면
  HOLD·SELL 은 부분합만 쓰고 일치/불일치를 판정하지 않는다.
- 구간 스캔 표: 덮은 초는 합집합 길이, 구간이 공백 안에만 있으면 '미수집', 창 사이 공백은 log_gaps_kst 로 적는다.
  개요: 창이 여럿으로 끊기면 log_window_gaps_kst, 제외한 창은 scan_defects. 연속 창이면 출력은 r7 과 바이트 동일.

r9(12-04, claude-ops-next-20261204) — 11칸 실제 원천(scan-read11) 연결. r8 의 다른 규칙·칸은 그대로.
- 새 원천 모양 scan_read11: read11(scan11/1 파서)의 결과. 기동·DB·health·입력 경보는 scan_read 와 같게 읽고, 회차는 11칸으로 검증한다.
    * 수집 머리 scan_collection: parser 'scan11/1'·session_id 94·fields 가 원문 11칸 순서와 같아야 하고, 원천 목록에 적은
      scan_parser_sha256 과 같아야 한다. 건수(lines_matched = COMPLETE+PARTIAL_LINE+DEFECT+다른 세션+UNPARSED, 행 수·행 상태 집계)가
      어긋나면 그 원천의 스캔은 '미수집(사유)'다. 다른 세션 줄은 회차가 아니다(건수만 남긴다).
    * UNPARSED(세션 번호 미확정 잘린 줄)가 있으면 시각 불명 행처럼 그 로그 창과 겹치는 구간의 회차 수·모든 지표가 미확정이다.
    * 행: 파서의 metric_defects(TRUNCATED·MISSING·NULL·INVALID·DUPLICATE)를 그대로 결측 사유로 쓴다. 11칸 중 metrics 에도 결함에도
      없는 칸은 MISSING. 값과 결함이 함께 있거나, 줄 상태가 결함과 맞지 않거나(COMPLETE 인데 결함·그 밖은 결함 없음), 모르는 줄 상태·칸이면
      그 행 전체 결측이다. 11칸 합이 감시 수를 넘으면 행 전체 결측(COUNTS_EXCEED_WATCHED).
- 단위: 11칸 값은 코인별 사건 수다. 원문(bf2514f5a DynamicTradingService processScanningTick)에서 감시 코인 하나는 캔들부족·캔들미갱신
  (건너뜀) 또는 평가 → HOLD·SELL·BUY 중 하나이고, BUY 는 7개 관문 칸 중 많아야 하나에 더해지거나 칸 없이 후보가 된다.
  '진입 조건 없음' 줄은 후보가 없을 때만 찍힌다(진입 한도 제외로 후보가 비면 그 BUY 는 어느 칸에도 없다).
    * 그래서 회차 수는 '진입 조건 없음 로그 회차'일 뿐이다. 전체 스캔 회차·BUY 신호 수·전략 평가 분모는 이 원천만으로 미확정이다
      (BUY=0 으로 쓰지 않는다). 감시 수 − 11칸 합(완전 행만)은 칸 없는 BUY(진입 한도 제외로 보이는 것)로 따로 적는다.
    * 평가 회차 판정(11칸 행): HOLD·SELL·7개 BUY 관문 칸 중 정상 양수가 있거나 감시 수 − 11칸 합 > 0 이면 평가, 모두 정상 0 이고
      감시 수 = 캔들부족 + 캔들미갱신 이면 평가 없음, 그 밖은 판정 불가. 5칸 행은 r7 규칙 그대로.
- 5칸 원천과 섞일 때: 한 구간에 11칸 행이 있으면 추가 6칸 합은 5칸 행 수만큼 '미수집(5칸 원천 N회차, 11칸 부분합 M)'이다.
  5칸 원천의 6칸을 0 으로 채우지 않는다. 11칸 행이 없는 구간·개요의 출력은 r8 과 바이트 동일.
- 범위 구분(scan.ranges, 11칸 원천이 있을 때만): 컨테이너마다 [기동, 마지막 읽기] 와 실제 로그 창을 나눠, 창 안은 그대로의 합,
  기동~첫 줄·마지막 줄~읽기는 '미수집'이다. 하루 창 전체는 로그 창이 다 덮지 않으면 회차·합을 '미확정(부분합 …, 미수집 …)'으로 쓴다.

v3(12-07, claude-scan12-integration-20261207) — 12칸(평가원장차단) 원천 연결. codex v2 의 다른 규칙·칸은 그대로(새 사본).
- 새 원천 모양 scan_read12: read12 결과. 원천의 product_sha(전체 40자 소문자 16진)를 PRODUCT_CONTRACTS 에서 정확히 찾아
  파서 판·칸 목록·파서 해시를 정한다. 줄 모양·접두사로 11/12칸을 추측하지 않는다. 모르는 SHA·원천 목록 핀 불일치·
  계약과 다른 파서 해시는 그 원천의 스캔 전체가 '미수집(사유)'다.
- 12칸 행은 r9 11칸 행과 같은 엄격 검증(scan_rows11 을 칸 목록 인자로)을 쓴다. scan12.classify 는 검증기로 쓰지 않는다.
- 평가원장차단은 건너뜀 칸이다(전략 평가 안 함). HOLD·BUY 관문·DB 오류 건수로 세지 않는다. 칸 없는 코인 사건 = 감시 − 12칸 합.
- 11/12칸 혼합 구간: 평가원장차단 합은 '미수집(11칸 이하 원천 N회차, 12칸 부분합 M)'. 11칸 회차를 0 으로 채우지 않는다.
- 12칸 원천이 없으면 출력은 v2 와 바이트 동일.
"""
import hashlib
import json
import math
import pathlib
from datetime import datetime, timedelta, timezone

UNCOLLECTED = '미수집'
UNCONFIRMED = '미확정'
NOT_APPLICABLE = '해당 없음'
KST = timezone(timedelta(hours=9))
SERVER = 'server'
NO_LEASE_ALERT = 'DYN94_RUNNING_WITHOUT_VALID_LEASE'


def ts(v):
    """ISO(Z·오프셋, 나노초 허용) 또는 epoch 숫자/문자열 → epoch 초(float). 해석할 수 없으면 None(추정 없음)."""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip()
    try:
        return float(s)
    except ValueError:
        pass
    if s.endswith('Z'):
        s = s[:-1] + '+00:00'
    head, sep, tail = s.partition('.')
    if sep:
        n = 0
        while n < len(tail) and tail[n].isdigit():
            n += 1
        digits, rest = tail[:n], tail[n:]   # 소수부의 앞쪽 숫자만(오프셋의 숫자를 섞지 않는다)
        s = head + '.' + digits[:6].ljust(6, '0') + rest
    try:
        d = datetime.fromisoformat(s)
    except ValueError:
        return None
    if d.tzinfo is None:
        return None   # 시간대 없는 시각은 축을 모르므로 쓰지 않는다
    return d.timestamp()


def kst(t):
    return datetime.fromtimestamp(t, KST).strftime('%m-%d %H:%M:%S') if isinstance(t, (int, float)) else t


# ── 원천 모양별 관측점·사건 ──────────────────────────────────────────

def _point(src, at, clock=SERVER):
    return {'at': ts(at), 'src': src, 'clock': clock, 'started': None, 'image': None, 'boot': None, 'source': None,
            'lease': None, 'dyn94': None, 'live203': None, 'monitor': None, 'input_guard': None}


def _db(d, p):
    if not isinstance(d, dict):
        return
    x = d.get('dyn94')
    if isinstance(x, dict):   # 배포 status 의 before.json 모양: {'status', 'started_epoch', ...}
        ids = x.get('order_ids')
        p['dyn94'] = {'status': x.get('status'), 'started_epoch': x.get('started_epoch'),
                      'orders': x.get('orders', len(ids) if isinstance(ids, list) else None)}
    elif 'dyn94' in d:
        p['dyn94'] = {'status': x, 'started_epoch': d.get('started_epoch'), 'orders': d.get('dyn_orders', d.get('dyn94_orders'))}
    y = d.get('live203')
    if isinstance(y, dict):
        p['live203'] = {'status': y.get('status'), 'orders': y.get('orders')}
    elif 'live203' in d:
        p['live203'] = {'status': y, 'orders': d.get('live_orders', d.get('live203_orders'))}


def _backend(b, p):
    if isinstance(b, dict):
        p['started'] = ts(b.get('started'))
        p['image'] = b.get('image')


def _lease(lease, p, target):
    if not isinstance(lease, dict):
        return
    p['boot'] = lease.get('productBootId') or p['boot']
    t = [x for x in lease.get('targets') or [] if x.get('target') == target]
    if t and isinstance(t[0].get('valid'), bool):
        rm = t[0].get('remainingMillis')
        p['lease'] = {'valid': t[0]['valid'], 'remaining_s': rm / 1000.0 if t[0]['valid'] and isinstance(rm, (int, float)) else None,
                      'renew_count': t[0].get('renewCount') if isinstance(t[0].get('renewCount'), int) else None,
                      'holder': t[0].get('leaseHolder')}


def from_night_sample(doc, src, target):
    """야간 유한 관측 표본(observe.py): 임대 상세는 없고 경보만 있다. 경보 정의: dyn94 RUNNING 이고 대상 valid=true 가 없을 때."""
    p = _point(src, doc.get('at'))
    _backend(doc.get('backend'), p)
    _db(doc.get('db'), p)
    alerts = doc.get('alerts')
    if isinstance(alerts, list) and (p['dyn94'] or {}).get('status') == 'RUNNING':
        # RUNNING 인데 경보가 없으면 valid=true 가 있었다는 뜻이지만 남은 시간·횟수가 없어 그 시점만 말한다.
        p['lease'] = {'valid': NO_LEASE_ALERT not in alerts, 'remaining_s': None, 'renew_count': None, 'holder': None}
    ig = doc.get('input_guard')
    if isinstance(ig, dict):
        p['input_guard'] = {'key': '%s:%s' % (ig.get('market'), ig.get('timeframe')), 'status': ig.get('status')}
    return [p], []


def from_read(doc, src, target):
    """감시·배포 읽기(adopt/runtime-final/execguard/user-handover read). db 또는 state 를 쓴다."""
    p = _point(src, doc.get('at'))
    _backend(doc.get('backend'), p)
    _db(doc.get('db') if 'db' in doc else doc.get('state'), p)
    _lease(doc.get('lease'), p, target)
    p['source'] = doc.get('source')
    events = []
    ph = doc.get('phase') if isinstance(doc.get('phase'), dict) else None
    if ph is not None:
        procs = doc.get('processes') or {}
        def alive(*names):
            for n in names:
                x = procs.get(n)
                if isinstance(x, dict):
                    v = x.get('alive_matching', x.get('matches_job') if x.get('exists') else False)
                    return v if isinstance(v, bool) else None
            return None
        p['monitor'] = {'primary_pid': ph.get('observer_pid'), 'watchdog_pid': ph.get('watchdog_pid'), 'phase': ph.get('phase'),
                        'primary_alive': alive('primary', 'observer'), 'watchdog_alive': alive('watchdog'),
                        'runner_alive': alive('runner'), 'manifest': doc.get('manifest_sha256'),
                        'hold': doc.get('hold'), 'final': doc.get('runner_final') or doc.get('observer_final')}
    g = doc.get('lease_granted')
    if isinstance(g, dict) and g.get('first_grant') is True and ts(g.get('at')) is not None:
        events.append({'at': ts(g['at']), 'kind': 'LEASE_FIRST_GRANT', 'boot': g.get('product_boot_id'),
                       'ttl': g.get('ttl_seconds'), 'monitor_pid': (ph or {}).get('observer_pid'), 'src': src})
    if doc.get('approval_at'):
        events.append({'at': ts(doc['approval_at']), 'kind': 'USER_APPROVAL', 'src': src})
    hc = doc.get('handover_consumed')
    if isinstance(hc, dict):
        events.append({'at': ts(hc.get('at')), 'kind': 'HANDOVER_MARKERS_CONSUMED', 'src': src})
        for name in sorted(((hc.get('spec') or {}).get('block_dir_expected') or {})):
            if name.startswith('BLOCKED-'):   # 이전 감시의 보류 표지. 이름 끝의 UTC 시각만 쓴다(사유는 이 원천에 없다)
                stamp = name.rsplit('-', 1)[-1].replace('.json', '')
                try:
                    at = datetime.strptime(stamp, '%Y%m%dT%H%M%S%fZ').replace(tzinfo=timezone.utc).timestamp()
                except ValueError:
                    at = None
                if at is not None:
                    events.append({'at': at, 'kind': 'PREVIOUS_MONITOR_BLOCK_MARKER', 'name': name,
                                   'reason': UNCOLLECTED + '(표지 이름만 있음)', 'src': src})
    run_lock = doc.get('run_lock')
    if isinstance(run_lock, dict) and ts(run_lock.get('at')) is not None:
        events.append({'at': ts(run_lock['at']), 'kind': 'MONITOR_RUN_LOCK', 'mode': run_lock.get('mode'),
                       'started_epoch': run_lock.get('started_epoch'), 'src': src})
    return [p], events


def from_deploy_status(doc, src, target):
    """배포 작업 status.json: 단계 파일마다 시각이 있다. 컨테이너 상태는 관측점, 의도·오류는 사건."""
    points, events = [], []
    for step, v in doc.items():
        if not isinstance(v, dict) or ts(v.get('at')) is None:
            continue
        at = ts(v.get('at'))
        if 'containers' in v or 'backend' in v:
            p = _point(src + '#' + step, v['at'])
            _backend((v.get('containers') or {}).get('backend') or v.get('backend'), p)
            _db(v.get('db') if 'db' in v else v.get('state'), p)
            _lease(v.get('lease'), p, target)
            p['source'] = v.get('source')
            points.append(p)
        if step == 'activation-intent.json' and v.get('source'):
            events.append({'at': at, 'kind': 'SOURCE_SWITCH_INTENT', 'source': v['source'], 'image': v.get('image'), 'src': src})
        if step == 'restart-intent.json':
            events.append({'at': at, 'kind': 'PLANNED_RESTART_INTENT', 'image': v.get('image'), 'reason': v.get('reason'), 'src': src})
        if step == 'error.json':
            events.append({'at': at, 'kind': 'MAINTENANCE_STOPPED', 'reason': v.get('reason'), 'src': src})
    return points, events


def from_lease_rows(doc, src, target, item):
    """r5: counts-and-lease.json 의 lease_records[job].rows 와 hold[job]. 행마다 관측점(ok 면 valid, 입증은 row_intervals 가 한다)."""
    job = item['job']
    rec = (doc.get('lease_records') or {}).get(job)
    if not isinstance(rec, dict) or not isinstance(rec.get('rows'), list):
        raise RuntimeError('LEASE_ROWS_MISSING:' + job)
    points, events = [], []
    for i, r in enumerate(rec['rows']):
        p = _point('%s#%s[%d]' % (src, job, i), r.get('at'))
        if r.get('ok') is True:
            p['lease'] = {'valid': True, 'remaining_s': None, 'renew_count': None, 'holder': None, 'row': True}
        p['lease_row'] = {'job': job, 'ok': r.get('ok'), 'first_grant': r.get('first_grant'), 'code': r.get('code'),
                          'remaining_seconds': r.get('remaining_seconds')}
        points.append(p)
    h = (doc.get('hold') or {}).get(job)
    if isinstance(h, dict) and ts(h.get('at')) is not None:
        events.append({'at': ts(h['at']), 'kind': 'PREVIOUS_MONITOR_HOLD', 'job': job, 'reason': h.get('reason'), 'src': src})
    return points, events


def from_scan_read(doc, src, target, item):
    """r5: 입력·손절 읽기(input-sl-read). 기동 확인 관측점 1개 + 스캔 회차·입력 경보 사건. 로그 창은 item 이 아니라 원천의 log_window."""
    p = _point(src, doc.get('at'))
    _backend(doc.get('backend'), p)
    if (doc.get('backend') or {}).get('running') is True and (doc.get('health') or {}).get('status') == 'UP':
        p['alive'] = True   # 제품 health 응답 + 컨테이너 실행 중(기동 시각은 started 로 붙인다)
    sess = ((doc.get('db') or {}).get('session') or {})
    if sess.get('id') == 94:
        p['dyn94'] = {'status': sess.get('status'), 'started_epoch': None, 'orders': None}
    wl = sess.get('watchlist_json')
    try:
        watch = set(json.loads(wl)) if isinstance(wl, str) else set()
    except ValueError:
        watch = set()
    lw = doc.get('log_window') or {}
    td = 'LOG_WINDOW_NOT_OBJECT' if not isinstance(lw, dict) else None   # r8
    if td:
        lw = {}
    win = {'at': ts(lw.get('first')), 'kind': 'SCAN_LOG_WINDOW', 'first': ts(lw.get('first')), 'last': ts(lw.get('last')),
           'scope': lw.get('capture_scope'), 'src': src}
    td = td or ','.join(x for x in (_raw_time_defect(lw, 'first'), _raw_time_defect(lw, 'last')) if x)
    if td:
        win['time_defect'] = td
    events = [win]
    scans, section, unplaced = scan_rows(doc, src)   # r7
    if section:
        win['scan_section'] = section
    if unplaced:
        win['unplaced'] = unplaced
    events += scans
    for g in doc.get('guard_events') or []:
        if ts(g.get('at')) is not None:
            market = str(g.get('key', '')).split(':')[0]
            events.append({'at': ts(g['at']), 'kind': 'INPUT_GUARD_LAST_LOG', 'key': g.get('key'), 'state': g.get('state'),
                           'problem': g.get('problem'), 'missing': g.get('missing'), 'allowed': g.get('allowed'),
                           'in_watchlist_at_read': (market in watch) if watch else UNCOLLECTED, 'src': src})
    return [p], events


def from_scan_read11(doc, src, target, item):
    """r9: read11 결과. 관측점·입력 경보는 scan_read 와 같고, 회차만 11칸 검증으로 바꾼다. 로그 창에 기동·읽기 시각을 붙인다."""
    points, events = from_scan_read(dict(doc, dyn94_scans=[]), src, target, item)
    win = events[0]
    events = [win] + [e for e in events[1:] if e['kind'] != 'SCAN']
    win.pop('scan_section', None)
    win.pop('unplaced', None)
    win['parser'] = SCAN11_PARSER
    win['container_started'] = ts((doc.get('backend') or {}).get('started')) if isinstance(doc.get('backend'), dict) else None
    win['read_at'] = ts(doc.get('at'))
    section, unparsed, counts = collection_defect(doc, item)
    if counts is not None:
        win['collection_counts'] = counts
    scans = []
    if section is None:
        scans, section, unplaced = scan_rows11(doc, src)
        unparsed = unparsed + unplaced
    if section:
        win['scan_section'] = section
    if unparsed:
        win['unplaced'] = unparsed
    return points, events + scans


# ── v3: 12칸 원천(scan-read12) ───────────────────────────────────────
def product_contract(doc, item):
    """→ (계약 또는 None, 사유). 전체 SHA 정확 일치만 신뢰한다. 원천 목록(item)의 product_sha 핀과 파서 해시 핀도 계약과 같아야 한다."""
    sha = doc.get('product_sha')
    if not isinstance(sha, str) or not PRODUCT_SHA_RE.fullmatch(sha):
        return None, 'PRODUCT_SHA_INVALID:%s' % (sha if isinstance(sha, str) else type(sha).__name__)
    k = PRODUCT_CONTRACTS.get(sha)
    if k is None:
        return None, 'PRODUCT_SHA_UNTRUSTED:' + sha
    if item.get('product_sha') != sha:
        return None, 'PRODUCT_SHA_PIN_MISMATCH'
    if item.get('scan_parser_sha256') != k['parser_sha256']:
        return None, 'PARSER_SHA256_NOT_CONTRACT'
    return k, None


def from_scan_read12(doc, src, target, item):
    """v3: read12 결과. 관측점·입력 경보는 scan_read 와 같다. 회차는 제품 SHA 계약의 칸 목록으로 r9 와 같은 엄격 검증을 한다."""
    points, events = from_scan_read(dict(doc, dyn94_scans=[]), src, target, item)
    win = events[0]
    events = [win] + [e for e in events[1:] if e['kind'] != 'SCAN']
    win.pop('scan_section', None)
    win.pop('unplaced', None)
    win['container_started'] = ts((doc.get('backend') or {}).get('started')) if isinstance(doc.get('backend'), dict) else None
    win['read_at'] = ts(doc.get('at'))
    k, why = product_contract(doc, item)
    if k is None:
        win['parser'] = 'UNTRUSTED'
        win['scan_section'] = why
        return points, events
    win['parser'] = k['parser']
    win['fields'] = k['fields']
    win['product_sha'] = doc['product_sha']
    section, unparsed, counts = collection_defect(doc, item, k)
    if counts is not None:
        win['collection_counts'] = counts
    scans = []
    if section is None:
        scans, section, unplaced = scan_rows11(doc, src, k['fields'])
        unparsed = unparsed + unplaced
    if section:
        win['scan_section'] = section
    if unparsed:
        win['unplaced'] = unparsed
    return points, events + scans


# ── r7: 스캔 회차 지표 검증 ───────────────────────────────────────────
SCAN_METRICS = ('HOLD', 'SELL', 'EMA200차단', '캔들부족', '캔들미갱신')
EVAL_METRICS = ('HOLD', 'SELL', 'EMA200차단')
ALL = '*'


def count_ok(v):
    return isinstance(v, int) and not isinstance(v, bool) and v >= 0


def scan_rows(doc, src):
    """→ (SCAN 사건, 구역 사유 또는 None, 시각 불명 행 사유 목록). 정상 값만 metrics 에 남기고 결함은 bad 에 적는다."""
    if 'dyn94_scans' not in doc:
        return [], 'MISSING', []
    rows = doc['dyn94_scans']
    if rows is None:
        return [], 'NULL', []
    if not isinstance(rows, list):
        return [], 'NOT_LIST:' + type(rows).__name__, []
    events, unplaced = [], []
    for i, s in enumerate(rows):
        if not isinstance(s, dict):
            unplaced.append('ROW_NOT_OBJECT:%d' % i)
            continue
        at = s.get('at')
        t = ts(at) if isinstance(at, str) else None
        if t is None:
            unplaced.append('AT_INVALID:%d' % i)
            continue
        e = {'at': t, 'kind': 'SCAN', 'watched': s.get('watched'), 'src': src, 'row': i}
        m, bad = s.get('metrics'), {}
        if not isinstance(m, dict):
            e['metrics'] = {}
            bad[ALL] = 'METRICS_MISSING' if 'metrics' not in s else 'METRICS_NULL' if m is None else 'METRICS_NOT_OBJECT'
        else:
            e['metrics'] = {k: v for k, v in m.items() if count_ok(v)}
            for k in SCAN_METRICS:
                if k not in m:
                    bad[k] = 'MISSING'
            for k, v in m.items():
                if not count_ok(v):
                    bad[k] = 'NULL' if v is None else 'INVALID'
        if bad:
            e['bad'] = bad
        if not count_ok(s.get('watched')):
            e['watched_invalid'] = True
        events.append(e)
    return events, None, unplaced


# ── r9: 11칸 원천(scan-read11) ───────────────────────────────────────
SCAN11_FIELDS = ('HOLD', 'SELL', 'EMA200차단', 'RANGE차단', '블랙스완차단', 'BTC급락차단', '손실쿨다운차단', '동일코인차단',
                 'WF미검증차단', '캔들부족', '캔들미갱신')
SCAN11_PARSER = 'scan11/1'
BUY_GATES = ('EMA200차단', 'RANGE차단', '블랙스완차단', 'BTC급락차단', '손실쿨다운차단', '동일코인차단', 'WF미검증차단')
EVAL11 = ('HOLD', 'SELL') + BUY_GATES
SKIPS = ('캔들부족', '캔들미갱신')
LEGACY_ONLY_MISSING = tuple(k for k in SCAN11_FIELDS if k not in SCAN_METRICS)   # 5칸 원천에서 미수집인 6칸
DEFECT_REASONS = {'TRUNCATED', 'MISSING', 'NULL', 'INVALID', 'DUPLICATE'}
LINE_STATUSES = {'COMPLETE', 'PARTIAL_LINE', 'DEFECT'}
COUNT_KEYS = ('lines_matched', 'COMPLETE', 'PARTIAL_LINE', 'DEFECT', 'other_session_lines', 'unparsed_scan_lines')
# v3: 신뢰 계약. 로그 원문(DynamicTradingService '진입 조건 없음' 줄)을 git show 로 대조한 전체 SHA 만 넣는다.
LEDGER = '평가원장차단'
SCAN12_FIELDS = SCAN11_FIELDS + (LEDGER,)
SCAN11_PARSER_SHA256 = '373fc882c8bcee504a5c8e34105b811eb9acec0d1380c41bc8db40e54b817e3e'   # scan-read11/scan11.py
SCAN12_PARSER_SHA256 = 'fe7549447c6d6ee31451b62c7f64f066a8086ce97f7080795e520a556d88b94a'   # claude-eval-ledger-column/scan12.py
_K11 = {'parser': SCAN11_PARSER, 'fields': SCAN11_FIELDS, 'parser_sha256': SCAN11_PARSER_SHA256}
_K12 = {'parser': 'scan12/1', 'fields': SCAN12_FIELDS, 'parser_sha256': SCAN12_PARSER_SHA256}
PRODUCT_CONTRACTS = {'bf2514f5a6cf79196c5ad65de667baf5ebd27497': _K11,   # 1366~1370행 11칸
                     '709cfd4d4e0401deca62a7560057cf828eecdab3': _K12,   # 1371~1375행 12칸
                     '14c8d600b062aac5471a4932e2b7951a9dd33894': _K12,   # 1371~1375행 12칸(709 와 같은 줄)
                     '5ba31072ed7602be573338ba9ba3691fb3ca55c7': _K12}   # 1371~1375행 12칸(14c 와 1~2050행 바이트 동일, 누적 1086·1162행)
import re as _re   # noqa: E402
PRODUCT_SHA_RE = _re.compile(r'[0-9a-f]{40}')


def collection_defect(doc, item, k=None):
    """→ (구역 사유 또는 None, 시각 불명 사유 목록, 수집 머리 요약). 머리가 원문 11칸·고정 파서와 다르면 스캔 전체를 쓰지 않는다."""
    k = k or _K11   # v3: 계약 인자(없으면 r9 11칸 그대로)
    c = doc.get('scan_collection')
    if not isinstance(c, dict):
        return 'SCAN_COLLECTION_' + ('MISSING' if 'scan_collection' not in doc else 'NOT_OBJECT'), [], None
    if c.get('parser') != k['parser']:
        return 'PARSER_VERSION:%s' % c.get('parser'), [], None
    if c.get('session_id') != 94 or isinstance(c.get('session_id'), bool):
        return 'SESSION_ID:%s' % c.get('session_id'), [], None
    if c.get('fields') != list(k['fields']):
        return 'FIELDS_NOT_ORIGINAL_%d' % len(k['fields']), [], None
    pin = item.get('scan_parser_sha256')
    if not pin or doc.get('scan_parser_sha256') != pin:
        return 'PARSER_SHA256_UNVERIFIED', [], None
    n = c.get('counts')
    if not isinstance(n, dict) or any(not count_ok(n.get(k)) for k in COUNT_KEYS):
        return 'COUNTS_INVALID', [], None
    rows = doc.get('dyn94_scans')
    if isinstance(rows, list):
        st = {s: sum(1 for r in rows if isinstance(r, dict) and r.get('line_status') == s) for s in LINE_STATUSES}
        if (n['lines_matched'] != sum(n[k] for k in COUNT_KEYS[1:]) or len(rows) != n['COMPLETE'] + n['PARTIAL_LINE'] + n['DEFECT']
                or any(st[s] != n[s] for s in LINE_STATUSES)):
            return 'COUNTS_MISMATCH', [], None
    unparsed = ['UNPARSED_SCAN_LINE:%d' % i for i in range(n['unparsed_scan_lines'])]
    return None, unparsed, {k: n[k] for k in COUNT_KEYS}


def scan_rows11(doc, src, fields=SCAN11_FIELDS):
    """r9: 11칸 행 → (SCAN 사건, 구역 사유, 시각 불명 행). 파서 결함 사유를 그대로 옮기고 0 으로 채우지 않는다."""
    if 'dyn94_scans' not in doc:
        return [], 'MISSING', []
    rows = doc['dyn94_scans']
    if rows is None:
        return [], 'NULL', []
    if not isinstance(rows, list):
        return [], 'NOT_LIST:' + type(rows).__name__, []
    events, unplaced = [], []
    for i, s in enumerate(rows):
        if not isinstance(s, dict):
            unplaced.append('ROW_NOT_OBJECT:%d' % i)
            continue
        at = s.get('at')
        t = ts(at) if isinstance(at, str) else None
        if t is None:
            unplaced.append('AT_INVALID:%d' % i)
            continue
        e = {'at': t, 'kind': 'SCAN', 'watched': s.get('watched'), 'src': src, 'row': i, 'fields': fields,
             'line_status': s.get('line_status')}
        m, md, bad = s.get('metrics'), s.get('metric_defects', {}), {}
        if not isinstance(m, dict):
            e['metrics'] = {}
            bad[ALL] = 'METRICS_MISSING' if 'metrics' not in s else 'METRICS_NULL' if m is None else 'METRICS_NOT_OBJECT'
        elif not isinstance(md, dict) or any(k not in fields for k in md) or any(not isinstance(r, str) or r not in DEFECT_REASONS for r in md.values()):
            e['metrics'] = {}
            bad[ALL] = 'METRIC_DEFECTS_INVALID'
        else:
            e['metrics'] = {k: v for k, v in m.items() if k in fields and count_ok(v)}
            for k in fields:
                if k in md:
                    bad[k] = md[k]
                elif k not in m:
                    bad[k] = 'MISSING'
            for k, v in m.items():
                if k not in fields:
                    bad[ALL] = 'UNKNOWN_FIELD:' + str(k)
                elif k in md:
                    bad[ALL] = 'VALUE_AND_DEFECT:' + k
                elif not count_ok(v):
                    bad[k] = 'NULL' if v is None else 'INVALID'
            ls = s.get('line_status')
            if ls not in LINE_STATUSES:
                bad[ALL] = 'LINE_STATUS_INVALID:%s' % ls
            elif ALL not in bad and (ls == 'COMPLETE') == bool(bad or 'watched_defect' in s or s.get('unknown_tokens')):
                bad[ALL] = 'LINE_STATUS_CONFLICT:' + ls
        if 'unknown_tokens' in s and (not isinstance(s['unknown_tokens'], list) or any(not isinstance(x, str) for x in s['unknown_tokens'])):
            bad[ALL] = 'UNKNOWN_TOKENS_INVALID'
        elif s.get('unknown_tokens'):
            bad[ALL] = 'UNKNOWN_TOKENS'
        if not count_ok(s.get('watched')) or 'watched_defect' in s:
            e['watched_invalid'] = True
        elif not bad and sum(e['metrics'].values()) > s['watched']:
            bad[ALL] = 'COUNTS_EXCEED_WATCHED'
        if ALL in bad:
            bad = {ALL: bad[ALL]}
        if bad:
            e['bad'] = bad
        events.append(e)
    return events, None, unplaced


def residual(e, iss):
    """r9: 완전 11칸 행의 감시 수 − 11칸 합(칸 없는 BUY). 모르면 None."""
    if 'fields' not in e or iss or e.get('watched_invalid'):
        return None
    return e['watched'] - sum(e['metrics'][k] for k in e['fields'])   # v3: 12칸 행은 12칸 합


def eval_state(e, iss):
    """평가 회차면 True, 평가 없음 False, 판정 불가 None. 5칸 행은 r7 규칙, 11칸 행은 r9 규칙."""
    if 'fields' not in e:
        vals = [metric_known(e, k, iss) for k in EVAL_METRICS]
        if any(v for v in vals if v is not None):
            return True
        return None if any(v is None for v in vals) else False
    vals = [metric_known(e, k, iss) for k in EVAL11]
    if any(v for v in vals if v is not None):
        return True
    r = residual(e, iss)
    if r is None:
        return None
    return r > 0


def dup_ats(scans):
    seen, dup = set(), set()
    for e in scans:
        (dup if e['at'] in seen else seen).add(e['at'])
    return dup


def scan_issue(e, dups):
    """회차의 결측 칸 → {칸: 사유}. ALL 이면 모든 칸."""
    if e['at'] in dups:
        return {ALL: 'DUPLICATE_AT'}
    return e.get('bad') or {}


def metric_known(e, k, iss):
    """정상 값이면 그 값, 결측이면 None."""
    m = e.get('metrics')
    if ALL in iss or k in iss or not isinstance(m, dict):   # 직접 호출(사건을 scan_rows 로 만들지 않은 경우)도 같은 규칙
        return None
    v = m.get(k)
    return v if count_ok(v) else None


def _windows(quiet):
    return [e for e in quiet if e['kind'] == 'SCAN_LOG_WINDOW']


def _touches(w, a, b):
    """원천 로그 창이 [a, b) 와 겹치는가. 창을 모르면 겹칠 수 있다고 본다."""
    if w.get('first') is None or w.get('last') is None:
        return True
    return w['first'] < b and w['last'] >= a


def _raw_time_defect(lw, key):
    """r8: 원천 log_window 의 시각 칸 결함 — 키 없음·null·해석 불가(시간대 없음 포함)를 구분한다."""
    if key not in lw:
        return key.upper() + '_MISSING'
    if lw[key] is None:
        return key.upper() + '_NULL'
    return key.upper() + '_INVALID' if ts(lw[key]) is None else None


def window_defect(w):
    """r8: 창을 합집합에 못 쓰는 사유(없으면 None)."""
    if w.get('time_defect'):
        return w['time_defect']
    if w.get('first') is None or w.get('last') is None:
        return 'TIME_UNKNOWN'
    if w['first'] > w['last']:
        return 'REVERSED'
    return None


def window_union(windows):
    """r8: 유효 창(시각 정상·구역 정상)의 실제 합집합 → ([[first, last], ...] 시각순, 제외 창 사유 목록).
    겹치거나 경계가 닿으면(뒤 창 first ≤ 앞 창 last) 잇는다. 1초라도 떨어지면 따로 둔다."""
    good, bad = [], []
    for w in windows:
        d = window_defect(w)
        if d:
            bad.append('%s 로그 창 %s(제외)' % (w.get('src', '?'), d))
        elif not w.get('scan_section'):
            good.append((w['first'], w['last']))
    merged = []
    for f, l_ in sorted(good):
        if merged and f <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], l_)
        else:
            merged.append([f, l_])
    return merged, bad


def uncovered(merged, a, b):
    """r8: [a, b] 중 합집합 밖 구간 → [(시작, 끝, 창 사이 여부)]. 양쪽에 유효 창이 있으면 창 사이 공백, 아니면 가장자리."""
    gaps, cur = [], a
    for f, l_ in merged:
        if l_ < cur:
            continue
        if f > b:
            break
        if f > cur:
            gaps.append((cur, f))
        cur = max(cur, l_)
        if cur >= b:
            break
    if cur < b:
        gaps.append((cur, b))
    return [(g0, g1, any(l_ <= g0 for _, l_ in merged) and any(f >= g1 for f, _ in merged)) for g0, g1 in gaps]


def covered_seconds(merged, a, b):
    return sum(max(0.0, min(l_, b) - max(f, a)) for f, l_ in merged)


def _gap_text(g0, g1, sep='~'):
    return '%s%s%s' % (kst(g0), sep, kst(g1))


def window_gaps(windows, a, b):
    """[a, b) 의 로그 쪽 결함 → (구역 결측 목록, 시각 불명 행 수)."""
    hit = [w for w in windows if _touches(w, a, b)]
    errs = ['%s dyn94_scans %s' % (w['src'], w['scan_section']) for w in hit if w.get('scan_section')]
    return errs, sum(len(w.get('unplaced', ())) for w in hit)


def _partial(n, missing, extra=''):
    parts = ['부분합 %d' % n] + (['결측 %d회차' % missing] if missing else []) + ([extra] if extra else [])
    return UNCONFIRMED + '(%s)' % ', '.join(parts)


def _defect_lines(sc, dups, unplaced_reasons):
    out = []
    for e in sc:
        iss = scan_issue(e, dups)
        tag = '%s %s#%s' % (kst(e['at']), e.get('src', '?'), e.get('row', '?'))
        out += ['%s %s %s' % (tag, k if k != ALL else '전체', r) for k, r in iss.items()]
        if e.get('watched_invalid'):
            out.append('%s watched INVALID' % tag)
    return out + list(unplaced_reasons)


SHAPES = {'night_sample': from_night_sample, 'read': from_read, 'deploy_status': from_deploy_status,
          'lease_rows': from_lease_rows, 'scan_read': from_scan_read, 'scan_read11': from_scan_read11,
          'scan_read12': from_scan_read12}   # v3
ITEM_SHAPES = {'lease_rows', 'scan_read', 'scan_read11', 'scan_read12'}
QUIET_EVENTS = {'SCAN', 'SCAN_LOG_WINDOW', 'INPUT_GUARD_LAST_LOG'}   # 구간 경계·사건 칸에 넣지 않는다(따로 집계)


def load_timeline(tl, base_dir, target):
    """원천 목록 → (관측점, 사건, 읽은 원천). 해시가 다르면 읽지 않는다. 묶음(glob)은 '이름 해시' 줄의 해시로 대조한다."""
    points, events, inputs = [], [], []
    for item in tl['sources']:
        if 'glob' in item:
            files = sorted((base_dir / item['dir']).glob(item['glob']))
            listing = ''.join('%s %s\n' % (f.name, hashlib.sha256(f.read_bytes()).hexdigest()) for f in files)
            got = hashlib.sha256(listing.encode()).hexdigest()
            if got != item['listing_sha256'] or len(files) != item['count']:
                raise RuntimeError('SOURCE_HASH_MISMATCH:' + item['dir'])
            inputs.append({'path': item['dir'] + '/' + item['glob'], 'count': len(files), 'listing_sha256': got})
            pairs = [(item['dir'] + '/' + f.name, f.read_bytes()) for f in files]
        else:
            raw = (base_dir / item['path']).read_bytes()
            got = hashlib.sha256(raw).hexdigest()
            if got != item['sha256']:
                raise RuntimeError('SOURCE_HASH_MISMATCH:' + item['path'])
            inputs.append({'path': item['path'], 'sha256': got})
            pairs = [(item['path'], raw)]
        for name, raw in pairs:
            extra = {'item': item} if item['shape'] in ITEM_SHAPES else {}
            ps, es = SHAPES[item['shape']](json.loads(raw), name, target, **extra)
            for p in ps:
                p['clock'] = item.get('clock')
            points += [p for p in ps if p['at'] is not None]
            events += [e for e in es if e.get('at') is not None]
    return points, events, inputs


# ── 계산 ─────────────────────────────────────────────────────────────

def container_starts(points):
    """관측된 backend 기동 시각마다 하나. 같은 기동 시각의 관측에서 productBootId 를 모은다(둘 이상이면 미확정)."""
    out = {}
    for p in points:
        if p['started'] is None:
            continue
        c = out.setdefault(p['started'], {'at': p['started'], 'images': set(), 'boots': set()})
        if p['image']:
            c['images'].add(p['image'])
        if p['boot']:
            c['boots'].add(p['boot'])
    res = []
    for at in sorted(out):
        c = out[at]
        res.append({'at': at, 'image': c['images'].pop() if len(c['images']) == 1 else (UNCONFIRMED if c['images'] else UNCOLLECTED),
                    'boot': c['boots'].pop() if len(c['boots']) == 1 else (UNCONFIRMED if c['boots'] else UNCOLLECTED)})
    return res


def boot_window(starts, t):
    """t 가 속한 기동(그 시각 이전 마지막 기동)과 다음 기동 시각."""
    cur, nxt = None, None
    for s in starts:
        if s['at'] <= t:
            cur = s
        elif nxt is None:
            nxt = s['at']
    return cur, nxt


def lease_anchors(points, events, starts, rule):
    """임대 입증 기준점. 서버 시계 + 기동이 알려진 것만. 최초 부여는 횟수 0·남은 시간 TTL."""
    out = []
    for p in points:
        l = p['lease']
        if p['clock'] != SERVER or not l or l['valid'] is not True or l.get('row'):
            continue   # r5: lease.jsonl 행은 row_intervals 규칙으로만 입증한다
        cur, _ = boot_window(starts, p['at'])
        boot = p['boot'] or (cur or {}).get('boot')
        out.append({'t': p['at'], 'r': l['remaining_s'] or 0.0, 'c': l['renew_count'], 'boot': boot,
                    'pid': (p['monitor'] or {}).get('primary_pid'), 'src': p['src']})
    for e in events:
        if e['kind'] == 'LEASE_FIRST_GRANT':
            out.append({'t': e['at'], 'r': float(e.get('ttl') or rule['ttl_seconds']), 'c': 0, 'boot': e.get('boot'),
                        'pid': e.get('monitor_pid'), 'src': e['src'], 'grant': True})
    return sorted(out, key=lambda a: a['t'])


def continuous(a1, a2, rule):
    """두 기준점 사이에 만료가 없었음을 입증할 수 있나. 근거 문자열 또는 None."""
    if a1['boot'] in (None, UNCOLLECTED, UNCONFIRMED) or a1['boot'] != a2['boot']:
        return None
    if a2.get('grant'):
        return None   # 새 최초 부여 = 그 직전에는 살아 있는 임대가 없었다
    if a1['pid'] is None or a1['pid'] != a2['pid']:
        return None   # 같은 감시기 하나의 갱신 간격 전제를 쓸 수 없다
    if a2['t'] <= a1['t'] + a1['r']:
        return 'OVERLAP'
    if not isinstance(a2['c'], int) or not isinstance(a1['c'], int) or a2['c'] < a1['c']:
        return None
    bound = math.floor((a2['t'] - a1['t'] - a1['r']) / rule['renew_min_spacing_seconds'])
    return 'RENEWCOUNT %d > %d' % (a2['c'], bound) if a2['c'] > bound else None


def proven_lease(anchors, starts, rule):
    """입증된 임대 유효 구간 목록. 다음 기동 시각에서 자른다(재기동하면 임대 없음)."""
    ivs = []
    for i, a in enumerate(anchors):
        _, nxt = boot_window(starts, a['t'])
        end = a['t'] + a['r']
        if nxt is not None:
            end = min(end, nxt)
        prev = anchors[i - 1] if i else None
        why = continuous(prev, a, rule) if prev is not None else None
        if ivs and why and ivs[-1]['boot'] == a['boot']:
            ivs[-1]['end'] = max(ivs[-1]['end'], end)
            ivs[-1]['basis'].append(why)
            ivs[-1]['anchors'] += 1
        else:
            ivs.append({'start': a['t'], 'end': end, 'boot': a['boot'], 'basis': ['GRANT' if a.get('grant') else 'POINT'], 'anchors': 1})
    merged = []
    for iv in ivs:   # 같은 기동 안에서 겹치는 단독 구간은 합친다(겹침 자체가 근거)
        if merged and merged[-1]['boot'] == iv['boot'] and iv['start'] <= merged[-1]['end']:
            merged[-1]['end'] = max(merged[-1]['end'], iv['end'])
            merged[-1]['basis'] += ['OVERLAP'] + iv['basis']
            merged[-1]['anchors'] += iv['anchors']
        else:
            merged.append(iv)
    return merged


def row_intervals(points, starts, rule):
    """r5: 감시기 lease.jsonl 행 → 입증 구간과 작업별 판정. 서버 시계 행만 쓴다(모듈 머리말의 규칙)."""
    ttl, spacing = rule['ttl_seconds'], rule['renew_min_spacing_seconds']
    by_job = {}
    for p in points:
        if p.get('lease_row') and p['clock'] == SERVER:
            by_job.setdefault(p['lease_row']['job'], []).append(p)
    ivs, report = [], {}
    for job in sorted(by_job):
        rows = sorted(by_job[job], key=lambda p: p['at'])
        gaps = [b['at'] - a['at'] for a, b in zip(rows, rows[1:])]
        rep = {'rows': len(rows), 'ok': sum(1 for p in rows if p['lease_row']['ok'] is True),
               'first_grant_rows': [kst(p['at']) for p in rows if p['lease_row']['first_grant'] is True],
               'first_kst': kst(rows[0]['at']), 'last_kst': kst(rows[-1]['at']),
               'min_gap_seconds': round(min(gaps), 3) if gaps else None, 'max_gap_seconds': round(max(gaps), 3) if gaps else None}
        report[job] = rep
        if gaps and min(gaps) < spacing:
            rep['verdict'] = UNCONFIRMED + ' — 행 간격 %.3f초 < %d초(기록자 둘 이상 의심), 입증에 쓰지 않음' % (min(gaps), spacing)
            continue
        wins = {(boot_window(starts, p['at'])[0] or {}).get('at') for p in rows if p['lease_row']['ok'] is True}
        if len(wins) > 1:   # 수용 productBootId 가 고정인데 서로 다른 기동에서 ok → 원천·시각 축 모순
            rep['verdict'] = UNCONFIRMED + ' — ok 행이 서로 다른 기동 %d개에 걸침(모순), 입증에 쓰지 않음' % len(wins)
            continue
        cur, used, mine, contradiction = None, 0, [], None
        for a, b in zip(rows, rows[1:]):
            r = a['lease_row']
            if r['ok'] is not True or r['remaining_seconds'] != ttl:
                cur = None
                continue
            if r['first_grant'] is True and mine and b['at'] <= mine[-1]['end']:
                # 처리 시각 p ≤ 다음 행 at ≤ 앞 행이 입증한 끝 → 살아 있는 임대가 있었어야 하는데 '최초 부여' → 원천·전제 모순.
                # (at < 끝 < 다음 at 이면 p 가 만료 뒤일 수 있어 모순이 아니다 — 새 조각은 끝 뒤에서 시작하므로 합쳐지지 않는다)
                contradiction = kst(a['at'])
                break
            start, nxt = boot_window(starts, a['at'])
            lo, hi = b['at'], a['at'] + ttl
            if nxt is not None:
                hi = min(hi, nxt)
            if hi <= lo:
                cur = None
                continue
            boot = (start or {}).get('boot', UNCOLLECTED)
            used += 1
            if cur is not None and lo <= cur['end'] and cur['boot'] == boot and r['first_grant'] is not True:
                # 최초 부여 행은 그 직전에 살아 있는 임대가 없었다는 뜻 → 앞 구간과 잇지 않는다
                cur['end'] = max(cur['end'], hi)
                cur['anchors'] += 1
            else:
                cur = {'start': lo, 'end': hi, 'boot': boot, 'basis': ['LEASE_ROWS(%s)' % job], 'anchors': 1}
                mine.append(cur)
        if contradiction:
            rep['verdict'] = UNCONFIRMED + ' — %s 최초 부여가 앞 행의 입증 구간 안(모순), 입증에 쓰지 않음' % contradiction
            continue
        ivs += mine
        rep['rows_used'] = used
        rep['verdict'] = 'PROVEN %d구간' % len(mine)
    return ivs, report


def alive_until(points, starts):
    """r5: 기동별 '제품이 살아 있었다'는 마지막 근거 시각. 임대는 JVM 메모리에 있으므로 이 시각 뒤로는 입증하지 않는다.
    근거: 제품 응답에 productBootId 가 있는 관측(임대 GET), ok 임대 행(처리 시각 ≥ at), backend running=true 관측.
    같은 기동 안에서 T 에 살아 있었다면 기동~T 내내 살아 있었다(같은 무작위 productBootId 로 되살아나지 않는다)."""
    out = {}
    for p in points:
        if p['clock'] != SERVER:
            continue
        ok_row = (p.get('lease_row') or {}).get('ok') is True
        if not (ok_row or p['boot'] is not None or p.get('alive') is True):
            continue
        cur, _ = boot_window(starts, p['at'])
        if cur is not None:
            out[cur['at']] = max(out.get(cur['at'], p['at']), p['at'])
    return out


def cut_to_alive(ivs, points, starts):
    alive = alive_until(points, starts)
    out = []
    for iv in ivs:
        cur, _ = boot_window(starts, iv['start'])
        last = alive.get((cur or {}).get('at'))
        if last is None or iv['start'] >= last:
            continue   # 이 기동의 생존 근거가 구간 시작 전에 끝났다 — 입증 없음
        if iv['end'] > last:
            iv = dict(iv, end=last, basis=iv['basis'] + ['ALIVE_UNTIL %s' % kst(last)])
        out.append(iv)
    return out


def merge_ivs(ivs):
    """같은 boot 에서 겹치거나 맞닿는 입증 구간을 합친다(근거는 모은다)."""
    out = []
    for iv in sorted(ivs, key=lambda x: (str(x['boot']), x['start'])):
        if out and out[-1]['boot'] == iv['boot'] and iv['start'] <= out[-1]['end']:
            out[-1]['end'] = max(out[-1]['end'], iv['end'])
            out[-1]['basis'] = out[-1]['basis'] + [b for b in iv['basis'] if b not in out[-1]['basis']]
            out[-1]['anchors'] += iv['anchors']
        else:
            out.append(dict(iv, basis=list(iv['basis'])))
    return sorted(out, key=lambda x: x['start'])


def overlap(a0, a1, ivs):
    return sum(max(0.0, min(a1, iv['end']) - max(a0, iv['start'])) for iv in ivs)


def build_timeline(tl, base_dir):
    points, events, inputs = load_timeline(tl, base_dir, tl['target'])
    res = compute(points, events, tl, inputs)
    if 'decisions' in tl:   # r5
        res['decisions'] = decisions(tl['decisions'], base_dir, [e for e in events if e['kind'] == 'SCAN'],
                                     [e for e in events if e['kind'] == 'SCAN_LOG_WINDOW'])
    return res


def _read_checked(base_dir, ref):
    raw = (base_dir / ref['path']).read_bytes()
    if hashlib.sha256(raw).hexdigest() != ref['sha256']:
        raise RuntimeError('SOURCE_HASH_MISMATCH:' + ref['path'])
    return json.loads(raw)


def decisions(spec, base_dir, scans, scan_windows=None):
    """r5: strategy_log·order 서버 집계 → 범위별 분모. 원천 읽기 범위를 넘겨 말하지 않는다."""
    counts = _read_checked(base_dir, spec['counts'])['db']
    details = _read_checked(base_dir, spec['details'])['db']
    return decide(counts, details, spec, scans, scan_windows=scan_windows)


# ── r6: 필수 구역 검증 ────────────────────────────────────────────────
# 정상 빈 배열만 0 이다. 누락·null·배열 아님·행 형식 오류·중복 집계키는 그 구역을 '미수집(사유)'로 둔다.
# 미수집 구역은 차감·정상 대조·단계 판정에 쓰지 않는다(그 칸은 미확정). 다른 정상 구역은 그대로 낸다.
_STR, _INT, _TIME = 'str', 'int', 'time'
REQUIRED_SECTIONS = {
    # (원천, 키): (필드 → 형식, 중복 집계키)
    ('counts', 'decisions'): ({'session_type': _STR, 'session_id': _INT, 'signal': _STR, 'rows': _INT, 'first_at': _TIME,
                               'last_at': _TIME, 'marked_executed': _INT, 'has_block_reason': _INT},
                              ('session_type', 'session_id', 'signal')),
    ('counts', 'new_orders'): ({'session_kind': _STR, 'session_id': _INT, 'side': _STR, 'state': _STR, 'rows': _INT},
                               ('session_kind', 'session_id', 'side', 'state')),
    ('details', 'blocks'): ({'session_type': _STR, 'session_id': _INT, 'reason_code': _STR, 'rows': _INT},
                            ('session_type', 'session_id', 'reason_code')),
    ('details', 'after_user_grant'): ({'signal': _STR, 'rows': _INT, 'first_at': _TIME, 'last_at': _TIME}, ('signal',)),
}


def _field_ok(v, kind):
    if kind == _STR:
        return isinstance(v, str) and v.strip() != ''
    if kind == _INT:
        return isinstance(v, int) and not isinstance(v, bool) and v >= 0
    return isinstance(v, str) and ts(v) is not None   # 시각: 시간대 있는 ISO 문자열만


def check_section(doc, key, fields, dup_key):
    """→ (행 목록, None) 또는 (None, 사유). 사유는 첫 결함 하나만 적는다(행 번호 포함)."""
    if not isinstance(doc, dict) or key not in doc:
        return None, 'MISSING'
    rows = doc[key]
    if rows is None:
        return None, 'NULL'
    if not isinstance(rows, list):
        return None, 'NOT_LIST:' + type(rows).__name__
    seen = set()
    for i, r in enumerate(rows):
        if not isinstance(r, dict):
            return None, 'ROW_NOT_OBJECT:%d' % i
        for f, kind in fields.items():
            if f not in r:
                return None, 'ROW_FIELD_MISSING:%d:%s' % (i, f)
            if not _field_ok(r[f], kind):
                return None, 'ROW_FIELD_INVALID:%d:%s' % (i, f)
        if 'first_at' in fields and 'last_at' in fields and ts(r['first_at']) > ts(r['last_at']):
            return None, 'ROW_TIME_ORDER:%d' % i
        k = tuple(r[f] for f in dup_key)
        if k in seen:
            return None, 'DUPLICATE_KEY:%d:%s' % (i, '/'.join(map(str, k)))
        seen.add(k)
    return rows, None


def required_time(doc, key, label):
    """범위 끝 시각은 모든 분모의 축이다 — 없거나 해석 불가면 출력하지 않고 명시 실패."""
    t = ts(doc.get(key)) if isinstance(doc, dict) else None
    if t is None or not isinstance(doc.get(key), str):
        raise RuntimeError('REQUIRED_TIME_INVALID:' + label)
    return t


def log_side(scan_windows, scans, a, b):
    """r8: 로그 쪽 [a, b] → (판정을 막는 사유 문자열 또는 '', 판정은 막지 않는 제외 창 사유 목록).
    scan_windows=None 은 창 정보를 넘기지 않는 직접 호출(r5·r6 시험)."""
    if scan_windows is None or (not scan_windows and not scans):
        return '', []
    errs, unplaced = window_gaps(scan_windows, a, b)
    merged, bad = window_union(scan_windows)
    why = list(errs)
    if unplaced:
        why.append('시각 불명 %d행' % unplaced)
    if not merged:
        why += bad
        if not errs:
            why.append('로그 창 미수집')
        return ', '.join(why), []
    gaps = uncovered(merged, a, b)
    why += ['로그 창 사이 공백 ' + _gap_text(g0, g1) for g0, g1, between in gaps if between]
    if any(not between for _, _, between in gaps):
        why.append('로그 창이 범위 일부만 덮음')
    if gaps:
        return ', '.join(why + bad), []
    return ', '.join(why), bad


def log_side_gap(scan_windows, scans, a, b):
    """r7 이름 유지: 판정을 막는 사유만."""
    return log_side(scan_windows, scans, a, b)[0]


def decide(counts, details, spec, scans=(), scan_windows=None):
    sigs = spec.get('signals', ['BUY', 'SELL', 'HOLD'])
    if not isinstance(counts, dict) or not isinstance(details, dict):
        raise RuntimeError('REQUIRED_DOC_NOT_OBJECT')
    d0 = ts(spec['day_start'])
    snap = required_time(counts, 'snapshot_at', 'counts.snapshot_at')
    det_at, split = required_time(details, 'at', 'details.at'), ts(spec['split']['at'])
    keys = spec['sessions']
    src = {'counts': counts, 'details': details}
    sec, why = {}, {}
    for (doc, key), (fields, dup) in REQUIRED_SECTIONS.items():
        sec[key], reason = check_section(src[doc], key, fields, dup)
        if reason:
            why['%s.%s' % (doc, key)] = reason
    bad = lambda key: sec[key] is None   # noqa: E731
    miss = lambda name: UNCOLLECTED + '(%s %s)' % (name, why[name])   # noqa: E731
    day = {}
    for k in keys:
        st, sid = k.split(':')
        if bad('decisions'):
            day[k] = {'signals': miss('counts.decisions'), 'other_signals': UNCOLLECTED, 'marked_executed': UNCOLLECTED,
                      'has_block_reason': UNCOLLECTED, 'spans': UNCOLLECTED}
            continue
        rows = [r for r in sec['decisions'] if r['session_type'] == st and r['session_id'] == int(sid)]
        day[k] = {'signals': {s: 0 for s in sigs}, 'other_signals': {}, 'marked_executed': 0, 'has_block_reason': 0, 'spans': {}}
        for r in rows:
            tgt = day[k]['signals'] if r['signal'] in sigs else day[k]['other_signals']
            tgt[r['signal']] = r['rows']
            day[k]['marked_executed'] += r['marked_executed']
            day[k]['has_block_reason'] += r['has_block_reason']
            day[k]['spans'][r['signal']] = [kst(ts(r['first_at'])), kst(ts(r['last_at']))]
    blocks = {}
    for k in keys:
        st, sid = k.split(':')
        if bad('blocks'):
            blocks[k] = miss('details.blocks')
            continue
        rs = [r for r in sec['blocks'] if r['session_type'] == st and r['session_id'] == int(sid)]
        blocks[k] = {r['reason_code']: r['rows'] for r in rs}
    sk = spec['split']['session']
    if bad('after_user_grant'):
        after = {'signals': miss('details.after_user_grant'), 'other_signals': UNCOLLECTED, 'spans': UNCOLLECTED}
        conds = {'after_user_grant_collected': False}
    else:
        after_rows = sec['after_user_grant']
        after = {'signals': {s: 0 for s in sigs}, 'other_signals': {}, 'spans': {}}
        for r in after_rows:
            (after['signals'] if r['signal'] in sigs else after['other_signals'])[r['signal']] = r['rows']
            after['spans'][r['signal']] = [kst(ts(r['first_at'])), kst(ts(r['last_at']))]
        a_first = min((ts(r['first_at']) for r in after_rows), default=None)
        a_last = max((ts(r['last_at']) for r in after_rows), default=None)
        # 인수 전(차감): 두 읽기 사이 같은 범위의 행이 바뀌지 않았다고 볼 수 있을 때만
        conds = {'after_rows_within_first_snapshot': a_last is None or a_last <= snap,
                 'after_rows_not_before_split': a_first is None or a_first >= split,
                 'row_retention_basis': bool(spec.get('retention_basis'))}
    if bad('decisions'):
        conds = dict(conds, decisions_collected=False)
    if all(conds.values()):
        pre = {'signals': {s: day[sk]['signals'][s] - after['signals'][s] for s in sigs}, 'conditions': conds,
               'remaining_assumption': '첫 읽기 뒤 늦게 커밋된 행(created_at 이 첫 읽기 이전)이 없다는 전제. 근거 없음 — 범위 끝 차이로만 생기는 오차',
               'range_kst': [kst(d0), kst(split)]}
    else:
        pre = {'signals': UNCONFIRMED, 'conditions': conds}
    if bad('blocks') or bad('decisions'):
        check_blocks = {k: UNCONFIRMED + '(필수 구역 미수집)' for k in keys}
    else:
        blk_total = {k: sum(v.values()) for k, v in blocks.items()}
        check_blocks = {k: ('일치' if blk_total[k] == day[k]['has_block_reason'] else
                            '차이 %d — 두 읽기 끝 시각이 다르다(%s / %s)' % (blk_total[k] - day[k]['has_block_reason'], kst(snap), kst(det_at)))
                        for k in keys}
    sc = [e for e in scans if split <= e['at'] <= det_at]
    gap, wnotes = log_side(scan_windows, scans, split, det_at)   # r7·r8
    if sc and bad('after_user_grant'):
        xc = UNCONFIRMED + '(DB 쪽 details.after_user_grant 미수집 — 로그 %d회차만 있음)' % len(sc)
    elif sc:
        dups = dup_ats(scans)

        def side(k):   # r7: 정상 정수만 더한다. 결측 회차·로그 쪽 결함이 있으면 부분합으로만 말한다
            vals = [metric_known(e, k, scan_issue(e, dups)) for e in sc]
            n, miss = sum(v for v in vals if v is not None), sum(1 for v in vals if v is None)
            return _partial(n, miss, gap) if miss or gap else n
        log_hold, log_sell = side('HOLD'), side('SELL')
        ndup = sum(1 for e in sc if e['at'] in dups)
        n_scans = len(sc) if not (ndup or gap) else UNCONFIRMED + '(행 %d%s%s)' % (
            len(sc), ', 같은 시각 중복 %d행' % ndup if ndup else '', ', ' + gap if gap else '')
        if isinstance(log_hold, str) or isinstance(log_sell, str):
            verdict = UNCONFIRMED + '(로그 쪽 지표 결측·범위 부분 — 일치/불일치 판정 안 함)'
        else:
            verdict = '일치' if (log_hold, log_sell) == (after['signals'].get('HOLD'), after['signals'].get('SELL')) else '불일치 — 원인 미확정'
        xc = {'range_kst': [kst(split), kst(det_at)], 'log_scans': n_scans, 'log_HOLD': log_hold, 'db_HOLD': after['signals'].get('HOLD'),
              'log_SELL': log_sell, 'db_SELL': after['signals'].get('SELL'), 'verdict': verdict}
        defects = _defect_lines(sc, dups, []) + wnotes   # r8: 제외 창(다른 유효 창이 덮어 판정은 함)
        if defects:
            xc['scan_defects'] = defects
    elif gap:
        xc = UNCOLLECTED + '(로그 쪽 %s)' % gap
    else:
        xc = UNCOLLECTED
    orders = {}
    for k in keys:
        st, sid = k.split(':')
        if bad('new_orders'):
            orders[k] = miss('counts.new_orders')
            continue
        rs = [r for r in sec['new_orders'] if r['session_kind'] == st and r['session_id'] == int(sid)]
        orders[k] = {'rows': sum(r['rows'] for r in rs), 'by_side_state': {'%s/%s' % (r['side'], r['state']): r['rows'] for r in rs}}
    stages = {}
    for k in keys:
        n = orders[k]['rows'] if isinstance(orders[k], dict) else None
        blk_ok, dec_ok = isinstance(blocks[k], dict), isinstance(day[k]['signals'], dict)
        stages[k] = {'평가': day[k]['signals'], '보호·실행 차단(사유)': (blocks[k] or 0) if blk_ok else blocks[k],
                     '주문 의도(order 행)': n if n is not None else orders[k],
                     '외부 제출·체결·청산': UNCOLLECTED if n is None else 0 if n == 0 else UNCOLLECTED + '(행별 상태 원천 필요)',
                     '정산': UNCOLLECTED if n is None else NOT_APPLICABLE + '(주문 0)' if n == 0 else UNCOLLECTED,
                     '임대·한도 차단': (UNCONFIRMED + '(필수 구역 미수집)' if not (blk_ok and dec_ok) else
                                   '0 — 차단 사유는 무보유 매도뿐, BUY 행 %d' % day[k]['signals'].get('BUY', 0)
                                   if not (set(blocks[k]) - {'NO_POSITION_TO_SELL', 'SCANNING_NO_POSITION_TO_SELL'}) else UNCONFIRMED)}
    out = {'day_range_kst': [kst(d0), kst(snap)], 'blocks_range_kst': [kst(d0), kst(det_at)], 'day': day, 'blocks': blocks,
            'blocks_check': check_blocks,
            'after_split': dict(after, session=sk, label=spec['split']['label'], range_kst=[kst(split), kst(det_at)]),
            'before_split_derived': dict(pre, session=sk), 'log_vs_db_after_split': xc,
            'new_order_rows': dict(orders, range_kst=[kst(d0), kst(snap)], basis='order 테이블 created_at 범위 직접 집계(수명 주문 수 차이가 아님)'),
            'stages': stages, 'per_coin': UNCOLLECTED + '(집계에 코인 칸 없음)',
            'notes': ['HOLD 행 수는 시장 기회 수가 아니다. 입력 검사에서 평가 전에 빠진 코인은 strategy_log 에 없을 수 있다.',
                      'LIVE:203 DAILY_SMA20 은 H1 입력·일봉 마감 판단이라 DYNAMIC:94 의 코인별 H1 평가와 같은 분모로 합치지 않는다.',
                      '과거 #94 수명 주문 2건과 12-01 강제청산은 이 범위의 새 주문·성적에 넣지 않는다.',
                      '실거래 표본 0건 — 수익성 순위는 내지 않는다.']}
    if why:   # r6: 정상 원천에서는 칸을 더하지 않는다(r5 출력과 바이트 동일)
        out['required_sections_uncollected'] = why
    return out


def compute(points, events, tl, inputs=()):
    """관측점·사건 → 구간 표. 같은 (종류, 시각) 사건은 여러 원천에 있어도 하나로 센다(원천은 모아 둔다)."""
    target = tl['target']
    rule = tl['renew_rule']
    w0, w1 = ts(tl['window'][0]), ts(tl['window'][1])
    points = sorted(points, key=lambda p: p['at'])
    quiet = [e for e in events if e['kind'] in QUIET_EVENTS]   # r5: 스캔·입력 경보는 따로 집계
    events = [e for e in events if e['kind'] not in QUIET_EVENTS]
    uniq = {}
    for e in sorted(events, key=lambda e: e['at']):
        k = (e['kind'], round(e['at'], 3))
        if k in uniq:
            uniq[k].setdefault('also_in', []).append(e['src'])
        else:
            uniq[k] = dict(e)
    events = list(uniq.values())
    unclocked = [p['src'] for p in points if p['clock'] != SERVER]
    starts = container_starts([p for p in points if p['clock'] == SERVER])
    for s in starts:   # 기동 직전 '계획 재기동 의도'가 있으면 계획으로, 아니면 미확정
        intents = [e for e in events if e['kind'] == 'PLANNED_RESTART_INTENT' and 0 <= s['at'] - e['at'] <= tl.get('intent_max_lead_seconds', 120)]
        s['planned'] = ('PLANNED(%s)' % intents[-1]['src']) if intents else UNCONFIRMED
    anchors = lease_anchors(points, events, starts, rule)
    ivs = proven_lease(anchors, starts, rule)
    row_ivs, row_report = row_intervals(points, starts, rule)   # r5
    if row_ivs:
        ivs = merge_ivs(ivs + row_ivs)
    if tl.get('alive_cut'):
        ivs = cut_to_alive(ivs, points, starts)                # r5: 기동별 생존 근거 밖은 입증하지 않는다
    in_win = [p for p in points if w0 <= p['at'] < w1 and p['clock'] == SERVER]
    last_obs = in_win[-1]['at'] if in_win else None
    cuts = {w0, w1}
    cuts |= {s['at'] for s in starts if w0 < s['at'] < w1}
    cuts |= {e['at'] for e in events if w0 < e['at'] < w1 and e['kind'] in
             ('LEASE_FIRST_GRANT', 'SOURCE_SWITCH_INTENT', 'PREVIOUS_MONITOR_BLOCK_MARKER', 'USER_APPROVAL', 'MONITOR_RUN_LOCK',
              'PREVIOUS_MONITOR_HOLD')}
    cuts |= {x for iv in ivs for x in (iv['start'], iv['end']) if w0 < x < w1}
    if last_obs is not None and last_obs < w1:
        cuts.add(last_obs)
    cuts = sorted(cuts)
    segs = []
    for a, b in zip(cuts, cuts[1:]):
        segs.append(segment(a, b, points, events, starts, ivs, last_obs))
    # 같은 성질의 이웃 구간은 합친다(경계 사건이 없는 칸 나눔 방지)
    merged = []
    for s in segs:
        if merged and same_kind(merged[-1], s):
            m = merged[-1]
            m['end'] = s['end']
            m['seconds'] = round(m['seconds'] + s['seconds'], 3)
            m['lease_proven_seconds'] = round(m['lease_proven_seconds'] + s['lease_proven_seconds'], 3)
            for k in ('no_lease_points', 'valid_points', 'points'):
                m[k] += s[k]
            m['max_point_gap_seconds'] = gap(m, points)
            m['dyn94'] = orders_span(m, points, 'dyn94', tl)
            m['live203'] = live_span(m, points)
            m['input_guard'] = guard_span(m, points)
            m['monitors'] = monitors_span(m, points)
            m['sources_seen'] = sorted({p['source'] for p in points if m['start'] <= p['at'] < m['end'] and p['source']})
            m['events'] += s['events']
        else:
            merged.append(s)
    for s in merged:
        s['start_kst'], s['end_kst'] = kst(s['start']), kst(s['end'])
        if quiet:   # r5
            s['scans'] = scans_span(s, quiet)
    res = {'target': target, 'window': tl['window'], 'renew_rule': rule, 'inputs': list(inputs), 'unclocked_points': unclocked,
           'container_starts': [dict(s, at_kst=kst(s['at'])) for s in starts if s['at'] < w1],
           'lease_proven': [dict(iv, start_kst=kst(iv['start']), end_kst=kst(iv['end'])) for iv in ivs if iv['end'] > w0 and iv['start'] < w1],
           'events': [dict(e, at_kst=kst(e['at'])) for e in events if w0 <= e['at'] < w1],
           'segments': merged, 'totals': totals(merged, points, w0, w1, last_obs, tl),
           'needed': needed(merged, tl)}
    if row_report:   # r5 — 원천이 있을 때만 칸을 더한다(r4 원천의 결과는 r4 와 같다)
        res['lease_rows'] = row_report
    if quiet:
        res['scan'] = scan_overview(quiet)
        rng = scan_ranges(quiet, w0, w1)   # r9: 11칸 원천이 있을 때만
        if rng is not None:
            res['scan']['ranges'] = rng
    return res


def _scan_window(quiet):
    """개요 표시용 처음~끝. r8: 시각 결함·역전 창은 뺀다(끊김은 log_window_gaps_kst 로 따로 적는다)."""
    ws = [e for e in _windows(quiet) if window_defect(e) is None]
    return (min(e['first'] for e in ws), max(e['last'] for e in ws)) if ws else None


def scans_span(s, quiet):
    """r5: 구간 안 #94 스캔 회차. 로그 창이 구간을 다 덮지 않으면 덮인 부분만 말하고 나머지는 미수집으로 적는다.
    r8: 덮음은 min~max 가 아니라 유효 창 합집합으로 잰다."""
    ws = _windows(quiet)
    merged, _ = window_union(ws)
    reach = merged + [[w['first'], w['last']] for w in ws if w.get('scan_section') and window_defect(w) is None]
    if not any(f < s['end'] and l_ >= s['start'] for f, l_ in reach):
        return UNCOLLECTED
    errs, _ = window_gaps(ws, s['start'], s['end'])   # r7
    if errs:
        return UNCOLLECTED + '(%s)' % ', '.join(errs)
    unplaced = [r for w in ws if _touches(w, s['start'], s['end']) for r in w.get('unplaced', ())]
    covered = covered_seconds(merged, s['start'], s['end'])
    inner_gaps = [_gap_text(g0, g1, ' ~ ') for g0, g1, between in uncovered(merged, s['start'], s['end']) if between]
    allsc = [e for e in quiet if e['kind'] == 'SCAN']
    dups = dup_ats(allsc)
    sc = [e for e in allsc if s['start'] <= e['at'] < s['end']]
    tot, miss = {}, {}
    for e in sc:
        iss = scan_issue(e, dups)
        for k, v in e['metrics'].items():
            if metric_known(e, k, iss) is not None:
                tot[k] = tot.get(k, 0) + v
        for k in (dict.fromkeys(e.get('fields', SCAN_METRICS) + tuple(e['metrics'])) if ALL in iss else iss):   # r9: 11칸 행은 11칸 모두, 한 칸 한 번
            miss[k] = miss.get(k, 0) + 1
    if unplaced:
        for k in SCAN_METRICS + tuple(tot) + tuple(dict.fromkeys(f for w in ws if w.get('parser') and _touches(w, s['start'], s['end'])
                                                                for f in w.get('fields', SCAN11_FIELDS))):   # v3: 12칸 창이면 평가원장차단도
            miss.setdefault(k, 0)
    extra = '시각 불명 %d행' % len(unplaced) if unplaced else ''
    for k in miss:
        tot[k] = _partial(tot.get(k, 0), miss[k], extra)
    if any('fields' in e for e in sc):   # r9: 11칸 행과 5칸 행이 섞이면 추가 6칸은 5칸 행만큼 미수집(0 으로 채우지 않음)
        for k in LEGACY_ONLY_MISSING:
            n5 = sum(1 for e in sc if 'fields' not in e and k not in e['metrics'])
            if n5:
                part = tot.get(k, 0)
                tot[k] = UNCOLLECTED + '(5칸 원천 %d회차, %s 부분합 %s)' % (
                    n5, '11·12칸' if any(LEDGER in e.get('fields', ()) for e in sc) else '11칸', part)
    if any(LEDGER in e.get('fields', ()) for e in sc):   # v3: 11칸 이하 회차의 평가원장차단은 미수집(0 으로 채우지 않음)
        n11 = sum(1 for e in sc if LEDGER not in e.get('fields', ()))
        if n11:
            tot[LEDGER] = UNCOLLECTED + '(11칸 이하 원천 %d회차, 12칸 부분합 %s)' % (n11, tot.get(LEDGER, 0))
    known_yes, unknown = [], []
    for e in sc:
        st = eval_state(e, scan_issue(e, dups))   # r9: 11칸 행은 BUY 관문 7칸·칸 없는 BUY 까지 본다
        if st:
            known_yes.append(e)
        elif st is None:
            unknown.append(e)
    ndup = sum(1 for e in sc if e['at'] in dups)
    n_scans = len(sc) if not (ndup or unplaced) else UNCONFIRMED + '(시각 확인 행 %d%s%s)' % (
        len(sc), ', 같은 시각 중복 %d행' % ndup if ndup else '', ', ' + extra if extra else '')
    n_eval = len(known_yes) if not (unknown or unplaced) else UNCONFIRMED + '(확인 %d, 판정 불가 %d회차%s)' % (
        len(known_yes), len(unknown), ', ' + extra if extra else '')
    keep = {id(e) for e in known_yes + unknown}
    shown = [e for e in sc if id(e) in keep]   # 원래 순서 유지
    out = {'log_covered_seconds': round(covered, 3), 'log_covers_all': covered >= s['end'] - s['start'] - 1e-6,
           'scans': n_scans, 'scans_with_evaluation': n_eval, 'metric_sums': tot,
           'evaluation_scans_kst': ['%s 대상%s %s%s' % (kst(e['at']), UNCOLLECTED if e.get('watched_invalid') else e['watched'],
                                                     ' '.join('%s%s' % kv for kv in e['metrics'].items()),
                                                     ' [결측 %s]' % ','.join('%s:%s' % kv for kv in scan_issue(e, dups).items())
                                                     if scan_issue(e, dups) else '')
                                    for e in shown]}
    if inner_gaps:   # r8
        out['log_gaps_kst'] = inner_gaps
    defects = _defect_lines(sc, dups, unplaced)
    if defects:
        out['scan_defects'] = defects
    return out


def scan_overview(quiet):
    win = _scan_window(quiet)
    guards = [e for e in quiet if e['kind'] == 'INPUT_GUARD_LAST_LOG']
    allsc = [e for e in quiet if e['kind'] == 'SCAN']
    ws = _windows(quiet)
    errs = ['%s dyn94_scans %s' % (w['src'], w['scan_section']) for w in ws if w.get('scan_section')]   # r7
    unplaced = [r for w in ws for r in w.get('unplaced', ())]
    dups = dup_ats(allsc)
    ndup = sum(1 for e in allsc if e['at'] in dups)
    if errs:
        n_scans = UNCOLLECTED + '(%s)' % ', '.join(errs)
    elif win is None and not allsc:
        n_scans = UNCOLLECTED + '(로그 창 미수집)'
    elif ndup or unplaced:
        n_scans = UNCONFIRMED + '(시각 확인 행 %d%s%s)' % (len(allsc), ', 같은 시각 중복 %d행' % ndup if ndup else '',
                                                    ', 시각 불명 %d행' % len(unplaced) if unplaced else '')
    else:
        n_scans = len(allsc)
    merged, bad = window_union(ws)   # r8
    defects = errs + bad + _defect_lines(allsc, dups, unplaced)
    res = _scan_overview_body(win, guards, n_scans)
    if len(merged) > 1:
        res['log_window_gaps_kst'] = [_gap_text(merged[i][1], merged[i + 1][0], ' ~ ') for i in range(len(merged) - 1)]
    if defects:
        res['scan_defects'] = defects
    return res


def _mark_partial(x, why):
    """r9: 범위를 다 덮지 못한 scans_span 결과 → 회차·합을 '미확정(부분합 …, why)' 로. 이미 문자열인 칸은 그대로."""
    if not isinstance(x, dict) or x['log_covers_all']:
        return x
    y = dict(x)
    y['scans'] = UNCONFIRMED + '(로그 회차 부분 %s, %s)' % (x['scans'], why) if isinstance(x['scans'], int) else x['scans']
    y['scans_with_evaluation'] = (UNCONFIRMED + '(부분 %s, %s)' % (x['scans_with_evaluation'], why)
                                  if isinstance(x['scans_with_evaluation'], int) else x['scans_with_evaluation'])
    y['metric_sums'] = {k: (UNCONFIRMED + '(부분합 %d, %s)' % (v, why) if isinstance(v, int) else v) for k, v in x['metric_sums'].items()}
    return y


def scan_ranges(quiet, w0, w1):
    """r9: 11칸 원천이 있을 때만. 컨테이너별 [기동, 마지막 읽기] 안의 실제 로그 창 합과 창 밖 미수집, 하루 창 전체의 부분합을 나눈다."""
    ws = [w for w in _windows(quiet) if w.get('parser')]
    if not ws:
        return None
    out = {'unit': ('11칸 값은 코인별 사건 수다. 회차는 "SCANNING 완료: 진입 조건 없음" 로그 줄 수이며 BUY 진입 회차는 이 줄을 찍지 않는다.'),
           'containers': []}
    if any(LEDGER in w.get('fields', ()) for w in ws):   # v3
        out['ledger_blocked_meaning'] = ('평가원장차단은 평가 시도 원장 청구가 막혀 전략 평가를 하지 않은 코인 사건 수다. 전략 HOLD 가 아니고 '
                                         'DB 오류 건수도 아니다(대기시간 초과·작업자 경합 포함). 11칸 원천 회차에는 미수집이다. '
                                         '12칸 행의 칸 없는 코인 사건은 감시 − 12칸 합이다.')
    for c in sorted({w.get('container_started') for w in ws}, key=lambda v: (v is None, v or 0)):
        cw = [w for w in ws if w.get('container_started') == c]
        srcs = {w['src'] for w in cw}
        sub = cw + [e for e in quiet if e['kind'] == 'SCAN' and e['src'] in srcs]
        merged, bad = window_union(cw)
        reads = [w['read_at'] for w in cw if w.get('read_at') is not None]
        row = {'container_started_kst': kst(c) if c is not None else UNCOLLECTED + '(기동 시각 없음)',
               'last_read_kst': kst(max(reads)) if reads else UNCOLLECTED,
               'log_windows_kst': [[kst(f), kst(l_)] for f, l_ in merged] or UNCOLLECTED}
        errs = ['%s dyn94_scans %s' % (w['src'], w['scan_section']) for w in cw if w.get('scan_section')]
        if errs or not merged:
            row['in_log_windows'] = UNCOLLECTED + '(%s)' % ', '.join(errs + bad or ['로그 창 미수집'])
        else:
            x = scans_span({'start': merged[0][0], 'end': merged[-1][1] + 1e-3}, sub)   # 끝 줄 시각의 회차까지 넣는다
            if isinstance(x, dict):   # 범위가 창 처음~끝이므로 덮지 못한 곳은 창 사이 공백뿐이다
                x['log_covered_seconds'] = round(covered_seconds(merged, merged[0][0], merged[-1][1]), 3)
                x['log_covers_all'] = len(merged) == 1
            row['in_log_windows'] = _mark_partial(x, '로그 창 사이 공백')
            if c is not None and reads:
                row['outside_log_in_container'] = ['%s %s' % (_gap_text(g0, g1, ' ~ '), UNCOLLECTED)
                                                   for g0, g1, _ in uncovered(merged, c, max(reads)) if g1 - g0 > 1e-6]
            res = [(e, residual(e, scan_issue(e, dup_ats([x for x in sub if x['kind'] == 'SCAN'])))) for e in sub if e['kind'] == 'SCAN']
            known = [r for _, r in res if r is not None]
            row['coin_events_without_field'] = {
                'sum': sum(known), 'rows_positive': sum(1 for r in known if r > 0), 'rows_known': len(known),
                'rows_unknown': len(res) - len(known),
                'meaning': '감시 수 − 11칸 합(완전 행만). 원문상 관문 칸 없이 후보가 됐다가 진입 한도로 빠진 BUY 로 보인다'}
        out['containers'].append(row)
    merged, _ = window_union(_windows(quiet))
    holes = '; '.join(_gap_text(g0, g1, ' ~ ') for g0, g1, _ in uncovered(merged, w0, w1)) if merged else '전체'
    day = scans_span({'start': w0, 'end': w1}, quiet)
    out['day'] = {'range_kst': [kst(w0), kst(w1)], 'log_uncollected_kst': holes or '없음',
                  'scans': _mark_partial(day, '로그 미수집 ' + holes) if isinstance(day, dict) else day}
    out['denominators'] = {
        'no_entry_log_rows': '위 회차 칸(진입 조건 없음 줄만)',
        'all_scan_ticks': UNCONFIRMED + '(BUY 진입 회차는 이 줄을 찍지 않는다 — 진입 회차 원천 없음)',
        'buy_signals': UNCONFIRMED + '(진입 회차의 BUY 미포함, 진입 한도로 빠진 BUY 는 칸 없음. 7개 관문 칸 합은 차단된 BUY 사건 수일 뿐 0/전체가 아니다)',
        'strategy_evaluation_denominator': UNCONFIRMED + '(strategy_log 원천 없음 — 로그 회차·코인 사건 수로 대신하지 않는다)'}
    return out


def _scan_overview_body(win, guards, n_scans):
    return {'log_window_kst': [kst(win[0]), kst(win[1])] if win else UNCOLLECTED,
            'scans': n_scans,
            'input_guard_last_logs': [{'at_kst': kst(g['at']), 'key': g['key'], 'state': g['state'], 'problem': g['problem'],
                                       'missing': g['missing'], 'allowed': g['allowed'], 'in_watchlist_at_read': g['in_watchlist_at_read']}
                                      for g in sorted(guards, key=lambda g: g['at'])],
            'note': ('스캔 지표는 로그 회차 합이다. 캔들부족은 이력 부족·최신성/결측 차단 혼합(원인 미분리), 캔들미갱신은 같은 H1 봉 중복 평가 건너뜀이다. '
                     '입력 경보는 마지막 로그 기록이며 매 회차 판정이 아니다. 목록 포함 여부는 읽기 시점 저장 목록 기준이다.')}


def segment(a, b, points, events, starts, ivs, last_obs):
    cur, _ = boot_window(starts, a)
    inside = [p for p in points if a <= p['at'] < b and p['clock'] == SERVER]
    proven = overlap(a, b, ivs)
    if last_obs is None or a >= last_obs:
        lease = 'UNOBSERVED_AFTER_LAST_POINT' if proven < (b - a) else 'LEASE_PROVEN'
    elif proven >= (b - a) - 1e-6:
        lease = 'LEASE_PROVEN'
    elif proven > 0:
        lease = 'LEASE_PROVEN_PARTIAL'
    elif any((p['lease'] or {}).get('valid') is False for p in inside):
        lease = 'NO_LEASE_AT_POINTS'
    elif inside:
        lease = 'LEASE_STATE_NOT_IN_POINTS'
    else:
        lease = 'UNOBSERVED_GAP'
    s = {'start': a, 'end': b, 'seconds': round(b - a, 3),
         'boot': (cur or {}).get('boot', UNCOLLECTED), 'container_started': kst((cur or {}).get('at', UNCOLLECTED)),
         'image': (cur or {}).get('image', UNCOLLECTED), 'container_planned': (cur or {}).get('planned', UNCOLLECTED),
         'lease': lease, 'lease_proven_seconds': round(proven, 3),
         'points': len(inside), 'no_lease_points': sum(1 for p in inside if (p['lease'] or {}).get('valid') is False),
         'valid_points': sum(1 for p in inside if (p['lease'] or {}).get('valid') is True),
         'sources_seen': sorted({p['source'] for p in inside if p['source']}),
         'events': [{'at_kst': kst(e['at']), 'kind': e['kind']} for e in events if a <= e['at'] < b]}
    s['max_point_gap_seconds'] = gap(s, points)
    s['monitors'] = monitors_span(s, points)
    s['dyn94'] = orders_span(s, points, 'dyn94', None)
    s['live203'] = live_span(s, points)
    s['input_guard'] = guard_span(s, points)
    return s


def same_kind(x, y):
    return (x['lease'] == y['lease'] and x['boot'] == y['boot'] and x['container_started'] == y['container_started']
            and not y['events'] and x['lease'] != 'LEASE_PROVEN_PARTIAL')


def gap(s, points):
    ts_ = [s['start']] + [p['at'] for p in points if s['start'] <= p['at'] < s['end'] and p['clock'] == SERVER] + [s['end']]
    return round(max(b - a for a, b in zip(ts_, ts_[1:])), 3)


def monitors_span(s, points):
    """구간 안 관측의 감시(주/보조 PID·생존·manifest). 러너 생존은 따로 적고 감시 종료 판단에 쓰지 않는다."""
    seen = {}
    for p in points:
        m = p['monitor']
        if m and s['start'] <= p['at'] < s['end']:
            k = (m['primary_pid'], m['watchdog_pid'])
            x = seen.setdefault(k, {'primary_pid': k[0], 'watchdog_pid': k[1], 'phases': set(), 'primary_alive': set(),
                                    'watchdog_alive': set(), 'runner_alive': set(), 'manifest': set(), 'points': 0})
            x['phases'].add(m['phase'])
            x['primary_alive'].add(m['primary_alive'])
            x['watchdog_alive'].add(m['watchdog_alive'])
            x['runner_alive'].add(m['runner_alive'])
            if m['manifest']:
                x['manifest'].add(m['manifest'])
            x['points'] += 1
    out = []
    for x in seen.values():
        out.append({k: (sorted(UNCOLLECTED if i is None else str(i) for i in v) if isinstance(v, set) else v) for k, v in x.items()})
    return out or UNCOLLECTED


def orders_span(s, points, key, tl):
    ps = [p for p in points if s['start'] <= p['at'] < s['end'] and p[key] and p[key].get('orders') is not None]
    if not ps:
        return UNCOLLECTED
    epochs = sorted({str(p[key].get('started_epoch')) for p in ps if p[key].get('started_epoch') is not None})
    return {'started_epochs': epochs or [UNCOLLECTED], 'statuses': sorted({str(p[key].get('status')) for p in ps}),
            'lifetime_orders_first': ps[0][key]['orders'], 'lifetime_orders_last': ps[-1][key]['orders'],
            'first_at_kst': kst(ps[0]['at']), 'last_at_kst': kst(ps[-1]['at'])}


def live_span(s, points):
    ps = [p for p in points if s['start'] <= p['at'] < s['end'] and p['live203']]
    if not ps:
        return UNCOLLECTED
    return {'statuses': sorted({str(p['live203'].get('status')) for p in ps}),
            'lifetime_orders': sorted({p['live203'].get('orders') for p in ps if p['live203'].get('orders') is not None}) or [UNCOLLECTED],
            'points': len(ps)}


def guard_span(s, points):
    ps = [p for p in points if s['start'] <= p['at'] < s['end'] and p['input_guard']]
    if not ps:
        return UNCOLLECTED
    out = {}
    for p in ps:
        g = p['input_guard']
        out.setdefault(g['key'], {}).setdefault(str(g['status']), 0)
        out[g['key']][str(g['status'])] += 1
    return out


def totals(segs, points, w0, w1, last_obs, tl):
    sec = lambda f: round(sum(s['seconds'] for s in segs if f(s)), 3)
    d94 = [p for p in points if w0 <= p['at'] < w1 and p['clock'] == SERVER and p['dyn94'] and p['dyn94'].get('orders') is not None]
    epochs = sorted({str(p['dyn94'].get('started_epoch')) for p in d94 if p['dyn94'].get('started_epoch') is not None})
    if not d94:
        new_orders = UNCOLLECTED
    elif len(epochs) != 1:
        new_orders = UNCONFIRMED + ' — 관측 사이 started_epoch 가 바뀌었다'
    elif not tl.get('order_rows_retained_basis'):
        new_orders = UNCONFIRMED + ' — 주문 행 보존 근거 미기재'
    else:
        new_orders = {'between': [kst(d94[0]['at']), kst(d94[-1]['at'])],
                      'count': d94[-1]['dyn94']['orders'] - d94[0]['dyn94']['orders'],
                      'outside': '첫 관측 전·마지막 관측 뒤는 미수집'}
    pairs = {(p['monitor']['primary_pid'], p['monitor']['watchdog_pid']) for p in points
             if w0 <= p['at'] < w1 and p['clock'] == SERVER and p['monitor']}
    if len(epochs) == 1:
        continuity = {'started_epoch': epochs[0], 'started_kst': kst(float(epochs[0])), 'monitor_pairs_seen': len(pairs),
                      'class': 'SAME_EXECUTION' + ('_ACROSS_MONITORS(승계 — 새 세션·새 주문 아님)' if len(pairs) > 1 else '')}
    else:
        continuity = UNCONFIRMED if epochs else UNCOLLECTED
    return {'window_seconds': round(w1 - w0, 3), 'dyn94_execution': continuity, 'observed_until_kst': kst(last_obs) if last_obs else UNCOLLECTED,
            'lease_proven_seconds': round(sum(s['lease_proven_seconds'] for s in segs), 3),
            'no_lease_at_points_seconds': sec(lambda s: s['lease'] == 'NO_LEASE_AT_POINTS'),
            'unobserved_gap_seconds': sec(lambda s: s['lease'] == 'UNOBSERVED_GAP'),
            'after_last_point_seconds': sec(lambda s: s['lease'] == 'UNOBSERVED_AFTER_LAST_POINT'),
            'dyn94_started_epochs': epochs or UNCOLLECTED,
            'dyn94_new_order_rows': new_orders,
            'container_starts_in_window': sum(1 for p in container_starts([q for q in points if q['clock'] == SERVER]) if w0 <= p['at'] < w1),
            'note': '유효 운용은 임대 입증 구간만이다. 무임대 관측·관측 공백은 전략 무신호·결함으로 분류하지 않는다.'}


def needed(segs, tl):
    out = []
    kinds = ('UNOBSERVED_GAP', 'UNOBSERVED_AFTER_LAST_POINT', 'NO_LEASE_AT_POINTS', 'LEASE_PROVEN_PARTIAL')
    if tl.get('needed_per_range'):   # r5: 상태가 점에 없는 구간도 목록에 넣고, 구간 epoch 범위를 붙인다
        kinds += ('LEASE_STATE_NOT_IN_POINTS',)
    for s in segs:
        if s['lease'] in kinds:
            need = tl.get('lease_log_hint', 'lease.jsonl(at, ok, first_grant, code) — 해당 구간 감시기 출력')
            if tl.get('needed_per_range'):
                need += ' — at %d ~ %d' % (math.floor(s['start']), math.ceil(s['end']))
            out.append({'range_kst': [s['start_kst'] if 'start_kst' in s else kst(s['start']), kst(s['end'])], 'lease': s['lease'],
                        'need': need})
    return out


def to_markdown(t):
    head = ('| 구간(KST) | 초 | 기동·boot·이미지 | 계획 재기동 | source(관측) | 감시 주/보조 PID·생존·manifest·러너 | 임대 | 입증 초 | 관측점(무임대/유효/전체)·최대 공백 '
            '| #94 started_epoch·상태·수명주문(처음→끝) | #203 상태·수명주문 | 입력 경보 | 사건 |\n|' + '---|' * 13)
    rows = []
    for s in t['segments']:
        mons = s['monitors']
        mon = UNCOLLECTED if not isinstance(mons, list) else '; '.join(
            '%s/%s 생존%s/%s 러너%s %s' % (m['primary_pid'], m['watchdog_pid'], ','.join(m['primary_alive']), ','.join(m['watchdog_alive']),
                                          ','.join(m['runner_alive']), (m['manifest'][0][:8] if m['manifest'] else 'manifest ' + UNCOLLECTED)) for m in mons)
        d = s['dyn94']
        dyn = UNCOLLECTED if not isinstance(d, dict) else '%s %s %s→%s' % (','.join(d['started_epochs']), ','.join(d['statuses']),
                                                                       d['lifetime_orders_first'], d['lifetime_orders_last'])
        l = s['live203']
        live = UNCOLLECTED if not isinstance(l, dict) else '%s 주문%s' % (','.join(l['statuses']), ','.join(map(str, l['lifetime_orders'])))
        g = s['input_guard']
        guard = UNCOLLECTED if not isinstance(g, dict) else '; '.join('%s %s' % (k, ' '.join('%s%d' % kv for kv in sorted(v.items()))) for k, v in g.items())
        boot = s['boot'][:8] if isinstance(s['boot'], str) and s['boot'] not in (UNCOLLECTED, UNCONFIRMED) else s['boot']
        img = s['image'][7:15] if isinstance(s['image'], str) and s['image'].startswith('sha256:') else s['image']
        rows.append('| %s ~ %s | %s | %s %s %s | %s | %s | %s | %s | %s | %d/%d/%d · %s초 | %s | %s | %s | %s |' % (
            s['start_kst'], s['end_kst'], s['seconds'], s['container_started'], boot, img, s['container_planned'],
            ','.join(x[:8] for x in s['sources_seen']) or UNCOLLECTED, mon, s['lease'], s['lease_proven_seconds'],
            s['no_lease_points'], s['valid_points'], s['points'], s['max_point_gap_seconds'], dyn, live, guard,
            ', '.join('%s %s' % (e['at_kst'], e['kind']) for e in s['events']) or '-'))
    tt = t['totals']
    lines = ['## 운용 구간 — %s (%s ~ %s)' % (t['target'], t['window'][0], t['window'][1]), '', head] + rows + [
        '', '- 임대 입증 합계 %s초 · 무임대 관측 구간 %s초 · 관측 공백 %s초 · 마지막 관측 뒤 %s초(관측 끝 %s)' % (
            tt['lease_proven_seconds'], tt['no_lease_at_points_seconds'], tt['unobserved_gap_seconds'], tt['after_last_point_seconds'],
            tt['observed_until_kst']),
        '- #94 실행: %s · 관측 사이 새 주문 행: %s' % (tt['dyn94_execution'], tt['dyn94_new_order_rows']),
        '- 창 안 backend 기동 %s회(Docker 자동 재시작 횟수와 무관)' % tt['container_starts_in_window'],
        '- 임대 입증 근거: ' + '; '.join('%s~%s boot %s %s' % (iv['start_kst'], iv['end_kst'], str(iv['boot'])[:8], ','.join(iv['basis']))
                                     for iv in t['lease_proven']),
        '- 시계 축 불명으로 입증에서 뺀 관측: %s' % (len(t['unclocked_points']) or '없음'),
        '- ' + tt['note'], '', '### 구간 원천 추가 필요', ''] + [
        '- %s ~ %s (%s): %s' % (n['range_kst'][0], n['range_kst'][1], n['lease'], n['need']) for n in t['needed']]
    lines += _md_r5(t)
    return '\n'.join(lines) + '\n'


def _md_r5(t):
    """r5 칸이 있을 때만 붙인다."""
    out = []
    if 'lease_rows' in t:
        out += ['', '### 임대 갱신 행(lease.jsonl 선택 필드)', '', '| 작업 | 행(ok) | 처음~끝 | 최초부여 행 | 간격 최소/최대 초 | 쓴 행 | 판정 |', '|---|---|---|---|---|---|---|']
        for job, r in t['lease_rows'].items():
            out.append('| %s | %d(%d) | %s ~ %s | %s | %s / %s | %s | %s |' % (
                job, r['rows'], r['ok'], r['first_kst'], r['last_kst'], ','.join(r['first_grant_rows']) or '-',
                r['min_gap_seconds'], r['max_gap_seconds'], r.get('rows_used', 0), r['verdict']))
    if 'scan' in t:
        sc = t['scan']
        out += ['', '### #94 스캔 회차(현 기동 로그 %s ~ %s%s, 회차 %s)' % (
                    sc['log_window_kst'][0], sc['log_window_kst'][1],
                    ', 창 사이 공백 ' + '; '.join(sc['log_window_gaps_kst']) if 'log_window_gaps_kst' in sc else '', sc['scans'])
                if isinstance(sc['log_window_kst'], list) else '### #94 스캔 회차(로그 창 미수집)', '',
                '| 구간(KST) | 로그 덮음 | 회차 | 평가 있는 회차 | 지표 합 | 평가 회차 |', '|---|---|---|---|---|---|']
        defects = []
        for s in t['segments']:
            x = s.get('scans', UNCOLLECTED)
            if not isinstance(x, dict):
                if isinstance(x, str) and x != UNCOLLECTED:   # r7: 원천 구역 결측 — 0 으로 그리지 않고 사유를 쓴다
                    out.append('| %s ~ %s | %s | | | | |' % (s['start_kst'], s['end_kst'], x))
                continue
            out.append('| %s ~ %s | %s | %s | %s | %s | %s |' % (
                s['start_kst'], s['end_kst'], '전체' if x['log_covers_all'] else '일부 %s초%s' % (
                    x['log_covered_seconds'], '(공백 %s)' % '; '.join(x['log_gaps_kst']) if 'log_gaps_kst' in x else ''), x['scans'],
                x['scans_with_evaluation'], ' '.join('%s%s' % kv for kv in x['metric_sums'].items()) or '-',
                '; '.join(x['evaluation_scans_kst']) or '-'))
            defects += [d for d in x.get('scan_defects', ()) if d not in defects]
        defects += [d for d in sc.get('scan_defects', ()) if d not in defects]
        out += ['', '- 로그 창 밖 구간은 스캔 미수집이다(표에 없음).', '- 입력 경보 마지막 기록: ' + ('; '.join(
            '%s %s %s 결측%s/허용%s 목록%s' % (g['at_kst'], g['key'], g['state'], g['missing'], g['allowed'],
                                          {True: '안', False: '밖'}.get(g['in_watchlist_at_read'], g['in_watchlist_at_read']))
            for g in sc['input_guard_last_logs']) or '없음'), '- ' + sc['note']]
        if defects:   # r7
            out.append('- **스캔 지표 결측(0 으로 바꾸지 않음, 해당 칸 부분합만)**: ' + '; '.join(defects))
        if 'ranges' in sc:   # r9
            out += _md_r9(sc['ranges'])
    if 'decisions' in t:
        d = t['decisions']
        out += ['', '### 평가·차단·주문 분모(strategy_log·order 서버 집계)', '',
                '| 범위(KST) | 세션 | BUY | SELL | HOLD | 기타 | 실행표시 | 차단사유 행 |', '|---|---|---|---|---|---|---|---|']
        for k, v in d['day'].items():
            sg_ = _sig3(v['signals'])
            out.append('| %s ~ %s | %s | %s | %s | %s | %s | %s | %s |' % (d['day_range_kst'][0], d['day_range_kst'][1], k, sg_['BUY'], sg_['SELL'],
                                                                     sg_['HOLD'], v['other_signals'] or '-', v['marked_executed'], v['has_block_reason']))
        a = d['after_split']
        as_ = _sig3(a['signals'])
        out.append('| %s ~ %s (%s) | %s | %s | %s | %s | %s | - | - |' % (a['range_kst'][0], a['range_kst'][1], a['label'], a['session'],
                                                                     as_['BUY'], as_['SELL'], as_['HOLD'], a['other_signals'] or '-'))
        b = d['before_split_derived']
        if isinstance(b['signals'], dict):
            out.append('| %s ~ %s (차감) | %s | %d | %d | %d | - | - | - |' % (b['range_kst'][0], b['range_kst'][1], b['session'],
                                                                         b['signals']['BUY'], b['signals']['SELL'], b['signals']['HOLD']))
        else:
            out.append('| 인수 전(차감) | %s | %s | | | | | |' % (b['session'], b['signals']))
        out += ['', '| 세션 | 평가 | 보호·실행 차단(사유) | 임대·한도 차단 | 주문 의도(order 행) | 외부 제출·체결·청산 | 정산 |', '|---|---|---|---|---|---|---|']
        for k, s in d['stages'].items():
            out.append('| %s | %s | %s | %s | %s | %s | %s |' % (k, (' '.join('%s%d' % kv for kv in s['평가'].items()) if isinstance(s['평가'], dict) else s['평가']),
                                                         s['보호·실행 차단(사유)'], s['임대·한도 차단'], s['주문 의도(order 행)'],
                                                         s['외부 제출·체결·청산'], s['정산']))
        x = d['log_vs_db_after_split']
        out += ['', '- 차단 사유 범위 %s ~ %s, 행 수 대조: %s' % (d['blocks_range_kst'][0], d['blocks_range_kst'][1],
                                                         ', '.join('%s %s' % kv for kv in d['blocks_check'].items())),
                '- 인수 뒤 로그 대 DB: ' + (x if not isinstance(x, dict) else 'HOLD 로그%s/DB%s · SELL 로그%s/DB%s (%s회차) → %s' % (
                    x['log_HOLD'], x['db_HOLD'], x['log_SELL'], x['db_SELL'], x['log_scans'], x['verdict'])
                    + (' · 스캔 지표 결측: ' + '; '.join(x['scan_defects']) if 'scan_defects' in x else '')),
                '- 새 주문 행: ' + ', '.join('%s %s' % (k, v['rows'] if isinstance(v, dict) else v) for k, v in d['new_order_rows'].items() if k in d['day'])
                + ' (%s ~ %s, %s)' % (d['new_order_rows']['range_kst'][0], d['new_order_rows']['range_kst'][1], d['new_order_rows']['basis'])]
        if isinstance(b['signals'], dict):
            out.append('- 차감 전제: ' + b['remaining_assumption'])
        out += ['- 코인별: ' + d['per_coin']] + ['- ' + n for n in d['notes']]
        if 'required_sections_uncollected' in d:   # r6
            out.append('- **필수 구역 미수집(0 으로 바꾸지 않음, 차감·대조 제외)**: ' + ', '.join(
                '%s %s' % kv for kv in d['required_sections_uncollected'].items()))
    return out


def _md_r9(r):
    def sums(x):
        if not isinstance(x, dict):
            return '로그 회차 %s' % x
        return '로그 회차 %s · 평가 회차 %s · %s' % (x['scans'], x['scans_with_evaluation'],
                                               ' '.join('%s%s' % kv for kv in x['metric_sums'].items()) or '-')
    out = ['', '### 11칸 원천 범위 구분(r9)', '', '- 단위: ' + r['unit']]
    for c in r['containers']:
        out.append('- 컨테이너 기동 %s ~ 마지막 읽기 %s · 로그 창 %s: %s' % (
            c['container_started_kst'], c['last_read_kst'],
            ', '.join('%s~%s' % tuple(w) for w in c['log_windows_kst']) if isinstance(c['log_windows_kst'], list) else c['log_windows_kst'],
            sums(c['in_log_windows'])))
        if c.get('outside_log_in_container'):
            out.append('  - 같은 컨테이너 로그 창 밖: ' + '; '.join(c['outside_log_in_container']))
        if 'coin_events_without_field' in c:
            x = c['coin_events_without_field']
            out.append('  - 칸 없는 코인 사건(감시 − 11칸 합): 합 %d, 양수 행 %d / 확인 행 %d, 확인 불가 행 %d' % (
                x['sum'], x['rows_positive'], x['rows_known'], x['rows_unknown']))
    dy = r['day']
    out.append('- 하루 %s ~ %s (로그 미수집 %s): %s' % (dy['range_kst'][0], dy['range_kst'][1], dy['log_uncollected_kst'],
                                                  sums(dy['scans']).replace(', 로그 미수집 ' + dy['log_uncollected_kst'], '')))
    d = r['denominators']
    out += ['- 분모: 전체 스캔 회차 %s · BUY 신호 %s · 전략 평가 분모 %s' % (d['all_scan_ticks'], d['buy_signals'],
                                                                   d['strategy_evaluation_denominator'])]
    return out


def _sig3(sig):
    """r6: 신호 칸이 미수집 문자열이면 세 칸 모두 그 표시로."""
    return sig if isinstance(sig, dict) else {'BUY': sig, 'SELL': '', 'HOLD': ''}
