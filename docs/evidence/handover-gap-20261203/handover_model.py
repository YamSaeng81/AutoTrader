"""계획 배포 인계(planned handover) 판정 설계 모형 — 운영 실행 불가.

이 파일은 설계안의 수용/거절 규칙을 순수 함수로 적은 것이다. 서버 경로·DB·API·docker·/proc 을 읽지 않고,
POST·임대·잠금 변경을 하지 않는다. 입력은 사람이 고정한 인계 기록(record), 1회 운영자 승인(approval),
실행 순간에 읽은 관측(observed)의 세 사전이다. 실제 러너 모드로 옮길 때 관측을 채우는 읽기는 기존 adopt 의
check_adopt_history 읽기(ADOPT_SQL·lease GET·control_procs·kernel boot·pins)와 같은 것을 쓴다.

consume() 만 파일 시스템을 쓰며, 시험의 임시 폴더에서 '같은 인계 동시 2회 실행 거절'을 보이기 위한 것이다.
기존 RUN-LOCK·BLOCKED-*·ADOPT-* 는 지우거나 고쳐 쓰지 않는다. 새 표지 두 개(HANDOVER-…, HANDOVER-APPROVAL-…)만
O_EXCL 로 만든다.
"""
import datetime
import hashlib
import json
import pathlib
import re

RECORD_SCHEMA = 'pair94-planned-handover/1'
APPROVAL_SCHEMA = 'pair94-handover-operator-approval/1'
SID = 94

# 이전 감시기의 종료로 승계를 허용하는 '계획된 핀/boot 전환' 사유(정확히 일치만). 그 밖은 모두 자동 승계 거절.
PLANNED_HOLD_REASONS = frozenset({
    'PIN_CHANGED',                                   # 감시기가 docker 핀 변화를 먼저 봄
    'WATCHDOG_PIN_CHANGED',                          # 보조 감시가 heartbeat 공백 뒤 핀 변화를 봄
    'LEASE_HALTED_PRODUCT_BOOT_NOT_ACCEPTED',        # 임대 갱신 직전 GET 의 제품 boot 변화
    'LEASE_HALTED_SUPERVISION_LEASE_BOOT_MISMATCH',  # 임대 POST 의 boot 거절
})
# 결정 D3(미정): 'PIN_CHANGED_BEFORE_STOP:CAP_READ_STALE' 같은 '재기동 중 읽기 공백이 먼저 보인 뒤 핀 재확인' 사유.
# 최소안은 받지 않는다(아래 집합이 비어 있음). 받기로 하면 접미 사유를 여기 정확히 적는다.
PLANNED_HOLD_PREFIXED = frozenset()

# 이전 출력 폴더에 하나라도 있으면 승계 거절 — 정지·비상정지 요청, 시작 취소, 보조 감시 발동, 정상/비정상 final.
FORBIDDEN_OUTPUT_MARKERS = ('sent-stop', 'sent-emergency-stop', 'cancel-start.flag', 'watchdog-fired.json', 'final.json')
RUNNER_BLOCK_REASON = 'RuntimeError:OBSERVER_UNCONFIRMED_FINAL'   # 러너가 살아 있다가 감시기 HOLD 를 본 경우의 차단 표지


def sha(b):
    return hashlib.sha256(b).hexdigest()


def canonical(obj):
    return (json.dumps(obj, sort_keys=True, indent=1, ensure_ascii=True) + '\n').encode('ascii')


def kst(text):
    dt = datetime.datetime.fromisoformat(text)
    if dt.utcoffset() != datetime.timedelta(hours=9):
        raise ValueError('NOT_KST')
    return dt


def planned_reason(r):
    if r in PLANNED_HOLD_REASONS:
        return True
    head, _, tail = r.partition(':')
    return bool(tail) and (head + ':' + tail) in PLANNED_HOLD_PREFIXED


