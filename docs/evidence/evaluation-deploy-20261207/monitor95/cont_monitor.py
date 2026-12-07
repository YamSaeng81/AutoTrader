"""DYNAMIC#95 연속 운용 감시기 후보 — 관측 기한으로 정상 보유를 청산하지 않는다. #203 은 읽기만 한다.

검토·실행된 r2 감시기 pair_monitor.py 의 읽기·판정·정지·종료 대조 함수를 그대로 쓰고(adopt-r3 에서 제어 POST 직전 guard 인자만 추가),
연속 운용에 필요한 부분만 이 파일에 둔다.

r2 와 다른 점
- 관측 기한(observe_seconds·not_after) 정지 없음. 하루(KST) 단위로 '파일 구간'만 회전하고 세션은 그대로 둔다.
  회전 대조는 1회 읽기(capture_once)로 바로 돌아오고, 보류되면 30분 동안 1분마다 다시 본다(r2 capture_point 의 20초×3 재시도는
  반복 중에 쓰면 감시 공백 35초를 넘겨 OBSERVATION_STALE 로 #95 를 청산할 수 있다 — 시험 회차 runs/test-r2.txt 에서 재현).
- 정지 사유는 r2 의 안전 사유 + 아래 새 사유. 정지 API 는 #95 보유를 시장가 청산한다(제품 기존 동작) — 그래서 새 사유는
  감시 자체를 믿을 수 없게 된 경우로 한정한다.
    WATCHDOG_LOST          보조 감시 heartbeat 가 끊김(감시 이중화 상실)
    PIN_CHANGED            운영 Git·backend/frontend 이미지·기동 시각·재시작 수가 고정값과 달라짐(검토하지 않은 코드)
    SETTLEMENT_UNRESOLVED  #95 회계 대기·매도 미반영·정리 대기·진행 중 주문이 SETTLEMENT_GRACE_SECONDS 넘게 남음
    RECONCILE_MISMATCH     구간 회전 때 현금·잔량 대조가 불일치(외부 계좌 활동 의심). 보류(DEFERRED)는 기록만 한다
    OPERATOR_CANCEL        명시 중단(CANCEL 표지) — 청산 효과는 r2 와 같다
- CLOCK_MOVED 를 '시작 이후 누적 차'가 아니라 '한 반복의 차'로 본다. 며칠 운용하면 NTP 미세 보정이 누적돼 정상 보유를
  청산하는 일을 막는다.
- 시작 모드(start: #95 STOPPED → 러너가 start 1회)와 인수 모드(takeover: 이미 RUNNING 인 #95 를 새 감시기가 이어받음,
  start/stop 을 보내지 않고 시작) 두 가지. 인수 조건은 cont_runner.py 가 먼저 확인하고, 여기서는 실제 DB 상태만 다시 본다.
- 판단 공백(NO_RECENT_DECISION)은 정지하지 않고 alerts.jsonl 에 남긴다 — 입력 공백을 청산 사유로 쓰지 않는다.

12-02 r2 (review-lease-integration-20261202) — 감시 임대 필수, 불확실은 '무임대 보류'
- 설정 lease 는 필수다. 감시기가 건강할 때만 30초마다 갱신하고, 최초 부여 성공 표지(lease-granted.json)를 남긴다.
- 보류(HOLD): 정지·청산 POST 0, 임대 갱신 중단(감시기 종료), BLOCKED 표지, hold.json·error.json·경보. 제품은 임대가 없으면
  #95 신규 매수만 거절하고 매도·보호 청산은 허용한다. 다음 가동은 사람이 확인하고 차단을 풀 때까지 막힌다.
    · 인수(takeover) 실패: arm 실패(미결·조용함 미확정·대조 불일치 등), 최초 임대 부여 전의 모든 정지 사유·예외,
      TAKEOVER_ADMISSION_SECONDS 안에 부여 없음. (명시 중단 OPERATOR_CANCEL 만 기존대로 정지)
    · 기동·핀 변경: PIN_CHANGED, keeper 의 boot/설정 불일치(halted), 그리고 다른 정지 사유·예외·보조 감시 발동 직전의
      핀 재확인이 불일치일 때(재기동 중 API·DB 공백이 CAP_READ_STALE·OBSERVATION_STALE·예외로 먼저 보이는 우회 경로).
- 유지: 정상 운용 중 확정된 외부 활동·한도·시계·감시 상실 등의 기존 정지, 명시 중단 정지, 임대 갱신 실패 자체의 정지 0.
- 배포 뒤에야 아는 값(이미지 ID·기동 시각)은 소스 상수가 아니라 실행 설정(배포 인수 기록에서 옮김)으로 받는다.

12-02 adopt-r1 (dynamic94-manual-restart-20261202) — 사용자가 직접 시작한 RUNNING #95 의 명시 인수(adopt)
- start(STOPPED 전용)·takeover(죽은 연속 감시의 이력 필요)의 조건은 바꾸지 않는다. adopt 는 별도 모드다.
- adopt 는 시작/정지/비상정지 POST 0 으로 armed 한다. 조건: #95 RUNNING·started_epoch 가 사전 등록값과 정확히 같음,
  OPEN/CLOSING 보유0·활성/UNKNOWN/상태불명 주문0·회계 대기0·매도 미반영0·정리 대기0(첫 버전은 무보유만), 외부 REAL 실행0,
  #203 REAL, 한도 첫 주문 여유, 대조 기준점 조용함(ADOPT_QUIESCE_SECONDS 안). 하나라도 아니면 무임대 보류(정지0·부여0).
- 최초 임대 부여 전의 모든 정지 사유·예외·ADOPT_ADMISSION_SECONDS 초과는 takeover 와 같은 무임대 보류다.
- 인수한 세션의 started_epoch 가 바뀌면(사용자 재시작 등) ADOPTED_START_CHANGED — 부여 전후 모두 정지 없이 보류한다.
- 부여 뒤의 기존 정지 정책(확정 외부 활동·감시 상실·명시 중단 등)은 takeover 와 같다.

12-02 adopt-r2 (adopt-boundary-20261202, review-adopt-ui-20261202 F1) — 인수 실행 확인 공통화
- adopt 는 인수한 실행(종류 DYNAMIC·ID 95·started_epoch)을 ctx['adopted_execution'] 에 고정한다.
- 자동 정지·비상 정지(conclude), 감시기 예외 fallback(run_armed), 보조 감시 정지(watchdog) 직전에 DB 를 새로 읽어
  현재 실행이 그 실행과 같은지 확인한다. 다르면 ADOPTED_START_CHANGED, 읽기 실패·형식 불명이면 ADOPTED_EXECUTION_UNCONFIRMED
  — 둘 다 무임대 보류(정지·청산 POST 0, 갱신 중단, 차단·경보).
- 반복의 사유 우선순위: 스냅숏에서 실행 변경·확인 불가가 보이면 다른 사유(CAP_READ_STALE·CLOCK_MOVED·대조 불일치 등)보다 먼저 택한다.
  명시 중단(CANCEL)만 기존 명시 정책대로 정지한다.
- 같은 실행이 확인되면 정상 운용 중 확정된 외부 활동·감시 상실 등의 기존 정지는 그대로다. start/takeover 는 바뀌지 않는다.

12-02 adopt-r3 (adopt-exec-guard-20261202, review-adopt-r2-20261202 F1 잔여) — 각 자동 제어 POST 직전 확인
- adopt 의 자동 정지 경로(conclude→finish, 감시기 예외 fallback, 보조 감시)는 execution_guard(ctx) 를 pair_monitor 에 명시적으로
  넘긴다. 최초 stop POST 직전과, 정지 확인 대기(최대 60초) 뒤 emergency-stop POST 직전에 DB 를 새로 읽어 인수한 실행과 비교한다.
- 다르면 ADOPTED_START_CHANGED_BEFORE_<STOP|EMERGENCY_STOP>, 읽기 실패·형식 불명이면 ADOPTED_EXECUTION_UNCONFIRMED_BEFORE_…
  — 무임대 보류(그 POST 0, 갱신 중단, 차단·경보). 보류는 Hold 로 끝나며 fallback·비상 정지로 바뀌지 않는다.
- 명시 중단(OPERATOR_CANCEL) 정책과 start/takeover 는 guard 를 넘기지 않는다(기존과 같음).
- 한계: DB 읽기와 POST 사이의 짧은 경합은 클라이언트 확인으로 원자적으로 없어지지 않는다(README §5).

12-03 adopt-r4 (claude-execcheck-20261203) — 서버 기대 실행 비교 API(제품 b2da889c) 연결
- 실행 설정 adopt_expected_started_at = 사전 등록의 started_at_kst 원문(러너가 그대로 옮김). adopt 에서만 필수이고 start/takeover 는 null.
  등록 epoch(baseline_started_epoch)와 정확히 같은 시각이어야 한다(검사만 하고 새 값을 만들지 않는다).
- adopt 의 자동 stop/emergency guard 는 이 원문을 expected_started_at 으로 들고 pair_monitor 가 그대로 쿼리로 보낸다.
  POST 직전 DB 확인은 그대로다. 서버 409 EXECUTION_CHANGED·503 EXECUTION_CHECK_UNAVAILABLE·400 은 ServerControlHold → 무임대 보류
  (후속 POST·재시도·비상 승격 0). 명시 중단(CANCEL)·start/takeover 는 guard 가 없으므로 쿼리도 없다(기존과 같음).
- adopt-r5: 서버의 다른 409·코드 없는/손상 503 도 ServerControlHold(SERVER_CONFLICT_UNCONFIRMED / SERVER_UNAVAILABLE_UNCONFIRMED)
  → 같은 무임대 보류. 이 파일의 동작 코드는 바꾸지 않았다(pair_monitor.server_hold 만 변경).
- PRODUCT 는 기대값 API 가 있는 제품으로 바꿨다 — 핀(git HEAD)이 다르면 감시기가 돌지 않으므로, 쿼리를 모르는 제품(43e13c76 등이
  쿼리를 무시하고 정지하는 경우)에 보내지 않는다.

12-03 monitor-r7 (handover-r7-20261203, review-handover-gap-20261203 D1~D6) — 계획 배포 인계
- 러너 handover 모드는 감시기를 mode=adopt 그대로 띄우고 설정에 'handover'(인계 사양)만 더한다. 이 키는 adopt 에서만 받고
  다른 모드·형식 불일치는 CONFIG_REJECTED. 키가 없으면 기존 start/takeover/adopt 와 바이트 단위로 같은 설정이다.
- adopt 의 armed 조건(RUNNING·등록 epoch·무보유·무미결·조용함·대조·한도), 실행 확인 guard·기대 started_at 원문,
  409/503 보류, 기록 실패 보호(r6)는 그대로 쓴다. 바꾼 것은 최초 임대 POST 직전 handover.pregrant 확인 하나다
  (lease_keeper.pregrant). 실패는 LEASE_HALTED_HANDOVER_PREGRANT_REFUSED 무임대 보류(정지 0).

12-03 monitor-r9 — 계획 배포 전환(transition)
- 러너 transition 모드도 감시기를 mode=adopt 그대로 띄우고 설정에 'transition'(전환 사양)만 더한다. 'handover' 와 함께 둘 수 없고
  adopt 에서만, transition.valid_spec 이 맞을 때만 받는다. 최초 임대 POST 직전 확인만 transition.pregrant 로 바뀐다
  (lease_keeper 는 그대로 — 실패 코드는 같은 HANDOVER_PREGRANT_REFUSED:<조건> 이고 무임대 보류, 정지 0).

사용: python3 -I cont_monitor.py <config.json>             # 감시기
      python3 -I cont_monitor.py --watchdog <config.json>  # 보조 감시(감시기 heartbeat 정지 → #95 정지 1회·차단)
"""
import datetime
import json
import os
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import pair_ledger as pl  # noqa: E402
import pair_monitor as base  # noqa: E402   # r2 검토본 + adopt-r3 제어 POST 직전 guard 인자
import lease_api  # noqa: E402     # 12-02 감시 임대 경로 전용(safe_api 는 바이트 불변)
import lease_keeper  # noqa: E402
import handover  # noqa: E402     # monitor-r7: 계획 배포 인계의 최초 부여 직전 확인
import transition  # noqa: E402   # monitor-r9: 계획 배포 전환의 최초 부여 직전 확인
import re  # noqa: E402

