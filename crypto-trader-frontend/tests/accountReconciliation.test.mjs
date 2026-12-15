import assert from 'node:assert/strict';
import { test } from 'node:test';
import {
  classifyReconciliationError,
  countExcludedExternalCoins,
  countReconciliationWarnings,
  formatReconcileKrw,
  formatReconcileKst,
  formatReconcileQty,
  formatSignedReconcileKrw,
  formatSignedReconcileQty,
  formatUnjudgedReason,
  getCoinStatusMeta,
  getKrwStatusMeta,
  getOverallStatusMeta,
  sumNullableNumbers,
} from '../src/lib/accountReconciliation.ts';

test('FD06 오류 분류는 404(미지원), 503/거래소 불가 코드(0원 대체 금지), 일반 500 오류를 정확히 구분한다', () => {
  const unsupported = classifyReconciliationError(404, null, null);
  assert.equal(unsupported.kind, 'unsupported');
  assert.ok(unsupported.message.includes('지원하지 않습니다'));

  for (const code of [
    'API_KEY_NOT_CONFIGURED',
    'EXCHANGE_AUTH_FAILED',
    'EXCHANGE_RATE_LIMITED',
    'EXCHANGE_TIMEOUT',
    'EXCHANGE_API_ERROR',
    'EXCHANGE_UNAVAILABLE',
  ]) {
    const res = classifyReconciliationError(503, code, '거래소 조회 불가 안내');
    assert.equal(res.kind, 'unavailable');
    assert.equal(res.code, code);
    assert.equal(res.message, '거래소 조회 불가 안내');
  }

  const statusOnly503 = classifyReconciliationError(503, null, null);
  assert.equal(statusOnly503.kind, 'unavailable');
  assert.ok(statusOnly503.message.includes('0원으로 추정하지 않음'));

  const generic500 = classifyReconciliationError(500, 'INTERNAL_ERROR', '서버 오류');
  assert.equal(generic500.kind, 'error');
  assert.equal(generic500.message, '서버 오류');
});

test('종합·원화·코인 상태 배지 메타가 라이트·다크 클래스를 모두 포함하고 미지 값에 안전하다', () => {
  for (const s of ['MATCH', 'MISMATCH', 'UNJUDGED']) {
    const meta = getOverallStatusMeta(s);
    assert.ok(meta.label.length > 0);
    assert.ok(meta.badgeClass.includes('dark:'));
  }
  assert.equal(getOverallStatusMeta('FUTURE').label, 'FUTURE');
  assert.equal(getOverallStatusMeta('constructor').label, 'constructor');
  assert.equal(getKrwStatusMeta('toString').label, 'toString');
  assert.equal(getCoinStatusMeta('valueOf').label, 'valueOf');
  assert.equal(getOverallStatusMeta(null).label, '미확인');

  for (const s of ['MATCH', 'SURPLUS_UNASSIGNED', 'OVER_ALLOCATED', 'UNJUDGED']) {
    const meta = getKrwStatusMeta(s);
    assert.ok(meta.label.length > 0);
    assert.ok(meta.badgeClass.includes('dark:'));
  }

  const dust = getCoinStatusMeta('DUST');
  const untracked = getCoinStatusMeta('UNTRACKED_EXCESS');
  const dbExcess = getCoinStatusMeta('DB_EXCESS');
  assert.notEqual(dust.badgeClass, untracked.badgeClass);
  assert.notEqual(untracked.badgeClass, dbExcess.badgeClass);
  assert.ok(dbExcess.badgeClass.includes('dark:'));
});

test('판정 보류 중 원화 초과 배정과 실제 코인 불일치를 각각 한 번 집계한다', () => {
  const data = {
    status: 'UNJUDGED',
    krw: { status: 'OVER_ALLOCATED' },
    coinSummary: { dbExcessCount: 1, untrackedExcessCount: 1 },
    coins: ['DB_EXCESS', 'UNTRACKED_EXCESS', 'EXCLUDED_EXTERNAL', 'DUST', 'MATCH']
      .map((status) => ({ status })),
  };

  assert.equal(countReconciliationWarnings(data), 3);
  assert.equal(countReconciliationWarnings({ ...data, krw: null, coins: undefined }), 0);
  assert.equal(countReconciliationWarnings(null), 0);
  assert.equal(countReconciliationWarnings(undefined), 0);
});

