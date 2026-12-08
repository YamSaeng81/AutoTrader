"""DYNAMIC#95 연속 운용 러너 후보 — 시작(start) 또는 인수(takeover) 1회. #203 은 제어하지 않는다. 세션을 만들지 않는다.

start    : 직전 배치(12-01 pair95-20261201-r1 등)가 COMPLETE·프로세스 종료·차단 없음이고 #95 가 STOPPED·미결0·보유0일 때
           감시기 armed → 보조 감시 준비 → #95 start POST 1회. 응답 불명이면 재요청하지 않고 cancel-start 표지로 넘긴다.
takeover : 직전 연속 배치의 감시기·보조 감시·러너가 모두 죽었고(서버 재부팅·프로세스 소실), final 이 없고, 정지·시작 불명
           표지가 없을 때만 새 감시기가 이미 RUNNING 인 #95 를 이어받는다. start/stop 을 보내지 않고 시작한다.
           감시기 준비가 실패하면 감시기가 #95 정지 1회(보유 청산)·차단을 남긴다 — 감시 없는 실행을 남기지 않는다.
           핀(Git·이미지·기동 시각)이 설정과 다르면 어떤 제어도 하지 않고 끝난다(검토하지 않은 코드에 요청하지 않음).

단일 실행: 배치 폴더 run-once, 배치 간 BLOCK_DIR/RUN-LOCK(자동 해제 없음). 인수는 잠금 보유자가 죽었음을 확인한 뒤
BLOCK_DIR/TAKEOVER-<직전 배치> 를 한 번만 만들고 잠금 내용을 바꾼다 — 같은 직전 배치를 두 번 인수하지 못한다.
OS 재부팅 뒤 자동 실행(서비스·cron) 등록은 하지 않는다. 인수는 사람이 핀·상태를 검토한 뒤 1회 실행한다.

12-02 r2 — 감시 임대 필수
- run-config 의 lease(holder·review_pin·수용 boot 2개)는 필수이며 시작 POST·잠금 전에 검증하고 감시기 설정에 그대로 넘긴다.
- policy-manifest.json: 제품 SHA·임대 정책·감시 실행 파일 해시. review_pin = 이 파일 바이트의 SHA-256(자기 참조 없음).
  배포 뒤에야 아는 이미지 ID·기동 시각·boot 값은 manifest 가 아니라 run-config(배포 인수 기록에서 옮김)에 둔다.
- start: armed → 보조 감시 준비 → 감시기의 최초 임대 부여 성공 표지(lease-granted.json, POST 성공 뒤에만 생김) →
  주/보조 감시 생존·heartbeat 신선 확인 → start 1회. 부여가 없거나 감시기가 먼저 끝나면 시작하지 않는다(cancel-start).
- takeover: 인수 실패·최초 부여 전 문제는 감시기가 정지 없이 보류(무임대·차단)한다. 러너도 정지 요청을 보내지 않는다.

12-02 adopt-r1 — 사용자가 직접 시작한 RUNNING #95 의 명시 인수(adopt). start/takeover 조건·경로는 그대로다.
adopt    : 이전 연속 감시가 없던 RUNNING #95 를, 사람이 미리 고정한 사전 등록 파일(adopt-registration.json, 해시는 run-config)과
           실제 값이 모두 같을 때만 새 감시기가 이어받는다. 시작/정지/비상정지 POST 0. 러너는 GET 읽기만 한다.
           등록: 사용자 직접 시작 사실·세션(DYNAMIC 95 REAL)·실제 started_at/epoch·제품 SHA·이미지·StartedAt·재시작수·
           productBootId·kernel boot_id·등록 시점 #95 주문 ID·근거 파일 해시(adopt-evidence/). 비거나 바뀌거나 실제와 다르면 거절.
           거절 조건(잠금 전, 제어·부여 0): 등록 불일치, #95 RUNNING/REAL/무보유·무미결 아님, 등록 뒤 #95 새 주문, 다른 boot,
           다른 감시·러너 프로세스 생존, 임대가 이미 유효(다른 보유자), 직전 배치 미종결, 이전 차단·잠금 존재.
           잠금: BLOCK_DIR/RUN-LOCK 새로 만들기(있으면 거절, 자동 해제 없음) + ADOPT-DYNAMIC-95-<started_epoch> 1회.
           이후 감시기가 무보유·조용함·대조·한도 확인 → 주/보조 감시 건강일 때만 최초 임대를 요청한다. 실패는 무임대 보류.

12-02 adopt-r2 (adopt-boundary-20261202, review-adopt-ui-20261202 F2·F3)
- 제어 프로세스: 러너의 조상 전체를 빼지 않는다. 러너 자신과 조상 중 검증된 `sh|bash|dash -c` 래퍼(제어 표지가 cont_runner.py 뿐)만
  뺀다. 사라진 PID 만 정상 부재이고 권한 오류 등 cmdline 읽기 실패는 확인 불가(거절)다.
- 임대 GET: 제품 view() 형태(키 집합·형)와 정책 값(활성·유효 설정·holder·TTL 상한 90·유예 900)이 맞고, DYNAMIC:95 행이 정확히 하나·
  대상 중복 없음·모든 행 valid=false(95 행 remainingMillis 0)일 때만 부여 전 조건을 통과한다. 빈 targets·중복·형식 충돌은 거절.

12-03 monitor-r7 — 계획 배포 인계(handover). start/adopt/takeover 조건·경로·전역 차단 디렉터리는 그대로다.
handover : adopt 로 인수된 이전 연속 감시가 계획된 핀/boot 전환 HOLD(정확히 4종) 로 끝나고 모든 프로세스가 죽은 뒤, 같은 #95 실행을
           한 번 이어받는다. 입력: 총괄이 고정한 handover-record.json(해시는 run-config handover.record_sha256)과 사용자의 승인 파일
           (명령줄 --handover-approval <파일>, 기록 바이트 해시에 결합·최대 60분). 판정은 handover.check_runner 가 실제 파일·DB·임대·
           /proc 을 읽어 한다. 기존 RUN-LOCK·BLOCKED-*·ADOPT-* 는 읽기만 하고 바이트를 바꾸지 않는다. 수용 뒤 HANDOVER-<이전 배치>-
           DYNAMIC-95-<epoch> → HANDOVER-APPROVAL-<승인 해시> 를 O_EXCL 로 만든다(실패 = 임대 0, 표지 삭제·자동 재시도 0).
           감시기는 mode=adopt + 인계 사양으로 띄우며 최초 임대 POST 직전에 다시 확인한다. 시작/정지/비상정지 POST 0.
           연쇄 인계(이전 배치가 handover)·보유 중 인계·파생 HOLD 사유는 거절한다.

12-03 monitor-r9 — 계획 배포 전환(transition). start/takeover/adopt/handover 조건·경로·거절은 그대로다(handover.py 바이트 동일).
transition : handover 로 이어받은 연속 감시(이전 배치)가 계획된 핀/boot 전환 HOLD(정확히 4종)로 끝나고 모든 프로세스가 확정 종료된 뒤,
             같은 #95 실행을 한 번 이어받는다. 허용 체인은 원점 adopt → handover 1 → transition 1(원점 뒤 2고리)뿐이며,
             transition 출신 재전환은 거절한다. 입력: 총괄이 고정한 transition-record.json(해시는 run-config transition.record_sha256)과
             사용자 승인 파일(명령줄 --transition-approval <파일>, 기록 바이트 해시·이전/다음 배치에 결합·최대 60분).
             판정은 transition.check_runner 가 원점 adopt·인계 기록·승인 사본·표지 본문·소비 기록의 의미 연결과 이전 배치 HOLD·새 차단
             파일·DB·임대·/proc 을 실제로 읽어 한다. 기존 RUN-LOCK·BLOCKED-*·ADOPT-*·HANDOVER-* 는 읽기만 한다. 수용 뒤
             TRANSITION-<이전 배치>-DYNAMIC-95-<epoch> → TRANSITION-APPROVAL-<승인 해시> 를 O_EXCL 로 만든다(실패 = 임대 0, 삭제·재시도 0).
             감시기는 mode=adopt + 전환 사양으로 띄우며 최초 임대 POST 직전에 transition.pregrant 로 전부 다시 확인한다. 제어 POST 0.

사용: python3 -I cont_runner.py   (같은 폴더의 run-config.json·policy-manifest.json)
      python3 -I cont_runner.py --handover-approval <승인 파일>     (mode=handover 일 때만, 사용자 직접 1회)
      python3 -I cont_runner.py --transition-approval <승인 파일>   (mode=transition 일 때만, 사용자 직접 1회)
"""
import hashlib
import json
import os
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import pair_ledger as pl  # noqa: E402
import pair_monitor as base  # noqa: E402
import cont_monitor as cm  # noqa: E402
import lease_api  # noqa: E402
import lease_keeper as lk  # noqa: E402
import handover  # noqa: E402      # monitor-r7
import transition  # noqa: E402    # monitor-r9

