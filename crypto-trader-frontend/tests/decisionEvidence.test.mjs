import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { DecisionEvidenceProtectedError, fetchDecisionEvidence } from '../src/lib/api.ts';
import {
  SETTING_SOURCE_LABEL, driftView,
  formatSettingValue, isDecisionEvidenceProtected, resolveDecisionEvidenceSessionType, splitDistribution,
} from '../src/lib/decisionEvidence.ts';

const source = path => readFileSync(new URL(path, import.meta.url), 'utf8');

function evidence(sessionType, sessionId, days) {
  return {
    session: { sessionType, sessionId, strategyName: 'X', coinPair: 'KRW-BTC', timeframe: 'H1', status: 'RUNNING',
      windowDays: days, fromUtc: '2026-11-21T00:00:00Z', toUtc: '2026-12-21T00:00:00Z' },
    effectiveSettings: [],
    decisions: { totalEvaluations: 0, signalCounts: { BUY: 0, SELL: 0, HOLD: 0, OTHER: 0 }, executedCount: 0,
      blockedCount: 0, blockedReasons: [], regimeDistribution: {}, rulesetHashes: {} },
    executionDrift: { status: 'NO_SAMPLES', sampleCount: 0, avgSlippageBps: null, maxAbsSlippageBps: null, avgLatencyMs: null },
  };
}
function recorder() {
  const calls = [];
  const get = async (url, config) => {
    calls.push({ url, ...config.params });
    return { data: { success: true, data: evidence(config.params.sessionType, config.params.sessionId, config.params.days), error: null } };
  };
  return { calls, get };
}

test('보호 PAPER #522·#587 은 네트워크 호출 0건으로 즉시 거절(소문자·공백 포함), #521·#588 은 허용', async () => {
  const { calls, get } = recorder();
  for (const id of [522, 550, 587]) {
    for (const rawType of ['PAPER', 'paper', ' PAPER ', 'Paper']) {
      assert.equal(isDecisionEvidenceProtected(rawType, id), true);
      await assert.rejects(fetchDecisionEvidence(get, rawType, id, 30), DecisionEvidenceProtectedError);
    }
  }
  await assert.rejects(fetchDecisionEvidence(get, 'INVALID', 10, 30), /유효하지 않은 세션 종류/);
  assert.equal(calls.length, 0);
  for (const id of [521, 588]) await fetchDecisionEvidence(get, ' paper ', id, 30);
  assert.deepEqual(calls.map(c => c.sessionId), [521, 588]);
  assert.deepEqual(calls.map(c => c.sessionType), ['PAPER', 'PAPER']);
  assert.equal(calls[0].url, '/api/v1/logs/decision-evidence');
  // 보호 범위는 PAPER 에만 적용
  for (const t of ['LIVE', 'DYNAMIC', 'DYN_PAPER', 'live']) assert.equal(isDecisionEvidenceProtected(t, 550), false);
});

test('응답의 세션/기간이 요청과 다르면 오류(0건 위장 금지)', async () => {
  const get = async () => ({ data: { success: true, data: evidence('PAPER', 999, 30), error: null } });
  await assert.rejects(fetchDecisionEvidence(get, 'PAPER', 10, 30));
  const fail = async () => ({ data: { success: false, data: null, error: { code: 'X', message: 'x' } } });
  await assert.rejects(fetchDecisionEvidence(fail, 'LIVE', 10, 7));
});

test('DYNAMIC 상세는 REAL→DYNAMIC, PAPER→DYN_PAPER, 미확인→조회 안 함', () => {
  assert.equal(resolveDecisionEvidenceSessionType('DYNAMIC', 'REAL'), 'DYNAMIC');
  assert.equal(resolveDecisionEvidenceSessionType('DYNAMIC', 'PAPER'), 'DYN_PAPER');
  assert.equal(resolveDecisionEvidenceSessionType('DYNAMIC', null), null);
  assert.equal(resolveDecisionEvidenceSessionType('LIVE', null), 'LIVE');
  assert.equal(resolveDecisionEvidenceSessionType('PAPER'), 'PAPER');
});

test('NO_SAMPLES/표본 0 은 0 bps 대신 표본 없음, 지연 null 은 미계측', () => {
  assert.deepEqual(driftView({ status: 'NO_SAMPLES', sampleCount: 0, avgSlippageBps: null, maxAbsSlippageBps: null, avgLatencyMs: null }),
    { kind: 'no-samples', label: '표본 없음' });
  assert.equal(driftView({ status: 'OK', sampleCount: 0, avgSlippageBps: 0, maxAbsSlippageBps: 0, avgLatencyMs: null }).kind, 'no-samples');
  const v = driftView({ status: 'OK', sampleCount: 3, avgSlippageBps: 1.5, maxAbsSlippageBps: 4.25, avgLatencyMs: null });
  assert.equal(v.kind, 'samples');
  assert.equal(v.avgSlippage, '1.50 bps');
  assert.equal(v.maxAbsSlippage, '4.25 bps');
  assert.equal(v.latency, '미계측');
});

