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

export interface HealthSnapshot {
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
    const anomalyCount = snapshot.balanceMismatchCount + snapshot.ghostPositionCount + snapshot.stuckPositionCount
        + (snapshot.sequenceGapChecked && snapshot.orderSequenceGap > 0 ? 1 : 0);

    return {
        anomalyCount,
        status: anomalyCount > 0 ? 'anomaly' : snapshot.sequenceGapChecked ? 'clear' : 'partial',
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