HOME = pathlib.Path.home()
BATCHES = HOME / 'work-batches'
BLOCK_DIR = BATCHES / 'pair95-cache-restart-20261208-blocks'
PREV_BLOCK_DIR = BATCHES / 'pair95-20261201-blocks'      # 12-01 유한 가동의 차단·잠금(읽기만)
ARM_SECONDS = 900       # 인수 때 #203 체결 등으로 기준점이 잠시 조용하지 않을 수 있다(capture_point 3회 시도 포함)
WATCHDOG_READY_SECONDS = 20
START_WINDOW_SECONDS = 45   # armed 뒤 이 안에 최초 임대 부여가 확인돼야 시작(감시기의 시작 대기 60초보다 짧게)
FRESH_SECONDS = 30          # 시작 직전 주/보조 감시 heartbeat 신선도
TAKEOVER_ADMIT_WAIT_SECONDS = cm.TAKEOVER_ADMISSION_SECONDS + 60
ADOPT_ADMIT_WAIT_SECONDS = cm.ADOPT_ADMISSION_SECONDS + 60
SPAWN = subprocess.Popen
STATE = {'lock_owned': False}
NAME = re.compile(r'pair95-(20261201-r[0-9]{1,2}|cont-2026[0-9]{4}-r[0-9]{1,2})')
RUN_KEYS = {'batch_name', 'mode', 'predecessor', 'interval_budget', 'live203_reserve', 'no_decision_grace_seconds',
            'backend_started_at', 'frontend_started_at', 'backend_image', 'frontend_image', 'allow_emergency_escalation', 'lease'}
# 실행 폴더에 두고 policy-manifest 로 해시를 묶는 파일(시험 파일 제외).
SOURCES = ('cont_runner.py', 'cont_monitor.py', 'pair_monitor.py', 'pair_ledger.py', 'safe_api.py', 'lease_api.py',
           'lease_keeper.py', 'dyn_gate_check.py', 'gate-dynamic.sql', 'handover.py', 'transition.py', 'restart-proof.json')
MANIFEST = 'policy-manifest.json'
MANIFEST_SCHEMA = 'pair95-cache-planned-restart-policy/1'      # /2: adopt(adopt-r1), /3: handover(monitor-r7), /4: transition(r9)
ADOPT_RUN_KEYS = RUN_KEYS | {'adopt'}
ADOPT_CFG_KEYS = {'registration_sha256'}
HANDOVER_RUN_KEYS = RUN_KEYS | {'handover'}
HANDOVER_CFG_KEYS = {'record_sha256'}
TRANSITION_RUN_KEYS = RUN_KEYS | {'transition'}
TRANSITION_CFG_KEYS = {'record_sha256'}
REGISTRATION = 'adopt-registration.json'
REGISTRATION_SCHEMA = 'pair95-user-start-adoption/1'
EVIDENCE_DIR = 'adopt-evidence'
REG_KEYS = {'schema', 'user_started', 'user_statement', 'session', 'started_at_kst', 'started_epoch', 'product_commit',
            'backend', 'frontend', 'product_boot_id', 'kernel_boot_id', 'dyn95_order_ids', 'observed_at_kst', 'evidence'}
_EPOCH = re.compile(r'[0-9]{10}\.[0-9]{1,6}')
_SHA = re.compile(r'[0-9a-f]{64}')
_KST_TS = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{1,6})?\+09:00')
# 이 배치 밖에서 살아 있으면 안 되는 제어 감시·러너(읽기 전용 관측은 이름이 다르다). 불명확하면 거절 쪽이다.
CONTROL_MARKERS = (b'cont_monitor.py', b'cont_runner.py', b'pair_monitor.py', b'pair_runner.py')
LEASE_POLICY = {'target': lease_api.TARGET, 'members': 'DYNAMIC:95', 'holder': 'pair95-cont', 'settle_grace_seconds': 900,
                'ttl_seconds': lk.TTL_SECONDS, 'renew_seconds': lk.RENEW_SECONDS}

HISTORY_SQL = r"""
SELECT json_build_object(
 'dyn95',(SELECT json_build_object('status',status,'mode',trading_mode,'started_epoch',extract(epoch from started_at),
   'active',(SELECT count(*) FROM "order" WHERE session_kind='DYNAMIC' AND session_id=95 AND (state IN ('FILLED','CANCELLED','FAILED')) IS NOT TRUE),
   'fill_pending',(SELECT count(*) FROM "order" WHERE session_kind='DYNAMIC' AND session_id=95 AND fill_accounting_pending),
   'open_positions',(SELECT count(*) FROM position WHERE session_kind='DYNAMIC' AND session_id=95 AND (status = 'CLOSED') IS NOT TRUE),
   'cleanup_pending',(SELECT count(*) FROM position_cleanup WHERE session_kind='DYNAMIC' AND session_id=95 AND done_at IS NULL))
   FROM dynamic_session WHERE id=95),
 'live215',(SELECT json_build_object('status',status,'mode',session_type) FROM live_trading_session WHERE id=215),
 'live203',(SELECT json_build_object('status',status,'mode',session_type) FROM live_trading_session WHERE id=203));
"""


def pid_alive(pid, marker):
    try:
        cmd = pathlib.Path('/proc/%d/cmdline' % int(pid)).read_bytes()
    except (FileNotFoundError, ProcessLookupError, ValueError, TypeError):
        return False
    return marker in cmd


def load_json(p):
    return json.loads(p.read_text(), parse_float=pl.D) if p.is_file() else None