def evaluate(record, approval, observed):
    """실패한 조건 이름 목록. 비어 있을 때만 수용. 판단에 필요한 값이 없거나 형식이 다르면 그 조건은 실패(거절)다."""
    failed = []

    def check(name, fn):
        try:
            ok = fn() is True
        except Exception:           # 값 누락·형식 불명은 거절 쪽
            ok = False
        if not ok:
            failed.append(name)

    d, ex, pr, lk, sc = (record.get(k) for k in ('deploy', 'execution', 'predecessor', 'locks', 'successor'))
    o = observed
    rec_sha = sha(canonical(record))

    # A. 기록·승인
    check('record_schema', lambda: record['schema'] == RECORD_SCHEMA)
    check('approval_bound_to_record', lambda: approval['schema'] == APPROVAL_SCHEMA and approval['handover_record_sha256'] == rec_sha
          and isinstance(approval['approver_statement'], str) and approval['approver_statement'].strip() != '')
    check('approval_after_hold_and_unexpired', lambda: kst(pr['hold_at_kst']) <= kst(approval['approved_at_kst'])
          <= o['now'] <= kst(approval['expires_at_kst'])
          and kst(approval['expires_at_kst']) - kst(approval['approved_at_kst']) <= datetime.timedelta(minutes=60))
    check('approval_not_consumed', lambda: o['approval_consumed'] is False)
    check('handover_not_done_before', lambda: o['handover_marker_exists'] is False)

    # B. 배포 기록: old→new 가 실제로 계획한 전환이고, 지금 실제 값이 new 와 같다
    check('deploy_changes_product_or_backend', lambda: d['old']['product_commit'] != d['new']['product_commit']
          or d['old']['backend'] != d['new']['backend'])
    check('deploy_old_matches_predecessor_config', lambda: d['old'] == pr['config_pins'])
    check('pins_now_new', lambda: o['pins'] == {'git': d['new']['product_commit'],
                                                'backend': dict(d['new']['backend'], running=True, restarts=0),
                                                'frontend': dict(d['new']['frontend'], running=True, restarts=0)})
    check('product_boot_now_new', lambda: o['product_boot_id'] == d['new']['product_boot_id'] != d['old']['product_boot_id'])
    check('kernel_boot_unchanged', lambda: o['kernel_boot_id'] == d['old']['kernel_boot_id'] == d['new']['kernel_boot_id'])
    check('successor_pin_is_new_monitor', lambda: sc['review_pin'] == d['new']['monitor_review_pin']
          and o['successor_review_pin'] == sc['review_pin'] and o['successor_registration_sha256'] == sc['registration_sha256'])

    # C. 이전 감시 종료 원인: 계획된 핀/boot 전환으로 생긴 HOLD 하나뿐
    check('predecessor_hold_reason_planned', lambda: planned_reason(pr['hold_reason'])
          and o['hold']['reason'] == pr['hold_reason'] and o['hold']['status'] == 'HOLD_NO_LEASE_OPERATOR_REVIEW')
    check('predecessor_hold_bytes_recorded', lambda: o['hold_sha256'] == pr['hold_sha256'] and o['error_sha256'] == pr['error_sha256'])
    check('predecessor_hold_in_deploy_window', lambda: kst(d['window']['begin_kst']) <= kst(pr['hold_at_kst'])
          <= kst(d['window']['end_kst']))
    check('predecessor_no_stop_or_final', lambda: not any(o['output_markers'][m] for m in FORBIDDEN_OUTPUT_MARKERS))
    check('predecessor_no_stop_sent', lambda: o['hold']['stop_sent_by_this_monitor'] is False)

    # D. 프로세스·임대: 이전 감시 전부 종료, 다른 제어 프로세스 0, 유효 임대 0
    check('predecessor_processes_dead', lambda: set(o['pids_alive']) == {pr['runner_pid'], pr['observer_pid'], pr['watchdog_pid']}
          and not any(o['pids_alive'].values()))
    check('no_other_control_process', lambda: o['control_procs'] == [])
    check('lease_view_contract', lambda: o['lease']['contract'] is True)
    check('no_valid_lease', lambda: o['lease']['no_valid'] is True)

    # E. 잠금·차단: 지우지 않고, 기록한 바이트 그대로이며, 새 차단이 하나도 없다
    check('run_lock_is_predecessor', lambda: o['run_lock_sha256'] == lk['run_lock_sha256'] and o['run_lock']['batch_name'] == pr['batch']
          and o['run_lock']['mode'] == 'adopt' and o['run_lock']['started_epoch'] == ex['started_epoch'])
    check('adopt_marker_is_this_execution', lambda: o['adopt_marker_name'] == 'ADOPT-DYNAMIC-94-' + ex['started_epoch']
          and o['adopt_marker_sha256'] == lk['adopt_marker_sha256'])
    check('blocked_exactly_recorded', lambda: o['blocked'] == lk['blocked'] and len(lk['blocked']) >= 1)
    check('blocked_reasons_planned', lambda: all(r in ('HOLD_NO_LEASE:' + pr['hold_reason'], RUNNER_BLOCK_REASON)
                                                 for r in o['blocked_reasons'].values())
          and set(o['blocked_reasons']) == set(lk['blocked'])
          and sum(r.startswith('HOLD_NO_LEASE:') for r in o['blocked_reasons'].values()) == 1)
    check('no_unknown_block_files', lambda: o['unknown_block_files'] == [])

    # F. 실행·보유: 같은 실행(started_epoch)이 RUNNING REAL, 무보유·무미결, 기록 뒤 새 주문 0
    t = o.get('dyn94') or {}
    check('same_execution_running_real', lambda: t['status'] == 'RUNNING' and t['mode'] == 'REAL'
          and str(t['started_epoch']) == ex['started_epoch'] and ex['session'] == {'kind': 'DYNAMIC', 'id': SID, 'trading_mode': 'REAL'})
    check('flat_settled', lambda: all(t[k] == 0 for k in ('active', 'fill_pending', 'open_positions', 'cleanup_pending')))
    check('no_order_since_record', lambda: t['order_ids'] == ex['dyn94_order_ids'])
    check('live215_not_running', lambda: o['live215']['status'] not in ('RUNNING', 'PAUSED'))
    check('live203_real', lambda: o['live203']['mode'] == 'REAL')
    return failed


