import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import { CRITICAL_SCHEDULER_TASKS, formatRuntimeNumber, normalizeRuntimeMetrics, runtimeErrorMessage } from './healthCheckView.ts';

const pool = { activeCount: 1, poolSize: 4, corePoolSize: 4, queuedTasks: 2 };
const task = (taskName, values = {}) => ({
    taskName, scheduleKind: 'FIXED_DELAY', expectedIntervalMs: 5000, runCount: 1,
    errorCount: 0, runningCount: 0, lastDurationMs: 2, maxDurationMs: 3,
    lastIntervalLagMs: 0, maxIntervalLagMs: 0, lastErrorType: null, lastErrorAt: null, ...values,
});

describe('runtime observation', () => {
    it('keeps null and missing measurements distinct from zero', () => {
        assert.equal(normalizeRuntimeMetrics(null), null);
        assert.equal(formatRuntimeNumber(null), '관측 불가');
        assert.equal(formatRuntimeNumber(undefined), '관측 불가');
        assert.equal(formatRuntimeNumber(NaN), '관측 불가');
        assert.equal(formatRuntimeNumber(0, ' ms'), '0 ms');
        assert.equal((normalizeRuntimeMetrics({ schedulers: null })?.tasks).length, 4);
        assert.equal(normalizeRuntimeMetrics({})?.tasks.every(row => row.metrics === null), true);
    });
    it('uses legacy schedulerPool only for the default pool', () => {
        const result = normalizeRuntimeMetrics({ schedulerPool: pool });
        assert.deepEqual(result?.pools.map(row => row.metrics), [pool, null]);
    });
    it('prefers named pools and supports null pool entries', () => {
        const critical = { ...pool, activeCount: 3 };
        const result = normalizeRuntimeMetrics({ schedulerPool: pool, schedulerPools: { taskScheduler: critical, criticalTaskScheduler: pool } });
        assert.deepEqual(result?.pools.map(row => row.metrics), [critical, pool]);
        assert.equal(normalizeRuntimeMetrics({ schedulerPools: { taskScheduler: null } })?.pools[0].metrics, null);
    });
    it('includes the four critical tasks plus errors and lag without duplicates', () => {
        const schedulers = [...CRITICAL_SCHEDULER_TASKS.map(name => task(name)), task('healthy'), task('failed', { errorCount: 1 }), task('lagged', { maxIntervalLagMs: 10 }), task('lastError', { lastErrorType: 'Timeout' })];
        const rows = normalizeRuntimeMetrics({ schedulers })?.tasks ?? [];
        assert.deepEqual(rows.map(row => row.taskName), [...CRITICAL_SCHEDULER_TASKS, 'failed', 'lagged', 'lastError']);
        assert.equal(rows[0].metrics?.expectedIntervalMs, 5000);
    });
    it('preserves API and network failure messages', () => {
        assert.equal(runtimeErrorMessage(new Error('Network Error')), 'Network Error');
        assert.equal(runtimeErrorMessage({ response: { data: { error: { message: 'Access denied' } } } }), 'Access denied');
        assert.ok((runtimeErrorMessage(null)).includes('실패'));
    });
});

describe('data quality observation', () => {
    it('separates trading impact and auxiliary reporting without session reads', async () => {
        const { readFile } = await import('node:fs/promises');
        const source = await readFile(new URL('../app/admin/health-check/DataQualityObservation.tsx', import.meta.url), 'utf8');
        assert.ok(source.includes('거래 직접 입력'));
        assert.ok(source.includes('참고용 보조 소스'));
        assert.ok(source.includes('role="alert"'));
        assert.ok(source.includes('role="status"'));
        assert.ok(!source.includes('sessionApi'));
        assert.ok(!source.includes('\u003f\u003f\u003f'));
    });

    it('separates API errors, optional counts, and quality axis states', async () => {
        const { qualityAxisState, optionalQualityCount } = await import('./healthCheckView.ts');
        assert.equal(qualityAxisState({ tradingInputHealthy: true, auxiliarySourcesHealthy: true }), '정상');
        assert.equal(qualityAxisState({ tradingInputHealthy: false, auxiliarySourcesHealthy: true }), '거래 입력 이상');
        assert.equal(qualityAxisState({ tradingInputHealthy: true, auxiliarySourcesHealthy: false }), '참고 소스 이상');
        assert.equal(qualityAxisState(null, 'failure'), 'API 오류');
        assert.equal(optionalQualityCount(null), '미집계');
        assert.equal(optionalQualityCount(undefined), '미집계');
        assert.equal(optionalQualityCount(0), '0');
    });
});