def validate_run_config(cfg):
    if cfg.get('mode') != 'start':
        raise RuntimeError('FRESH_SESSION_START_ONLY')
    if 'FILL' in json.dumps(cfg):
        raise RuntimeError('CONFIG_PLACEHOLDER_UNFILLED')
    if cfg.get('mode') == 'handover':
        if set(cfg) != HANDOVER_RUN_KEYS or not isinstance(cfg['handover'], dict) or set(cfg['handover']) != HANDOVER_CFG_KEYS \
                or not isinstance(cfg['handover']['record_sha256'], str) or not _SHA.fullmatch(cfg['handover']['record_sha256']):
            raise RuntimeError('CONFIG_KEYS_REJECTED')
        if not str(cfg['predecessor']).startswith('pair95-cont-'):
            raise RuntimeError('HANDOVER_ONLY_FROM_CONTINUOUS_BATCH')
    elif cfg.get('mode') == 'transition':
        if set(cfg) != TRANSITION_RUN_KEYS or not isinstance(cfg['transition'], dict) or set(cfg['transition']) != TRANSITION_CFG_KEYS \
                or not isinstance(cfg['transition']['record_sha256'], str) or not _SHA.fullmatch(cfg['transition']['record_sha256']):
            raise RuntimeError('CONFIG_KEYS_REJECTED')
        if not str(cfg['predecessor']).startswith('pair95-cont-'):
            raise RuntimeError('TRANSITION_ONLY_FROM_CONTINUOUS_BATCH')
    elif cfg.get('mode') == 'adopt':
        if set(cfg) != ADOPT_RUN_KEYS or not isinstance(cfg['adopt'], dict) or set(cfg['adopt']) != ADOPT_CFG_KEYS \
                or not isinstance(cfg['adopt']['registration_sha256'], str) or not _SHA.fullmatch(cfg['adopt']['registration_sha256']):
            raise RuntimeError('CONFIG_KEYS_REJECTED')
    elif set(cfg) != RUN_KEYS or cfg['mode'] not in ('start', 'takeover'):
        raise RuntimeError('CONFIG_KEYS_REJECTED')
    if not NAME.fullmatch(str(cfg['batch_name'])) or not NAME.fullmatch(str(cfg['predecessor'])) \
            or cfg['batch_name'] == cfg['predecessor']:
        raise RuntimeError('BATCH_NAME_REJECTED')
    if cfg['mode'] == 'takeover' and not cfg['predecessor'].startswith('pair95-cont-'):
        raise RuntimeError('TAKEOVER_ONLY_FROM_CONTINUOUS_BATCH')
    cm.validate_deploy(cfg)
    lk.validate(cfg['lease'])               # LEASE_CONFIG_REJECTED
    if cfg['lease']['holder'] != LEASE_POLICY['holder']:
        raise RuntimeError('LEASE_HOLDER_NOT_POLICY')


def policy_manifest(product, sources):
    """정책 manifest 내용(배포 전 고정 값만). review_pin 은 이 내용을 직렬화한 파일 바이트의 SHA-256 이다."""
    return {'schema': MANIFEST_SCHEMA, 'product_commit': product, 'lease': dict(LEASE_POLICY),
            'monitor': {'settlement_grace_seconds': cm.SETTLEMENT_GRACE_SECONDS, 'takeover_admission_seconds': cm.TAKEOVER_ADMISSION_SECONDS,
                        'start_window_seconds': START_WINDOW_SECONDS, 'keep_stop_reasons': sorted(cm.KEEP_STOP_REASONS)},
            'fresh_start': {'target': 95, 'state': 'STOPPED', 'prior_started_epoch': '1796625431.948852', 'predecessor': 'pair95-cont-20261207-r1', 'old_policy': 'baf287c60af4c554d471df30aff299e31665627a2e6f349bc8b5b0d0c6f2bd41', 'proof': 'restart-proof.json', 'retained_cost_member': 94, 'old_markers_preserved': True},
            'adopt': {'admission_seconds': cm.ADOPT_ADMISSION_SECONDS, 'quiesce_seconds': cm.ADOPT_QUIESCE_SECONDS,
                      'flat_only': True, 'control_posts': 0, 'registration_schema': REGISTRATION_SCHEMA,
                      'hold_always_reasons': sorted(cm.HOLD_ALWAYS_REASONS),
                      'control_expected_started_at': 'registration.started_at_kst'},    # adopt-r4
            'handover': {'record_schema': handover.RECORD_SCHEMA, 'approval_schema': handover.APPROVAL_SCHEMA,
                         'approval_max_seconds': handover.APPROVAL_MAX_SECONDS,
                         'server_clock_tolerance_seconds': handover.SERVER_CLOCK_TOLERANCE_SECONDS,
                         'planned_hold_reasons': sorted(handover.PLANNED_HOLD_REASONS), 'predecessor_mode': 'adopt',
                         'flat_only': True, 'control_posts': 0, 'monitor_mode': 'adopt', 'pregrant_recheck': True,
                         'legacy_predecessor_review_pin': handover.LEGACY_R3_REVIEW_PIN,
                         'control_expected_started_at': 'record.execution.started_at_kst'},   # monitor-r7
            'transition': {'record_schema': transition.RECORD_SCHEMA, 'approval_schema': transition.APPROVAL_SCHEMA,
                           'approval_max_seconds': transition.APPROVAL_MAX_SECONDS,
                           'server_clock_tolerance_seconds': handover.SERVER_CLOCK_TOLERANCE_SECONDS,
                           'planned_hold_reasons': sorted(transition.PLANNED_HOLD_REASONS), 'predecessor_mode': 'handover',
                           'origin_mode': 'adopt', 'max_links_after_origin': transition.MAX_LINKS,
                           'retransition_from_transition': False, 'block_link_seconds': transition.BLOCK_LINK_SECONDS,
                           'flat_only': True, 'control_posts': 0, 'monitor_mode': 'adopt', 'pregrant_recheck': True,
                           'control_expected_started_at': 'record.execution.started_at_kst'},   # monitor-r9
            'sources': dict(sorted(sources.items()))}


def manifest_bytes(manifest):
    return (json.dumps(manifest, sort_keys=True, indent=1, ensure_ascii=True) + '\n').encode('ascii')


def check_manifest(root, cfg):
    """시작·잠금 전. 순서: review_pin=파일 해시 → 제품 SHA → 정책 → 실행 파일 해시."""
    raw = (root / MANIFEST).read_bytes()
    if hashlib.sha256(raw).hexdigest() != cfg['lease']['review_pin']:
        raise RuntimeError('REVIEW_PIN_NOT_MANIFEST_HASH')
    m = json.loads(raw)
    if not isinstance(m, dict) or m.get('schema') != MANIFEST_SCHEMA or m.get('product_commit') != cm.PRODUCT:
        raise RuntimeError('MANIFEST_PRODUCT_MISMATCH')
    srcs = m.get('sources')
    if not isinstance(srcs, dict) or m != policy_manifest(cm.PRODUCT, srcs):
        raise RuntimeError('MANIFEST_POLICY_MISMATCH')
    if set(srcs) != set(SOURCES):
        raise RuntimeError('SOURCE_HASH_MISMATCH')
    for name, digest in srcs.items():
        if pathlib.Path(name).name != name or hashlib.sha256((root / name).read_bytes()).hexdigest() != digest:
            raise RuntimeError('SOURCE_HASH_MISMATCH')