test('외부·에어드랍 제외 배지는 라이트·다크 인디고 색상으로 기존 네 상태와 구분한다', () => {
  const { label, badgeClass } = getCoinStatusMeta('EXCLUDED_EXTERNAL');
  assert.equal(label, '외부·에어드랍 제외');

  const classes = badgeClass.split(' ');
  for (const token of ['bg-indigo-100', 'text-indigo-900', 'dark:bg-indigo-950', 'dark:text-indigo-200']) {
    assert.ok(classes.includes(token));
  }

  for (const status of ['MATCH', 'DUST', 'UNTRACKED_EXCESS', 'DB_EXCESS']) {
    const otherClasses = getCoinStatusMeta(status).badgeClass.split(' ');
    assert.ok(!otherClasses.includes('bg-indigo-100'));
    assert.ok(!otherClasses.includes('dark:bg-indigo-950'));
  }
});

test('제외 건수가 생략된 응답은 코인 행에서 집계하고 서버가 제공한 0을 유지한다', () => {
  const legacy = { coins: [{ status: 'DUST' }] };
  assert.equal(countExcludedExternalCoins(legacy), 0);

  const withoutCount = { coins: [...legacy.coins, { status: 'EXCLUDED_EXTERNAL' }] };
  assert.equal(countExcludedExternalCoins(withoutCount), 1);
  assert.equal(countExcludedExternalCoins({ ...withoutCount, excludedExternalCount: 0 }), 0);
  assert.equal(countExcludedExternalCoins({ ...withoutCount, excludedExternalCount: 2 }), 2);
});

test('미판정 사유 라벨이 3종 사유와 미지 사유를 안전하게 매핑한다', () => {
  assert.ok(formatUnjudgedReason('IN_FLIGHT_ORDERS').includes('주문'));
  assert.ok(formatUnjudgedReason('PENDING_FILL_ACCOUNTING').includes('회계'));
  assert.ok(formatUnjudgedReason('POST_AS_OF_FILLS').includes('체결'));
  assert.equal(formatUnjudgedReason('NEW_REASON'), 'NEW_REASON');
  assert.equal(formatUnjudgedReason('toString'), 'toString');
});

test('금액·수량·시각 포맷은 null/NaN을 0으로 채우지 않고 대시로 표시하며 부호와 KST 변환을 보존한다', () => {
  assert.equal(formatReconcileKrw(null), '—');
  assert.equal(formatReconcileKrw(undefined), '—');
  assert.equal(formatReconcileKrw(Number.NaN), '—');
  assert.equal(formatReconcileKrw(0), '0원');
  assert.equal(formatReconcileKrw(-0), '0원');
  assert.equal(formatReconcileKrw(30200.5), '30,200.5원');

  assert.equal(formatSignedReconcileKrw(null), '—');
  assert.equal(formatSignedReconcileKrw(0), '0원');
  assert.equal(formatSignedReconcileKrw(69800), '+69,800원');
  assert.equal(formatSignedReconcileKrw(-150.25), '−150.25원');

  assert.equal(formatReconcileQty(null), '—');
  assert.equal(formatReconcileQty(0.00123456), '0.00123456');
  assert.equal(formatSignedReconcileQty(null), '—');
  assert.equal(formatSignedReconcileQty(0), '0');
  assert.equal(formatSignedReconcileQty(0.5), '+0.5');
  assert.equal(formatSignedReconcileQty(-0.01), '−0.01');

  assert.equal(formatReconcileKst(null), '—');
  assert.equal(formatReconcileKst('invalid'), '—');
  assert.equal(formatReconcileKst('2026-12-15T06:00:00Z'), '2026-12-15 15:00:00');

  assert.equal(sumNullableNumbers(12000, 5000), 17000);
  assert.equal(sumNullableNumbers(0, 0), 0);
  assert.equal(sumNullableNumbers(null, 5000), null);
  assert.equal(sumNullableNumbers(12000, undefined), null);
  assert.equal(sumNullableNumbers(Number.NaN, 5000), null);
  assert.equal(formatReconcileKrw(sumNullableNumbers(null, 5000)), '—');
});
