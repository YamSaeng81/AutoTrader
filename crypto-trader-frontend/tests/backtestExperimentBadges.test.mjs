import assert from 'node:assert/strict';
import { test } from 'node:test';
import { getBacktestExperimentBadges, matchesBacktestExperimentFilter } from '../src/lib/backtestExperimentBadges.ts';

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

test('keeps legacy and default backtest detail responses free of badges', () => {
  const legacyDetail = { id: '42', strategyType: 'DAILY_SMA20', coinPair: 'KRW-BTC' };
  const defaultConfig = { maxHoldHours: 0, stopLossPct: 2 };
  assert.deepEqual(getBacktestExperimentBadges(legacyDetail), []);
  assert.deepEqual(getBacktestExperimentBadges({ ...legacyDetail, config: defaultConfig }), []);
  assert.deepEqual(getBacktestExperimentBadges({ ...legacyDetail, configJson: JSON.stringify(defaultConfig) }), []);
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

const experimentFilters = ['ALL', 'ENTRY_FILTER', 'VOL_TARGET', 'OTHER_OVERRIDE', 'DEFAULT_V6'];

function assertMatchesOnly(result, expected) {
  assert.deepEqual(
    experimentFilters.filter(filter => matchesBacktestExperimentFilter(result, filter)),
    ['ALL', ...expected],
  );
}

test('matches each experiment filter independently when overrides coexist', () => {
  const entryFilter = { blockBtcBearMacro: true, minCoinRet24hPct: 3 };
  const volTarget = { targetDailyVolPct: 2.5 };
  assertMatchesOnly({
    configJson: JSON.stringify({ _exitOverrides: { entryFilter, volTarget } }),
  }, ['ENTRY_FILTER', 'VOL_TARGET']);
  assertMatchesOnly({
    config: { _exitOverrides: { entryFilter, volTarget, maxHoldHours: 0 } },
  }, ['ENTRY_FILTER', 'VOL_TARGET', 'OTHER_OVERRIDE']);
});

test('matches a standalone VolTarget, trailing, or stop-loss override', () => {
  assertMatchesOnly({
    configJson: { _exitOverrides: { volTarget: { targetDailyVolPct: 2.5 } } },
  }, ['VOL_TARGET']);
  assertMatchesOnly({
    configJson: { _exitOverrides: { profitTrailing: { activationPct: 3, distancePct: 2, breakevenBufferPct: 0.3 } } },
  }, ['OTHER_OVERRIDE']);
  assertMatchesOnly({
    configJson: '{',
    config: { _exitOverrides: { stopLossPct: 2 } },
  }, ['OTHER_OVERRIDE']);
});

test('matches default v6 when neither config contains a valid experiment badge', () => {
  for (const result of [
    {},
    { configJson: '{' },
    { config: { maxHoldHours: 0, stopLossPct: 2 } },
    { configJson: { _exitOverrides: { signalExitEnabled: false } } },
    { configJson: { _exitOverrides: {
      entryFilter: { minCoinRet24hPct: 21 },
      volTarget: { targetDailyVolPct: 0.49 },
      profitTrailing: { activationPct: 2, distancePct: 2, breakevenBufferPct: 0.3 },
      maxHoldHours: -1,
      stopLossPct: 0,
    } } },
  ]) {
    assertMatchesOnly(result, ['DEFAULT_V6']);
  }
});
