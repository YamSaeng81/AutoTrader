import assert from 'node:assert/strict';
import { test } from 'node:test';
import axios from 'axios';
import {
    ENTRY_PAUSE_REASON_MAX_LENGTH, ENTRY_PAUSE_UNSUPPORTED,
    getActiveEntryPause, getEntryPauseFallback, getEntryPauseSourceInfo, parseEntryPauseStatus, validateEntryPauseReason,
} from '../src/lib/entryPause.ts';

const allowed = { paused: false, reason: null, source: null, updatedBy: null, updatedAt: null };

test('the read-only notice uses only a successful paused status', () => {
    const paused = { ...allowed, paused: true, source: 'MANUAL' };
    assert.equal(getActiveEntryPause({ data: paused, isError: false }), paused);
    for (const data of [allowed, undefined, getEntryPauseFallback({ response: { status: 404 } })]) {
        assert.equal(getActiveEntryPause({ data, isError: false }), null);
    }
    assert.equal(getActiveEntryPause({ data: paused, isError: true }), null);
});

test('entry pause parses allowed and paused states without coercing malformed responses', () => {
    assert.deepEqual(parseEntryPauseStatus({ success: true, data: allowed }), allowed);
    const paused = {
        paused: true, reason: ' limit reached ', source: 'CALENDAR_MONTH_LOSS',
        updatedBy: '  ', updatedAt: ' 2026-12-15T04:00:00Z ',
    };
    assert.deepEqual(parseEntryPauseStatus({ success: true, data: paused }), {
        ...paused, reason: 'limit reached', updatedBy: null, updatedAt: '2026-12-15T04:00:00Z',
    });
    for (const data of [null, {}, { ...allowed, paused: 'false' }, { ...allowed, source: 'UNKNOWN' },
        { ...allowed, reason: 42 }, { ...allowed, updatedBy: undefined }, { ...allowed, updatedAt: 42 }]) {
        assert.throws(() => parseEntryPauseStatus({ success: true, data }));
    }
    assert.throws(() => parseEntryPauseStatus({ success: false, data: allowed }));
});

test('pause requires a trimmed reason, resume allows blank, and both enforce the length limit', () => {
    assert.equal(validateEntryPauseReason(' \n\t ', true).valid, false);
    assert.deepEqual(validateEntryPauseReason(' \n\t ', false), { valid: true, reason: '' });
    assert.deepEqual(validateEntryPauseReason(' 점검 ', true), { valid: true, reason: '점검' });
    const max = '가'.repeat(ENTRY_PAUSE_REASON_MAX_LENGTH);
    for (const required of [true, false]) {
        assert.deepEqual(validateEntryPauseReason(` ${max} `, required), { valid: true, reason: max });
        assert.equal(validateEntryPauseReason(max + '가', required).valid, false);
    }
});

test('resume explains a manual pause and emphasizes an automatic monthly loss pause', () => {
    const manual = getEntryPauseSourceInfo('MANUAL');
    assert.equal(manual.label, '수동');
    assert.match(manual.resumeMessage, /신규 매수가 다시 허용/);
    assert.doesNotMatch(manual.resumeMessage, /자동/);
    const automatic = getEntryPauseSourceInfo('CALENDAR_MONTH_LOSS');
    assert.equal(automatic.label, '달력월 손실 한도');
    assert.match(automatic.resumeMessage, /달력월 손실 한도에 도달해 자동으로 중단/);
    assert.equal(getEntryPauseSourceInfo(null).label, '미확인');
});

test('only HTTP 404 shows the unsupported API notice', () => {
    assert.equal(getEntryPauseFallback({ response: { status: 404 } }), ENTRY_PAUSE_UNSUPPORTED);
    for (const error of [null, new Error('404'), { status: 404 }, { response: { status: '404' } },
        { response: { status: 401 } }, { response: { status: 503 } }]) {
        assert.equal(getEntryPauseFallback(error), null);
    }
});

test('entry pause API uses the contracted HTTP verbs, paths and payloads', async (t) => {
    const originalAdapter = axios.defaults.adapter;
    t.after(() => { axios.defaults.adapter = originalAdapter; });
    const sent = [];
    const envelope = { success: true, data: allowed };
    axios.defaults.adapter = async (config) => {
        sent.push([config.method, config.url, config.data && JSON.parse(config.data)]);
        return { data: envelope, status: 200, statusText: 'OK', headers: {}, config };
    };

    const { entryPauseApi } = await import('../src/lib/api.ts');
    assert.deepEqual(await entryPauseApi.get(), envelope);
    await entryPauseApi.pause({ reason: '점검', updatedBy: 'operator' });
    await entryPauseApi.resume();
    await entryPauseApi.resume({ reason: '완료', updatedBy: 'operator' });
    const path = '/api/v1/trading/entry-pause';
    assert.deepEqual(sent, [
        ['get', path, undefined],
        ['post', path, { reason: '점검', updatedBy: 'operator' }],
        ['post', `${path}/resume`, {}],
        ['post', `${path}/resume`, { reason: '완료', updatedBy: 'operator' }],
    ]);
});