def procs_dead(batch):
    """배치의 러너·감시기·보조 감시가 모두 죽었는가. pid 기록이 없으면 확인 불가(False)."""
    pid = (batch / 'pid.txt').read_text().strip() if (batch / 'pid.txt').is_file() else None
    phase = load_json(batch / '01-DYNAMIC-95' / 'phase.json') or {}
    if pid is None or not phase.get('observer_pid'):
        return False, ['PID_RECORD_MISSING']
    alive = [n for n, p, m in (('runner', pid, b'_runner.py'), ('observer', phase.get('observer_pid'), b'_monitor.py'),
                               ('watchdog', phase.get('watchdog_pid'), b'_monitor.py')) if p and pid_alive(p, m)]
    return not alive, alive


def check_start_history(pred, prev_blocks):
    # One planned restart of the exact, previously empty #95 run. No deletion or takeover of old locks.
    proof = load_json(ROOT / 'restart-proof.json')
    if not isinstance(proof, dict) or set(proof) != {'schema','old_final_sha256','old_blocks'} or proof['schema'] != 'empty95-planned-restart/1':
        raise RuntimeError('RESTART_PROOF_REJECTED')
    if pred.name != 'pair95-cont-20261207-r1' or pred.is_symlink():
        raise RuntimeError('RESTART_PREDECESSOR_REJECTED')
    raw = (pred / 'policy-manifest.json').read_bytes()
    if hashlib.sha256(raw).hexdigest() != 'baf287c60af4c554d471df30aff299e31665627a2e6f349bc8b5b0d0c6f2bd41':
        raise RuntimeError('RESTART_OLD_SOURCE_CHANGED')
    old_policy = json.loads(raw)
    if any((pred/n).is_symlink() or hashlib.sha256((pred/n).read_bytes()).hexdigest() != h for n,h in old_policy['sources'].items()):
        raise RuntimeError('RESTART_OLD_SOURCE_CHANGED')
    final_path = pred / '01-DYNAMIC-95' / 'observer-output' / 'final.json'
    if final_path.is_symlink() or hashlib.sha256(final_path.read_bytes()).hexdigest() != proof['old_final_sha256']:
        raise RuntimeError('RESTART_OLD_FINAL_CHANGED')
    final = json.loads(final_path.read_bytes())
    checks0 = final.get('checks')
    expected_checks = {'gate_pass','dyn95_settled','dyn95_traded_back_to_baseline','other_holdings_unchanged','btc_vs_live203_ledger','cash_vs_applied_orders_203_95','krw_locked_zero','cap_view_ok_after','reason_not_violation'}
    if final.get('sid') != 95 or final.get('reason') != 'STOPPED_EXTERNALLY' or final.get('gate') != 'PASS' or final.get('orders') != [] or final.get('positions') != [] or final.get('buy_count') != 0 or final.get('sell_count') != 0 or not isinstance(checks0, dict) or set(checks0) != expected_checks or checks0.get('reason_not_violation') is not False or any(v is not True for k,v in checks0.items() if k != 'reason_not_violation'):
        raise RuntimeError('RESTART_PREDECESSOR_NOT_CLEAN')
    old_blocks = BATCHES / 'pair95-continuous-blocks'
    if old_blocks.is_symlink() or not isinstance(proof['old_blocks'], dict):
        raise RuntimeError('RESTART_OLD_BLOCKS_CHANGED')
    actual = {}
    for p in old_blocks.iterdir():
        if p.is_symlink() or not p.is_file():raise RuntimeError('RESTART_OLD_BLOCKS_CHANGED')
        actual[p.name] = hashlib.sha256(p.read_bytes()).hexdigest()
    if actual != proof['old_blocks'] or 'RUN-LOCK' not in actual:
        raise RuntimeError('RESTART_OLD_BLOCKS_CHANGED')
    db = json.loads(base.sql_query(ADOPT_SQL), parse_float=pl.D)
    target = db.get('dyn95') or {}
    old = json.loads(base.sql_query("SELECT json_build_object('status',(SELECT status FROM dynamic_session WHERE id=94), 'orders',(SELECT COALESCE(json_agg(id ORDER BY id),'[]'::json) FROM \"order\" WHERE session_kind='DYNAMIC' AND session_id=94), 'residual',(SELECT count(*) FROM position WHERE session_kind='DYNAMIC' AND session_id=94 AND (status='CLOSED') IS NOT TRUE));"))
    dead, alive = procs_dead(pred)
    checks = {
      'stopped_real': target.get('status') == 'STOPPED' and target.get('mode') == 'REAL',
      'same_prior_execution': str(target.get('started_epoch')) == '1796625431.948852',
      'no_orders': target.get('order_ids') == [],
      'empty': all(type(target.get(k)) is int and target[k] == 0 for k in ('active','fill_pending','open_positions','cleanup_pending')),
      'old_stopped_history_preserved': old.get('status') == 'STOPPED' and old.get('orders') == [12341,12344] and old.get('residual') == 0,
      'predecessor_dead': dead,
      'no_other_controller': control_procs(os.getpid()) == [],
      'live203_real': (db.get('live203') or {}).get('mode') == 'REAL',
      'live215_not_active': (db.get('live215') or {}).get('status') in ('CREATED','STOPPED','EMERGENCY_STOPPED','DELETED'),
    }
    return all(checks.values()), {'checks': checks, 'db': db, 'old': old, 'started_epoch': target.get('started_epoch')}


def check_takeover_history(pred):
    out = pred / '01-DYNAMIC-95' / 'observer-output'
    dead, alive = procs_dead(pred)
    checks = {
        'predecessor_was_armed': (out / 'armed.json').is_file(),
        'predecessor_no_final': not (out / 'final.json').exists() and not (pred / 'final.json').exists(),
        'predecessor_no_stop_or_unknown_start': not any((out / n).exists() for n in ('sent-stop', 'sent-emergency-stop', 'cancel-start.flag',
                                                                                    'watchdog-fired.json', 'hold.json', 'error.json')),
        'predecessor_processes_dead': dead,
    }
    return all(checks.values()), {'checks': checks, 'alive': alive}


# ── adopt: 사용자 직접 시작 RUNNING #95 의 명시 인수 ─────────────────────────

ADOPT_SQL = r"""
SELECT json_build_object(
 'dyn95',(SELECT json_build_object('status',status,'mode',trading_mode,'started_epoch',extract(epoch from started_at),
   'active',(SELECT count(*) FROM "order" WHERE session_kind='DYNAMIC' AND session_id=95 AND (state IN ('FILLED','CANCELLED','FAILED')) IS NOT TRUE),
   'fill_pending',(SELECT count(*) FROM "order" WHERE session_kind='DYNAMIC' AND session_id=95 AND fill_accounting_pending),
   'open_positions',(SELECT count(*) FROM position WHERE session_kind='DYNAMIC' AND session_id=95 AND (status = 'CLOSED') IS NOT TRUE),
   'cleanup_pending',(SELECT count(*) FROM position_cleanup WHERE session_kind='DYNAMIC' AND session_id=95 AND done_at IS NULL),
   'order_ids',(SELECT coalesce(json_agg(id ORDER BY id),'[]'::json) FROM "order" WHERE session_kind='DYNAMIC' AND session_id=95))
   FROM dynamic_session WHERE id=95),
 'live215',(SELECT json_build_object('status',status,'mode',session_type) FROM live_trading_session WHERE id=215),
 'live203',(SELECT json_build_object('status',status,'mode',session_type) FROM live_trading_session WHERE id=203));
"""


