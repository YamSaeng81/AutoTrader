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

 it('data quality separates trading impact and auxiliary reporting without session reads', async () => {
 const { readFile } = await import('node:fs/promises');
 const source = await readFile(new URL('../app/admin/health-check/DataQualityObservation.tsx', import.meta.url), 'utf8');
 assert.ok(source.includes('?? ?? ?? ??'));
 assert.ok(source.includes('??? ???'));
 assert.ok(source.includes('role="alert"'));
 assert.ok(source.includes('role="status"'));
 assert.ok(!source.includes('sessionApi'));
 });