D = base.D
SID, LIVE = base.SID, base.LIVE
# 검토한 제품 출처(integration/supervised-dynamic-r2-db064fbd). 정책 manifest 에 함께 묶인다.
# 이미지 ID·기동 시각은 배포 뒤에야 알 수 있어 소스에 두지 않는다 — 배포 인수 기록의 값을 실행 설정으로 받는다.
PRODUCT = '581994e630a84910d8409d9388114c87774482f1'   # adopt-r4: 기대값 API 후보(43e13c76 위)
_IMAGE = re.compile(r'sha256:[0-9a-f]{64}')
_STARTED = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{9}Z')
KST = datetime.timezone(datetime.timedelta(hours=9))
PIN_CHECK_SECONDS = 300
SAMPLE_SECONDS = 60
SETTLEMENT_GRACE_SECONDS = 900
WATCHDOG_START_GRACE = 60
STEP_CLOCK_TOLERANCE = 2
NEW_VIOLATIONS = {'WATCHDOG_LOST', 'PIN_CHANGED', 'SETTLEMENT_UNRESOLVED', 'RECONCILE_MISMATCH', 'TAKEOVER_REFUSED',
                  'ADOPTED_START_CHANGED', 'ADOPTED_EXECUTION_UNCONFIRMED'}
base.VIOLATIONS |= NEW_VIOLATIONS    # finish() 의 reason_not_violation 판정에 반영(새 사유는 COMPLETE 가 아니다)
base.PRODUCT = PRODUCT               # final.json 기록용(옛 44ab 값 대신). 이미지는 load_config 에서 설정값으로 바꾼다
INF = float('inf')
TAKEOVER_ADMISSION_SECONDS = 300     # 인수 armed 뒤 이 안에 최초 임대 부여가 없으면 보류
KEEP_STOP_REASONS = {'OPERATOR_CANCEL'}   # 명시 중단 — 인수 승인 전·핀 불일치여도 기존대로 정지(보유 청산)
MODES = ('start', 'takeover', 'adopt')
ADOPT_ADMISSION_SECONDS = 300        # adopt armed 뒤 이 안에 최초 임대 부여가 없으면 보류
ADOPT_QUIESCE_SECONDS = 120          # adopt 기준점 조용함 대기(#203 정상 체결 등). 넘으면 보류 — 대조 없이 부여하지 않는다
HOLD_ALWAYS_REASONS = {'PIN_CHANGED', 'ADOPTED_START_CHANGED', 'ADOPTED_EXECUTION_UNCONFIRMED'}   # 부여 전후 모두 정지 없이 보류
EXEC_CHANGED, EXEC_UNCONFIRMED = 'ADOPTED_START_CHANGED', 'ADOPTED_EXECUTION_UNCONFIRMED'