def ancestors(pid, proc=pathlib.Path('/proc')):
    """pid 와 그 조상(1 제외). 실행 래퍼(sh -c '… cont_runner.py')의 명령줄을 다른 제어 프로세스로 보지 않게 한다."""
    chain = set()
    while pid and pid > 1 and pid not in chain:
        chain.add(pid)
        stat = (proc / str(pid) / 'stat').read_text()
        pid = int(stat[stat.rindex(')') + 2:].split()[1])      # 'pid (comm) state ppid ...'
    return chain


SHELLS = {b'sh', b'bash', b'dash'}
RUNNER_MARKER = b'cont_runner.py'


def shell_runner_wrapper(cmd):
    """검증된 실행 래퍼인가: argv 가 `<sh|bash|dash> -c <명령>` 이고 명령의 제어 표지가 러너(cont_runner.py)뿐이다.

    adopt-r2(F2): 조상 전체를 빼지 않는다 — 실제 감시기(python3 cont_monitor.py …)가 러너의 부모여도 제어 프로세스로 센다."""
    argv = cmd.rstrip(b'\0').split(b'\0')
    if len(argv) < 3 or argv[0].rsplit(b'/', 1)[-1] not in SHELLS or argv[1] != b'-c':
        return False
    rest = b'\0'.join(argv[2:])                     # 명령 문자열과 뒤따르는 $0 $1 … 전부에서 표지를 본다
    marks = [m for m in CONTROL_MARKERS if m in rest]
    return marks == [RUNNER_MARKER]


def control_procs(exclude_pid, proc=pathlib.Path('/proc')):
    """이 러너 밖에서 살아 있는 제어 감시·러너 프로세스(pid 목록). 판단 불가는 거절(예외)이다.

    제외: 러너 자신, 그리고 러너의 조상 중 검증된 쉘 실행 래퍼(shell_runner_wrapper)만. 다른 조상은 표지가 있으면 센다.
    cmdline 읽기: 목록 뒤 사라진 PID(FileNotFoundError·ProcessLookupError)만 정상 부재로 건너뛴다. 권한 오류 등 다른 OSError 는
    확인 불가(PROC_CMDLINE_UNREADABLE)로 올린다 — 제어 프로세스 0 으로 바꾸지 않는다."""
    if not proc.is_dir():
        raise RuntimeError('PROC_UNREADABLE')
    mine = ancestors(exclude_pid, proc)
    found = []
    for d in proc.iterdir():
        if not d.name.isdigit() or int(d.name) == exclude_pid:
            continue
        try:
            cmd = (d / 'cmdline').read_bytes()
        except (FileNotFoundError, ProcessLookupError):
            continue                                # 목록 뒤 종료한 프로세스 — 정상 부재
        except OSError:
            raise RuntimeError('PROC_CMDLINE_UNREADABLE')
        if not any(m in cmd for m in CONTROL_MARKERS):
            continue
        if int(d.name) in mine and shell_runner_wrapper(cmd):
            continue                                # 이 러너의 sh -c 래퍼
        found.append(int(d.name))
    return sorted(found)


def kst_epoch(text):
    """'+09:00' ISO 시각 → 정확한 Decimal epoch(부동소수 변환 없음)."""
    import datetime
    dt = datetime.datetime.fromisoformat(text)
    delta = dt - datetime.datetime(1970, 1, 1, tzinfo=datetime.timezone.utc)
    return pl.D(delta.days * 86400 + delta.seconds) + pl.D(delta.microseconds) / pl.D(1000000)


def load_registration(root, cfg):
    """사전 등록 파일 — 해시가 run-config 와 같고 형식·내부 일관성·설정 핀과 일치해야 한다. 실제 값과의 대조는 check_adopt_history."""
    p = root / REGISTRATION
    if not p.is_file():
        raise RuntimeError('REGISTRATION_MISSING')
    raw = p.read_bytes()
    if hashlib.sha256(raw).hexdigest() != cfg['adopt']['registration_sha256']:
        raise RuntimeError('REGISTRATION_HASH_MISMATCH')
    reg = json.loads(raw)
    if not isinstance(reg, dict) or set(reg) != REG_KEYS or reg['schema'] != REGISTRATION_SCHEMA:
        raise RuntimeError('REGISTRATION_KEYS_REJECTED')
    if 'FILL' in raw.decode('utf-8', 'replace'):
        raise RuntimeError('REGISTRATION_PLACEHOLDER_UNFILLED')
    if reg['user_started'] is not True or not isinstance(reg['user_statement'], str) or not reg['user_statement'].strip():
        raise RuntimeError('REGISTRATION_USER_START_NOT_STATED')
    if reg['session'] != {'kind': 'DYNAMIC', 'id': pl.DYN_SID, 'trading_mode': 'REAL'}:
        raise RuntimeError('REGISTRATION_SESSION_REJECTED')
    for k in ('started_at_kst', 'observed_at_kst'):
        if not isinstance(reg[k], str) or not _KST_TS.fullmatch(reg[k]):
            raise RuntimeError('REGISTRATION_TIME_REJECTED')
    if not isinstance(reg['started_epoch'], str) or not _EPOCH.fullmatch(reg['started_epoch']):
        raise RuntimeError('REGISTRATION_EPOCH_REJECTED')
    if kst_epoch(reg['started_at_kst']) != pl.D(reg['started_epoch']):
        raise RuntimeError('REGISTRATION_STARTED_AT_EPOCH_DIFFER')
    if kst_epoch(reg['observed_at_kst']) < pl.D(reg['started_epoch']):
        raise RuntimeError('REGISTRATION_OBSERVED_BEFORE_START')
    if reg['product_commit'] != cm.PRODUCT:
        raise RuntimeError('REGISTRATION_PRODUCT_MISMATCH')
    for side in ('backend', 'frontend'):
        v = reg[side]
        if not isinstance(v, dict) or set(v) != {'image', 'started_at', 'restarts'} or type(v['restarts']) is not int \
                or v != {'image': cfg[side + '_image'], 'started_at': cfg[side + '_started_at'], 'restarts': 0}:
            raise RuntimeError('REGISTRATION_PIN_NOT_CONFIG')
    if reg['product_boot_id'] != cfg['lease']['accepted_product_boot_id'] or reg['kernel_boot_id'] != cfg['lease']['accepted_kernel_boot_id']:
        raise RuntimeError('REGISTRATION_BOOT_NOT_CONFIG')
    ids = reg['dyn95_order_ids']
    if not isinstance(ids, list) or any(type(i) is not int for i in ids) or ids != sorted(set(ids)):
        raise RuntimeError('REGISTRATION_ORDER_IDS_REJECTED')
    ev = reg['evidence']
    if not isinstance(ev, list) or not ev:
        raise RuntimeError('REGISTRATION_EVIDENCE_MISSING')
    for e in ev:
        if not isinstance(e, dict) or set(e) != {'file', 'sha256'} or not isinstance(e['file'], str) \
                or pathlib.Path(e['file']).name != e['file'] or not isinstance(e['sha256'], str) or not _SHA.fullmatch(e['sha256']):
            raise RuntimeError('REGISTRATION_EVIDENCE_REJECTED')
        f = root / EVIDENCE_DIR / e['file']
        if not f.is_file() or hashlib.sha256(f.read_bytes()).hexdigest() != e['sha256']:
            raise RuntimeError('REGISTRATION_EVIDENCE_HASH_MISMATCH')
    return reg


