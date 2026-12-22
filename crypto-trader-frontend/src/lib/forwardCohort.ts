/**
 * 전향 모의투자 코호트 분류 및 9쌍 비교 계산(순수 함수).
 *
 * 코호트 범위 (2026-12-15 시작, 2026-12-28 1차 평가):
 * - A/B ON  (F1+F2):   PAPER #607..615 (9세션, Arm B 동일)
 * - A/B OFF (대조군):  PAPER #616..624 (9세션)
 * - Arm C   (VT 2.5%): PAPER #625..633 (9세션)
 * - Alpha #6 (H4 추세): PAPER #634..637 (4세션)
 *
 * 보호 66세션(PAPER #522..587)은 isProtectedPaper 로 원천 차단한다.
 */
import { isProtectedPaper } from './paperSessionProtection.mjs';

export interface ForwardSessionLike {
    id: number;
    strategyName: string;
    coinPair: string;
    timeframe: string;
    status: string;
    initialCapital: number;
    totalAssetKrw: number | null;
    totalReturnPct: number | null;
    realizedPnl?: number | null;
    startedAt?: string | null;
}

export interface ForwardPairRow<T extends ForwardSessionLike = ForwardSessionLike> {
    key: string;
    coinPair: string;
    strategyName: string;
    left: T | null;
    right: T | null;
    /** leftReturn - rightReturn (둘 다 평가 가능할 때만 계산, 아니면 null) */
    returnDiffPct: number | null;
}

export interface CohortStats {
    total: number;
    running: number;
    evaluatedCount: number;
    avgReturnPct: number | null;
    totalBookPnlKrw: number | null;
}

export interface ForwardCohortReport<T extends ForwardSessionLike = ForwardSessionLike> {
    abOn: T[];
    abOff: T[];
    armC: T[];
    alpha6: T[];
    abPairs: ForwardPairRow<T>[];
    vtPairs: ForwardPairRow<T>[];
    stats: {
        abOn: CohortStats;
        abOff: CohortStats;
        armC: CohortStats;
        alpha6: CohortStats;
    };
}

export const FORWARD_COHORT_RANGES = {
    AB_ON: [607, 615] as const,
    AB_OFF: [616, 624] as const,
    ARM_C: [625, 633] as const,
    ALPHA6: [634, 637] as const,
};

function inRange(id: number, [lo, hi]: readonly [number, number]): boolean {
    return Number.isInteger(id) && id >= lo && id <= hi;
}

function finiteNumber(v: number | null | undefined): number | null {
    return typeof v === 'number' && Number.isFinite(v) ? v : null;
}

/** 코호트 통계 — 평가 불가(null) 세션은 0으로 바꾸지 않고 분모에서 제외한다. */
export function computeCohortStats<T extends ForwardSessionLike>(sessions: readonly T[]): CohortStats {
    const running = sessions.filter(s => s.status === 'RUNNING').length;
    const returns = sessions
        .map(s => finiteNumber(s.totalReturnPct))
        .filter((v): v is number => v !== null);
    const pnls = sessions
        .map(s => {
            const total = finiteNumber(s.totalAssetKrw);
            const init = finiteNumber(s.initialCapital);
            return total !== null && init !== null ? total - init : null;
        })
        .filter((v): v is number => v !== null);

    return {
        total: sessions.length,
        running,
        evaluatedCount: returns.length,
        avgReturnPct: returns.length > 0 ? returns.reduce((a, b) => a + b, 0) / returns.length : null,
        totalBookPnlKrw: pnls.length > 0 ? pnls.reduce((a, b) => a + b, 0) : null,
    };
}

/** 두 코호트를 (coinPair, strategyName) 키로 1:1 매칭해 비교 행을 만든다. */
export function pairCohorts<T extends ForwardSessionLike>(
    leftList: readonly T[],
    rightList: readonly T[],
): ForwardPairRow<T>[] {
    const map = new Map<string, ForwardPairRow<T>>();
    const upsert = (s: T, side: 'left' | 'right') => {
        const key = `${s.coinPair}::${s.strategyName}`;
        const existing = map.get(key) ?? {
            key,
            coinPair: s.coinPair,
            strategyName: s.strategyName,
            left: null,
            right: null,
            returnDiffPct: null,
        };
        existing[side] = s;
        map.set(key, existing);
    };
    for (const s of leftList) upsert(s, 'left');
    for (const s of rightList) upsert(s, 'right');

    const rows = [...map.values()].map(row => {
        const lr = finiteNumber(row.left?.totalReturnPct);
        const rr = finiteNumber(row.right?.totalReturnPct);
        return {
            ...row,
            returnDiffPct: lr !== null && rr !== null ? lr - rr : null,
        };
    });

    rows.sort((a, b) => a.coinPair.localeCompare(b.coinPair) || a.strategyName.localeCompare(b.strategyName));
    return rows;
}

/** 모의투자 전체 목록에서 보호 66세션을 제외한 뒤 전향 검증 4코호트와 비교표를 구성한다. */
export function buildForwardCohortReport<T extends ForwardSessionLike>(
    allSessions: readonly T[],
): ForwardCohortReport<T> {
    const safe = allSessions.filter(s => !isProtectedPaper(s.id));
    const abOn = safe.filter(s => inRange(s.id, FORWARD_COHORT_RANGES.AB_ON));
    const abOff = safe.filter(s => inRange(s.id, FORWARD_COHORT_RANGES.AB_OFF));
    const armC = safe.filter(s => inRange(s.id, FORWARD_COHORT_RANGES.ARM_C));
    const alpha6 = safe.filter(s => inRange(s.id, FORWARD_COHORT_RANGES.ALPHA6))
        .sort((a, b) => a.id - b.id);

    return {
        abOn,
        abOff,
        armC,
        alpha6,
        abPairs: pairCohorts(abOn, abOff),
        vtPairs: pairCohorts(armC, abOn),
        stats: {
            abOn: computeCohortStats(abOn),
            abOff: computeCohortStats(abOff),
            armC: computeCohortStats(armC),
            alpha6: computeCohortStats(alpha6),
        },
    };
}
