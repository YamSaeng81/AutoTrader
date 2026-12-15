import assert from 'node:assert/strict';
import { test } from 'node:test';
import {
    MAX_HOLD_HOURS,
    parseEntryFilter,
    parseMaxHoldHours,
    sessionCreationOptions,
} from '../src/lib/tradingFormOptions.ts';

const emptyFilter = {
    blockBtcBearMacro: false,
    minCoinRet24hPct: '',
    minVolumeRatio20: '',
};
const recommended = { ...emptyFilter, blockBtcBearMacro: true, minCoinRet24hPct: '3.0' };
const paperParams = { paperExecutionMode: 'LIVE_ALIGNED' };

test('OFF and blank hold hours leave the regular live and paper request JSON unchanged', () => {
    const filter = parseEntryFilter(null, 'M15', false);
    const holdHours = parseMaxHoldHours('');
    assert.deepEqual(filter, {});
    assert.deepEqual(holdHours, {});
    assert.deepEqual(sessionCreationOptions(filter.value, holdHours.value), {});
    assert.deepEqual(sessionCreationOptions(filter.value, holdHours.value, paperParams), {
        strategyParams: paperParams,
    });
});

test('opt-in with no configured filters omits all filter keys', () => {
    const filter = parseEntryFilter(emptyFilter, 'H1', false);
    assert.deepEqual(filter, {});
    assert.deepEqual(sessionCreationOptions(filter.value, 24), { maxHoldHours: 24 });
});

test('the F1+F2 preset emits flat typed keys alongside the existing paper parameters', () => {
    const filter = parseEntryFilter(recommended, 'H1', false);
    assert.equal(filter.error, undefined);
    assert.deepEqual(sessionCreationOptions(filter.value, 0, paperParams), {
        strategyParams: {
            paperExecutionMode: 'LIVE_ALIGNED',
            'entryFilter.blockBtcBearMacro': true,
            'entryFilter.minCoinRet24hPct': 3,
        },
        maxHoldHours: 0,
    });
    assert.deepEqual(paperParams, { paperExecutionMode: 'LIVE_ALIGNED' });
});

test('individual F2 and F3 work without F1 and preserve a zero F2 threshold', () => {
    const filter = parseEntryFilter({ ...emptyFilter, minCoinRet24hPct: '0', minVolumeRatio20: '1.5' }, 'M15', false);
    assert.equal(filter.error, undefined);
    assert.deepEqual(sessionCreationOptions(filter.value, undefined), {
        strategyParams: {
            'entryFilter.blockBtcBearMacro': false,
            'entryFilter.minCoinRet24hPct': 0,
            'entryFilter.minVolumeRatio20': 1.5,
        },
    });
});

test('F1 requires H1', () => {
    for (const timeframe of ['M1', 'M15', 'H4', 'D1']) {
        const result = parseEntryFilter(recommended, timeframe, false);
        assert.match(result.error, /H1/);
        assert.equal(result.value, undefined);
    }
    assert.equal(parseEntryFilter(recommended, 'H1', false).error, undefined);
});

test('DAILY_SMA20 blocks opt-in but accepts OFF', () => {
    for (const filter of [recommended, { ...emptyFilter, minVolumeRatio20: '2' }, emptyFilter]) {
        const result = parseEntryFilter(filter, 'H1', true);
        assert.match(result.error, /DAILY_SMA20/);
        assert.equal(result.value, undefined);
    }
    assert.deepEqual(parseEntryFilter(null, 'H1', true), {});
});

test('backend F2 and F3 boundaries are inclusive and reject values outside the profile', () => {
    const bounds = [
        { key: 'minCoinRet24hPct', min: 0, max: 20, invalid: ['-20', '-0.01', '20.01', '100', 'NaN'] },
        { key: 'minVolumeRatio20', min: 1, max: 10, invalid: ['0.1', '0.99', '10.01', '50', 'Infinity'] },
    ];
    for (const { key, min, max, invalid } of bounds) {
        for (const limit of [min, max]) {
            assert.deepEqual(parseEntryFilter({ ...emptyFilter, [key]: String(limit) }, 'D1', false), {
                value: { [key]: limit },
            });
        }
        for (const input of invalid) {
            const result = parseEntryFilter({ ...emptyFilter, [key]: input }, 'D1', false);
            assert.ok(result.error, `${key}=${input}`);
            assert.equal(result.value, undefined);
        }
    }
});

test('maxHoldHours omits empty input and preserves zero and whole hours', () => {
    for (const input of ['', '  ']) {
        const result = parseMaxHoldHours(input);
        assert.deepEqual(result, {});
        assert.deepEqual(sessionCreationOptions(undefined, result.value), {});
    }
    for (const hours of [0, 1, 24, MAX_HOLD_HOURS]) {
        const result = parseMaxHoldHours(String(hours));
        assert.deepEqual(result, { value: hours });
        assert.deepEqual(sessionCreationOptions(undefined, result.value), { maxHoldHours: hours });
    }
});

test('maxHoldHours rejects negative, fractional, nonnumeric and out-of-range values', () => {
    for (const input of ['-1', '0.5', 'NaN', 'Infinity', String(MAX_HOLD_HOURS + 1)]) {
        const result = parseMaxHoldHours(input);
        assert.ok(result.error, input);
        assert.equal(result.value, undefined);
    }
});

test('paper bulk creation requires empty maxHoldHours', () => {
    assert.deepEqual(parseMaxHoldHours('', true), {});
    for (const input of ['0', '24']) {
        const result = parseMaxHoldHours(input, true);
        assert.match(result.error, /한 개만/);
        assert.equal(result.value, undefined);
    }
});
