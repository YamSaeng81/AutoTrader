import test from 'node:test';
import assert from 'node:assert/strict';
import { collectionViewState, walkForwardGateState } from '../src/lib/operationsViewState.mjs';
import { maskProtectedLogMessage, PROTECTED_LOG_MESSAGE } from '../src/lib/serverLogProtection.mjs';

test('masks the entire message for protected PAPER IDs, including the endpoints', () => {
    for (let id = 522; id <= 587; id++) {
        assert.equal(maskProtectedLogMessage(`[VolTarget 적용] PAPER #${id} BTC 민감 정보`), PROTECTED_LOG_MESSAGE);
    }
    for (const line of [
        '모의투자 전략 실행 오류 (sessionId=522): 민감 정보',
        '모의투자[LIVE_ALIGNED] 세션 중단 (id=587)',
        '모의 매수 체결 (sessionId=550): 민감 정보',
        'Evaluation attempt blocked: engine=PAPER sid=550',
        'LIVE #550 | PAPER #550',
    ]) {
        assert.equal(maskProtectedLogMessage(line), PROTECTED_LOG_MESSAGE, line);
    }
});

test('keeps LIVE, DYNAMIC, DYN_PAPER and unprotected PAPER references visible', () => {
    for (const line of [
        'LIVE #550', 'DYNAMIC #550', 'DYN_PAPER #550',
        '동적 모의투자 sessionId=550', 'PAPER #521', 'PAPER #588',
        'PAPER #5500', 'PAPER #521 | LIVE #550',
    ]) {
        assert.equal(maskProtectedLogMessage(line), line);
    }
});

test('uses the known paper logger when the message only has a session ID', () => {
    const line = '레짐 선감지 실패 (sessionId=550)';
    assert.equal(maskProtectedLogMessage(line, 'com.cryptoautotrader.api.service.PaperTradingService'), PROTECTED_LOG_MESSAGE);
    assert.equal(maskProtectedLogMessage(line, 'LiveTradingService'), line);
});

for (const page of ['data summary', 'strategy list']) {
    test(`${page} distinguishes loading, error, empty and populated results`, () => {
        const idle = { isError: false, isLoading: false };
        assert.equal(collectionViewState({ ...idle, isLoading: true }, []), 'loading');
        assert.equal(collectionViewState({ ...idle, isError: true }, []), 'error');
        assert.equal(collectionViewState({ ...idle, isError: true }, [{}]), 'error');
        assert.equal(collectionViewState(idle, []), 'empty');
        assert.equal(collectionViewState(idle, [{}]), 'ready');
    });
}

test('WF gate distinguishes confirmed OFF and ON from pending and failed requests', () => {
    assert.equal(walkForwardGateState({ isError: false }), 'loading');
    assert.equal(walkForwardGateState({ isError: true, data: { gateEnabled: false } }), 'error');
    assert.equal(walkForwardGateState({ isError: false, data: { gateEnabled: false } }), 'off');
    assert.equal(walkForwardGateState({ isError: false, data: { gateEnabled: true } }), 'on');
});