# ── 핀 ───────────────────────────────────────────────────────────────

def read_pins():
    def inspect(name):
        p = subprocess.run(['docker', 'inspect', name], capture_output=True, timeout=30)
        if p.returncode or p.stderr:
            raise RuntimeError('PIN_READ_FAILED')
        c = json.loads(p.stdout)[0]
        return {'image': c.get('Image'), 'started_at': c['State'].get('StartedAt'), 'running': c['State'].get('Running'),
                'restarts': c.get('RestartCount')}
    head = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=base.APP, capture_output=True, timeout=30)
    if head.returncode or head.stderr:
        raise RuntimeError('PIN_READ_FAILED')
    return {'git': head.stdout.decode().strip(), 'backend': inspect('autotrader-backend-1'), 'frontend': inspect('autotrader-frontend-1')}


def expected_pins(cfg):
    return {'git': PRODUCT,
            'backend': {'image': cfg['backend_image'], 'started_at': cfg['backend_started_at'], 'running': True, 'restarts': 0},
            'frontend': {'image': cfg['frontend_image'], 'started_at': cfg['frontend_started_at'], 'running': True, 'restarts': 0}}


def validate_deploy(cfg):
    """배포 인수 기록에서 옮긴 값의 형식만 본다(docker 의 나노초 RFC3339·이미지 ID). 실제 일치는 pins_ok 가 docker 로 확인한다."""
    for k in ('backend_started_at', 'frontend_started_at'):
        if not (isinstance(cfg.get(k), str) and _STARTED.fullmatch(cfg[k])):
            raise RuntimeError('STARTED_AT_NOT_DEPLOY_RECORD')
    for k in ('backend_image', 'frontend_image'):
        if not (isinstance(cfg.get(k), str) and _IMAGE.fullmatch(cfg[k])):
            raise RuntimeError('IMAGE_NOT_DEPLOY_RECORD')


def pins_ok(cfg):
    """읽기 실패는 일치로 보지 않는다(False)."""
    try:
        return read_pins() == expected_pins(cfg)
    except Exception:
        return False


# ── 설정 ─────────────────────────────────────────────────────────────

CONFIG_KEYS = {'kind', 'sid', 'mode', 'interval_budget', 'live203_reserve', 'no_decision_grace_seconds', 'baseline_started_epoch',
               'backend_started_at', 'frontend_started_at', 'backend_image', 'frontend_image', 'output', 'block_dir',
               'allow_emergency_escalation', 'lease', 'adopt_expected_started_at'}
_KST_TS = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{1,6})?\+09:00')


def kst_epoch_exact(text):
    """'+09:00' ISO → 정확한 Decimal epoch(정수 연산, 부동소수 없음). 검사용이며 이 값을 서버에 보내지 않는다."""
    dt = datetime.datetime.fromisoformat(text)
    delta = dt - datetime.datetime(1970, 1, 1, tzinfo=datetime.timezone.utc)
    return D(delta.days * 86400 + delta.seconds) + D(delta.microseconds) / D(1000000)


def load_config(path):
    cfg = json.loads(pathlib.Path(path).read_text())
    if isinstance(cfg, dict) and 'handover' in cfg:
        # monitor-r7: 인계 사양은 adopt 에서만, 형식이 정확할 때만. 그 밖의 키 집합은 기존과 같다.
        if cfg.get('mode') != 'adopt' or not handover.valid_spec(cfg['handover']):
            raise RuntimeError('CONFIG_REJECTED')
    if isinstance(cfg, dict) and 'transition' in cfg:
        # monitor-r9: 전환 사양도 adopt 에서만·형식이 정확할 때만, 인계 사양과 동시에는 거절.
        if cfg.get('mode') != 'adopt' or 'handover' in cfg or not transition.valid_spec(cfg['transition']):
            raise RuntimeError('CONFIG_REJECTED')
    # 'lease' 는 필수(12-02 r2) — 이번 운용 패키지는 임대 없이 돌지 않는다.
    if set(cfg) - {'handover', 'transition'} != CONFIG_KEYS or cfg['kind'] != 'DYNAMIC' or cfg['sid'] != SID or cfg['mode'] not in MODES:
        raise RuntimeError('CONFIG_REJECTED')
    grace = cfg['no_decision_grace_seconds']
    if type(grace) is not int or not 120 <= grace <= 7200:
        raise RuntimeError('GRACE_REJECTED')
    budget, reserve = pl.dec(cfg['interval_budget']), pl.dec(cfg['live203_reserve'])
    if budget < pl.next_bound(pl.FEE_RATE_MAX) or budget > pl.CAP - pl.PRIOR or reserve < 0:
        raise RuntimeError('INTERVAL_BUDGET_REJECTED')
    be = cfg['baseline_started_epoch']
    if be is not None and (not isinstance(be, (int, float)) or isinstance(be, bool)):
        raise RuntimeError('BASELINE_REJECTED')
    if cfg['mode'] == 'start' and be is None:
        raise RuntimeError('BASELINE_REQUIRED_FOR_START')
    if cfg['mode'] == 'adopt' and be is None:
        raise RuntimeError('REGISTERED_START_REQUIRED_FOR_ADOPT')   # adopt: 사전 등록한 사용자 시작 epoch
    iso = cfg['adopt_expected_started_at']
    if cfg['mode'] == 'adopt':
        # adopt-r4: 등록 원문 시각 — 서버 기대값으로 그대로 보낸다. 등록 epoch 와 같은 시각인지만 본다(값을 새로 만들지 않는다).
        if not isinstance(iso, str) or not _KST_TS.fullmatch(iso) or float(kst_epoch_exact(iso)) != float(be):
            raise RuntimeError('ADOPT_EXPECTED_STARTED_AT_REJECTED')
    elif iso is not None:
        raise RuntimeError('ADOPT_EXPECTED_STARTED_AT_ONLY_FOR_ADOPT')
    validate_deploy(cfg)
    if not isinstance(cfg['output'], str) or not isinstance(cfg['block_dir'], str) or type(cfg['allow_emergency_escalation']) is not bool:
        raise RuntimeError('CONFIG_REJECTED')
    lease_keeper.validate(cfg['lease'])
    base.IMAGE = cfg['backend_image']       # final.json 기록용
    return cfg, budget, reserve


# ── 보류(무임대·차단·사람 확인) ─────────────────────────────────────────

class Hold(RuntimeError):
    """정지·청산 POST 없이 끝내는 사유. 기록은 hold() 가 이미 남겼다."""


HOLD_STATUS = 'HOLD_NO_LEASE_OPERATOR_REVIEW'


