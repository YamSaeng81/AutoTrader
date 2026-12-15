import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';
import { test } from 'node:test';

// Resolve extensionless TypeScript imports as the frontend bundler does.
const hooks = registerHooks({
  resolve(specifier, context, nextResolve) {
    if (specifier.startsWith('@/')) {
      return nextResolve(new URL(`../src/${specifier.slice(2)}.ts`, import.meta.url).href, context);
    }
    return nextResolve(/^\.\.?\//.test(specifier) && !/\.[a-z]+$/i.test(specifier)
      ? `${specifier}.ts`
      : specifier, context);
  },
});
const { summarizePaperExperiment } = await import('../src/lib/paperExperimentSummary.ts');
hooks.deregister();

const on = { 'entryFilter.blockBtcBearMacro': true, 'entryFilter.minCoinRet24hPct': '3.0' };
const off = { abGroup: ' F1F2_CTRL_20261215 ' };
const armC = { ...on, 'volTarget.targetDailyVolPct': 2.5 };
const empty = { runCount: 0, confirmedCount: 0, pendingCount: 0, pnlKrw: null, averageReturnPct: null };

function card(id, strategyParams, values = {}, group = 'ab') {
  return {
    group,
    session: {
      id, strategyParams, status: 'RUNNING', initialCapital: 10_000,
      totalAssetKrw: 11_000, totalReturnPct: 10, ...values,
    },
  };
}

test('A/B separates ON from the tagged OFF control and averages per-session returns', () => {
  const result = summarizePaperExperiment('ab', [
    card(588, on),
    card(589, on, { initialCapital: 20_000, totalAssetKrw: 19_000, totalReturnPct: -5 }),
    card(590, off, { totalAssetKrw: 9800, totalReturnPct: -2 }),
    card(591, { 'entryFilter.blockBtcBearMacro': true }),
    card(592, { abGroup: 'other-control' }),
    card(593, armC, {}, 'f1f2-vt'),
    card(594, on, { status: 'STOPPED' }),
  ]);
  assert.deepEqual(result, {
    on: { runCount: 2, confirmedCount: 2, pendingCount: 0, pnlKrw: 0, averageReturnPct: 2.5 },
    off: { runCount: 1, confirmedCount: 1, pendingCount: 0, pnlKrw: -200, averageReturnPct: -2 },
    armC: empty,
  });
});

test('VT counts only Arm C in its tab', () => {
  const result = summarizePaperExperiment('f1f2-vt', [
    card(588, armC, {}, 'f1f2-vt'),
    card(589, armC, { totalAssetKrw: 9000, totalReturnPct: -10 }, 'f1f2-vt'),
    card(590, on),
    card(591, off),
  ]);
  assert.deepEqual(result, {
    on: empty,
    off: empty,
    armC: { runCount: 2, confirmedCount: 2, pendingCount: 0, pnlKrw: 0, averageReturnPct: 0 },
  });
});

test('pending valuations never contribute to profit or average return', () => {
  const result = summarizePaperExperiment('ab', [
    card(588, on),
    card(589, on, { pendingCloseCount: 1 }),
    card(590, on, { totalAssetKrw: null }),
    card(591, on, { totalReturnPct: null }),
    card(592, on, { totalReturnPct: NaN }),
    card(593, off, { valuationStatus: '평가 불가 — 청산 대기(미정산 보유, 유효 시세 없음)' }),
  ]);
  assert.deepEqual(result.on, { runCount: 5, confirmedCount: 1, pendingCount: 4, pnlKrw: 1000, averageReturnPct: 10 });
  assert.deepEqual(result.off, { ...empty, runCount: 1, pendingCount: 1 });
});

test('all 66 protected IDs and general cards are skipped before valuation access', () => {
  for (const [filter, params] of [['ab', on], ['f1f2-vt', armC]]) {
    const protectedCards = Array.from({ length: 66 }, (_, index) => card(522 + index, params, {}, filter));
    const excluded = [...protectedCards, card(588, params, {}, 'general')];
    for (const { session } of excluded) {
      Object.defineProperty(session, 'totalAssetKrw', {
        get() { throw new Error('Excluded valuation was read'); },
      });
    }
    assert.deepEqual(summarizePaperExperiment(filter, excluded), { on: empty, off: empty, armC: empty });
  }
});

test('empty lists have zero counts and unavailable financial metrics', () => {
  for (const filter of ['ab', 'f1f2-vt']) {
    assert.deepEqual(summarizePaperExperiment(filter, []), { on: empty, off: empty, armC: empty });
  }
});
