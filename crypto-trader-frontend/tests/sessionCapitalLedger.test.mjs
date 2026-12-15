import assert from 'node:assert/strict';
import { test } from 'node:test';
import {
  CAPITAL_LEDGER_EVENT_TYPES,
  classifyCapitalLedgerError,
  formatKrwOrDash,
  formatLedgerCoverageLabel,
  formatLedgerKst,
  formatSignedKrw,
  getCapitalLedgerEventMeta,
  getCapitalLedgerTarget,
  mergeLedgerPages,
} from '../src/lib/sessionCapitalLedger.ts';

test('실자금(LIVE·DYNAMIC REAL)과 양의 정수 ID만 원장 조회 대상으로 허용한다', () => {
  assert.deepEqual(getCapitalLedgerTarget('LIVE', 216, 'REAL'), { kind: 'LIVE', sessionId: 216 });
  assert.deepEqual(getCapitalLedgerTarget('DYNAMIC', 95, 'REAL'), { kind: 'DYNAMIC', sessionId: 95 });

  // PAPER / DYN_PAPER / 보호 세션 번호 / 미확인 모드 / 비정상 ID 는 전부 null
  assert.equal(getCapitalLedgerTarget('PAPER', 550, 'PAPER'), null);
  assert.equal(getCapitalLedgerTarget('PAPER', 550, 'REAL'), null);
  assert.equal(getCapitalLedgerTarget('LIVE', 216, 'PAPER'), null);
  assert.equal(getCapitalLedgerTarget('DYNAMIC', 95, 'PAPER'), null);
  for (const mode of [undefined, null, '', 'UNKNOWN']) {
    assert.equal(getCapitalLedgerTarget('LIVE', 216, mode), null);
    assert.equal(getCapitalLedgerTarget('DYNAMIC', 95, mode), null);
  }
  for (const id of [0, -1, 1.5, Number.NaN, Number.POSITIVE_INFINITY, Number.MAX_SAFE_INTEGER + 1]) {
    assert.equal(getCapitalLedgerTarget('LIVE', id, 'REAL'), null);
    assert.equal(getCapitalLedgerTarget('DYNAMIC', id, 'REAL'), null);
  }
});

test('오류 분류는 구버전 404와 세션 미존재 404(NOT_FOUND), 403, 400, 500을 정확히 구분한다', () => {
  assert.equal(classifyCapitalLedgerError(404, null), 'unavailable');
  assert.equal(classifyCapitalLedgerError(404, 'BAD_REQUEST'), 'unavailable');
  assert.equal(classifyCapitalLedgerError(404, 'NOT_FOUND'), 'not_found');
  assert.equal(classifyCapitalLedgerError(403, 'FORBIDDEN'), 'protected');
  assert.equal(classifyCapitalLedgerError(400, 'BAD_REQUEST'), 'unsupported');
  assert.equal(classifyCapitalLedgerError(500, null), 'error');
  assert.equal(classifyCapitalLedgerError(undefined, undefined), 'error');
});

test('9종 이벤트 유형 메타가 전부 정의되고 PHANTOM_SELL_CREDIT은 SELL_CREDIT과 구분된다', () => {
  assert.equal(CAPITAL_LEDGER_EVENT_TYPES.length, 9);
  for (const type of CAPITAL_LEDGER_EVENT_TYPES) {
    const meta = getCapitalLedgerEventMeta(type);
    assert.ok(meta.label.length > 0);
    assert.ok(meta.badgeClass.includes('dark:'));
  }
  const sellMeta = getCapitalLedgerEventMeta('SELL_CREDIT');
  const phantomMeta = getCapitalLedgerEventMeta('PHANTOM_SELL_CREDIT');
  assert.notEqual(sellMeta.label, phantomMeta.label);
  assert.notEqual(sellMeta.badgeClass, phantomMeta.badgeClass);
  assert.equal(getCapitalLedgerEventMeta('FUTURE_TYPE').label, 'FUTURE_TYPE');
});

test('금액·부호 포맷은 null/NaN을 대시로 두고 실제 0원은 보존한다', () => {
  assert.equal(formatKrwOrDash(null), '—');
  assert.equal(formatKrwOrDash(undefined), '—');
  assert.equal(formatKrwOrDash(Number.NaN), '—');
  assert.equal(formatKrwOrDash(0), '0원');
  assert.equal(formatKrwOrDash(-0), '0원');
  assert.equal(formatKrwOrDash(12345.67), '12,345.67원');

  assert.equal(formatSignedKrw(null), '—');
  assert.equal(formatSignedKrw(0), '0원');
  assert.equal(formatSignedKrw(5000), '+5,000원');
  assert.equal(formatSignedKrw(-10000.5), '−10,000.5원');
});

test('커버리지 라벨과 KST 시각 포맷이 유효·무효 입력을 안전하게 처리한다', () => {
  assert.equal(formatLedgerCoverageLabel('NO_EVENTS'), '기록 없음');
  assert.equal(formatLedgerCoverageLabel('SINCE_LEDGER_START'), '원장 도입 이후 기록');
  assert.equal(formatLedgerCoverageLabel('FROM_CREATION'), '세션 생성부터 전체');
  assert.equal(formatLedgerKst(null), '—');
  assert.equal(formatLedgerKst('not-a-date'), '—');
  assert.equal(formatLedgerKst('2026-12-15T05:30:45Z'), '2026-12-15 14:30:45');
});

test('커서 페이지 병합은 중복 ID를 제거하고 id 내림차순을 유지한다', () => {
  const mk = id => ({
    id,
    eventType: 'RESERVE',
    deltaAvailableKrw: -1000,
    deltaTotalAssetKrw: null,
    availableBeforeKrw: 10000,
    availableAfterKrw: 9000,
    orderId: null,
    positionId: null,
    settlementOrderRef: null,
    source: 'Test',
    txMode: 'WITHIN',
    createdAt: '2026-12-15T05:00:00Z',
  });
  const merged = mergeLedgerPages([mk(10), mk(8), mk(6)], [mk(8), mk(5), mk(9)]);
  assert.deepEqual(merged.map(item => item.id), [10, 9, 8, 6, 5]);
});
