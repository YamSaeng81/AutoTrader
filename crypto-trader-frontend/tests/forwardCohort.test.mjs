// 전향 모의투자 코호트 분류·9쌍 매칭·보호 66세션 원천 배제 회귀 시험
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { buildForwardCohortReport } from '../src/lib/forwardCohort.ts';

function mk(id, coinPair, strategyName, totalReturnPct, status = 'RUNNING', totalAssetKrw = 10_000_000) {
    return {
        id,
        coinPair,
        strategyName,
        timeframe: id >= 634 ? 'H4' : 'H1',
        status,
        initialCapital: 10_000_000,
        totalAssetKrw,
        totalReturnPct,
    };
}

test('보호 66세션(#522..587)은 결과에서 완전히 배제되고 전향 4코호트만 정확히 분류된다', () => {
    const sessions = [
        mk(522, 'KRW-BTC', 'PROTECTED', 99),
        mk(587, 'KRW-ETH', 'PROTECTED', -50),
        mk(607, 'KRW-BTC', 'COMPOSITE_MTF_BTC', 2.0, 'RUNNING', 10_200_000),
        mk(616, 'KRW-BTC', 'COMPOSITE_MTF_BTC', -0.5, 'RUNNING', 9_950_000),
        mk(625, 'KRW-BTC', 'COMPOSITE_MTF_BTC', 1.5, 'RUNNING', 10_150_000),
        mk(634, 'KRW-BTC', 'H4_TREND_EXPANSION', 0.0, 'RUNNING', 10_000_000),
        mk(635, 'KRW-ETH', 'H4_TREND_EXPANSION', null, 'RUNNING', null),
    ];

    const report = buildForwardCohortReport(sessions);
    assert.deepEqual(report.abOn.map(s => s.id), [607]);
    assert.deepEqual(report.abOff.map(s => s.id), [616]);
    assert.deepEqual(report.armC.map(s => s.id), [625]);
    assert.deepEqual(report.alpha6.map(s => s.id), [634, 635]);

    assert.equal(report.abPairs.length, 1);
    assert.equal(report.abPairs[0].returnDiffPct, 2.5);
    assert.equal(report.vtPairs[0].returnDiffPct, -0.5);

    // 평가 불가(null)는 0으로 바꾸지 않고 분모에서 제외
    assert.equal(report.stats.alpha6.total, 2);
    assert.equal(report.stats.alpha6.evaluatedCount, 1);
    assert.equal(report.stats.alpha6.avgReturnPct, 0);
});