it('formats safe KST observations and preserves section wiring', async () => {
 const {formatObservationKst}=await import('./healthCheckView.ts');
 assert.ok(formatObservationKst('2026-12-16T00:00:00Z').includes('KST'));
 assert.ok(formatObservationKst('2026-12-16T00:00:00Z').includes('9:00'));
 for(const value of [null, undefined, '', 'invalid']) assert.ok(!formatObservationKst(value).includes('Invalid'));
 const {readFile}=await import('node:fs/promises');
 for(const name of ['ObservationStrip','DataQualityObservation','RuntimeObservation']) {
 const source=await readFile(new URL(`../app/admin/health-check/${name}.tsx`,import.meta.url),'utf8');
 assert.ok(source.includes('refreshTick'));assert.ok(!source.includes('sessionApi'));assert.ok(!source.includes('\uFFFD'));
 }
 const strip=await readFile(new URL('../app/admin/health-check/ObservationStrip.tsx',import.meta.url),'utf8');
 for(const anchor of ['#runtime-observation','#data-quality-observation','#health-history']) assert.ok(strip.includes(anchor));
});
it('history axis covers API error, empty, failed, anomaly, partial and clear', async () => {
    const { historyAxisState } = await import('./healthCheckView.ts');
    const snapshot = { id: 1, checkedAt: '', status: 'OK', balanceMismatchCount: 0, ghostPositionCount: 0, stuckPositionCount: 0, orderSequenceGap: 0, sequenceGapChecked: true, balanceMismatchDetail: null, ghostPositionDetail: null, stuckPositionDetail: null };
    assert.deepEqual(historyAxisState(null, 'failed'), { label: 'API 오류', tone: 'danger' });
    for (const empty of [null, []]) assert.deepEqual(historyAxisState(empty), { label: '이력 없음', tone: 'neutral' });
    assert.deepEqual(historyAxisState([{ ...snapshot, status: 'FAILED', balanceMismatchCount: 2 }]), { label: '점검 실패', tone: 'danger' });
    assert.deepEqual(historyAxisState([{ ...snapshot, balanceMismatchCount: 2, sequenceGapChecked: false }]), { label: '이상 2건', tone: 'danger' });
    assert.deepEqual(historyAxisState([{ ...snapshot, sequenceGapChecked: false }]), { label: '일부 미확인', tone: 'warn' });
    assert.deepEqual(historyAxisState([snapshot]), { label: '최근 점검 정상', tone: 'ok' });
});

