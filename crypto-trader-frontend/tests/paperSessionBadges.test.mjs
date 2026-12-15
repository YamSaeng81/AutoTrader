import assert from 'node:assert/strict';
import { test } from 'node:test';
import { getSessionConfigSummary, parsePaperSessionBadges } from '../src/lib/paperSessionBadges.ts';

const general = {
  entryFilterLabel: '',
  volTargetLabel: '',
  abGroup: '',
  isLiveAligned: false,
  isF1F2AbSession: false,
};

test('flat VolTarget values create a badge and keep the A/B classification independent', () => {
  for (const value of [2.5, '2.50']) {
    assert.deepEqual(parsePaperSessionBadges({
      'volTarget.targetDailyVolPct': value,
      'volTarget.minScale': 0.25,
    }), { ...general, volTargetLabel: 'VT 2.5%' });
  }
  assert.deepEqual(parsePaperSessionBadges({
    'volTarget.targetDailyVolPct': 3,
    'entryFilter.blockBtcBearMacro': true,
    paperExecutionMode: 'LIVE_ALIGNED',
  }), { ...general, volTargetLabel: 'VT 3%', entryFilterLabel: 'F1', isF1F2AbSession: true, isLiveAligned: true });
});

test('invalid or missing daily volatility targets do not create badges', () => {
  assert.deepEqual(parsePaperSessionBadges({ 'volTarget.minScale': 0.25 }), general);
  for (const value of [null, '', '2.5%', true, NaN, Infinity, 0, -1]) {
    assert.deepEqual(parsePaperSessionBadges({ 'volTarget.targetDailyVolPct': value }), general);
  }
});

test('missing, null and empty strategy parameters are general sessions', () => {
  for (const params of [undefined, null, {}]) {
    assert.deepEqual(parsePaperSessionBadges(params), general);
  }
});

test('the experiment payload uses flat filter keys and paperExecutionMode', () => {
  assert.deepEqual(parsePaperSessionBadges({
    'entryFilter.blockBtcBearMacro': true,
    'entryFilter.minCoinRet24hPct': 3,
    paperExecutionMode: 'LIVE_ALIGNED',
  }), { ...general, entryFilterLabel: 'F1+F2 ≥3%', isLiveAligned: true, isF1F2AbSession: true });
});

test('nested filter keys accept string values', () => {
  assert.deepEqual(parsePaperSessionBadges({
    entryFilter: { blockBtcBearMacro: 'true', minCoinRet24hPct: '3.0' },
  }), { ...general, entryFilterLabel: 'F1+F2 ≥3%', isF1F2AbSession: true });
});

test('flat keys take precedence when both filter shapes define a value', () => {
  assert.deepEqual(parsePaperSessionBadges({
    'entryFilter.blockBtcBearMacro': false,
    'entryFilter.minCoinRet24hPct': null,
    entryFilter: { blockBtcBearMacro: true, minCoinRet24hPct: 3 },
  }), general);
});

test('F1 alone and positive fractional F2 alone each qualify for A/B', () => {
  assert.deepEqual(parsePaperSessionBadges({ entryFilter: { blockBtcBearMacro: 'true' } }), {
    ...general, entryFilterLabel: 'F1', isF1F2AbSession: true,
  });
  assert.deepEqual(parsePaperSessionBadges({ entryFilter: { minCoinRet24hPct: 0.25 } }), {
    ...general, entryFilterLabel: 'F2 ≥0.25%', isF1F2AbSession: true,
  });
});

test('F3 activates at 1× and accepts numeric strings', () => {
  for (const [value, label] of [[1, 'F3 ≥1×'], ['3.0', 'F3 ≥3×']]) {
    assert.deepEqual(parsePaperSessionBadges({ 'entryFilter.minVolumeRatio20': value }), {
      ...general, entryFilterLabel: label, isF1F2AbSession: true,
    });
  }
});

test('nonpositive F2 and F3 below 1× are inactive', () => {
  for (const value of [0, '0', -1, '-1']) {
    assert.deepEqual(parsePaperSessionBadges({ entryFilter: { minCoinRet24hPct: value } }), general);
  }
  assert.deepEqual(parsePaperSessionBadges({ entryFilter: { minVolumeRatio20: '0.99' } }), general);
});

test('a control group is included with entry filters off', () => {
  assert.deepEqual(parsePaperSessionBadges({
    abGroup: ' F1F2_CTRL_20261215 ',
    paperExecutionMode: 'LIVE_ALIGNED',
    entryFilter: { blockBtcBearMacro: 'false', minCoinRet24hPct: 0 },
  }), { ...general, abGroup: 'F1F2_CTRL_20261215', isLiveAligned: true, isF1F2AbSession: true });
  assert.deepEqual(parsePaperSessionBadges({ abGroup: '  ' }), general);
});

test('LIVE_ALIGNED alone keeps the session in the general filter', () => {
  for (const key of ['executionMode', 'paperExecutionMode']) {
    assert.deepEqual(parsePaperSessionBadges({ [key]: 'LIVE_ALIGNED' }), { ...general, isLiveAligned: true });
    assert.deepEqual(parsePaperSessionBadges({ [key]: 'live_aligned' }), general);
  }
});

