import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { getListViewState } from '../src/lib/listViewState.ts';
import {
    formatPerformanceValue, PERFORMANCE_DEFAULT_DATE, performanceRangeLabel,
    parseRegimeStrategyChanges, requirePerformanceData, shouldLoadPerformance,
} from '../src/lib/performanceView.ts';
import {
    getHistoryDeleteBlock, historyErrorMessage, requireTradingSessions,
} from '../src/lib/tradingHistory.ts';

test('performance values keep actual zero and omit units for unavailable valuations', () => {
    for (const value of [null, undefined, NaN, Infinity]) {
        assert.equal(formatPerformanceValue(value, { unit: '원', signed: true }), '—');
        assert.equal(formatPerformanceValue(value, { unit: '%', decimals: 2 }), '—');
    }
    assert.equal(formatPerformanceValue(0, { unit: '원', signed: true }), '0원');
    assert.equal(formatPerformanceValue(0, { unit: '%', decimals: 2 }), '0.00%');
    assert.equal(formatPerformanceValue(1000, { unit: '원', signed: true }), '+1,000원');
    assert.equal(formatPerformanceValue(-2.5, { unit: '%', decimals: 2, signed: true }), '-2.50%');
});

test('list distinguishes pending, failed, empty, filtered and stale successful rows', () => {
    assert.equal(getListViewState({ total: undefined, isError: false }), 'loading');
    assert.equal(getListViewState({ total: undefined, isError: true }), 'error');
    assert.equal(getListViewState({ total: 0, isError: false }), 'empty');
    assert.equal(getListViewState({ total: 3, visible: 0, isError: false }), 'filtered-empty');
    assert.equal(getListViewState({ total: 3, visible: 1, isError: true }), 'ready');
});

test('performance requests are live only and labels match the successful date scope', () => {
    assert.equal(shouldLoadPerformance('live'), true);
    assert.equal(shouldLoadPerformance('paper'), false);
    assert.equal(performanceRangeLabel(PERFORMANCE_DEFAULT_DATE), '청산일 2026-06-23 이후');
    assert.equal(performanceRangeLabel(''), '전체 기간');
    const page = readFileSync(new URL('../src/app/performance/page.tsx', import.meta.url), 'utf8');
    assert.doesNotMatch(page, /paperTradingApi|paperData|paper-trading\/performance/);
    assert.equal([...page.matchAll(/enabled: liveEnabled/g)].length, 2);
});

test('failed performance envelopes and missing history lists are genuine errors', () => {
    for (const payload of [{ success: true, data: null }, { success: false, data: [] }]) {
        assert.throws(() => requirePerformanceData(payload));
        assert.throws(() => requireTradingSessions(payload));
    }
    assert.throws(() => requireTradingSessions(undefined));
    assert.throws(() => requireTradingSessions({ success: true, data: {} }));
    assert.deepEqual(requireTradingSessions({ success: true, data: [] }), []);
    assert.deepEqual(requirePerformanceData({ success: true, data: [] }), []);
});

test('history deletion uses the current row and preserves the server rejection detail', () => {
    const row = { id: 522, sessionType: 'PAPER', status: 'STOPPED' };
    for (const status of ['CREATED', 'STOPPED', 'EMERGENCY_STOPPED']) {
        assert.equal(getHistoryDeleteBlock([{ ...row, status }], row.id), null);
    }
    for (const status of ['RUNNING', 'DELETED', undefined]) {
        assert.match(getHistoryDeleteBlock([{ ...row, status }], row.id), /종료 상태가 아님/);
    }
    assert.match(getHistoryDeleteBlock([{ ...row, sessionType: 'REAL' }], row.id), /원장 보존/);
    assert.match(getHistoryDeleteBlock([{ ...row, sessionType: null }], row.id), /모드 미확인/);
    assert.match(getHistoryDeleteBlock([], row.id), /최신 목록/);
    assert.match(getHistoryDeleteBlock(undefined, row.id), /최신 목록/);
    assert.equal(historyErrorMessage({ response: { data: { error: { message: ' 정산 대기 ' } } } }, '삭제 실패'), '정산 대기');
    assert.equal(historyErrorMessage(new Error('요청 거절'), '삭제 실패'), '요청 거절');
    assert.equal(historyErrorMessage({ response: { data: '<html>' } }, '삭제 실패'), '삭제 실패');
});

test('malformed regime strategy metadata cannot break the performance view', () => {
    for (const raw of [undefined, null, '', '{', '{}', '"ACTIVATED:RSI"']) {
        assert.deepEqual(parseRegimeStrategyChanges(raw), []);
    }
    assert.deepEqual(parseRegimeStrategyChanges('["ACTIVATED:RSI", null, 42, "DEACTIVATED:CCI"]'), [
        'ACTIVATED:RSI', 'DEACTIVATED:CCI',
    ]);
});
