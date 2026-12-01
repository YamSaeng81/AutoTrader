"""R2 재부팅/재기동 공백 — 제품 감시 lease 관문 + 감시기 부팅 인수의 참조 모형(설계 검토용, 제품 코드 아님).

제품 쪽(ProductModel)은 CapitalReservationService.reserveForBuy ①-4(TrialCostCap) 바로 뒤 ①-5 자리에 둘 판정을 흉내 낸다.
감시기 쪽(MonitorModel)은 cont_runner/cont_monitor 에 더할 부팅 인수 순서를 흉내 낸다. 외부 호출 0, 순수 계산.

핵심 규칙
- lease 는 (kind, id) 1행. holder·product_boot_id·pin_hash·expires_at(DB 시계)·heartbeat_at.
- 제품 boot_id 는 backend 기동마다 새로 만든다(이전 값 재사용 금지). 재부팅·재기동 뒤 남아 있는 lease 행은 boot 불일치로 무효 —
  TTL 이 아직 남았어도 새 매수를 승인하지 않는다. 그래서 '서비스가 어떤 순서로 뜨는가'와 무관하게 재기동 직후 새 매수는 0 이다.
- lease 회원(DYNAMIC 94)의 '신규 매수 예약'만 막는다. 매도·보호 청산·정지·정리·#203·5만원 한도는 그대로(완화·강화 모두 없음).
- 만료되면 매수만 막고 세션을 정지하지 않는다(정지는 보유를 시장가 청산한다 — 감시 상실을 청산으로 바꾸지 않음).
"""
import dataclasses
import itertools

LEASE_MEMBERS = frozenset({('DYNAMIC', 94)})
TTL_MAX = 120               # 제품이 받는 최대 TTL(초)
RENEW_EVERY = 30            # 감시기 갱신 주기(초)
CAP = 50000

_ids = itertools.count(1)


def new_boot_id():
    return 'boot-%d' % next(_ids)


@dataclasses.dataclass
class Lease:
    holder: str
    product_boot_id: str
    pin_hash: str
    expires_at: float
    heartbeat_at: float


class ProductModel:
    def __init__(self, pin_hash, clock):
        self.clock = clock                   # DB 시계(now())
        self.pin_hash = pin_hash             # 제품 빌드 지문(git sha 등) — 감시기가 본 지문과 같아야 한다
        self.boot_id = new_boot_id()
        self.leases = {}                     # DB 표 — 재부팅에도 남는다
        self.used = 0
        self.buys, self.sells, self.rejects = [], [], []
        self.unknown_orders = {('DYNAMIC', 94): 0}
        self.unsettled = {('DYNAMIC', 94): 0}

    def reboot(self, pin_hash=None):
        self.boot_id = new_boot_id()         # 이전 boot_id 는 다시 쓰지 않는다
        if pin_hash is not None:
            self.pin_hash = pin_hash

    def lease_problem(self, kind, sid):
        if (kind, sid) not in LEASE_MEMBERS:
            return None
        lease = self.leases.get((kind, sid))
        if lease is None:
            return 'SUPERVISION_LEASE_ABSENT'
        if lease.product_boot_id != self.boot_id:
            return 'SUPERVISION_LEASE_PREVIOUS_BOOT'
        if lease.pin_hash != self.pin_hash:
            return 'SUPERVISION_LEASE_PIN_MISMATCH'
        if self.clock() >= lease.expires_at:
            return 'SUPERVISION_LEASE_EXPIRED'
        return None

    def reserve_buy(self, kind, sid, amount):
        """계좌 잠금 안 판정 순서 모형: ①-4 누적 한도 → ①-5 lease → (이하 기존 관문)."""
        if self.used + amount * 1.0025 > CAP:
            self.rejects.append((kind, sid, 'TRIAL_COST_CAP_REACHED'))
            return 'TRIAL_COST_CAP_REACHED'
        p = self.lease_problem(kind, sid)
        if p:
            self.rejects.append((kind, sid, p))
            return p
        self.used += amount * 1.0025
        self.buys.append((kind, sid, amount, self.clock()))
        return 'APPROVED'

    def sell(self, kind, sid, reason):
        self.sells.append((kind, sid, reason))   # lease 와 무관 — 보호 청산·자연 청산은 감시 상실에도 계속된다
        return 'SELL_ALLOWED'

    def renew(self, kind, sid, holder, claimed_boot_id, pin_hash, ttl):
        """POST lease. 거절 사유를 돌려주고 승인되면 None."""
        if (kind, sid) not in LEASE_MEMBERS:
            return 'LEASE_NOT_MEMBER'
        if not (type(ttl) is int and 0 < ttl <= TTL_MAX):     # bool 은 int 의 하위형 — 거절(r1 모형 결함)
            return 'LEASE_TTL_REJECTED'
        if claimed_boot_id != self.boot_id:
            return 'LEASE_BOOT_MISMATCH'
        if pin_hash != self.pin_hash:
            return 'LEASE_PIN_MISMATCH'
        if self.unknown_orders[(kind, sid)]:
            return 'LEASE_HELD_UNKNOWN_ORDER'
        cur = self.leases.get((kind, sid))
        fresh = cur is None or cur.product_boot_id != self.boot_id or self.clock() >= cur.expires_at
        if fresh and self.unsettled[(kind, sid)]:
            return 'LEASE_HELD_UNSETTLED'          # 첫 부여(재기동·만료 뒤)는 미정산이면 보류. 이어지는 갱신은 기존 중복매수 차단에 맡긴다
        if cur is not None and not fresh and cur.holder != holder:
            return 'LEASE_HELD_BY_OTHER'
        now = self.clock()
        self.leases[(kind, sid)] = Lease(holder, self.boot_id, pin_hash, now + ttl, now)
        return None


