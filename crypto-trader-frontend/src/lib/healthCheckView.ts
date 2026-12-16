export interface DetailRow {
    sessionKind?: string;
    sessionId?: number;
    positionId?: number;
    coinPair?: string;
    availableKrw?: number;
    totalAssetKrw?: number;
    heldHours?: number;
    [key: string]: unknown;
}

export interface HealthCheckExecution {
    status?: 'OK' | 'FAILED';
    errorType?: string | null;
    triggerSource?: 'SCHEDULED' | 'MANUAL';
}

export function healthCheckExecution(execution?: HealthCheckExecution | null) {
    const failed = execution?.status === 'FAILED';
    const errorType = execution?.errorType?.trim();
    return {
        failed,
        errorSummary: failed ? (errorType || '오류 유형을 확인할 수 없습니다.') : null,
        sourceLabel: execution?.triggerSource === 'SCHEDULED' ? '자동(08:30)'
            : execution?.triggerSource === 'MANUAL' ? '수동' : null,
    };
}

export interface HealthSnapshot extends HealthCheckExecution {
    id: number;
    checkedAt: string;
    balanceMismatchCount: number;
    balanceMismatchDetail: DetailRow[] | null;
    orderSequenceGap: number;
    sequenceGapChecked: boolean;
    ghostPositionCount: number;
    ghostPositionDetail: DetailRow[] | null;
    stuckPositionCount: number;
    stuckPositionDetail: DetailRow[] | null;
}

export function visibleHealthDetails(rows: readonly DetailRow[] | null): DetailRow[] {
    return (rows ?? []).filter(({ sessionKind, sessionId }) =>
        !(sessionKind === 'PAPER' && typeof sessionId === 'number' && sessionId >= 522 && sessionId <= 587));
}

export function summarizeHealthSnapshot(snapshot: HealthSnapshot) {
    const execution = healthCheckExecution(snapshot);
    const anomalyCount = snapshot.balanceMismatchCount + snapshot.ghostPositionCount + snapshot.stuckPositionCount
        + (snapshot.sequenceGapChecked && snapshot.orderSequenceGap > 0 ? 1 : 0);

    return {
        ...execution,
        anomalyCount,
        status: execution.failed ? 'failed' : anomalyCount > 0 ? 'anomaly' : snapshot.sequenceGapChecked ? 'clear' : 'partial',
        details: [
            visibleHealthDetails(snapshot.balanceMismatchDetail),
            visibleHealthDetails(snapshot.ghostPositionDetail),
            visibleHealthDetails(snapshot.stuckPositionDetail),
        ],
    } as const;
}

export function getHealthHistoryState(snapshots: readonly HealthSnapshot[] | null, error: string) {
    if (snapshots === null) return error ? 'error' : 'loading';
    return snapshots.length === 0 ? 'empty' : 'ready';
}
import type { RuntimeMetrics, RuntimeScheduler } from './types';

export const CRITICAL_SCHEDULER_TASKS = [
    'LiveTradingService.reconcileClosingPositions',
    'LiveTradingService.pollRestTickerFallback',
    'DynamicTradingService.reconcileDynamicClosingPositions',
    'OrderExecutionEngine.pollActiveOrders',
] as const;

/** 누락·비정상 수치를 0으로 바꾸지 않고 관측 불가로 표시한다. */
export function formatRuntimeNumber(value: number | null | undefined, unit = ''): string {
    return typeof value === 'number' && Number.isFinite(value) ? `${value.toLocaleString('ko-KR')}${unit}` : '관측 불가';
}

/** 다중 풀을 우선하고 구버전 단일 풀은 기본 풀에만 적용한다. */
export function normalizeRuntimeMetrics(data: RuntimeMetrics | null) {
    if (!data) return null;
    const pools = ['taskScheduler', 'criticalTaskScheduler'].map(name => ({
        name,
        metrics: data.schedulerPools?.[name] ?? (name === 'taskScheduler' ? data.schedulerPool : null) ?? null,
    }));
    const tasks = data.schedulers ?? [];
    const critical = CRITICAL_SCHEDULER_TASKS.map(taskName => ({ taskName, metrics: tasks.find(task => task.taskName === taskName) ?? null }));
    const other = tasks.filter(task => !CRITICAL_SCHEDULER_TASKS.some(name => name === task.taskName) && schedulerHasIssue(task))
        .map(metrics => ({ taskName: metrics.taskName, metrics }));
    return { ...data, pools, tasks: [...critical, ...other] };
}

/** 누적 오류나 최근·최대 지연이 있는 작업을 운영 요약에 포함한다. */
export function schedulerHasIssue(task: RuntimeScheduler): boolean {
    return (task.errorCount ?? 0) > 0 || (task.lastIntervalLagMs ?? 0) > 0 || (task.maxIntervalLagMs ?? 0) > 0 || Boolean(task.lastErrorType || task.lastErrorAt);
}

/** API가 제공한 실제 오류 메시지를 보존한다. */
export function runtimeErrorMessage(error: unknown): string {
    if (typeof error === 'object' && error !== null && 'response' in error) {
        const response = error.response as { data?: { error?: { message?: string } } } | undefined;
        if (response?.data?.error?.message) return response.data.error.message;
    }
    return error instanceof Error ? error.message : '런타임 관측 조회에 실패했습니다.';
}