test('FD13 avgLatencyMs 는 ms 단위로, null 은 미계측으로 표시', () => {
  const base = { status: 'OK', sampleCount: 3, avgSlippageBps: 1.5, maxAbsSlippageBps: 4.25 };
  assert.equal(driftView({ ...base, avgLatencyMs: 151.67 }).latency, '151.67 ms');
  assert.equal(driftView({ ...base, avgLatencyMs: 0 }).latency, '0 ms');
  assert.equal(driftView({ ...base, avgLatencyMs: null }).latency, '미계측');
});

test('설정 출처 4종 배지 라벨과 UNSET 은 0 이 아니라 — 로 표시', () => {
  assert.deepEqual(SETTING_SOURCE_LABEL, { SESSION_OVERRIDE: '세션 지정', GLOBAL_DB: '전역 DB', CODE_DEFAULT: '코드 기본값', UNSET: '미설정' });
  assert.equal(formatSettingValue(null, 'UNSET'), '—');
  assert.equal(formatSettingValue(0, 'UNSET'), '—');
  assert.equal(formatSettingValue(0, 'GLOBAL_DB'), '0');
  assert.equal(formatSettingValue(true, 'GLOBAL_DB'), '켜짐');
});

test('국면 UNSPECIFIED·지문 UNKNOWN 은 분리 집계', () => {
  const r = splitDistribution({ TREND: 2, UNSPECIFIED: 5, RANGE: 3 }, 'UNSPECIFIED');
  assert.deepEqual(r.known.map(i => i.key), ['RANGE', 'TREND']);
  assert.equal(r.unknownCount, 5);
  assert.equal(splitDistribution({ abc: 1 }, 'UNKNOWN').unknownCount, 0);
});

test('카드는 펼치기 전 조회하지 않고, 3개 상세 화면에 올바른 종류로 연결된다', () => {
  const card = source('../src/components/DecisionEvidenceCard.tsx');
  assert.match(card, /\{open \? <EvidenceBody/);
  assert.match(card, /queryKey: \['decision-evidence', sessionType, sessionId, days\]/);
  assert.match(source('../src/app/trading/[sessionId]/page.tsx'), /<DecisionEvidenceCard detailKind="LIVE"/);
  assert.match(source('../src/app/trading/dynamic/[id]/page.tsx'), /<DecisionEvidenceCard detailKind="DYNAMIC" sessionId=\{sid\} tradingMode=\{mode\.mode\}/);
  assert.match(source('../src/app/paper-trading/[sessionId]/page.tsx'), /<DecisionEvidenceCard detailKind="PAPER"/);
});

test('차단 사유 한국어 라벨: 등록 코드는 라벨, 긴 접두어 우선, 미등록은 원문 보존', async () => {
  const { formatBlockedReasonLabel, hasBlockedReasonLabel } = await import('../src/lib/decisionEvidence.ts');
  assert.equal(formatBlockedReasonLabel('EMA200 레짐 필터 — 현재가 EMA200 이하'), 'EMA200 하락 국면 필터');
  assert.equal(formatBlockedReasonLabel('BLACK_SWAN_GUARD 발동 — 1시간 내 급락'), '급락 방어(블랙스완) 발동');
  assert.equal(formatBlockedReasonLabel('BLACK_SWAN 쿨다운 — 3분 전'), '급락 차단 종목 대기 시간');
  assert.equal(formatBlockedReasonLabel('EXCHANGE_OUTAGE_HOLD_RELEASED'), '거래소 시세 장애 보류 해제');
  assert.equal(formatBlockedReasonLabel('EXCHANGE_OUTAGE_HOLD'), '거래소 시세 장애로 진입 보류');
  assert.equal(formatBlockedReasonLabel('TRIAL_COST_CAP_REACHED'), '시험 비용 한도 도달');
  assert.equal(formatBlockedReasonLabel('TRIAL_COST_CAP_ROW_INVALID'), '시험 비용 한도 설정 오류');
  assert.equal(formatBlockedReasonLabel('SUPERVISION_LEASE_EXPIRED'), '감독 임대 만료');
  assert.equal(formatBlockedReasonLabel('SUPERVISION_LEASE_PIN_MISMATCH'), '감독 임대 검증 실패');
  assert.equal(formatBlockedReasonLabel(' ENTRY_PAUSED '), '신규 진입 일시 중지');
  assert.equal(formatBlockedReasonLabel('ENTRY_FILTER_GATE 차단'), '진입 필터 게이트 차단');
  assert.equal(formatBlockedReasonLabel('이미 포지션 보유 중'), '이미 포지션 보유 중');
  assert.equal(formatBlockedReasonLabel('CIRCUIT_BREAKER'), 'CIRCUIT_BREAKER');
  for (const v of [null, undefined, '', '   ']) assert.equal(formatBlockedReasonLabel(v), '사유 미기록');
  assert.equal(hasBlockedReasonLabel('UNKNOWN_X'), false);
  assert.equal(hasBlockedReasonLabel('EMA200'), true);
  const card = source('../src/components/DecisionEvidenceCard.tsx');
  assert.match(card, /<code title=\{formatBlockedReasonLabel\(r\.key\)\}>\{r\.key\}<\/code>/);
});
