import assert from 'node:assert/strict';
import { test } from 'node:test';
import {
    getPaperStrategyAvailability, getResearchStrategyBadges, getStrategyAvailability, isResearchStrategy,
} from '../src/lib/strategyAvailability.ts';

const strategy = {
    name: 'STRATEGY',
    minimumCandleCount: 1,
    status: 'AVAILABLE',
    description: '',
    isActive: true,
    isComposite: false,
    liveReadiness: 'ENABLED',
};

test('ENABLED preserves its code classification when the DB disables creation', () => {
    assert.deepEqual(getStrategyAvailability({ ...strategy, isActive: false }, 'M15'), {
        codeReadiness: 'ENABLED',
        codeReadinessLabel: '실전 가능',
        dbActive: false,
        timeframeAllowed: true,
        selectable: false,
        blockReasons: ['DB 비활성(전략 관리에서 비활성화됨)'],
    });
});

test('active experimental strategy is selectable before separate live consent', () => {
    const result = getStrategyAvailability({ ...strategy, liveReadiness: 'EXPERIMENTAL' }, 'M15');
    assert.equal(result.codeReadinessLabel, '실험·관찰');
    assert.equal(result.selectable, true);
    assert.deepEqual(result.blockReasons, []);
});

test('H1_ONLY catalog list permits H1 and explains why M15 is blocked', () => {
    const h1Only = { ...strategy, allowedTimeframes: ['H1'] };
    const result = getStrategyAvailability(h1Only, 'M15');
    assert.equal(result.timeframeAllowed, false);
    assert.equal(result.selectable, false);
    assert.deepEqual(result.blockReasons, ['H1 전용 전략']);
    assert.equal(getStrategyAvailability(h1Only, ' h1 ').selectable, true);
});

for (const liveReadiness of ['BLOCKED', 'DEPRECATED']) {
    test(`${liveReadiness} blocks real and new paper sessions while preserving dynamic PAPER selection`, () => {
        const blocked = { ...strategy, liveReadiness };
        const result = getStrategyAvailability(blocked, 'M15');
        assert.equal(result.selectable, false);
        assert.match(result.blockReasons[0], new RegExp(liveReadiness));
        assert.equal(getStrategyAvailability(blocked, 'M15', 'PAPER').selectable, true);
        assert.deepEqual(getPaperStrategyAvailability(blocked, 'M15').blockReasons, result.blockReasons);
    });
}

test('reports simultaneous DB, code and timeframe blockers', () => {
    const result = getStrategyAvailability({
        ...strategy, isActive: false, liveReadiness: 'BLOCKED', allowedTimeframes: ['H1'],
    }, 'M15');
    assert.equal(result.blockReasons.length, 3);
});

test('new paper sessions allow experimental and unclassified active strategies', () => {
    assert.equal(getPaperStrategyAvailability({ ...strategy, liveReadiness: 'EXPERIMENTAL' }, 'M15').selectable, true);
    assert.equal(getPaperStrategyAvailability({ ...strategy, liveReadiness: undefined }, 'M15').selectable, true);
});

test('new paper sessions explain inactive, unverified and incompatible selections', () => {
    const h1Only = { ...strategy, name: 'DAILY_SMA20' };
    assert.deepEqual(getPaperStrategyAvailability({ ...h1Only, isActive: false }, 'M15').blockReasons, [
        'DB 비활성(전략 관리에서 비활성화됨)', 'H1 전용 전략',
    ]);
    assert.deepEqual(getPaperStrategyAvailability({ ...h1Only, isActive: undefined }, 'H1').blockReasons, [
        'DB 활성 여부를 확인할 수 없음',
    ]);
    assert.equal(getPaperStrategyAvailability(h1Only, ' h1 ').selectable, true);
});

test('research badges report code and DB status independently', () => {
    for (const liveReadiness of ['ENABLED', 'EXPERIMENTAL', 'BLOCKED', 'DEPRECATED']) {
        const active = getResearchStrategyBadges({ ...strategy, liveReadiness });
        assert.match(active.codeLabel, new RegExp(liveReadiness));
        assert.equal(active.dbLabel, 'DB 활성');
        assert.equal(active.notice, null);
    }
    assert.deepEqual(getResearchStrategyBadges({ ...strategy, liveReadiness: 'DEPRECATED', isActive: false }), {
        codeLabel: '코드 분류 DEPRECATED (보존·중단)',
        dbLabel: 'DB 비활성',
        notice: '현재 DB 비활성 — 재검증 후 전략 관리에서 활성화 가능',
    });
    assert.deepEqual(getResearchStrategyBadges(), {
        codeLabel: '코드 분류 미확인',
        dbLabel: 'DB 활성 미확인',
        notice: null,
    });
});

test('research choices retain inactive core and implemented deprecated strategies', () => {
    assert.equal(isResearchStrategy({ ...strategy, isActive: false, liveReadiness: 'BLOCKED' }), true);
    const legacy = { ...strategy, visibility: 'LEGACY_HIDDEN', tradable: false, liveReadiness: 'DEPRECATED' };
    assert.equal(isResearchStrategy(legacy), true);
    assert.equal(isResearchStrategy({ ...legacy, status: 'TEST_TOOL' }), false);
    assert.equal(isResearchStrategy({ ...legacy, status: 'SKELETON' }), false);
});

test('legacy response allows omitted metadata, but explicit DB activation is required', () => {
    const { liveReadiness, isActive, ...legacy } = strategy;
    const result = getStrategyAvailability({ ...legacy, isActive }, 'M15');
    assert.equal(result.codeReadiness, null);
    assert.equal(result.codeReadinessLabel, '미확인');
    assert.equal(result.timeframeAllowed, true);
    assert.equal(result.selectable, true);
    const unknownDb = getStrategyAvailability(legacy, 'M15');
    assert.equal(unknownDb.dbActive, null);
    assert.equal(unknownDb.selectable, false);
    assert.deepEqual(unknownDb.blockReasons, ['DB 활성 여부를 확인할 수 없음']);
});
