import assert from 'node:assert/strict';
import { test } from 'node:test';
import { getSessionConfigSummary, parsePaperSessionBadges, parseSessionStrategyBadges } from '../src/lib/paperSessionBadges.ts';

const general = {
  entryFilterLabel: '',
  volTargetLabel: '',
  abGroup: '',
  isLiveAligned: false,
  isF1F2AbSession: false,
  isF1F2VolTargetSession: false,
};

test('LIVE and DYNAMIC list badges display combined filters, zero F2, and VolTarget', () => {
  const combined = parseSessionStrategyBadges({
    'entryFilter.blockBtcBearMacro': true,
    'entryFilter.minCoinRet24hPct': 3,
    'volTarget.targetDailyVolPct': 2.5,
  });
  assert.equal(combined.entryFilterLabels.join('+'), 'F1+F2 ≥3%');
  assert.equal(combined.volTarget?.label, 'VT 2.5%');
  assert.deepEqual(parseSessionStrategyBadges({ 'entryFilter.minCoinRet24hPct': 0 }), {
    entryFilterLabels: ['F2 ≥0%'],
    volTarget: null,
  });
});

test('LIVE and DYNAMIC list badges omit missing, inactive and out-of-range settings', () => {
  for (const params of [
    undefined,
    null,
    'invalid',
    { 'entryFilter.blockBtcBearMacro': false, 'volTarget.minScale': 0.25 },
    { 'entryFilter.minCoinRet24hPct': 20.01, 'volTarget.targetDailyVolPct': 0.49 },
    { 'entryFilter.minVolumeRatio20': 0.99, 'volTarget.targetDailyVolPct': 2.5, 'volTarget.minScale': 1.01 },
  ]) {
    assert.deepEqual(parseSessionStrategyBadges(params), { entryFilterLabels: [], volTarget: null });
  }
});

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

test('F1+F2 with valid VolTarget is counted separately from the nine A/B pairs', () => {
  const filterOn = {
    'entryFilter.blockBtcBearMacro': true,
    'entryFilter.minCoinRet24hPct': '3.0',
    paperExecutionMode: 'LIVE_ALIGNED',
  };
  const control = { abGroup: 'F1F2_CTRL_20261215', paperExecutionMode: 'LIVE_ALIGNED' };
  const withVolTarget = { ...filterOn, 'volTarget.targetDailyVolPct': 2.5 };
  const sessions = Array.from({ length: 9 }, () => [control, filterOn, withVolTarget]).flat();
  const badges = sessions.map(parsePaperSessionBadges);
  assert.equal(badges.filter(b => b.isF1F2AbSession).length, 18);
  assert.equal(badges.filter(b => b.isF1F2VolTargetSession).length, 9);
  assert.deepEqual(parsePaperSessionBadges(withVolTarget), {
    ...general,
    entryFilterLabel: 'F1+F2 ≥3%',
    volTargetLabel: 'VT 2.5%',
    isLiveAligned: true,
    isF1F2VolTargetSession: true,
  });
});