class MonitorModel:
    """부팅 인수 순서: 커널 boot_id → 표지 → 핀 → 제품 boot_id → UNKNOWN/미정산 → 기동 후 대조 → lease 부여."""

    def __init__(self, name, product, kernel_boot_id, markers, expected_pins, actual_pins):
        self.name, self.p = name, product
        self.kernel_boot_id = kernel_boot_id
        self.markers = markers                  # {'RUN-LOCK': {'kernel_boot_id':..}, 'TAKEOVER-x': {...}}
        self.expected_pins, self.actual_pins = expected_pins, actual_pins
        self.log = []
        self.stop_posts = 0
        self.granted_boot = None                # 부여받은 제품 boot_id. 갱신은 이 값만 쓴다 — 제품의 현재 값을 다시 읽어 맞추지 않는다

    def boot_takeover(self, reconcile):
        for k, v in self.markers.items():
            if v.get('kernel_boot_id') != self.kernel_boot_id:
                self.log.append(('REFUSE', 'STALE_BOOT_MARKER:' + k))
                return 'REFUSED_STALE_MARKER'          # 옛 부팅 표지는 인수 근거로 쓰지 않는다(삭제도 하지 않음 — 사람 확인)
        if self.actual_pins is None:
            self.log.append(('REFUSE', 'PIN_READ_FAILED'))
            return 'REFUSED_PIN_UNREADABLE'
        if self.actual_pins != self.expected_pins:
            self.log.append(('REFUSE', 'PIN_MISMATCH'))
            return 'REFUSED_PIN_MISMATCH'               # 제어 0, lease 0 → 제품이 신규 매수를 계속 막는다
        verdict = reconcile()
        if verdict == 'DEFERRED':
            self.log.append(('HOLD', 'RECONCILE_DEFERRED'))
            return 'HELD_DEFERRED'
        if verdict != 'MATCH':
            self.log.append(('HOLD', 'RECONCILE_' + str(verdict)))
            return 'HELD_MISMATCH'                      # 매수는 이미 막혀 있다 — 자동 정지(청산)는 하지 않고 사람 판단(설계 결정점)
        r = self.p.renew('DYNAMIC', 94, self.name, self.p.boot_id, self.expected_pins['product_hash'], 90)
        if r:
            self.log.append(('HOLD', r))
            return 'HELD_' + r
        self.granted_boot = self.p.boot_id
        self.log.append(('GRANTED', self.p.boot_id))
        return 'GRANTED'

    def heartbeat(self):
        """backend 만 재기동돼도(감시기는 생존) 옛 boot_id 로는 갱신이 거절된다 → 새 매수 0, 감시기는 PIN_CHANGED 경로로 간다."""
        if self.granted_boot is None:
            return 'NO_LEASE'
        return self.p.renew('DYNAMIC', 94, self.name, self.granted_boot, self.expected_pins['product_hash'], 90) or 'RENEWED'