def predecessor_closed(pred):
    """직전 배치가 실행되지 않았거나(STAGED_NOT_STARTED: run-once·pid 없음), 실행됐다면 프로세스가 모두 죽고 final/error 가 있다."""
    if not (pred / 'run-once').exists() and not (pred / 'pid.txt').exists():
        return True, 'STAGED_NOT_STARTED'
    dead, alive = procs_dead(pred)
    closed = (pred / 'final.json').exists() or (pred / 'error.json').exists()
    return dead and closed, ('RAN_CLOSED' if dead and closed else 'RAN_NOT_CLOSED:' + ','.join(alive))


def check_adopt_history(root, cfg, reg, pred, prev_blocks, block_dir):
    """실제 값 대조(읽기만). 하나라도 아니면 잠금 전 거절 — 제어·임대 부여·차단 표지 0."""
    db = json.loads(base.sql_query(ADOPT_SQL), parse_float=pl.D)
    d94 = db.get('dyn95') or {}
    try:
        kboot = lk.read_kernel_boot_id()
    except Exception:
        kboot = None
    try:
        view = lease_api.request('GET', lease_api.GET_PATH, base.token(), parse_float=pl.D)
    except Exception:
        view = None
    lease_contract, lease_free = lease_view_checks(view)
    try:
        others = control_procs(os.getpid())
    except Exception:
        others = None
    pred_ok, pred_state = predecessor_closed(pred)
    prev_lock = load_json(prev_blocks / 'RUN-LOCK') if (prev_blocks / 'RUN-LOCK').is_file() else None
    checks = {
        'dyn95_running_real': d94.get('status') == 'RUNNING' and d94.get('mode') == 'REAL',
        'dyn95_started_epoch_registered': d94.get('started_epoch') is not None and pl.D(str(d94['started_epoch'])) == pl.D(reg['started_epoch']),
        'dyn95_flat_settled': all(d94.get(k) == 0 for k in ('active', 'fill_pending', 'open_positions', 'cleanup_pending')),
        'dyn95_no_order_since_registration': d94.get('order_ids') == reg['dyn95_order_ids'],
        'live215_not_running': (db.get('live215') or {}).get('status') not in ('RUNNING', 'PAUSED'),
        'live203_real': (db.get('live203') or {}).get('mode') == 'REAL',
        'kernel_boot_registered': kboot == reg['kernel_boot_id'],
        'product_lease_active': isinstance(view, dict) and view.get('enabled') is True and view.get('configValid') is True,
        'product_boot_registered': isinstance(view, dict) and view.get('productBootId') == reg['product_boot_id'],
        'lease_view_contract': lease_contract,
        'no_valid_lease_held': lease_free,
        'no_other_control_process': others == [],
        'predecessor_closed': pred_ok,
        'previous_blocks_clear': not any(prev_blocks.glob('BLOCKED-*')),
        'previous_lock_holder_dead': prev_lock is None or not pid_alive(prev_lock.get('pid'), b'_runner.py'),
        'continuous_blocks_clear': not any(block_dir.glob('BLOCKED-*')),
        'continuous_lock_absent': not (block_dir / 'RUN-LOCK').exists(),
        'session_not_adopted_before': not (block_dir / adopt_marker(reg)).exists(),
    }
    return all(checks.values()), {'checks': checks, 'db': db, 'kernel_boot': kboot, 'lease_view': view, 'other_control_pids': others,
                                  'predecessor_state': pred_state, 'started_epoch': reg['started_epoch'], 'mode': 'adopt'}


LEASE_VIEW_KEYS = {'enabled', 'configValid', 'configProblem', 'productBootId', 'ttlMaxSeconds', 'holder', 'settleGraceSeconds',
                   'targets'}
LEASE_ROW_KEYS = {'target', 'valid', 'leaseHolder', 'remainingMillis', 'renewCount', 'consecutiveFailures', 'lastFailureCode'}


def _nat(v):
    return type(v) is int and v >= 0


def _str_or_none(v):
    return v is None or isinstance(v, str)


def lease_view_checks(view):
    """adopt 부여 전 조건 — 제품 48f44109 SupervisionLease.view() 공개 GET 형태 그대로여야 한다(adopt-r2 F3).

    (형식·정책 일치, 대상 95 의 유효 임대 없음) 두 값을 돌려준다. 대상 행 누락·중복·형식 충돌·정책 값 불일치는 형식 실패이고,
    그때는 '유효 임대 없음'도 증명되지 않은 것으로 본다(빈 targets 는 무임대 근거가 아니다)."""
    if not isinstance(view, dict) or set(view) != LEASE_VIEW_KEYS:
        return False, False
    policy = (view['enabled'] is True and view['configValid'] is True and view['configProblem'] is None
              and isinstance(view['productBootId'], str)
              and view['holder'] == LEASE_POLICY['holder'] and type(view['ttlMaxSeconds']) is int
              and view['ttlMaxSeconds'] == lease_api.TTL_MAX and type(view['settleGraceSeconds']) is int
              and view['settleGraceSeconds'] == LEASE_POLICY['settle_grace_seconds'])
    rows = view['targets']
    if not isinstance(rows, list) or not all(isinstance(r, dict) and set(r) == LEASE_ROW_KEYS for r in rows):
        return False, False
    shaped = all(isinstance(r['target'], str) and type(r['valid']) is bool and _str_or_none(r['leaseHolder'])
                 and _nat(r['remainingMillis']) and (r['renewCount'] is None or _nat(r['renewCount']))
                 and _nat(r['consecutiveFailures']) and _str_or_none(r['lastFailureCode'])
                 and (r['valid'] or r['remainingMillis'] == 0) for r in rows)    # 무효 행의 남은 시간은 제품 정의상 0
    names = [r['target'] for r in rows] if shaped else []
    mine = [r for r in rows if r['target'] == lease_api.TARGET] if shaped else []
    contract = policy and shaped and len(names) == len(set(names)) and len(mine) == 1
    no_valid = contract and all(r['valid'] is False for r in rows) and mine[0]['remainingMillis'] == 0
    return contract, no_valid


def adopt_marker(reg):
    return 'ADOPT-DYNAMIC-95-' + reg['started_epoch']