test('the F1+F2+VT group requires both filters and a valid VT profile', () => {
  const combined = {
    'entryFilter.blockBtcBearMacro': true,
    'entryFilter.minCoinRet24hPct': 3,
    'volTarget.targetDailyVolPct': 3,
  };
  assert.equal(parsePaperSessionBadges(combined).isF1F2VolTargetSession, true);
  for (const inactive of [
    { 'entryFilter.blockBtcBearMacro': false },
    { 'entryFilter.minCoinRet24hPct': 0 },
    { 'entryFilter.minCoinRet24hPct': 20.01 },
    { 'volTarget.targetDailyVolPct': undefined },
    { 'volTarget.targetDailyVolPct': 10.01 },
    { 'volTarget.minScale': 0.09 },
  ]) {
    const badges = parsePaperSessionBadges({ ...combined, ...inactive });
    assert.equal(badges.isF1F2VolTargetSession, false);
    assert.equal(badges.isF1F2AbSession, true);
  }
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
  assert.deepEqual(getSessionConfigSummary({ strategyParams: null, maxHoldHours: null, stopLossPct: null, investRatio: null }, 'PAPER'), {
    entryFilterLabels: [],
    volTarget: null,
    inactiveFilterLabel: '미적용',
    maxHoldLabel: '기본(24h)',
    stopLossLabel: '전역 기본',
    investRatioLabel: '전역 기본',
    executionMode: 'PAPER (기본)',
    watchFilters: [],
  });
  assert.deepEqual(getSessionConfigSummary({}, 'LIVE'), {
    entryFilterLabels: [],
    volTarget: null,
    inactiveFilterLabel: '미적용',
    maxHoldLabel: '미확인',
    stopLossLabel: '미확인',
    investRatioLabel: '미확인',
    executionMode: 'LIVE (기본)',
    watchFilters: [],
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
    investRatio: 0.8,
  };
  assert.deepEqual(getSessionConfigSummary(session, 'PAPER'), {
    entryFilterLabels: ['F1', 'F2 ≥0%', 'F3 ≥1×'],
    volTarget: { label: 'VT 2.5%', minScale: 0.1 },
    inactiveFilterLabel: '미적용',
    maxHoldLabel: '무제한(0h)',
    stopLossLabel: '3.5%',
    investRatioLabel: '80%',
    executionMode: 'LIVE_ALIGNED',
    watchFilters: [],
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

test('paper detail distinguishes omitted fields from explicit defaults and numeric values', () => {
  const legacy = getSessionConfigSummary({}, 'PAPER');
  assert.equal(legacy.maxHoldLabel, '미확인');
  assert.equal(legacy.stopLossLabel, '미확인');
  assert.equal(legacy.investRatioLabel, '미확인');

  const saved = getSessionConfigSummary({ maxHoldHours: 0, stopLossPct: 5, investRatio: 1 }, 'PAPER');
  assert.equal(saved.maxHoldLabel, '무제한(0h)');
  assert.equal(saved.stopLossLabel, '5%');
  assert.equal(saved.investRatioLabel, '100%');
  assert.equal(getSessionConfigSummary({ investRatio: 0.333 }, 'PAPER').investRatioLabel, '33.3%');
});

test('dynamic detail shows the available watchlist thresholds and leaves missing settings unconfirmed', () => {
  const config = getSessionConfigSummary({
    maxHoldHours: 48,
    stopLossPct: 5,
    investRatio: '80',
    minAtrPct: 1.5,
    maxSpreadPct: '0.30',
    maxCandidateSize: 30,
    targetWatchSize: 5,
    watchlistRefreshMin: 60,
  }, 'DYNAMIC');
  assert.equal(config.inactiveFilterLabel, '미확인');
  assert.equal(config.maxHoldLabel, '48h');
  assert.equal(config.stopLossLabel, '5%');
  assert.equal(config.investRatioLabel, '80%');
  assert.deepEqual(config.watchFilters, [
    { label: '최소 24시간 거래대금', value: '전역 설정 · 미확인' },
    { label: '최소 ATR(14)', value: '1.5%' },
    { label: '최대 스프레드', value: '0.3%' },
    { label: '거래대금 상위 후보', value: '30개' },
    { label: '최종 감시 최대', value: '5개' },
    { label: '감시목록 설정 갱신 주기', value: '60분' },
  ]);
});

test('dynamic detail uses the shared filter parsers when strategy parameters are present', () => {
  const active = getSessionConfigSummary({
    strategyParams: {
      'entryFilter.blockBtcBearMacro': true,
      'entryFilter.minCoinRet24hPct': 3,
      'entryFilter.minVolumeRatio20': 1.2,
      'volTarget.targetDailyVolPct': 2.5,
    },
    maxHoldHours: 0,
  }, 'DYNAMIC');
  assert.deepEqual(active.entryFilterLabels, ['F1', 'F2 ≥3%', 'F3 ≥1.2×']);
  assert.deepEqual(active.volTarget, { label: 'VT 2.5%', minScale: 0.25 });
  assert.equal(active.maxHoldLabel, '무제한(0h)');
  assert.equal(getSessionConfigSummary({ strategyParams: null }, 'DYNAMIC').inactiveFilterLabel, '미적용');
});

test('dynamic detail distinguishes legacy missing strategy parameters from returned parameters for both display rows', () => {
  const configRows = (session) => {
    const { entryFilterLabels, volTarget, inactiveFilterLabel } = getSessionConfigSummary(session, 'DYNAMIC');
    return [entryFilterLabels.length ? entryFilterLabels : inactiveFilterLabel, volTarget?.label ?? inactiveFilterLabel];
  };
  const session = { id: 95, maxHoldHours: 24 };
  assert.deepEqual(configRows(session), ['미확인', '미확인']);
  assert.deepEqual(configRows({ ...session, strategyParams: null }), ['미적용', '미적용']);
  assert.deepEqual(configRows({
    ...session,
    strategyParams: {
      'entryFilter.blockBtcBearMacro': true,
      'entryFilter.minCoinRet24hPct': '3.0',
      'entryFilter.minVolumeRatio20': '1.5',
      'volTarget.targetDailyVolPct': '2.50',
      'volTarget.minScale': '0.25',
    },
  }), [['F1', 'F2 ≥3%', 'F3 ≥1.5×'], 'VT 2.5%']);
});

test('dynamic detail keeps zero thresholds, rejects malformed filters, and handles legacy null fields', () => {
  const config = getSessionConfigSummary({
    maxHoldHours: null,
    stopLossPct: null,
    investRatio: null,
    minAtrPct: 0,
    maxSpreadPct: -1,
    maxCandidateSize: 8.5,
    targetWatchSize: null,
  }, 'DYNAMIC');
  assert.equal(config.maxHoldLabel, '무제한(미설정)');
  assert.equal(config.stopLossLabel, '미확인');
  assert.equal(config.investRatioLabel, '미확인');
  assert.deepEqual(config.watchFilters.map(({ value }) => value), [
    '전역 설정 · 미확인', '0%', '미확인', '미확인', '미확인', '미확인',
  ]);
});
