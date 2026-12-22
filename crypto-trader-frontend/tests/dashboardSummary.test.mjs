import assert from 'node:assert/strict';
import { test } from 'node:test';
import { getDashboardSummary } from '../src/lib/dashboardSummary.ts';

const success = data => ({ status: 'success', data });
const pending = { status: 'pending' };
const error = { status: 'error' };
const running = { status: 'RUNNING' };
const stopped = { status: 'STOPPED' };

const input = {
    account: success({ apiKeyConfigured: true, totalAssetKrw: 1_000_000, totalUnrealizedPnlPct: -0.5 }),
    trading: success({ totalPnl: -2500 }),
    live: success([running, stopped]),
    performance: success({ returnRatePct: -0.25 }),
    paper: success([running, running, stopped]),
    strategies: success([{ isActive: true }, { isActive: false }]),
    health: success({ status: 'UP', latencyMs: 45, webSocketConnected: true }),
};

test('all cards show loading while their primary queries are pending', () => {
    const summary = getDashboardSummary(Object.fromEntries(Object.keys(input).map(key => [key, pending])));
    assert.deepEqual(Object.values(summary).map(card => card.value), Array(4).fill('조회 중'));
});

test('all cards show query failure even when a previous value is cached', () => {
    const summary = getDashboardSummary(Object.fromEntries(Object.entries(input).map(([key, query]) => [
        key, { ...query, ...error },
    ])));
    assert.deepEqual(Object.values(summary).map(card => card.value), Array(4).fill('조회 실패'));
});

test('successful queries show account, live profit, active counts, and exchange health', () => {
    const summary = getDashboardSummary(input);
    assert.deepEqual(summary.account, { value: '1,000,000 KRW', sub: '평가손익 -0.50%' });
    assert.deepEqual(summary.livePnl, { value: '-2,500 KRW', sub: '수익률 -0.25%', tone: 'negative' });
    assert.deepEqual(summary.active, { value: '3개 구동 중', sub: '실전 1 · 모의 2 · 전략 1종 활성', tone: 'active' });
    assert.deepEqual(summary.health, { value: 'Normal', sub: '거래소 응답 45ms · WS 연결됨', tone: 'positive' });
});

test('a running live session displays a verified zero return and zero profit with neutral tone (no plus sign)', () => {
    const { livePnl } = getDashboardSummary({ ...input, trading: success({ totalPnl: 0 }), performance: success({ returnRatePct: 0 }) });
    assert.equal(livePnl.value, '0 KRW');
    assert.equal(livePnl.sub, '수익률 0.00%');
    assert.equal(livePnl.tone, undefined);
});

test('positive profit keeps plus sign and positive tone', () => {
    const { livePnl } = getDashboardSummary({ ...input, trading: success({ totalPnl: 1200 }), performance: success({ returnRatePct: 1.25 }) });
    assert.equal(livePnl.value, '+1,200 KRW');
    assert.equal(livePnl.sub, '수익률 +1.25%');
    assert.equal(livePnl.tone, 'positive');
});

test('dynamic sessions are counted accurately in active summary when provided', () => {
    const dynamic = success([
        { status: 'RUNNING', tradingMode: 'REAL' },
        { status: 'RUNNING', tradingMode: 'PAPER' },
        { status: 'STOPPED', tradingMode: 'REAL' },
    ]);
    const { active } = getDashboardSummary({ ...input, dynamic });
    assert.equal(active.value, '5개 구동 중');
    assert.equal(active.sub, '실전(고정 1 · 동적 1) · 모의 3 · 전략 1종 활성');
});

test('running live sessions distinguish unavailable and pending performance', () => {
    for (const [performance, sub] of [[pending, '수익률 조회 중'], [error, '수익률 조회 실패'], [success(null), '수익률 조회 실패']]) {
        assert.equal(getDashboardSummary({ ...input, performance }).livePnl.sub, sub);
    }
});

test('successful empty session lists show zero running sessions', () => {
    const { active, livePnl } = getDashboardSummary({ ...input, live: success([]), paper: success([]), strategies: success([]) });
    assert.equal(active.value, '0개 구동 중');
    assert.equal(active.sub, '실전 0 · 모의 0 · 전략 0종 활성');
    assert.equal(livePnl.sub, '진행 중인 세션 없음');
});

test('pending or failed session and strategy queries cannot produce zero active counts', () => {
    for (const key of ['live', 'paper', 'strategies']) {
        assert.equal(getDashboardSummary({ ...input, [key]: pending }).active.value, '조회 중');
        assert.equal(getDashboardSummary({ ...input, [key]: error }).active.value, '조회 실패');
    }
    assert.equal(getDashboardSummary({ ...input, live: error }).livePnl.sub, '실전 세션 조회 실패');
});

test('an unlinked account, a failed balance lookup, and a confirmed zero balance are distinct', () => {
    const summarize = data => getDashboardSummary({ ...input, account: success(data) }).account;
    assert.deepEqual(summarize({ apiKeyConfigured: false }), { value: '—', sub: '계좌 미연동' });
    assert.equal(summarize({ apiKeyConfigured: true, error: 'unavailable' }).value, '조회 실패');
    assert.equal(summarize({ apiKeyConfigured: true }).value, '조회 실패');
    assert.equal(summarize({ apiKeyConfigured: true, totalAssetKrw: 0 }).value, '0 KRW');
});

test('degraded and down exchange statuses remain available health readings', () => {
    for (const [status, value, tone] of [['DEGRADED', 'Warning', 'warning'], ['DOWN', 'DOWN', 'negative']]) {
        const health = success({ status, latencyMs: 0, webSocketConnected: false });
        assert.deepEqual(getDashboardSummary({ ...input, health }).health, {
            value, tone, sub: '거래소 응답 0ms · WS 끊김',
        });
    }
});