def acquire(cfg, root, block_dir, reg=None):
    """배치 간 단일 잠금. start 는 새 잠금, takeover 는 죽은 보유자의 잠금을 한 번만 넘겨받는다."""
    block_dir.mkdir(mode=0o700, exist_ok=True)
    if any(block_dir.glob('BLOCKED-*')):
        raise RuntimeError('ENTRY_BLOCKED')
    holder = {'batch': str(root), 'pid': os.getpid(), 'at': base.utc(), 'mode': cfg['mode']}
    lock = block_dir / 'RUN-LOCK'
    if cfg['mode'] == 'start':
        if not base.mark_once(lock, json.dumps(holder)):
            raise RuntimeError('ANOTHER_PAIR94_BATCH_HOLDS_LOCK')
    elif cfg['mode'] == 'adopt':
        # 같은 사용자 시작의 중복 인수 금지 표지를 먼저 확인(읽기)하고, 새 잠금 → 표지 순으로 만든다. 기존 잠금은 넘겨받지 않는다.
        if (block_dir / adopt_marker(reg)).exists():
            raise RuntimeError('SESSION_ALREADY_ADOPTED')
        if not base.mark_once(lock, json.dumps(dict(holder, started_epoch=reg['started_epoch']))):
            raise RuntimeError('ANOTHER_PAIR94_BATCH_HOLDS_LOCK')
        STATE['lock_owned'] = True
        if not base.mark_once(block_dir / adopt_marker(reg), json.dumps(holder)):
            raise RuntimeError('SESSION_ALREADY_ADOPTED')
    else:
        old = load_json(lock)
        if not isinstance(old, dict) or pathlib.Path(old.get('batch', '')).name != cfg['predecessor']:
            raise RuntimeError('LOCK_NOT_HELD_BY_PREDECESSOR')
        if pid_alive(old.get('pid'), b'_runner.py'):
            raise RuntimeError('LOCK_HOLDER_ALIVE')
        if not base.mark_once(block_dir / ('TAKEOVER-' + cfg['predecessor']), json.dumps(holder)):
            raise RuntimeError('PREDECESSOR_ALREADY_TAKEN_OVER')
        base.record(lock, holder)
    STATE['lock_owned'] = True


def spawn(args, log_path):
    with log_path.open('xb') as log:
        return SPAWN([sys.executable, '-I', '-u'] + args, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)


def run(cfg, folder, block_dir, baseline_started_epoch, expected_started_at=None, handover_spec=None):
    out = folder / 'observer-output'
    # monitor-r7/r9: handover·transition 은 감시기를 adopt 그대로 띄우고 인계/전환 사양만 더한다(최초 부여 직전 재확인).
    mcfg = {'kind': 'DYNAMIC', 'sid': pl.DYN_SID, 'mode': 'adopt' if cfg['mode'] in ('handover', 'transition') else cfg['mode'], 'interval_budget': cfg['interval_budget'],
            'live203_reserve': cfg['live203_reserve'], 'no_decision_grace_seconds': cfg['no_decision_grace_seconds'],
            'baseline_started_epoch': baseline_started_epoch, 'backend_started_at': cfg['backend_started_at'],
            'frontend_started_at': cfg['frontend_started_at'], 'backend_image': cfg['backend_image'],
            'frontend_image': cfg['frontend_image'], 'output': str(out), 'block_dir': str(block_dir),
            'allow_emergency_escalation': cfg['allow_emergency_escalation'], 'lease': cfg['lease'],
            'adopt_expected_started_at': expected_started_at}     # adopt-r4: 등록 started_at_kst 원문 그대로(adopt 만)
    if cfg['mode'] == 'handover':
        mcfg['handover'] = handover_spec                         # 검증된 기록의 started_at_kst 원문이 expected_started_at
    elif cfg['mode'] == 'transition':
        mcfg['transition'] = handover_spec                       # monitor-r9: 전환 소비 사양(transition.valid_spec)
    base.record(folder / 'observer-config.json', mcfg)
    child = spawn([str(ROOT / 'cont_monitor.py'), str(folder / 'observer-config.json')], folder / 'observer.log')
    base.record(folder / 'phase.json', {'phase': 'ARMING', 'observer_pid': child.pid, 'watchdog_pid': None})
    until = base.MONO() + ARM_SECONDS
    while not (out / 'armed.json').is_file():
        if child.poll() is not None or base.MONO() >= until:
            raise RuntimeError('OBSERVER_NOT_ARMED')   # takeover 면 감시기가 정지 없이 보류·차단을 남겼다
        base.SLEEP(0.2)
    armed_m = base.MONO()
    dog = spawn([str(ROOT / 'cont_monitor.py'), '--watchdog', str(folder / 'observer-config.json')], folder / 'watchdog.log')
    base.record(folder / 'phase.json', {'phase': 'WATCHDOG_STARTING', 'observer_pid': child.pid, 'watchdog_pid': dog.pid})
    ready = pathlib.Path(str(out) + '.watchdog-ready.json')
    until = base.MONO() + WATCHDOG_READY_SECONDS
    while not ready.is_file():
        if dog.poll() is not None or base.MONO() >= until:
            if cfg['mode'] == 'start':
                (out / 'cancel-start.flag').open('x').close()   # 시작 안 함 — 감시기가 NOT_STARTED 로 닫는다
                raise RuntimeError('WATCHDOG_NOT_READY_NO_START')
            raise RuntimeError('WATCHDOG_NOT_READY')        # takeover/adopt: 최초 부여 전이므로 감시기가 정지 없이 보류한다
        base.SLEEP(0.2)
    granted = out / lk.GRANTED_FILE
    if cfg['mode'] == 'start':
        try:
            # armed 만으로 시작하지 않는다 — 감시기 POST 성공으로 생긴 최초 부여 표지가 있어야 한다(GET 결과는 쓰지 않음).
            base.record(folder / 'phase.json', {'phase': 'AWAITING_LEASE', 'observer_pid': child.pid, 'watchdog_pid': dog.pid})
            while not granted.is_file():
                if child.poll() is not None or dog.poll() is not None:
                    raise RuntimeError('OBSERVER_EXITED_BEFORE_LEASE')
                if base.MONO() - armed_m >= START_WINDOW_SECONDS:
                    raise RuntimeError('LEASE_NOT_GRANTED_NO_START')
                base.SLEEP(0.2)
            if child.poll() is not None or dog.poll() is not None:
                raise RuntimeError('MONITOR_EXITED_BEFORE_START')
            now = base.WALL()
            for hb in (out / 'heartbeat.json', out / 'watchdog-heartbeat.json'):
                if not hb.is_file() or now - hb.stat().st_mtime > FRESH_SECONDS:
                    raise RuntimeError('MONITOR_NOT_FRESH_BEFORE_START')
            if (out / 'hold.json').exists() or base.MONO() - armed_m >= START_WINDOW_SECONDS:
                raise RuntimeError('START_WINDOW_CLOSED')
            if (ROOT / 'CANCEL').exists() or any(block_dir.glob('BLOCKED-*')):
                raise RuntimeError('START_WITHHELD')
            if not base.mark_once(folder / 'sent-start', base.utc()):
                raise RuntimeError('START_ALREADY_SENT')
            started = base.api('POST', base.START)
            base.record(folder / 'start-response.json', started)
            if started.get('id') != pl.DYN_SID or started.get('status') != 'RUNNING':
                raise RuntimeError('START_NOT_CONFIRMED')
        except Exception:
            try:
                (out / 'cancel-start.flag').open('x').close()
            except FileExistsError:
                pass
            raise
    else:
        # 인수: 러너는 아무 요청도 보내지 않는다. 부여 여부만 기록한다(부여가 없으면 감시기가 스스로 보류한다).
        # adopt 도 같다 — 러너는 시작/정지/비상정지를 보내지 않는다.
        base.record(folder / 'phase.json', {'phase': 'ADMITTING', 'observer_pid': child.pid, 'watchdog_pid': dog.pid})
        wait = ADOPT_ADMIT_WAIT_SECONDS if cfg['mode'] in ('adopt', 'handover', 'transition') else TAKEOVER_ADMIT_WAIT_SECONDS
        until = base.MONO() + wait
        while not granted.is_file():
            if child.poll() is not None or base.MONO() >= until:
                raise RuntimeError({'adopt': 'ADOPT_NOT_ADMITTED', 'handover': 'HANDOVER_NOT_ADMITTED',
                                    'transition': 'TRANSITION_NOT_ADMITTED'}.get(cfg['mode'],
                                                                                                'TAKEOVER_NOT_ADMITTED'))
            base.SLEEP(1)
    base.record(folder / 'phase.json', {'phase': 'OBSERVING', 'observer_pid': child.pid, 'watchdog_pid': dog.pid})
    rc = child.wait()       # 연속 운용 — 기한 없음. 러너가 죽어도 감시기·보조 감시는 계속된다(start_new_session).
    if rc or not (out / 'final.json').is_file():
        raise RuntimeError('OBSERVER_UNCONFIRMED_FINAL')
    return json.loads((out / 'final.json').read_text(), parse_float=pl.D)


