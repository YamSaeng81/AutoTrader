import assert from 'node:assert/strict';
import { test } from 'node:test';
import { getBacktestExperimentBadges } from '../src/lib/backtestExperimentBadges.ts';

test('labels all five overrides from the stored configuration', () => {
  const configJson = {
    _exitOverrides: {
      entryFilter: { blockBtcBearMacro: true, minCoinRet24hPct: '3.00' },
      volTarget: { targetDailyVolPct: '2.50', minScale: '0.25' },
      profitTrailing: { activationPct: '3', distancePct: '2', breakevenBufferPct: '0.3' },
      maxHoldHours: 0,
      stopLossPct: '1.25',
    },
  };
  const expected = ['F1+F2 ≥3%', 'VT 2.5%', '트레일링 3% / 2% / 0.3%', '무제한(0h)', '손절 1.25%'];
  assert.deepEqual(getBacktestExperimentBadges({ configJson }), expected);
  assert.deepEqual(getBacktestExperimentBadges({ configJson: JSON.stringify(configJson) }), expected);
  assert.deepEqual(getBacktestExperimentBadges({ configJson: '{', config: configJson }), expected);
});

test('keeps existing rows without overrides free of badges', () => {
  for (const configJson of [undefined, null, '', '{', 'null', '[]', '42', [], {},
    { entryFilter: { blockBtcBearMacro: true }, maxHoldHours: 0 },
    { _exitOverrides: [] }, { _exitOverrides: null }, { _exitOverrides: {} },
    { _exitOverrides: { signalExitEnabled: false } },
  ]) {
    assert.deepEqual(getBacktestExperimentBadges({ configJson }), []);
  }
});

test('preserves zero thresholds and accepts inclusive profile boundaries', () => {
  assert.deepEqual(getBacktestExperimentBadges({
    config: { _exitOverrides: {
      entryFilter: { minCoinRet24hPct: 0, minVolumeRatio20: 1 },
      volTarget: { targetDailyVolPct: 0.5 },
      profitTrailing: { activationPct: 1.4, distancePct: 1.1, breakevenBufferPct: 0.3 },
      maxHoldHours: '48',
    } },
  }), ['F2 ≥0%+F3 ≥1×', 'VT 0.5%', '트레일링 1.4% / 1.1% / 0.3%', '최대 48h']);
});

test('ignores malformed values while preserving other valid overrides', () => {
  for (const invalid of [null, true, '', ' ', '0x2', '2%', [], NaN, Infinity, -1]) {
    assert.deepEqual(getBacktestExperimentBadges({
      configJson: { _exitOverrides: { maxHoldHours: invalid, stopLossPct: invalid } },
    }), []);
  }
  assert.deepEqual(getBacktestExperimentBadges({
    configJson: { _exitOverrides: {
      entryFilter: { blockBtcBearMacro: 'true', minCoinRet24hPct: 21, minVolumeRatio20: 0.9 },
      volTarget: { targetDailyVolPct: 10.1 },
      profitTrailing: { activationPct: 2, distancePct: 2, breakevenBufferPct: 0.3 },
      maxHoldHours: 1.5,
      stopLossPct: 2,
    } },
  }), ['손절 2%']);
});
