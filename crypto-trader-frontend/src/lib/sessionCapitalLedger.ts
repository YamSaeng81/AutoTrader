import type {
  CapitalLedgerEventItem,
  CapitalLedgerEventType,
  CapitalLedgerSessionKind,
} from './types';

export type LedgerDetailKind = 'LIVE' | 'DYNAMIC' | 'PAPER';

export interface CapitalLedgerTarget {
  kind: CapitalLedgerSessionKind;
  sessionId: number;
}

export interface CapitalLedgerEventMeta {
  label: string;
  badgeClass: string;
}

/** FD02 서버 허용 9종 이벤트 유형 (필터 드롭다운 순서 고정). */
export const CAPITAL_LEDGER_EVENT_TYPES: readonly CapitalLedgerEventType[] = [
  'RESERVE',
  'RESERVE_RELEASE',
  'BUY_REFUND',
  'SELL_CREDIT',
  'PHANTOM_SELL_CREDIT',
  'MANUAL_RELEASE',
  'ORPHAN_RESTORE',
  'RECONCILE',
  'OTHER',
] as const;

/** 이벤트 유형별 한국어 라벨과 라이트·다크 고대비(WCAG AA ≥ 4.5:1) 배지 스타일. */
export const CAPITAL_LEDGER_EVENT_META: Record<CapitalLedgerEventType, CapitalLedgerEventMeta> = {
  RESERVE: {
    label: '매수 예약 차감',
    badgeClass: 'border-sky-300 bg-sky-50 text-sky-900 dark:border-sky-700 dark:bg-sky-950/70 dark:text-sky-200',
  },
  RESERVE_RELEASE: {
    label: '미체결 예약 해제',
    badgeClass: 'border-slate-300 bg-slate-100 text-slate-900 dark:border-slate-600 dark:bg-slate-800 dark:text-slate-100',
  },
  BUY_REFUND: {
    label: '매수 미사용 반환',
    badgeClass: 'border-indigo-300 bg-indigo-50 text-indigo-900 dark:border-indigo-700 dark:bg-indigo-950/70 dark:text-indigo-200',
  },
  SELL_CREDIT: {
    label: '확정 매도 입금',
    badgeClass: 'border-emerald-300 bg-emerald-50 text-emerald-900 dark:border-emerald-700 dark:bg-emerald-950/70 dark:text-emerald-200',
  },
  PHANTOM_SELL_CREDIT: {
    label: '팬텀 추정 입금',
    badgeClass: 'border-amber-400 bg-amber-50 text-amber-950 dark:border-amber-600 dark:bg-amber-950/70 dark:text-amber-200',
  },
  MANUAL_RELEASE: {
    label: '장기 불명 수동 반환',
    badgeClass: 'border-rose-300 bg-rose-50 text-rose-900 dark:border-rose-700 dark:bg-rose-950/70 dark:text-rose-200',
  },
  ORPHAN_RESTORE: {
    label: '고아 포지션 복원',
    badgeClass: 'border-purple-300 bg-purple-50 text-purple-900 dark:border-purple-700 dark:bg-purple-950/70 dark:text-purple-200',
  },
  RECONCILE: {
    label: '정합성 복원',
    badgeClass: 'border-teal-300 bg-teal-50 text-teal-900 dark:border-teal-700 dark:bg-teal-950/70 dark:text-teal-200',
  },
  OTHER: {
    label: '기타 변동',
    badgeClass: 'border-slate-300 bg-slate-100 text-slate-800 dark:border-slate-600 dark:bg-slate-800 dark:text-slate-200',
  },
};

const FALLBACK_EVENT_META: CapitalLedgerEventMeta = {
  label: '미분류 변동',
  badgeClass: 'border-slate-300 bg-slate-100 text-slate-800 dark:border-slate-600 dark:bg-slate-800 dark:text-slate-200',
};

/** 이벤트 유형 문자열을 한국어 라벨·배지 메타로 변환한다. */
export function getCapitalLedgerEventMeta(eventType: string): CapitalLedgerEventMeta {
  if (Object.prototype.hasOwnProperty.call(CAPITAL_LEDGER_EVENT_META, eventType)) {
    return CAPITAL_LEDGER_EVENT_META[eventType as CapitalLedgerEventType];
  }
  return { ...FALLBACK_EVENT_META, label: eventType || FALLBACK_EVENT_META.label };
}

