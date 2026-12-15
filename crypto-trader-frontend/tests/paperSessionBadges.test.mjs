import assert from 'node:assert/strict';
import { test } from 'node:test';
import { parsePaperSessionBadges } from '../src/lib/paperSessionBadges.ts';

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