it('runtime axis covers missing, failed, unhealthy, waiting, saturation and critical errors', async () => {
    const { runtimeAxisState } = await import('./healthCheckView.ts');
    const healthy = { schedulerPools: { taskScheduler: pool }, dbPool: { threadsAwaitingConnection: 0 }, exchangeHealth: { status: 'UP' } };
    assert.deepEqual(runtimeAxisState(healthy, 'failed'), { label: 'API 오류', tone: 'danger' });
    assert.deepEqual(runtimeAxisState(null), { label: '데이터 없음', tone: 'neutral' });
    for (const missing of [{}, { ...healthy, dbPool: null }, { ...healthy, exchangeHealth: null }, { ...healthy, schedulerPools: {} }]) assert.deepEqual(runtimeAxisState(missing), { label: '일부 미집계', tone: 'warn' });
    for (const unhealthy of [
        { ...healthy, exchangeHealth: { status: 'DOWN' } },
        { ...healthy, exchangeHealth: { status: 'UNKNOWN' } },
        { ...healthy, dbPool: { threadsAwaitingConnection: 1 } },
        { ...healthy, schedulerPools: { criticalTaskScheduler: { ...pool, activeCount: 4 } } },
        ...CRITICAL_SCHEDULER_TASKS.map(name => ({ ...healthy, schedulers: [task(name, { errorCount: 1 })] })),
    ]) assert.deepEqual(runtimeAxisState(unhealthy), { label: '런타임 주의', tone: 'warn' });
    assert.deepEqual(runtimeAxisState(healthy), { label: '정상', tone: 'ok' });
    assert.equal(runtimeAxisState({ ...healthy, schedulers: [task('other', { errorCount: 1 })] }).tone, 'ok');
    assert.equal(runtimeAxisState({ ...healthy, schedulerPools: null, schedulerPool: pool }).tone, 'ok');
});
it('health page exposes the two related observation links with intact Korean', async () => {
    const { readFile } = await import('node:fs/promises');
    const page = await readFile(new URL('../app/admin/health-check/page.tsx', import.meta.url), 'utf8');
    assert.ok(page.includes('href="/settings/upbit-status"'));
    assert.ok(page.includes('href="/logs/signal-quality"'));
    assert.ok(page.includes('계좌 자본 대조 · FD06'));
    assert.ok(page.includes('신호 품질 · 404 격리'));
    assert.ok(!page.includes('\uFFFD'));
    assert.ok(!page.includes('\u003f\u003f\u003f'));
    assert.ok(!/[가-힣]\?\?/.test(page));
    assert.ok(!page.includes('sessionApi'));
});
it('observation tables use Korean labels and account status links back to health', async () => {
    const { readFile } = await import('node:fs/promises');
    const quality = await readFile(new URL('../app/admin/health-check/DataQualityObservation.tsx', import.meta.url), 'utf8');
    for (const label of ['H1 백테스트 캔들 지연 목록', '보조 뉴스 소스 상태', '최종 봉 KST', '최근 성공 KST', '오류 없음']) assert.ok(quality.includes(label));
    const strip = await readFile(new URL('../app/admin/health-check/ObservationStrip.tsx', import.meta.url), 'utf8');
    assert.ok(strip.includes("label: '조회 중'"));
    const account = await readFile(new URL('../app/settings/upbit-status/page.tsx', import.meta.url), 'utf8');
    assert.ok(account.includes('href="/admin/health-check"'));
    assert.ok(account.includes('운영 건전성·데이터 품질'));
});
it('signal quality links to data diagnostics without session API access or damaged text', async () => {
    const { readFile } = await import('node:fs/promises');
    const source = await readFile(new URL('../app/logs/signal-quality/page.tsx', import.meta.url), 'utf8');
    assert.equal(source.split('href="/admin/health-check#data-quality-observation"').length - 1, 1);
    assert.ok(source.includes('데이터 품질·404 격리'));
    assert.ok(!source.includes('sessionApi'));
    assert.ok(!source.includes('\uFFFD'));
    assert.ok(!source.includes('\u003f\u003f\u003f'));
    assert.ok(!/[가-힣]\?\?/.test(source));
});
it('news source management links to collection diagnostics without session access or text damage', async () => {
    const { readFile } = await import('node:fs/promises');
    const source = await readFile(new URL('../app/admin/news-sources/page.tsx', import.meta.url), 'utf8');
    assert.equal(source.split('href="/admin/health-check#data-quality-observation"').length - 1, 1);
    assert.ok(source.includes('데이터 품질·수집 상태'));
    assert.ok(!source.includes('sessionApi'));
    assert.ok(!source.includes('\uFFFD'));
    assert.ok(!source.includes('\u003f\u003f\u003f'));
    assert.ok(!/[가-힣]\?\?/.test(source));
});