def hold(cfg, out, reason, status=HOLD_STATUS):
    """정지 POST 0. 순서: hold.json(보조 감시가 먼저 본다) → 차단 표지 → 경보 → error.json. 각 단계 실패는 다음 단계를 막지 않는다."""
    rec = {'status': status, 'reason': reason, 'sid': SID, 'stop_sent_by_this_monitor': (out / 'sent-stop').exists(),
           'lease_renewal': 'STOPPED', 'note': 'no stop/liquidation POST; product rejects #95 new buys without a lease, '
                                               'sells/protective exits allowed; operator review required', 'at': base.utc()}
    try:
        base.mark_once(out / 'hold.json', json.dumps(rec, sort_keys=True))
    except Exception:
        pass
    base.block_entries(cfg['block_dir'], 'HOLD_NO_LEASE:' + reason)
    try:
        append_line(out / 'alerts.jsonl', {'at': base.WALL(), 'alert': 'HOLD_NO_LEASE', 'reason': reason, 'action': 'OPERATOR_REVIEW'})
    except Exception:
        pass
    try:
        base.record(out / 'error.json', rec)
    except Exception:
        pass
    return rec


def admitted(keeper):
    """인수·시작 승인 = 이 감시기의 최초 임대 부여 성공. keeper 가 없으면(기존 대역 시험의 직접 loop 호출) 승인으로 본다."""
    return keeper is None or keeper.granted_once


def execution_problem(ctx, t):
    """인수한 실행과 스냅숏의 #95 실행 비교. adopt 가 아니면 None. 다르면 EXEC_CHANGED, 판단 불가면 EXEC_UNCONFIRMED."""
    exp = ctx.get('adopted_execution') if isinstance(ctx, dict) else None
    if exp is None:
        if isinstance(ctx, dict) and ctx.get('mode') == 'adopt':
            return EXEC_UNCONFIRMED                 # adopt 인데 고정 실행이 없음 — 비교할 수 없다
        return None
    if not isinstance(t, dict) or 'id' not in t or 'started_epoch' not in t:
        return EXEC_UNCONFIRMED
    if exp.get('kind') != 'DYNAMIC' or t['id'] != exp.get('id'):
        return EXEC_CHANGED
    if t['started_epoch'] is None:
        return EXEC_CHANGED
    try:
        same = float(t['started_epoch']) == float(exp['started_epoch'])
    except (TypeError, ValueError, KeyError):
        return EXEC_UNCONFIRMED
    return None if same else EXEC_CHANGED


def current_execution_problem(ctx):
    """정지 직전 — DB 를 새로 읽어 확인한다. 읽기 실패는 같은 실행으로 보지 않는다(EXEC_UNCONFIRMED)."""
    if execution_problem(ctx, None) is None:
        return None                                 # adopt 아님(start/takeover 는 기존 정책 그대로)
    try:
        t = base.read(ctx['since_iso']).get('target')
    except Exception:
        return EXEC_UNCONFIRMED
    return execution_problem(ctx, t)


class ExecutionGuard:
    """adopt-r4: 제어 POST 직전 DB 확인(호출) + 서버에 보낼 등록 원문 시각(expected_started_at).
    원문이 없거나 형식이 아니면 확인 불가(EXEC_UNCONFIRMED)로 그 POST 를 보내지 않는다."""

    def __init__(self, ctx):
        self.ctx = ctx
        exp = ctx.get('adopted_execution') if isinstance(ctx, dict) else None
        self.expected_started_at = exp.get('expected_started_at') if isinstance(exp, dict) else None

    def __call__(self):
        if not isinstance(self.expected_started_at, str) or not _KST_TS.fullmatch(self.expected_started_at):
            return EXEC_UNCONFIRMED
        return current_execution_problem(self.ctx)


def execution_guard(ctx):
    """pair_monitor 의 제어 POST 직전 확인 함수. adopt 가 아니면 None(start/takeover 는 기존 정책 그대로)."""
    if execution_problem(ctx, None) is None:
        return None
    return ExecutionGuard(ctx)


def control_hold_reason(ch, reason=None):
    """ControlHold → 보류 사유 문자열. 예: ADOPTED_START_CHANGED_BEFORE_EMERGENCY_STOP:WATCHDOG_LOST"""
    return str(ch) + (':' + reason if reason else '')


def hold_reason_before_stop(cfg, ctx, keeper, reason):
    """자동 정지(=보유 청산) 직전 확인. 보류해야 하면 사유, 아니면 None. 명시 중단은 기존대로 정지한다."""
    if reason in KEEP_STOP_REASONS:
        return None
    e = current_execution_problem(ctx)
    if e:
        return e + '_BEFORE_STOP:' + reason        # 인수한 실행과 다르거나 확인 불가 — 그 실행을 청산하지 않는다
    if ctx is not None and not admitted(keeper):
        return ctx.get('mode', 'UNKNOWN').upper() + '_NOT_ADMITTED:' + reason
    if keeper is not None and keeper.halted:
        return 'LEASE_HALTED_' + keeper.halted + ':' + reason
    if not pins_ok(cfg):
        return 'PIN_CHANGED_BEFORE_STOP:' + reason
    return None


def conclude(out, cfg, ctx, reason, keeper):
    h = reason if reason in HOLD_ALWAYS_REASONS else hold_reason_before_stop(cfg, ctx, keeper, reason)
    if h:
        hold(cfg, out, h)
        raise Hold(h)
    guard = None if reason in KEEP_STOP_REASONS else execution_guard(ctx)   # 명시 중단은 기존 정책 그대로
    try:
        return finish(out, cfg, ctx, reason, guard)
    except base.ControlHold as ch:
        h = control_hold_reason(ch, reason)         # 정지 직전·정지 확인 대기 뒤 실행 변경/확인 불가 — 그 POST 0
        try:
            hold(cfg, out, h)
        finally:
            # A HOLD must never become observer-failure fallback if its record fails.
            raise Hold(h) from None


# ── 준비(armed) ───────────────────────────────────────────────────────

TAKEOVER_SETTLE_SECONDS = 600


def net_of_dyn95(point):
    """대조 시점의 계좌 보유에서 #95 의 OPEN 포지션 수량을 뺀다 — 구간 중 정상 보유를 '기타 보유 변화'로 보지 않게.

    CLOSING·형태 이상이면 None(대조 보류). 빼고 음수가 되면 그대로 두어 대조가 불일치로 드러나게 한다."""
    t = (point.get('snapshot') or {}).get('target') or {}
    holdings = {k: dict(v) for k, v in point['holdings'].items()}
    for p in t.get('positions') or []:
        if p.get('status') == 'CLOSING':
            return None
        if p.get('status') != 'OPEN':
            continue
        try:
            asset, size = p['coin'].split('-', 1)[1], pl.dec(p.get('size'))
        except (KeyError, ValueError, AttributeError):
            return None
        h = holdings.setdefault(asset, {'balance': '0', 'locked': '0'})
        h['balance'] = str(pl.dec(h['balance']) - size)
    return dict(point, holdings=holdings)


def wait_takeover_settled(since):
    end = base.MONO() + TAKEOVER_SETTLE_SECONDS
    while True:
        snap = base.read(since)
        t = snap.get('target') or {}
        if not unsettled94(t) or base.MONO() >= end:
            return snap
        base.SLEEP(10)


