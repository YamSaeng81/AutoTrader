import assert from 'node:assert/strict';
import { test } from 'node:test';
import { backtestDetailState, schedulerConfigState } from '../src/lib/backtestViewState.ts';

test('scheduler settings require a successful response before opening the form', () => {
    assert.equal(schedulerConfigState({ isPending: true, isError: false }), 'loading');
    assert.equal(schedulerConfigState({ isPending: false, isError: false, data: null }), 'error');
    const data = { enabled: false };
    assert.equal(schedulerConfigState({ isPending: false, isError: true, data }), 'error');
    assert.equal(schedulerConfigState({ isPending: false, isError: false, data }), 'ready');
});

test('backtest detail distinguishes missing results from transport failures', () => {
    const state = (overrides) => backtestDetailState({
        isPending: false, isError: false, error: null, data: undefined, ...overrides,
    });
    assert.equal(state({ isPending: true }), 'loading');
    assert.equal(state({ data: null }), 'missing');
    assert.equal(state({ isError: true, error: { response: { status: 404 } } }), 'missing');
    const badRequest = (message) => ({
        isError: true,
        error: { response: { status: 400, data: { error: { code: 'BAD_REQUEST', message } } } },
    });
    assert.equal(state(badRequest('백테스트 결과 없음: id=1')), 'missing');
    assert.equal(state(badRequest('잘못된 요청')), 'error');
    assert.equal(state({ isError: true, error: new Error('network') }), 'error');
    assert.equal(state({ isError: true, error: { response: { status: 503 } }, data: { id: 1 } }), 'error');
    assert.equal(state({ data: { id: 1 } }), 'ready');
});
