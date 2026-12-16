import { isProtectedPaper } from './paperSessionProtection.mjs';
import type {
  EquitySnapshotGranularity, EquitySnapshotSessionKind, SessionEquitySnapshot,
} from './types';

type DetailKind = 'LIVE' | 'DYNAMIC' | 'PAPER';

export interface SessionEquityQuery {
  kind: EquitySnapshotSessionKind;
  sessionId: number;
  granularity: EquitySnapshotGranularity;
}

/** 보호 범위는 일반 모의거래 세션 번호에만 적용한다. */
export function isProtectedPaperSession(kind: EquitySnapshotSessionKind, sessionId: number): boolean {
  return kind === 'PAPER' && isProtectedPaper(sessionId);
}

/** 상세 화면의 자금 모드와 세션 번호가 확인된 경우에만 단건 조회 대상을 반환한다. */
export function getSessionEquityQuery(
  detailKind: DetailKind, sessionId: number, fundMode?: string | null,
): SessionEquityQuery | null {
  if (!Number.isSafeInteger(sessionId) || sessionId <= 0) return null;
  if (isProtectedPaperSession(detailKind, sessionId)) return null;

  if (detailKind === 'PAPER') return { kind: 'PAPER', sessionId, granularity: 'H1' };
  if (fundMode === 'REAL') return { kind: detailKind, sessionId, granularity: 'M1' };
  if (detailKind === 'DYNAMIC' && fundMode === 'PAPER') {
    return { kind: 'DYN_PAPER', sessionId, granularity: 'H1' };
  }
  return null;
}

/** 버킷을 시각순으로 정렬하고 미판정 값은 null로 유지한다. 요약은 실제 수집 시각을 기준으로 고른다. */
export function normalizeSessionEquityCurve(items: readonly SessionEquitySnapshot[]) {
  let judgedCount = 0;
  let latestJudged: (SessionEquitySnapshot & { equityKrw: number }) | null = null;
  const points = items.map(item => {
    const equityKrw = item.judged ? item.equityKrw : null;
    if (equityKrw !== null) {
      judgedCount++;
      if (latestJudged === null || Date.parse(item.takenAt) >= Date.parse(latestJudged.takenAt)) {
        latestJudged = { ...item, equityKrw };
      }
    }
    return { ...item, equityKrw, timestamp: Date.parse(item.bucketAt) };
  }).sort((a, b) => a.timestamp - b.timestamp);

  return { points, judgedCount, unjudgedCount: items.length - judgedCount, latestJudged };
}

/** HTTP 상태를 카드의 구버전, 보호 대상, 재시도 가능 오류 상태로 분류한다. */
export function classifySessionEquityError(status?: number): 'unavailable' | 'protected' | 'error' {
  if (status === 404) return 'unavailable';
  if (status === 403) return 'protected';
  return 'error';
}

const kst = new Intl.DateTimeFormat('en-US', {
  timeZone: 'Asia/Seoul',
  month: '2-digit',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
});

/** 브라우저의 시간대와 관계없이 버킷과 수집 시각을 KST로 표시한다. */
export function formatEquityKst(value: number | string): string {
  const timestamp = typeof value === 'string' ? Date.parse(value) : value;
  return Number.isFinite(timestamp) ? kst.format(timestamp).replace(',', '') : '—';
}