def main(root=ROOT, block_dir=BLOCK_DIR, prev_blocks=PREV_BLOCK_DIR, batches=BATCHES, approval=None, transition_approval=None):
    os.umask(0o077)
    cfg = json.loads((root / 'run-config.json').read_text())
    validate_run_config(cfg)
    if (cfg['mode'] == 'handover') != (approval is not None):
        raise RuntimeError('HANDOVER_APPROVAL_ARGUMENT_REJECTED')   # 승인 파일은 handover 의 명시 입력으로만
    if (cfg['mode'] == 'transition') != (transition_approval is not None):
        raise RuntimeError('TRANSITION_APPROVAL_ARGUMENT_REJECTED')   # monitor-r9: 전환 승인은 transition 의 명시 입력으로만
    if root.name != cfg['batch_name']:
        raise RuntimeError('BATCH_FOLDER_MISMATCH')
    check_manifest(root, cfg)
    if not base.mark_once(root / 'run-once', str(os.getpid())):
        raise RuntimeError('ALREADY_RAN')
    (root / 'pid.txt').write_text(str(os.getpid()) + '\n')
    if not cm.pins_ok(cfg):
        raise RuntimeError('RUNTIME_PIN_MISMATCH')     # 잠금 전 — 제어·차단 표지 없음
    pred = batches / cfg['predecessor']
    reg = None
    ho = None
    if cfg['mode'] == 'start':
        ok, hist = check_start_history(pred, prev_blocks)
    elif cfg['mode'] == 'handover':
        ok, hist, ho = handover.check_runner(
            root, cfg, pathlib.Path(approval), pred, block_dir, control_procs, lease_view_checks, lk.read_kernel_boot_id,
            lambda: lease_api.request('GET', lease_api.GET_PATH, base.token(), parse_float=pl.D), base.WALL)
    elif cfg['mode'] == 'transition':
        ok, hist, ho = transition.check_runner(
            root, cfg, pathlib.Path(transition_approval), pred, batches, block_dir, control_procs, lease_view_checks,
            lk.read_kernel_boot_id, lambda: lease_api.request('GET', lease_api.GET_PATH, base.token(), parse_float=pl.D), base.WALL)
    elif cfg['mode'] == 'adopt':
        reg = load_registration(root, cfg)          # 등록 불일치는 잠금 전 거절(차단 표지 없음)
        ok, hist = check_adopt_history(root, cfg, reg, pred, prev_blocks, block_dir)
    else:
        ok, hist = check_takeover_history(pred)
    base.record(root / 'history.json', hist)
    if not ok:
        raise RuntimeError({'start': 'HISTORY_NOT_CLOSED', 'adopt': 'ADOPT_PRECONDITION_FAILED',
                            'handover': 'HANDOVER_PRECONDITION_FAILED',
                            'transition': 'TRANSITION_PRECONDITION_FAILED'}.get(cfg['mode'],
                                                                                                 'TAKEOVER_PRECONDITION_FAILED'))
    spec = None
    if cfg['mode'] == 'handover':
        # 기존 RUN-LOCK·BLOCKED·ADOPT 는 그대로 — 인계·승인 소비 표지만 새로 만든다. 표지를 실제로 만든 뒤에만 lock_owned.
        spec = handover.consume(root, cfg, ho, block_dir, pred, STATE)
    elif cfg['mode'] == 'transition':
        # 기존 RUN-LOCK·BLOCKED·ADOPT·HANDOVER 는 그대로 — 전환·승인 소비 표지만 새로 만든다.
        spec = transition.consume(root, cfg, ho, block_dir, pred, STATE)
    else:
        acquire(cfg, root, block_dir, reg)  # 이 뒤 실패만 차단 표지를 남긴다
    folder = root / '01-DYNAMIC-95'
    folder.mkdir(mode=0o700)
    baseline = {'start': lambda: None if hist['started_epoch'] is None else float(hist['started_epoch']), 'adopt': lambda: float(reg['started_epoch']),
                'handover': lambda: float(ho['record']['execution']['started_epoch']),
                'transition': lambda: float(ho['record']['execution']['started_epoch'])}.get(cfg['mode'], lambda: None)()
    expected = {'adopt': lambda: reg['started_at_kst'],
                'handover': lambda: ho['record']['execution']['started_at_kst'],
                'transition': lambda: ho['record']['execution']['started_at_kst']}.get(cfg['mode'], lambda: None)()
    final = run(cfg, folder, block_dir, baseline, expected, spec)
    base.record(root / 'final.json', {'status': final.get('status'), 'reason': final.get('reason'), 'gate': final.get('gate'),
                                      'checks': final.get('checks'), 'buy_count': final.get('buy_count'),
                                      'sell_count': final.get('sell_count'), 'mode': cfg['mode'], 'live203_controlled': False,
                                      'strategy_profitability_proven': False, 'at': base.utc()})
    return final


def parse_argv(argv):
    """[] 또는 ['--handover-approval', 파일]만. 그 밖은 USAGE."""
    if argv == []:
        return None
    if len(argv) == 2 and argv[0] == '--handover-approval' and argv[1]:
        return argv[1]
    raise RuntimeError('USAGE')


def parse_cli(argv):
    """monitor-r9: (handover 승인, transition 승인). ['--transition-approval', 파일] 만 새로 받고 나머지는 parse_argv 그대로."""
    if len(argv) == 2 and argv[0] == '--transition-approval' and argv[1]:
        return None, argv[1]
    return parse_argv(argv), None


if __name__ == '__main__':
    try:
        _h, _t = parse_cli(sys.argv[1:])
        main(approval=_h, transition_approval=_t)
    except Exception as exc:
        try:
            if STATE['lock_owned'] and BLOCK_DIR.is_dir():
                base.record(BLOCK_DIR / ('BLOCKED-RUNNER-%d.json' % os.getpid()), {'reason': type(exc).__name__ + ':' + base.safe_reason(exc)})
        except Exception:
            pass
        base.record(ROOT / 'error.json', {'status': 'INCOMPLETE_NO_RETRY', 'category': type(exc).__name__, 'reason': base.safe_reason(exc)})
        raise SystemExit(1)