/**
 * 실자금(LIVE · DYNAMIC REAL) 세션과 유효한 양의 정수 ID일 때만 단건 원장 조회 대상을 반환한다.
 * PAPER·DYN_PAPER·미확인 모드·잘못된 ID는 null을 반환해 불필요한 요청을 원천 차단한다.
 */
export function getCapitalLedgerTarget(
  detailKind: LedgerDetailKind,
  sessionId: number,
  fundMode?: string | null,
): CapitalLedgerTarget | null {
  if (!Number.isSafeInteger(sessionId) || sessionId <= 0) return null;
  if (detailKind !== 'LIVE' && detailKind !== 'DYNAMIC') return null;
  if (fundMode !== 'REAL') return null;
  return { kind: detailKind, sessionId };
}

export type CapitalLedgerErrorState = 'unavailable' | 'not_found' | 'protected' | 'unsupported' | 'error';

/**
 * HTTP 상태 코드와 서버 오류 코드를 UI 표시 상태로 분류한다.
 * 구버전 백엔드(엔드포인트 미존재 404)와 실제 세션 미존재(404 + NOT_FOUND)를 구분한다.
 */
export function classifyCapitalLedgerError(
  status?: number,
  errorCode?: string | null,
): CapitalLedgerErrorState {
  if (status === 403) return 'protected';
  if (status === 400) return 'unsupported';
  if (status === 404) {
    return errorCode === 'NOT_FOUND' ? 'not_found' : 'unavailable';
  }
  return 'error';
}

/** 원장 커버리지 코드를 한국어 배지 문구로 변환한다. */
export function formatLedgerCoverageLabel(coverage: string): string {
  if (coverage === 'NO_EVENTS') return '기록 없음';
  if (coverage === 'SINCE_LEDGER_START') return '원장 도입 이후 기록';
  if (coverage === 'FROM_CREATION') return '세션 생성부터 전체';
  return coverage || '미확인';
}

const krwFmt = new Intl.NumberFormat('ko-KR', { maximumFractionDigits: 2 });

/** 금액을 쉼표 포함 원 단위로 포맷한다. null·NaN은 '—'로 표시하고 실제 0원은 '0원'을 유지한다. */
export function formatKrwOrDash(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—';
  const normalized = Object.is(value, -0) ? 0 : value;
  return `${krwFmt.format(normalized)}원`;
}

/** 증감 금액에 명시적 부호(+/−)를 붙여 포맷한다. 0원은 '0원', null은 '—'. */
export function formatSignedKrw(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—';
  if (value === 0) return '0원';
  const sign = value > 0 ? '+' : '−';
  return `${sign}${krwFmt.format(Math.abs(value))}원`;
}

const kstFull = new Intl.DateTimeFormat('sv-SE', {
  timeZone: 'Asia/Seoul',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
  hourCycle: 'h23',
});

/** ISO 시각을 브라우저 시간대와 무관하게 KST(YYYY-MM-DD HH:mm:ss)로 표시한다. */
export function formatLedgerKst(iso: string | null | undefined): string {
  if (!iso) return '—';
  const ts = Date.parse(iso);
  return Number.isFinite(ts) ? kstFull.format(ts) : '—';
}

/**
 * 커서 페이지네이션(beforeId)으로 가져온 이전 페이지를 기존 목록과 병합한다.
 * 동일 이벤트 ID는 제거하고 항상 id 내림차순(최신순)을 유지한다.
 */
export function mergeLedgerPages(
  existing: readonly CapitalLedgerEventItem[],
  incoming: readonly CapitalLedgerEventItem[],
): CapitalLedgerEventItem[] {
  const byId = new Map<number, CapitalLedgerEventItem>();
  for (const item of existing) byId.set(item.id, item);
  for (const item of incoming) byId.set(item.id, item);
  return Array.from(byId.values()).sort((a, b) => b.id - a.id);
}
