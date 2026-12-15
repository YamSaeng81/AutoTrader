import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';
import { test } from 'node:test';
import { evaluatedMetric, formatSignalMetric, observationState, requireObservationData } from '../src/lib/observationState.ts';

const hooks = registerHooks({
    resolve(specifier, context, nextResolve) {
        if (specifier.startsWith('@/')) {
            return nextResolve(new URL(`../src/${specifier.slice(2)}.ts`, import.meta.url).href, context);
        }
        return nextResolve(/^\.\.?\//.test(specifier) && !/\.[a-z]+$/i.test(specifier)
            ? `${specifier}.ts` : specifier, context);
    },
});
const { recheckIds, visiblePaperHistoryRows } = await import('../src/lib/paperHistoryRow.ts');
hooks.deregister();

test('모의이력은 양쪽 경계를 포함한 보호 66세션 전체를 캐시·표시·집계 대상에서 제외한다', () => {
    const rows = Array.from({ length: 68 }, (_, index) => ({ id: 521 + index, pnl: 100 }));
    const visible = visiblePaperHistoryRows([...rows, { id: '550', pnl: 200 }, { id: null, pnl: 200 }]);
    assert.deepEqual(visible.map(row => row.id), [521, 588]);
    assert.equal(visible.reduce((sum, row) => sum + row.pnl, 0), 200);
    assert.deepEqual(visiblePaperHistoryRows([{ id: 522 }, { id: 550 }, { id: 587 }]), []);
});

test('보호 양쪽 경계와 내부 세션은 목록에 없더라도 단건·다건 삭제 검사에서 차단한다', () => {
    const rows = [521, 522, 550, 587, 588].map(id => ({
        id, status: 'STOPPED', pendingCloseCount: 0, valuationStatus: '평가 완료',
    }));
    const expected = [522, 550, 587].map(id => ({ id, why: '보존 대상' }));
    assert.deepEqual(recheckIds(rows.map(row => row.id), rows), expected);
    assert.deepEqual(recheckIds(rows.map(row => row.id), visiblePaperHistoryRows(rows)), expected);
    assert.deepEqual(recheckIds([587], visiblePaperHistoryRows(rows)), [expected[2]]);
});

test('오류와 로딩은 0건에 우선하고 원본 0건·필터 0건·빈 페이지를 구분한다', () => {
    const empty = { isError: false, isPending: false, total: 0, visible: 0 };
    assert.equal(observationState({ ...empty, isError: true, filtered: true }), 'error');
    assert.equal(observationState({ ...empty, isError: true, visible: 10 }), 'error');
    assert.equal(observationState({ ...empty, isPending: true }), 'loading');
    assert.equal(observationState(empty), 'empty');
    assert.equal(observationState({ ...empty, filtered: true }), 'filtered-empty');
    assert.equal(observationState({ ...empty, total: 20, filtered: true }), 'filtered-empty');
    assert.equal(observationState({ ...empty, total: 20 }), 'page-empty');
    assert.equal(observationState({ ...empty, total: 20, visible: 2, filtered: true }), 'ready');
});

test('서버 실패와 누락 응답만 오류이며 성공한 빈 배열은 유지한다', () => {
    assert.throws(() => requireObservationData({ success: false, data: [] }));
    assert.throws(() => requireObservationData({ success: true, data: null }));
    assert.throws(() => requireObservationData({ success: true }));
    assert.deepEqual(requireObservationData({ success: true, data: [] }), []);
});

test('미확정 지표는 대시, 평가가 끝난 실제 0은 0%로 표시한다', () => {
    for (const value of [null, undefined, NaN, Infinity]) {
        assert.equal(formatSignalMetric(evaluatedMetric(value, 5), 'rate'), '—');
    }
    assert.equal(formatSignalMetric(evaluatedMetric(0, 0), 'rate'), '—');
    assert.equal(formatSignalMetric(evaluatedMetric(0, 1), 'rate'), '0.0%');
    assert.equal(formatSignalMetric(evaluatedMetric(0, 1), 'return'), '+0.00%');
    assert.equal(formatSignalMetric(evaluatedMetric(-1.25, 1), 'return'), '-1.25%');
    assert.equal(formatSignalMetric(evaluatedMetric(0.666, 3), 'rounded-rate'), '67%');
});