def finish(out, cfg, ctx, reason, guard=None):
    """시작이 이 구간에서 관측되지 않았으면 #95 의 '새' 주문만 보고 NOT_STARTED 로 닫는다(12-01 과거 행 제외).
    그 밖은 r2 finish 그대로(정지 1회·정리·게이트·대조)."""
    t = base.read(ctx['since_iso'])['target']
    if t['status'] not in ('RUNNING', 'PAUSED') and not base.started_in_interval(t, ctx):
        new = [o for o in t['orders'] if o['id'] not in set(ctx['baseline_order_ids'])]
        if new or t.get('open_positions'):
            raise RuntimeError('NOT_STARTED_WITH_ACTIVITY')
        base.record(out / 'final.json', {'status': 'NOT_STARTED', 'reason': reason, 'sid': SID, 'new_orders': 0,
                                         'note': 'start not observed in this interval; no stop sent', 'at': base.utc()})
        return 'NOT_STARTED'
    return base.finish(out, cfg, ctx, reason, guard=guard)

def unsettled94(t):
    return any(t.get(k) for k in ('active_orders', 'fill_pending', 'sell_unapplied', 'cleanup_pending'))


def _common_checks(initial):
    live = initial.get('live203')
    if not isinstance(live, dict) or live.get('session_type') != 'REAL':
        raise RuntimeError('LIVE203_NOT_REAL')
    if initial.get('foreign_active') or initial.get('foreign_open_positions') or initial.get('foreign_cleanup'):
        raise RuntimeError('FOREIGN_ACTIVITY_BEFORE_ARM')
    for o in initial['target'].get('orders') or []:
        if o.get('state') not in pl.KNOWN_STATES or o.get('state') == 'UNKNOWN':
            raise RuntimeError('ORDER_UNKNOWN_BEFORE_ARM')
        if o.get('side') == 'BUY' and base.unproven_terminal(o):
            raise RuntimeError('BUY_TERMINAL_UNPROVEN_BEFORE_ARM')
    return live


def arm(cfg, budget, reserve, out):
    """start: #95 STOPPED·미결0·보유0. takeover: #95 RUNNING·미결0(보유 허용). 둘 다 대조 기준점이 조용해야 armed."""
    now = base.WALL()
    since = datetime.datetime.fromtimestamp(now, datetime.timezone.utc).isoformat()
    initial = base.read(since)
    if cfg['mode'] == 'takeover':
        initial = wait_takeover_settled(since)       # 이전 감시기 소실 직후 진행 중 주문이 끝나기를 기다린다(제어 없음)
    t = initial.get('target')
    if not isinstance(t, dict) or t.get('contract_ok') is not True:
        raise RuntimeError('INITIAL_CONTRACT_MISMATCH')
    live = _common_checks(initial)
    running = initial.get('real_running')
    if cfg['mode'] == 'start':
        if t.get('status') != 'STOPPED' or t.get('open_positions') or unsettled94(t):
            raise RuntimeError('INITIAL_TARGET_NOT_STOPPED_EMPTY')
        if t.get('started_epoch') is None or float(t['started_epoch']) != float(cfg['baseline_started_epoch']):
            raise RuntimeError('BASELINE_STARTED_CHANGED')
        if not isinstance(running, list) or any(not (x.get('kind') == 'LIVE' and x.get('id') == LIVE) for x in running):
            raise RuntimeError('FOREIGN_REAL_RUNNING_BEFORE_START')
    elif cfg['mode'] == 'adopt':
        # 사용자가 직접 시작한 RUNNING #95 — 첫 버전은 무보유·무미결만. 시작 시각은 사전 등록값과 정확히 같아야 한다.
        if t.get('status') != 'RUNNING' or t.get('started_epoch') is None:
            raise RuntimeError('ADOPT_TARGET_NOT_RUNNING')
        if float(t['started_epoch']) != float(cfg['baseline_started_epoch']):
            raise RuntimeError('ADOPT_STARTED_NOT_REGISTERED')
        if unsettled94(t):
            raise RuntimeError('ADOPT_UNRESOLVED_INTENT')
        if t.get('open_positions') or any((p.get('status') or 'UNKNOWN') != 'CLOSED' for p in t.get('positions') or []):
            raise RuntimeError('ADOPT_NOT_FLAT')
        allowed = {('DYNAMIC', SID), ('LIVE', LIVE)}
        if not isinstance(running, list) or any((x.get('kind'), x.get('id')) not in allowed for x in running):
            raise RuntimeError('FOREIGN_REAL_RUNNING_BEFORE_ADOPT')
    else:
        if t.get('status') != 'RUNNING' or t.get('started_epoch') is None:
            raise RuntimeError('TAKEOVER_TARGET_NOT_RUNNING')
        if unsettled94(t):
            raise RuntimeError('TAKEOVER_UNRESOLVED_INTENT')
        allowed = {('DYNAMIC', SID), ('LIVE', LIVE)}
        if not isinstance(running, list) or any((x.get('kind'), x.get('id')) not in allowed for x in running):
            raise RuntimeError('FOREIGN_REAL_RUNNING_BEFORE_TAKEOVER')
    view = base.read_cap()
    problem, usage = pl.check_cap_view(view)
    if problem:
        raise RuntimeError('CAP_NOT_READY_' + problem)
    nxt = pl.next_bound(usage['fee_rate'])
    live_buys = [o for o in live['orders'] if o.get('side') == 'BUY']
    if cfg['mode'] in ('start', 'adopt') and usage['remaining'] < nxt + (reserve if not live_buys else D(0)):
        raise RuntimeError('CAP_REMAINING_BELOW_FIRST_ORDER')
    try:
        existing, _ = pl.session_bound(t.get('orders') or [], usage['fee_rate'])
    except ValueError:
        raise RuntimeError('ROW_UNJUDGEABLE_BEFORE_ARM')
    wait = {'takeover': TAKEOVER_SETTLE_SECONDS, 'adopt': ADOPT_QUIESCE_SECONDS}.get(cfg['mode'], 0)
    end = base.MONO() + wait
    bp = base.capture_point(since)
    while not bp['quiescent'] and base.MONO() < end:
        base.SLEEP(10)
        bp = base.capture_point(since)
    if not bp['quiescent']:
        raise RuntimeError('BASELINE_NOT_QUIESCENT')
    if cfg['mode'] == 'adopt':
        # 기준점 시점에도 같은 세션·무보유·무미결인지 다시 본다(arm 첫 읽기와 기준점 사이의 변화).
        bt = (bp.get('snapshot') or {}).get('target') or {}
        if bt.get('status') != 'RUNNING' or bt.get('started_epoch') is None \
                or float(bt['started_epoch']) != float(cfg['baseline_started_epoch']):
            raise RuntimeError('ADOPT_STARTED_CHANGED_AT_BASELINE')
        if unsettled94(bt) or bt.get('open_positions'):
            raise RuntimeError('ADOPT_NOT_FLAT_AT_BASELINE')
    bp = net_of_dyn95(bp)
    if bp is None:
        raise RuntimeError('BASELINE_DYN95_POSITION_UNKNOWN')
    if bp['live203_open_btc'] is None or pl.quantities(bp['holdings']).get('BTC', D(0)) != bp['live203_open_btc']:
        raise RuntimeError('BASELINE_BTC_NOT_LIVE203_LEDGER')
    if bp['krw']['locked'] != 0:
        raise RuntimeError('KRW_LOCKED_AT_ARM')
    base.record(out / 'baseline.json', {k: v for k, v in bp.items() if k != 'snapshot'})
    now = base.WALL()
    # session_budget = 이 구간 전 #95 수명 상한 + 이 구간 허용분. r2 decide 는 수명 행으로 세므로 그 정의에 맞춘다.
    ctx = {'mode': cfg['mode'], 'armed_wall': now, 'since_iso': since,
           'armed_epoch': now if cfg['mode'] == 'start' else float(t['started_epoch']),
           'adopted_started_epoch': float(t['started_epoch']) if cfg['mode'] == 'adopt' else None,
           'adopted_execution': {'kind': 'DYNAMIC', 'id': SID, 'started_epoch': float(t['started_epoch']),
                                 'expected_started_at': cfg['adopt_expected_started_at']} if cfg['mode'] == 'adopt' else None,
           'deadline_epoch': INF, 'not_after_epoch': INF,
           'baseline_started_epoch': cfg['baseline_started_epoch'] if cfg['mode'] == 'start' else None,
           'no_decision_grace_seconds': cfg['no_decision_grace_seconds'],
           'session_budget': existing + budget, 'existing_bound': existing, 'interval_budget': budget, 'live203_reserve': reserve,
           'baseline_order_ids': sorted(o['id'] for o in t.get('orders') or [])}
    base.record(out / 'armed.json', {'sid': SID, 'pid': os.getpid(), 'mode': cfg['mode'], 'ctx': ctx, 'cap_before': usage,
                                     'live203_status': live.get('status'), 'live203_buy_rows': len(live_buys),
                                     'dyn95_status': t.get('status'), 'dyn95_open_positions': t.get('open_positions')})
    return ctx, view