def marker_names(record, approval):
    pr, ex = record['predecessor'], record['execution']
    return ('HANDOVER-%s-DYNAMIC-94-%s' % (pr['batch'], ex['started_epoch']),
            'HANDOVER-APPROVAL-' + sha(canonical(approval)))


def consume(block_dir, record, approval, holder):
    """수용 뒤 1회. 인계 표지 → 승인 소비 표지 순으로 O_EXCL 생성. 하나라도 이미 있으면 거절(동시 2회 중 하나만 통과).

    기존 RUN-LOCK 은 바이트 그대로 둔다. 새 보유자는 인계 표지 안에 이전 잠금 해시와 함께 적는다 — 그래서 RUN-LOCK 이 있는 한
    start/adopt 는 계속 거절되고, takeover 는 잠금 이름이 새 배치가 아니므로 거절된다(이후 승계도 이 인계 절차로만)."""
    block_dir = pathlib.Path(block_dir)
    h_name, a_name = marker_names(record, approval)
    body = json.dumps({'holder': holder, 'from_run_lock_sha256': record['locks']['run_lock_sha256'],
                       'record_sha256': sha(canonical(record))}, sort_keys=True)
    for name in (h_name, a_name):
        try:
            with (block_dir / name).open('x') as f:
                f.write(body + '\n')
        except FileExistsError:
            raise RuntimeError('HANDOVER_ALREADY_CONSUMED:' + name)
    return h_name, a_name