test('malformed parameters and thresholds are ignored', () => {
  for (const value of [null, false, [], [3], {}, '', ' ', '3%', '0x3', 'Infinity', '1e309', NaN, Infinity]) {
    assert.deepEqual(parsePaperSessionBadges({ entryFilter: value }), general);
    assert.deepEqual(parsePaperSessionBadges({
      entryFilter: { blockBtcBearMacro: value, minCoinRet24hPct: value, minVolumeRatio20: value },
      abGroup: ['F1F2_CTRL_20261215'],
      executionMode: ['LIVE_ALIGNED'],
    }), general);
  }
  assert.deepEqual(parsePaperSessionBadges({
    entryFilter: { blockBtcBearMacro: 1, minCoinRet24hPct: true, minVolumeRatio20: true },
    abGroup: 42,
  }), general);
  assert.deepEqual(parsePaperSessionBadges([]), general);
  assert.deepEqual(parsePaperSessionBadges('not a record'), general);
});

test('the summary shows inactive filters and the legacy execution defaults', () => {
  assert.deepEqual(getSessionConfigSummary({ strategyParams: null, maxHoldHours: null, stopLossPct: null }, 'PAPER'), {
    entryFilterLabels: [],
    volTarget: null,
    maxHoldLabel: '기본(24h)',
    stopLossLabel: '전역 기본',
    executionMode: 'PAPER (기본)',
  });
  assert.deepEqual(getSessionConfigSummary({}, 'LIVE'), {
    entryFilterLabels: [],
    volTarget: null,
    maxHoldLabel: '미확인',
    stopLossLabel: '미확인',
    executionMode: 'LIVE (기본)',
  });
});

test('the summary displays active options with their stored values', () => {
  const session = {
    strategyParams: {
      'entryFilter.blockBtcBearMacro': ' TRUE ',
      'entryFilter.minCoinRet24hPct': '0.0',
      'entryFilter.minVolumeRatio20': '1.0',
      'volTarget.targetDailyVolPct': '2.50',
      'volTarget.minScale': '0.10',
      paperExecutionMode: 'LIVE_ALIGNED',
      executionMode: 'LIVE',
    },
    maxHoldHours: '0',
    stopLossPct: '3.50',
  };
  assert.deepEqual(getSessionConfigSummary(session, 'PAPER'), {
    entryFilterLabels: ['F1', 'F2 ≥0%', 'F3 ≥1×'],
    volTarget: { label: 'VT 2.5%', minScale: 0.1 },
    maxHoldLabel: '무제한(0h)',
    stopLossLabel: '3.5%',
    executionMode: 'LIVE_ALIGNED',
  });
  assert.equal(getSessionConfigSummary(session, 'LIVE').executionMode, 'LIVE');
  assert.equal(getSessionConfigSummary({ strategyParams: { executionMode: 'LIVE_ALIGNED' } }, 'PAPER').executionMode, 'LIVE_ALIGNED');
  assert.equal(getSessionConfigSummary({ maxHoldHours: 36 }, 'LIVE').maxHoldLabel, '36h');
  assert.equal(getSessionConfigSummary({ maxHoldHours: 0 }, 'LIVE').maxHoldLabel, '무제한(0h)');
  assert.equal(getSessionConfigSummary({ stopLossPct: 0 }, 'LIVE').stopLossLabel, '0%');
});

test('invalid or nested-only entry filters are inactive in the engine summary', () => {
  for (const strategyParams of [
    { entryFilter: { blockBtcBearMacro: true, minCoinRet24hPct: 3 } },
    { 'entryFilter.blockBtcBearMacro': true, 'entryFilter.minCoinRet24hPct': 20.01 },
    { 'entryFilter.blockBtcBearMacro': true, 'entryFilter.minVolumeRatio20': 0.99 },
  ]) {
    assert.deepEqual(getSessionConfigSummary({ strategyParams }, 'LIVE').entryFilterLabels, []);
  }
});

test('VolTarget summary honors bounds and the default minimum scale', () => {
  const volTarget = (target, minScale) => getSessionConfigSummary({
    strategyParams: { 'volTarget.targetDailyVolPct': target, 'volTarget.minScale': minScale },
  }, 'LIVE').volTarget;
  assert.deepEqual(volTarget(0.5), { label: 'VT 0.5%', minScale: 0.25 });
  assert.deepEqual(volTarget(10, 1), { label: 'VT 10%', minScale: 1 });
  for (const [target, minScale] of [[0.49, 0.25], [10.01, 0.25], [null, 0.25], [2.5, 0.09], [2.5, 1.01]]) {
    assert.equal(volTarget(target, minScale), null);
  }
});

test('malformed risk fields do not look like session defaults', () => {
  for (const value of ['', false, NaN, Infinity, '24h', -1]) {
    const summary = getSessionConfigSummary({ maxHoldHours: value, stopLossPct: value }, 'LIVE');
    assert.equal(summary.maxHoldLabel, '미확인');
    assert.equal(summary.stopLossLabel, '미확인');
  }
  assert.equal(getSessionConfigSummary({ maxHoldHours: 1.5 }, 'LIVE').maxHoldLabel, '미확인');
});
