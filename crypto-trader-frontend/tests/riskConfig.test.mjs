import assert from 'node:assert/strict';
import { test } from 'node:test';
import { getRegisteredRiskMismatches, getRiskConfigLoadState } from '../src/lib/riskConfig.ts';

const registered = { maxDailyLossPct: 3.0, maxPortfolioDrawdownPct: 15.0 };

test('registered stage requires numerical equality on the two guard fields only', () => {
  assert.deepEqual(getRegisteredRiskMismatches({
    ...registered, maxWeeklyLossPct: 0, maxMonthlyLossPct: 8, mddThresholdPct: 10,
  }), []);
});

test('daily limit rejects values immediately above and below 3.0%', () => {
  for (const maxDailyLossPct of [2.99, 3.01, 0, null, undefined]) {
    assert.deepEqual(getRegisteredRiskMismatches({ ...registered, maxDailyLossPct }), ['maxDailyLossPct']);
  }
});

test('cumulative drawdown rejects values immediately above and below 15.0%', () => {
  for (const maxPortfolioDrawdownPct of [14.99, 15.01, 0, null, undefined]) {
    assert.deepEqual(getRegisteredRiskMismatches({ ...registered, maxPortfolioDrawdownPct }), ['maxPortfolioDrawdownPct']);
  }
  assert.deepEqual(getRegisteredRiskMismatches({}), ['maxDailyLossPct', 'maxPortfolioDrawdownPct']);
});

test('only a successful load with data enables the settings form', () => {
  assert.equal(getRiskConfigLoadState({ config: undefined, isLoading: true, isError: false }), 'loading');
  assert.equal(getRiskConfigLoadState({ config: null, isLoading: false, isError: false }), 'error');
  assert.equal(getRiskConfigLoadState({ config: undefined, isLoading: false, isError: true }), 'error');
  assert.equal(getRiskConfigLoadState({ config: registered, isLoading: false, isError: true }), 'error');
  assert.equal(getRiskConfigLoadState({ config: registered, isLoading: false, isError: false }), 'ready');
});