# ── 구간(파일) 회전 ───────────────────────────────────────────────────

def kst_day(epoch):
    return datetime.datetime.fromtimestamp(epoch, KST).strftime('%Y%m%d')


def append_line(path, value):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with path.open('a', encoding='ascii') as f:
        f.write(json.dumps(value, ensure_ascii=True, default=str, sort_keys=True) + '\n')
        f.flush()
        os.fsync(f.fileno())


def sample_of(snap, cap_view, now):
    t, l = snap.get('target') or {}, snap.get('live203') or {}
    _, usage = pl.check_cap_view(cap_view)
    return {'at': now, 'dyn95': {k: t.get(k) for k in ('status', 'open_positions', 'active_orders', 'fill_pending', 'sell_unapplied',
                                                         'cleanup_pending', 'decision_count', 'current_coin', 'scan_state')},
            'dyn95_orders': len(t.get('orders') or []), 'live203_status': l.get('status'), 'live203_orders': len(l.get('orders') or []),
            'cap_remaining': None if usage is None else usage['remaining'],
            'cap_unconfirmed_rows': None if usage is None else usage['unconfirmed_rows']}


RECHECK_SECONDS = 60
RECHECK_WINDOW_SECONDS = 1800


def capture_once(since_iso):
    """r2 capture_point 의 1회분(DB 읽기 → 계좌 GET → DB 읽기). 재시도·대기 없이 돌아온다 — 반복 중 감시 공백을 만들지 않는다."""
    a = base.read(since_iso)
    chance = base.api('GET', '/api/v1/settings/upbit/order-chance?market=KRW-BTC')
    if chance['market']['id'] != 'KRW-BTC' or chance['bid_account']['currency'] != 'KRW':
        raise RuntimeError('BROKER_MARKET_MISMATCH')
    holdings = base.holdings_map(base.api('GET', '/api/v1/account/summary'))
    b = base.read(since_iso)
    return {'krw': {'balance': pl.dec(chance['bid_account']['balance']), 'locked': pl.dec(chance['bid_account']['locked'])},
            'holdings': holdings, 'orders': (b['target']['orders'] or []) + (b['live203']['orders'] or []),
            'quiescent': base.fingerprint(a) == base.fingerprint(b) and base.quiescent(a) and base.quiescent(b),
            'live203_open_btc': base.live203_open_btc(b), 'attempt': 1, 'db_now': b.get('db_now'), 'snapshot': b}


ALL_DEFERRED_KEYS = ('cash', 'krw_locked', 'btc_vs_live203', 'other_holdings')


def rotation_reconcile(baseline, point):
    """회전 대조. 기준·현재 시점 어느 쪽이든 quiescent 가 True 로 확인되지 않으면(False·누락·불명) other_holdings 까지 전부 DEFERRED.

    pair_ledger.reconcile(r2 원문, 바이트 불변)은 quiescent 검사보다 먼저 기타 보유를 비교한다. 종료 후 대조에서는 조용함이
    전제였지만 실시간 회전에서는 '거래소 체결 반영 → DB 주문·포지션 반영' 사이의 정상 구간(예: 계좌에 SOL 도착, DB 미반영)을
    외부 활동 불일치로 오판해 RECONCILE_MISMATCH 정지(=보유 청산)로 이어진다(review-claude-overnight-20261202 R1 재현).
    조용하지 않은 구간의 관측 차이는 판정하지 않고 참고(other_changed_unjudged)로만 남긴다 — 일치로도 불일치로도 바꾸지 않는다."""
    qb, qa = baseline.get('quiescent'), point.get('quiescent')
    if qb is not True or qa is not True:
        try:
            b, a = pl.quantities(baseline['holdings']), pl.quantities(point['holdings'])
            seen = sorted(c for c in (set(b) | set(a)) - {'KRW', 'BTC'} if b.get(c, D(0)) != a.get(c, D(0)))
        except Exception:
            seen = 'UNREADABLE'
        out = {k: pl.DEFERRED for k in ALL_DEFERRED_KEYS}
        out['detail'] = {'deferred': 'NOT_QUIESCENT_FULL_DEFER', 'quiescent': {'baseline': qb, 'now': qa},
                         'other_changed_unjudged': seen}
        return out
    net = net_of_dyn95(point)
    if net is None:
        raise RuntimeError('DYN95_POSITION_CLOSING')
    return pl.reconcile(baseline, net, point['live203_open_btc'])


def reconcile_now(out, ctx):
    try:
        point = capture_once(ctx['since_iso'])
        baseline = json.loads((out / 'baseline.json').read_text(), parse_float=D)
        return rotation_reconcile(baseline, point)
    except Exception as exc:
        return {'cash': pl.DEFERRED, 'krw_locked': pl.DEFERRED, 'btc_vs_live203': pl.DEFERRED, 'other_holdings': pl.DEFERRED,
                'detail': {'deferred': 'CAPTURE_FAILED:' + base.safe_reason(exc)}}


def close_segment(out, day, seg, ctx, attempts):
    """끝난 하루 구간의 요약을 쓴다 — 세션 제어 없음. 반환: 'MISMATCH' | 'DEFERRED' | 'MATCH'."""
    rec = reconcile_now(out, ctx)
    verdict = {k: rec[k] for k in ('cash', 'krw_locked', 'btc_vs_live203', 'other_holdings')}
    summary = dict(seg, day=day, closed_at=base.WALL(), reconcile=verdict, reconcile_detail=rec['detail'],
                   reconcile_attempts=attempts, session_controlled=False)
    base.record(out / 'segments' / day / 'summary.json', summary)
    vals = verdict.values()
    return pl.MISMATCH if pl.MISMATCH in vals else (pl.DEFERRED if pl.DEFERRED in vals else pl.MATCH)


def new_segment(now):
    return {'opened_at': now, 'samples': 0, 'max_poll_gap_seconds': 0, 'alerts': 0}


# ── 판정 보조 ─────────────────────────────────────────────────────────

def last_decision_epoch(t):
    ds = t.get('decisions') or []
    try:
        return max(datetime.datetime.fromisoformat(str(d['created_at'])).timestamp() for d in ds) if ds else None
    except (KeyError, ValueError, TypeError):
        return None


