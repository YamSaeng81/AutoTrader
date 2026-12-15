import assert from 'node:assert/strict';
import { test } from 'node:test';
import axios from 'axios';

test('all four VolTarget endpoints serialize ON as a nested object and omit OFF', async (t) => {
    const sent = [];
    const job = { success: true, data: { jobId: 42, message: 'Job accepted' } };
    const originalAdapter = axios.defaults.adapter;
    t.after(() => { axios.defaults.adapter = originalAdapter; });
    axios.defaults.adapter = async (config) => {
        sent.push({ url: config.url, body: JSON.parse(config.data) });
        return { data: job, status: 200, statusText: 'OK', headers: {}, config };
    };

    const { backtestApi } = await import('../src/lib/api.ts');
    const dates = { timeframe: 'H1', startDate: '2025-01-01', endDate: '2025-06-01' };
    const single = { ...dates, coinPair: 'KRW-BTC', strategyType: 'COMPOSITE_BREAKOUT' };
    const batch = { ...dates, coinPairs: ['KRW-BTC'], strategyTypes: ['COMPOSITE_BREAKOUT'] };
    const cases = [
        [backtestApi.run, '/api/v1/backtest/run-async', single],
        [backtestApi.runBatch, '/api/v1/backtest/batch-async', batch],
        [backtestApi.walkForward, '/api/v1/backtest/walk-forward', { ...single, inSampleRatio: 0.7, windowCount: 3 }],
        [backtestApi.walkForwardBatch, '/api/v1/backtest/walk-forward-batch-async', { ...batch, inSampleRatio: 0.7, windowCount: 3 }],
    ];
    const volTarget = { targetDailyVolPct: 2.5, minScale: 0.25 };

    for (const [submit, url, request] of cases) {
        await submit({ ...request, volTarget: undefined });
        assert.deepEqual(sent.pop(), { url, body: request });
        await submit({ ...request, volTarget, entryFilter: { minCoinRet24hPct: 3 } });
        assert.deepEqual(sent.pop(), { url, body: { ...request, volTarget, entryFilter: { minCoinRet24hPct: 3 } } });
    }

    const singleAsyncCases = [
        [{}, {}],
        [{ entryFilter: { minVolumeRatio20: 1.5 } }, { entryFilter: { minVolumeRatio20: 1.5 } }],
        [
            { volTarget: { targetDailyVolPct: 3 }, entryFilter: { blockBtcBearMacro: false } },
            { volTarget: { targetDailyVolPct: 3 } },
        ],
    ];
    for (const [options, serializedOptions] of singleAsyncCases) {
        assert.deepEqual(await backtestApi.run({ ...single, ...options }), job);
        assert.deepEqual(sent.pop(), {
            url: '/api/v1/backtest/run-async',
            body: { ...single, ...serializedOptions },
        });
    }
});
