import assert from 'node:assert/strict';
import { test } from 'node:test';
import { getHealthHistoryState, healthCheckExecution, summarizeHealthSnapshot, visibleHealthDetails } from '../src/lib/healthCheckView.ts';
import { classifyUpbitQuery } from '../src/lib/upbitStatusView.ts';

const emptySnapshot = {
    id: 1, checkedAt: '',
    balanceMismatchCount: 0, balanceMismatchDetail: null,
    orderSequenceGap: 0, sequenceGapChecked: true,
    ghostPositionCount: 0, ghostPositionDetail: null,
    stuckPositionCount: 0, stuckPositionDetail: null,
};

test('보호 PAPER 세션의 양쪽 경계를 포함해 세 상세 목록에서 제외한다', () => {
    const protectedRows = [522, 550, 587].map(sessionId => ({ sessionKind: 'PAPER', sessionId, availableKrw: 1000 }));
    const visibleRows = [
        { sessionKind: 'PAPER', sessionId: 521 },
        { sessionKind: 'PAPER', sessionId: 588 },
        ...['LIVE', 'DYNAMIC', 'DYN_PAPER'].map(sessionKind => ({ sessionKind, sessionId: 550, availableKrw: 1000 })),
    ];
    const rows = Object.freeze([...protectedRows, ...visibleRows]);
    const result = summarizeHealthSnapshot({
        ...emptySnapshot,
        balanceMismatchDetail: rows,
        ghostPositionDetail: rows,
        stuckPositionDetail: rows,
    });
    assert.deepEqual(result.details, [visibleRows, visibleRows, visibleRows]);
    assert.deepEqual(visibleHealthDetails(protectedRows), []);
    assert.deepEqual(visibleHealthDetails(null), []);
});

test('건전성 요약은 정상, 일부 미확인, 이상을 구분한다', () => {
    assert.equal(summarizeHealthSnapshot(emptySnapshot).status, 'clear');
    const unchecked = { ...emptySnapshot, sequenceGapChecked: false, orderSequenceGap: 7 };
    assert.equal(summarizeHealthSnapshot(unchecked).status, 'partial');
    assert.equal(summarizeHealthSnapshot(unchecked).anomalyCount, 0);
    const anomaly = summarizeHealthSnapshot({ ...emptySnapshot, orderSequenceGap: 7, ghostPositionCount: 2 });
    assert.equal(anomaly.status, 'anomaly');
    assert.equal(anomaly.anomalyCount, 3);
});

test('건전성 이력은 초기 조회 실패와 정상 빈 이력을 구분하고 기존 결과를 유지한다', () => {
    assert.equal(getHealthHistoryState(null, ''), 'loading');
    assert.equal(getHealthHistoryState(null, '실패'), 'error');
    assert.equal(getHealthHistoryState([], ''), 'empty');
    assert.equal(getHealthHistoryState([], '실패'), 'empty');
    assert.equal(getHealthHistoryState([emptySnapshot], '실패'), 'ready');
});

test('업비트 조회는 로딩, 조회 실패, 성공 응답의 빈 값과 실제 미연결·0원을 구분한다', () => {
    const idle = { isError: false, isPending: false };
    const ok = data => ({ success: true, data, error: null });
    const actual = ok({ connected: false, totalAssetKrw: 0 });
    assert.equal(classifyUpbitQuery(undefined, { ...idle, isPending: true }).state, 'loading');
    assert.equal(classifyUpbitQuery(undefined, { ...idle, isError: true }).state, 'error');
    assert.equal(classifyUpbitQuery(actual, { ...idle, isError: true }).state, 'error');
    assert.equal(classifyUpbitQuery({ success: false, data: null, error: null }, idle).state, 'error');
    assert.equal(classifyUpbitQuery(ok(null), idle).state, 'empty');
    assert.deepEqual(classifyUpbitQuery(actual, idle), { state: 'ready', data: actual.data });
});

test('failed health checks take precedence over empty metrics and preserve the source', () => {
    const failed = summarizeHealthSnapshot({
        ...emptySnapshot, status: 'FAILED', errorType: 'DATABASE_TIMEOUT', triggerSource: 'SCHEDULED',
    });
    assert.equal(failed.anomalyCount, 0);
    assert.equal(failed.status, 'failed');
    assert.equal(failed.errorSummary, 'DATABASE_TIMEOUT');
    assert.equal(failed.sourceLabel, '자동(08:30)');
    const trigger = healthCheckExecution({ triggered: false, status: 'FAILED', errorType: null, triggerSource: 'MANUAL' });
    assert.equal(trigger.failed, true);
    assert.equal(trigger.sourceLabel, '수동');
    assert.ok(trigger.errorSummary);
});

test('legacy health response retains the existing status and has no source or error summary', () => {
    const legacy = summarizeHealthSnapshot(emptySnapshot);
    assert.equal(legacy.status, 'clear');
    assert.deepEqual(healthCheckExecution({ triggered: true }), {
        failed: false, errorSummary: null, sourceLabel: null,
    });
    assert.equal(healthCheckExecution({ status: 'OK', errorType: 'OLD_ERROR' }).errorSummary, null);
});