def watchdog_lost(out, ctx, now):
    ready = pathlib.Path(str(out) + '.watchdog-ready.json')
    hb = out / 'watchdog-heartbeat.json'
    if not ready.exists():
        return now - ctx['armed_wall'] > WATCHDOG_START_GRACE
    last = hb if hb.exists() else ready
    return now - last.stat().st_mtime > base.WATCHDOG_STALE_SECONDS


def watchdog_fresh(out, now):
    """임대 갱신용 — 보조 감시가 준비됐고 heartbeat 가 lease_keeper.WATCHDOG_FRESH_SECONDS 안인가(시작 유예 없음)."""
    ready = pathlib.Path(str(out) + '.watchdog-ready.json')
    hb = out / 'watchdog-heartbeat.json'
    if not ready.exists() or not hb.exists():
        return False
    return now - hb.stat().st_mtime <= lease_keeper.WATCHDOG_FRESH_SECONDS


# ── 반복 ─────────────────────────────────────────────────────────────

def loop(cfg, ctx, out, cap_view, max_loops=None, keeper=None):
    last_m, last_w = base.MONO(), base.WALL()
    armed_m = last_m
    last_db = last_cap = last_m
    last_pin = last_sample = -INF
    unsettled_since = None
    day = kst_day(last_w)
    seg = new_segment(last_w)
    recheck = None          # 보류된 전날 대조 — {'day','seg','until','attempts','next'}
    last_pin_ok = False
    loops = 0
    while max_loops is None or loops < max_loops:
        loops += 1
        snap = base.read(ctx['since_iso'])
        last_db = base.MONO()
        try:
            cap_view = base.read_cap()
            last_cap = base.MONO()
        except Exception:
            pass
        now_m, now = base.MONO(), base.WALL()
        step_gap = now_m - last_m
        clock_step = abs((now - last_w) - step_gap)
        last_m, last_w = now_m, now
        seg['max_poll_gap_seconds'] = max(seg['max_poll_gap_seconds'], round(step_gap, 3))
        base.record(out / 'state.json', {'at': base.utc(), 'snapshot': snap, 'cap': cap_view, 'day': day})
        base.beat(out)
        t = snap.get('target') or {}
        unsettled_since = (unsettled_since or now_m) if unsettled94(t) else None
        pin_bad = False
        if now_m - last_pin >= PIN_CHECK_SECONDS:
            last_pin = now_m
            pin_bad = not pins_ok(cfg)
            last_pin_ok = not pin_bad
        if now - last_sample >= SAMPLE_SECONDS:
            last_sample = now
            seg['samples'] += 1
            append_line(out / 'segments' / kst_day(now) / 'samples.jsonl', sample_of(snap, cap_view, now))
            ld = last_decision_epoch(t)
            if t.get('status') == 'RUNNING' and ld is not None and now - ld > ctx['no_decision_grace_seconds']:
                seg['alerts'] += 1
                append_line(out / 'segments' / kst_day(now) / 'alerts.jsonl', {'at': now, 'alert': 'NO_RECENT_DECISION',
                                                                                'last_decision_epoch': ld, 'action': 'NONE'})
        reason = None
        verdict = None
        if kst_day(now) != day:
            verdict = close_segment(out, day, seg, ctx, 1)
            if verdict == pl.DEFERRED:
                recheck = {'day': day, 'seg': seg, 'until': now + RECHECK_WINDOW_SECONDS, 'attempts': 1, 'next': now + RECHECK_SECONDS}
            day, seg = kst_day(now), new_segment(now)
        elif recheck is not None and now >= recheck['next']:
            recheck['attempts'] += 1
            verdict = close_segment(out, recheck['day'], recheck['seg'], ctx, recheck['attempts'])
            if verdict != pl.DEFERRED or now >= recheck['until']:
                recheck = None          # 창이 끝나도 DEFERRED 면 요약에 보류로 남긴다(0·일치로 채우지 않음)
            else:
                recheck['next'] = now + RECHECK_SECONDS
        if verdict is not None:
            last_db = base.MONO()       # 대조 읽기도 DB 읽기다
            if verdict == pl.MISMATCH:
                reason = 'RECONCILE_MISMATCH'
        cancel = (HERE / 'CANCEL').exists() or (out.parent / 'CANCEL').exists()
        exec_bad = execution_problem(ctx, snap.get('target'))
        if exec_bad:
            # 인수한 실행과 다름·확인 불가 — 다른 실패(한도 공백·시계·대조 등)가 이 사유를 덮지 않는다. 명시 중단만 기존 정책.
            reason = 'OPERATOR_CANCEL' if cancel else exec_bad
        elif reason:
            pass
        elif (out / 'cancel-start.flag').exists():
            reason = 'START_NOT_CONFIRMED'
        elif cancel:
            reason = 'OPERATOR_CANCEL'
        elif clock_step > STEP_CLOCK_TOLERANCE:
            reason = 'CLOCK_MOVED'
        elif now_m - last_cap > base.STALE_SECONDS:
            reason = 'CAP_READ_STALE'
        elif watchdog_lost(out, ctx, now):
            reason = 'WATCHDOG_LOST'
        elif pin_bad:
            reason = 'PIN_CHANGED'
        elif unsettled_since is not None and now_m - unsettled_since > SETTLEMENT_GRACE_SECONDS:
            reason = 'SETTLEMENT_UNRESOLVED'
        elif (ctx['mode'] == 'start' and t.get('status') == 'RUNNING' and not t.get('decision_count')
              and t.get('started_epoch') is not None and now - float(t['started_epoch']) >= ctx['no_decision_grace_seconds']):
            # r2 decide 의 같은 사유는 '수명 매수 0' 일 때만 본다 — 12-01 매수 행이 있어 시작 확인이 빠지지 않게 여기서 본다.
            reason = 'NO_DECISION_WITHIN_REGISTERED_GRACE'
        else:
            reason = base.decide(snap, cap_view, ctx, now)
        if reason:
            base.record(out / 'segments' / day / 'summary-open.json', dict(seg, day=day, ended_by=reason))
            return conclude(out, cfg, ctx, reason, keeper)
        if (out / 'hold.json').exists():
            raise Hold('HOLD_MARKER_PRESENT')       # 보조 감시가 보류를 기록했다 — 갱신하지 않고 끝낸다
        if keeper is not None:
            # 정지 사유가 없는 반복에서만. 갱신 실패는 기록만 하고 정지·청산하지 않는다.
            keeper.tick(base.MONO(), now, {'watchdog_fresh': watchdog_fresh(out, base.WALL()),
                                           'db_fresh': base.MONO() - last_db <= base.STALE_SECONDS,
                                           'cap_fresh': base.MONO() - last_cap <= base.STALE_SECONDS,
                                           'pins_recent_ok': last_pin_ok and base.MONO() - last_pin <= PIN_CHECK_SECONDS + base.POLL_SECONDS,
                                           'armed': ctx is not None}, day)
            if keeper.halted:
                h = 'LEASE_HALTED_' + keeper.halted
                hold(cfg, out, h)
                raise Hold(h)
            if ctx['mode'] == 'takeover' and not keeper.granted_once and base.MONO() - armed_m > TAKEOVER_ADMISSION_SECONDS:
                hold(cfg, out, 'TAKEOVER_LEASE_NOT_GRANTED')
                raise Hold('TAKEOVER_LEASE_NOT_GRANTED')
            if ctx['mode'] == 'adopt' and not keeper.granted_once and base.MONO() - armed_m > ADOPT_ADMISSION_SECONDS:
                hold(cfg, out, 'ADOPT_LEASE_NOT_GRANTED')
                raise Hold('ADOPT_LEASE_NOT_GRANTED')
        base.SLEEP(base.POLL_SECONDS)
        if base.MONO() - last_db > base.STALE_SECONDS + base.POLL_SECONDS:
            return conclude(out, cfg, ctx, 'OBSERVATION_STALE', keeper)
    return 'LOOP_LIMIT'


