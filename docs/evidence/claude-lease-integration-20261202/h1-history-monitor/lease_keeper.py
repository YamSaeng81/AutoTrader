"""감시 임대 갱신기 — 연속 감시기(cont_monitor) 반복 안에서 30초마다 제품 임대를 부여·갱신한다(12-02).

원칙
- 감시기 자신이 건강할 때만 부른다: 보조 감시 heartbeat 신선, DB·한도 읽기 신선, 최근 핀 확인 일치, 이번 반복 정지 사유 없음.
  하나라도 아니면 API 를 부르지 않고 실패로 기록한다 — 감시가 불명인데 API 만 반복 호출해 임대를 살리지 않는다.
- 부팅 결속: 운영자가 수용한 커널 boot_id 와 제품 productBootId 가 지금 값과 같아야 한다. 다르면 갱신하지 않는다.
  새 값을 자동 수용하지 않고(설정 파일을 쓰지 않음), 다른 부팅의 표지·기록을 근거로 쓰지 않는다.
- 실패는 1회부터 lease.jsonl·alerts.jsonl 에 남긴다. 마지막 성공 기한(감시기 단조 시계, 보낸 시각 + TTL)은 실패로 늘리지 않는다.
- 조회·갱신 실패, 기한 만료만으로 정지·청산 POST 를 보내지 않는다(제품이 신규 매수만 막는다). 기존 정지 사유는 감시기가 그대로 판단한다.
"""
import json
import re

import lease_api

TTL_SECONDS = 90
RENEW_SECONDS = 30
WATCHDOG_FRESH_SECONDS = 30
LEASE_KEYS = {'holder', 'review_pin', 'accepted_product_boot_id', 'accepted_kernel_boot_id'}
_UUID = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}')
_HOLDER = re.compile(r'[A-Za-z0-9._-]{1,64}')
_PIN = re.compile(r'[0-9a-f]{64}')


def validate(lcfg):
    if not (isinstance(lcfg, dict) and set(lcfg) == LEASE_KEYS
            and isinstance(lcfg['holder'], str) and _HOLDER.fullmatch(lcfg['holder'])
            and isinstance(lcfg['review_pin'], str) and _PIN.fullmatch(lcfg['review_pin'])
            and isinstance(lcfg['accepted_product_boot_id'], str) and _UUID.fullmatch(lcfg['accepted_product_boot_id'])
            and isinstance(lcfg['accepted_kernel_boot_id'], str) and _UUID.fullmatch(lcfg['accepted_kernel_boot_id'])):
        raise RuntimeError('LEASE_CONFIG_REJECTED')
    return lcfg


def read_kernel_boot_id():
    with open('/proc/sys/kernel/random/boot_id') as f:
        return f.read().strip()


class Keeper:
    def __init__(self, lcfg, out, api, record, append_line, kernel_boot=read_kernel_boot_id):
        self.cfg = validate(lcfg)
        self.out = out
        self.api = api                  # api(method, path, body=None) → data dict, 거절은 lease_api.LeaseRejected
        self.record = record
        self.append_line = append_line
        self.kernel_boot = kernel_boot
        self.last_attempt = None
        self.expiry_mono = None         # 마지막 성공의 보낸 시각 + TTL(감시기 단조 시계). 실패로 바꾸지 않는다.
        self.granted_once = False
        self.failures = 0
        self.last_code = None

    def due(self, now_m):
        return self.last_attempt is None or now_m - self.last_attempt >= RENEW_SECONDS

    def remaining(self, now_m):
        return None if self.expiry_mono is None else round(self.expiry_mono - now_m, 3)

    def tick(self, now_m, wall, health, day):
        """반복마다 부른다. 30초가 안 됐으면 아무것도 하지 않는다. 결과 기록을 돌려준다(시험용)."""
        if not self.due(now_m):
            return None
        self.last_attempt = now_m
        bad = sorted(k for k, v in health.items() if v is not True)
        if bad:
            return self._fail(now_m, wall, day, 'MONITOR_UNHEALTHY:' + ','.join(bad), called=False)
        try:
            kb = self.kernel_boot()
        except Exception:
            return self._fail(now_m, wall, day, 'KERNEL_BOOT_READ_FAILED', called=False)
        if kb != self.cfg['accepted_kernel_boot_id']:
            return self._fail(now_m, wall, day, 'KERNEL_BOOT_NOT_ACCEPTED', called=False)
        try:
            view = self.api('GET', lease_api.GET_PATH)
        except Exception:
            return self._fail(now_m, wall, day, 'LEASE_VIEW_READ_FAILED', called=False)
        if view.get('enabled') is not True or view.get('configValid') is not True:
            return self._fail(now_m, wall, day, 'PRODUCT_LEASE_NOT_ACTIVE', called=False)
        if view.get('productBootId') != self.cfg['accepted_product_boot_id']:
            return self._fail(now_m, wall, day, 'PRODUCT_BOOT_NOT_ACCEPTED', called=False)
        body = {'target': lease_api.TARGET, 'holder': self.cfg['holder'], 'productBootId': self.cfg['accepted_product_boot_id'],
                'pin': self.cfg['review_pin'], 'ttlSeconds': TTL_SECONDS}
        sent = now_m
        try:
            res = self.api('POST', lease_api.POST_PATH, body)
        except lease_api.LeaseRejected as e:
            return self._fail(now_m, wall, day, e.code, called=True)
        except Exception:
            return self._fail(now_m, wall, day, 'RENEW_CALL_FAILED', called=True)
        if (res.get('target') != lease_api.TARGET or res.get('productBootId') != self.cfg['accepted_product_boot_id']
                or res.get('remainingMillis') != TTL_SECONDS * 1000 or type(res.get('firstGrant')) is not bool):
            return self._fail(now_m, wall, day, 'RENEW_RESPONSE_UNEXPECTED', called=True)
        self.expiry_mono = sent + TTL_SECONDS
        self.granted_once = True
        self.failures = 0
        self.last_code = None
        entry = {'at': wall, 'ok': True, 'first_grant': res['firstGrant'], 'remaining_seconds': self.remaining(now_m)}
        self._write(entry)
        return entry

    def _fail(self, now_m, wall, day, code, called):
        self.failures += 1
        self.last_code = code
        entry = {'at': wall, 'ok': False, 'code': code, 'api_post_called': called, 'consecutive_failures': self.failures,
                 'remaining_seconds_last_success': self.remaining(now_m), 'action': 'NONE'}
        self._write(entry)
        self.append_line(self.out / 'segments' / day / 'alerts.jsonl',
                         {'at': wall, 'alert': 'LEASE_RENEW_FAILED', 'code': code, 'consecutive_failures': self.failures, 'action': 'NONE'})
        return entry

    def _write(self, entry):
        self.append_line(self.out / 'lease.jsonl', entry)
        self.record(self.out / 'lease-state.json', {'granted_once': self.granted_once, 'consecutive_failures': self.failures,
                                                     'last_code': self.last_code, 'last': json.loads(json.dumps(entry))})
