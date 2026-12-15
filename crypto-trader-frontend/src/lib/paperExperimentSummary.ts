import { getPaperExperimentArm } from './paperSessionBadges';
import { isPendingValuation, PENDING_VALUATION_LABEL } from './paperValuation';
import { isProtectedPaper } from './sessionDetail/model';
import type { PaperSession } from './types';

export type PaperExperimentFilter = 'ab' | 'f1f2-vt';

export interface PaperExperimentSummaryInput {
  group: PaperExperimentFilter | 'general';
  session: Pick<PaperSession, 'id' | 'status' | 'strategyParams' | 'initialCapital'
    | 'totalAssetKrw' | 'totalReturnPct' | 'pendingCloseCount' | 'valuationStatus'>;
}

export interface PaperExperimentMetrics {
  runCount: number;
  confirmedCount: number;
  pendingCount: number;
  /** 확정 평가손익의 합계. 확정 세션이 없으면 null. */
  pnlKrw: number | null;
  /** 확정 세션별 수익률(%)의 단순 평균. 확정 세션이 없으면 null. */
  averageReturnPct: number | null;
}

type Arm = NonNullable<ReturnType<typeof getPaperExperimentArm>>;
type PaperExperimentSummary = Record<Arm, PaperExperimentMetrics>;

function emptyMetrics(): PaperExperimentMetrics {
  return { runCount: 0, confirmedCount: 0, pendingCount: 0, pnlKrw: null, averageReturnPct: null };
}

/** 실험 탭의 실행 중인 세션만 집계한다. 일반 및 사전등록 비열람 세션은 평가 필드를 읽기 전에 제외한다. */
export function summarizePaperExperiment(
  filter: PaperExperimentFilter,
  cards: readonly PaperExperimentSummaryInput[],
): PaperExperimentSummary {
  const summary = { on: emptyMetrics(), off: emptyMetrics(), armC: emptyMetrics() };
  const returnSums = { on: 0, off: 0, armC: 0 };

  for (const card of cards) {
    if (!isPaperExperimentSummaryCandidate(filter, card)) continue;
    const { session } = card;
    const arm = getPaperExperimentArm(session.strategyParams);
    if (!arm || (arm === 'armC') !== (filter === 'f1f2-vt')) continue;

    const metrics = summary[arm];
    metrics.runCount++;
    const { totalAssetKrw, initialCapital, totalReturnPct } = session;
    if (isPendingValuation(session) || session.valuationStatus?.startsWith(PENDING_VALUATION_LABEL)
      || totalAssetKrw === null || !Number.isFinite(totalAssetKrw)
      || !Number.isFinite(initialCapital) || totalReturnPct === null || !Number.isFinite(totalReturnPct)) {
      metrics.pendingCount++;
      continue;
    }

    metrics.confirmedCount++;
    metrics.pnlKrw = (metrics.pnlKrw ?? 0) + (totalAssetKrw - initialCapital);
    returnSums[arm] += totalReturnPct;
    metrics.averageReturnPct = returnSums[arm] / metrics.confirmedCount;
  }

  return summary;
}

/** 일반 그룹과 사전등록 비열람 ID가 집계 입력에 들어가지 않도록 호출부에서도 사용한다. */
export function isPaperExperimentSummaryCandidate(
  filter: PaperExperimentFilter,
  { group, session }: PaperExperimentSummaryInput,
): boolean {
  return group !== 'general' && group === filter && !isProtectedPaper(session.id) && session.status === 'RUNNING';
}
