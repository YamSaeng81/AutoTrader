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
