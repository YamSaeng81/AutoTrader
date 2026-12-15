import assert from 'node:assert/strict';
import { test } from 'node:test';
import {
  classifySessionEquityError,
  formatEquityKst,
  getSessionEquityQuery,
  isProtectedPaperSession,
  normalizeSessionEquityCurve,
} from '../src/lib/sessionEquityCurve.ts';

test('PAPER 보호 범위는 522부터 587까지이고 다른 종류에는 적용하지 않는다', () => {
  for (const id of [522, 550, 587]) {
    assert.equal(isProtectedPaperSession('PAPER', id), true);
    assert.equal(getSessionEquityQuery('PAPER', id), null);
  }
  for (const id of [521, 588]) {
    assert.deepEqual(getSessionEquityQuery('PAPER', id), { kind: 'PAPER', sessionId: id, granularity: 'H1' });
  }
  for (const [detailKind, fundMode, kind, granularity] of [
    ['DYNAMIC', 'PAPER', 'DYN_PAPER', 'H1'],
    ['DYNAMIC', 'REAL', 'DYNAMIC', 'M1'],
    ['LIVE', 'REAL', 'LIVE', 'M1'],
  ]) {
    assert.equal(isProtectedPaperSession(kind, 550), false);
    assert.deepEqual(getSessionEquityQuery(detailKind, 550, fundMode), { kind, sessionId: 550, granularity });
  }
});

test('유효하지 않은 ID와 미확인 모드, 실거래 호환 PAPER는 조회 대상에서 제외한다', () => {
  for (const id of [0, -1, 1.5, NaN, Infinity, Number.MAX_SAFE_INTEGER + 1]) {
    assert.equal(getSessionEquityQuery('PAPER', id), null);
    assert.equal(getSessionEquityQuery('LIVE', id, 'REAL'), null);
    assert.equal(getSessionEquityQuery('DYNAMIC', id, 'PAPER'), null);
  }
  for (const mode of [undefined, null, '', 'UNKNOWN']) {
    assert.equal(getSessionEquityQuery('LIVE', 550, mode), null);
    assert.equal(getSessionEquityQuery('DYNAMIC', 550, mode), null);
  }
  assert.equal(getSessionEquityQuery('LIVE', 550, 'PAPER'), null);
});

function snapshot(minute, judged, equityKrw) {
  const timestamp = `2026-12-15T15:0${minute}:00Z`;
  return {
    bucketAt: timestamp, takenAt: timestamp, judged, equityKrw,
    availableKrw: 30, openBuyCommitKrw: 40, holdingsCostKrw: 20, holdingsMarkKrw: 50,
    openPositions: 2, closingPositions: 1, priceSource: 'TEST', sourceUpdatedAt: null,
  };
}

test('정렬 후 미판정 구간은 null로 남기고 실제 0원은 보존한다', () => {
  const latest = snapshot(3, true, 0);
  const older = { ...snapshot(1, true, 120), takenAt: '2026-12-15T15:02:45Z' };
  const input = [snapshot(4, true, null), latest, older, snapshot(2, false, 999)];
  const curve = normalizeSessionEquityCurve(input);
  assert.deepEqual(curve.points.map(point => point.equityKrw), [120, null, 0, null]);
  assert.deepEqual(curve.points.map(point => point.timestamp), [1, 2, 3, 4].map(
    minute => Date.parse(snapshot(minute, true, 0).bucketAt),
  ));
  assert.equal(curve.judgedCount, 2);
  assert.equal(curve.unjudgedCount, 2);
  assert.deepEqual(curve.latestJudged, latest);
  assert.equal(input[3].equityKrw, 999);
});

test('빈 배열과 전부 미판정인 배열에는 최근 판정이 없다', () => {
  assert.deepEqual(normalizeSessionEquityCurve([]), {
    points: [], judgedCount: 0, unjudgedCount: 0, latestJudged: null,
  });
  const curve = normalizeSessionEquityCurve([snapshot(1, false, null), snapshot(2, true, null)]);
  assert.equal(curve.latestJudged, null);
  assert.equal(curve.unjudgedCount, 2);
});

test('404, 403, 500 및 네트워크 실패를 분류한다', () => {
  assert.equal(classifySessionEquityError(404), 'unavailable');
  assert.equal(classifySessionEquityError(403), 'protected');
  assert.equal(classifySessionEquityError(500), 'error');
  assert.equal(classifySessionEquityError(), 'error');
});

test('UTC와 오프셋 입력을 자정 날짜 경계를 포함해 KST로 변환한다', () => {
  assert.equal(formatEquityKst('2026-12-15T14:59:00Z'), '12/15 23:59');
  assert.equal(formatEquityKst(Date.parse('2026-12-15T15:00:00Z')), '12/16 00:00');
  assert.equal(formatEquityKst('2026-12-16T09:01:00+09:00'), '12/16 09:01');
  assert.equal(formatEquityKst('invalid'), '—');
});