def main(config_path, max_loops=None):
    cfg, budget, reserve = load_config(config_path)
    if not pins_ok(cfg):
        raise RuntimeError('RUNTIME_PIN_MISMATCH')   # 준비 전 — 제어 없음
    out = pathlib.Path(cfg['output'])
    out.mkdir(mode=0o700)
    try:
        ctx, view = arm(cfg, budget, reserve, out)
    except Exception as exc:
        if cfg['mode'] == 'takeover':
            takeover_refused(cfg, out, exc)          # 인수 실패 — 무임대 보류, 정지 0
        elif cfg['mode'] == 'adopt':
            hold(cfg, out, 'ADOPT_REFUSED:' + base.safe_reason(exc), status='ADOPT_REFUSED_HOLD_NO_LEASE')
        else:
            hold(cfg, out, 'START_ARM_REFUSED:' + base.safe_reason(exc), status='START_REFUSED_HOLD_NO_LEASE')
        raise
    keeper = make_keeper(cfg, out)
    if cfg.get('handover') is not None:
        keeper.pregrant = lambda: handover.pregrant(cfg, out, config_path)   # 최초 부여 POST 직전에만 불린다
    elif cfg.get('transition') is not None:
        keeper.pregrant = lambda: transition.pregrant(cfg, out, config_path)  # monitor-r9: 같은 자리에서 전환 전제 재확인
    return run_armed(cfg, ctx, out, view, keeper, max_loops)


def run_armed(cfg, ctx, out, view, keeper, max_loops=None):
    """armed 뒤. 보류는 이미 기록됐다. 그 밖의 예외는 자동 정지(fallback) 전에 인수 승인·임대 중단·핀을 다시 본다."""
    try:
        return loop(cfg, ctx, out, view, max_loops, keeper)
    except Hold:
        raise
    except Exception as exc:
        reason = 'OBSERVER_FAILURE_' + type(exc).__name__
        h = hold_reason_before_stop(cfg, ctx, keeper, reason)
        if not h:
            try:
                base.fallback(cfg, ctx, out, 'OBSERVER_FAILURE:' + type(exc).__name__, exc, guard=execution_guard(ctx))
            except base.ControlHold as ch:
                h = control_hold_reason(ch, reason)  # fallback 의 정지·비상 정지 직전 실행 변경/확인 불가 — 그 POST 0
        if h:
            hold(cfg, out, h)
        raise


def make_keeper(cfg, out):
    return lease_keeper.Keeper(cfg['lease'], out,
                               lambda method, path, body=None: lease_api.request(method, path, base.token(), body, parse_float=D),
                               base.record, append_line)


def takeover_refused(cfg, out, exc):
    """인수 실패 — 정지·청산 POST 0, 임대 부여 0(keeper 를 만들기 전). 차단·경보·미완료 기록만 남긴다."""
    hold(cfg, out, 'TAKEOVER_REFUSED:' + base.safe_reason(exc), status='TAKEOVER_REFUSED_HOLD_NO_LEASE')


# ── 보조 감시(연속) ────────────────────────────────────────────────────

def watchdog(config_path, max_loops=None):
    """감시기 heartbeat 가 멈추면 #95 정지 1회(+비상 1회)·차단. 감시기 final/error 가 생기면 끝난다. 자체 기한 없음."""
    cfg, _, _ = load_config(config_path)
    out = pathlib.Path(cfg['output'])
    base.record(pathlib.Path(cfg['output'] + '.watchdog-ready.json'), {'pid': os.getpid(), 'at': base.utc()})
    loops = 0
    while max_loops is None or loops < max_loops:
        loops += 1
        if (out / 'final.json').exists() or (out / 'error.json').exists() or (out / 'hold.json').exists():
            return 'OBSERVER_DONE'
        base.record(out / 'watchdog-heartbeat.json', {'at': base.WALL(), 'pid': os.getpid()})
        armed, hb = out / 'armed.json', out / 'heartbeat.json'
        last = hb if hb.exists() else armed
        if armed.exists() and base.WALL() - last.stat().st_mtime > base.WATCHDOG_STALE_SECONDS:
            # 우회 청산 차단 — 인수 승인 전(임대 부여 표지 없음)이거나 기동·핀이 바뀌었으면 정지하지 않고 보류한다.
            # 인수(adopt)한 실행과 현재 실행이 같은지도 정지 직전에 새로 읽어 확인한다(다름·확인 불가 = 보류).
            h = None
            armed_doc = json.loads(armed.read_text())
            actx = armed_doc.get('ctx') if isinstance(armed_doc.get('ctx'), dict) else {}
            e = current_execution_problem(dict(actx, mode=armed_doc.get('mode')))   # adopt 인데 ctx 불명 = 확인 불가
            if e:
                h = 'WATCHDOG_' + e
            elif not (out / lease_keeper.GRANTED_FILE).exists():
                h = 'WATCHDOG_' + str(armed_doc.get('mode', 'UNKNOWN')).upper() + '_NOT_ADMITTED'
            elif not pins_ok(cfg):
                h = 'WATCHDOG_PIN_CHANGED'
            if h:
                hold(cfg, out, h)
                base.record(out / 'watchdog-held.json', {'at': base.WALL(), 'reason': h})
                return 'HELD'
            since = json.loads(armed.read_text())['ctx']['since_iso']
            try:
                status = base.read(since)['target']['status']
            except Exception:
                status = 'RUNNING'
            guard = execution_guard(dict(actx, mode=armed_doc.get('mode')))
            held = None
            try:
                base.stop_once(since, out, status, cfg['allow_emergency_escalation'], ' watchdog', guard=guard)
            except base.ControlHold as ch:
                held = 'WATCHDOG_' + control_hold_reason(ch)   # 정지·비상 정지 직전 실행 변경/확인 불가 — 그 POST 0
            finally:
                if held is None:
                    base.block_entries(cfg['block_dir'], 'WATCHDOG_HEARTBEAT_STALE')
                    base.record(out / 'watchdog-fired.json', {'at': base.WALL(), 'status_before': status})
            if held:
                hold(cfg, out, held)
                base.record(out / 'watchdog-held.json', {'at': base.WALL(), 'reason': held})
                return 'HELD'
            return 'FIRED'
        base.SLEEP(10)
    return 'LOOP_LIMIT'


if __name__ == '__main__':
    try:
        if len(sys.argv) == 3 and sys.argv[1] == '--watchdog':
            watchdog(sys.argv[2])
        elif len(sys.argv) == 2:
            main(sys.argv[1])
        else:
            raise RuntimeError('USAGE')
    except Exception as exc:
        print(json.dumps({'status': 'INCOMPLETE', 'category': type(exc).__name__}))
        raise SystemExit(1)
