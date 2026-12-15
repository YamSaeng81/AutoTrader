import type {
  AccountReconciliationCoinStatus,
  AccountReconciliationKrwStatus,
  AccountReconciliationOverallStatus,
  AccountReconciliationResponse,
  AccountReconciliationUnjudgedReason,
} from './types';

export interface ReconciliationBadgeMeta {
  label: string;
  badgeClass: string;
}

export type ReconciliationErrorKind = 'unsupported' | 'unavailable' | 'error';

export interface ReconciliationErrorView {
  kind: ReconciliationErrorKind;
  code: string | null;
  message: string;
}

const OVERALL_STATUS_META: Record<AccountReconciliationOverallStatus, ReconciliationBadgeMeta> = {
  MATCH: {
    label: '정상 일치',
    badgeClass:
      'bg-emerald-50 text-emerald-800 border-emerald-700 dark:bg-emerald-950 dark:text-emerald-200 dark:border-emerald-400',
  },
  MISMATCH: {
    label: '불일치 감지',
    badgeClass:
      'bg-red-50 text-red-800 border-red-700 dark:bg-red-950 dark:text-red-200 dark:border-red-400',
  },
  UNJUDGED: {
    label: '판정 보류',
    badgeClass:
      'bg-amber-50 text-amber-900 border-amber-700 dark:bg-amber-950 dark:text-amber-200 dark:border-amber-400',
  },
};

const KRW_STATUS_META: Record<AccountReconciliationKrwStatus, ReconciliationBadgeMeta> = {
  MATCH: {
    label: '일치',
    badgeClass:
      'bg-emerald-50 text-emerald-800 border-emerald-700 dark:bg-emerald-950 dark:text-emerald-200 dark:border-emerald-400',
  },
  SURPLUS_UNASSIGNED: {
    label: '미배정 여유금',
    badgeClass:
      'bg-sky-50 text-sky-900 border-sky-700 dark:bg-sky-950 dark:text-sky-200 dark:border-sky-400',
  },
  OVER_ALLOCATED: {
    label: '초과 배정 경고',
    badgeClass:
      'bg-red-50 text-red-800 border-red-700 dark:bg-red-950 dark:text-red-200 dark:border-red-400',
  },
  UNJUDGED: {
    label: '판정 보류',
    badgeClass:
      'bg-amber-50 text-amber-900 border-amber-700 dark:bg-amber-950 dark:text-amber-200 dark:border-amber-400',
  },
};

const COIN_STATUS_META: Record<AccountReconciliationCoinStatus, ReconciliationBadgeMeta> = {
  MATCH: {
    label: '일치',
    badgeClass:
      'bg-emerald-50 text-emerald-800 border-emerald-700 dark:bg-emerald-950 dark:text-emerald-200 dark:border-emerald-400',
  },
  DUST: {
    label: '먼지 잔고',
    badgeClass:
      'bg-slate-100 text-slate-800 border-slate-500 dark:bg-slate-800 dark:text-slate-200 dark:border-slate-500',
  },
  UNTRACKED_EXCESS: {
    label: '거래소 미추적 초과',
    badgeClass:
      'bg-amber-50 text-amber-900 border-amber-700 dark:bg-amber-950 dark:text-amber-200 dark:border-amber-400',
  },
  DB_EXCESS: {
    label: 'DB 초과(유령 위험)',
    badgeClass:
      'bg-red-50 text-red-800 border-red-700 dark:bg-red-950 dark:text-red-200 dark:border-red-400',
  },
  EXCLUDED_EXTERNAL: {
    label: '외부·에어드랍 제외',
    badgeClass:
      'bg-indigo-100 text-indigo-900 border-indigo-600 dark:bg-indigo-950 dark:text-indigo-200 dark:border-indigo-400',
  },
};

export function countReconciliationWarnings(
  data: Pick<AccountReconciliationResponse, 'krw' | 'coins'> | null | undefined,
): number {
  const krwWarnings = data?.krw?.status === 'OVER_ALLOCATED' ? 1 : 0;
  const coinWarnings = data?.coins?.filter(
    (coin) => coin.status === 'DB_EXCESS' || coin.status === 'UNTRACKED_EXCESS',
  ).length ?? 0;
  return krwWarnings + coinWarnings;
}

export function countExcludedExternalCoins(
  data: Pick<AccountReconciliationResponse, 'excludedExternalCount' | 'coins'>,
): number {
  return data.excludedExternalCount ??
    data.coins.filter((coin) => coin.status === 'EXCLUDED_EXTERNAL').length;
}

const UNJUDGED_REASON_LABELS: Record<AccountReconciliationUnjudgedReason, string> = {
  IN_FLIGHT_ORDERS: '진행·불명 상태 주문 존재',
  PENDING_FILL_ACCOUNTING: '회계 미반영 체결 대기',
  POST_AS_OF_FILLS: '스냅숏 기준 시각 이후 체결 반영',
};

const FALLBACK_BADGE_CLASS =
  'bg-slate-100 text-slate-800 border-slate-500 dark:bg-slate-800 dark:text-slate-200 dark:border-slate-500';

/**
 * FD06 대조 API HTTP 상태 코드와 오류 코드를 UI 상태로 분류한다.
 *
 * - HTTP 404 → 구버전 백엔드(기능 미지원)
 * - HTTP 503 또는 거래소 불가 오류 코드 → 거래소 조회 불가(0원 대체 금지)
 * - 그 외 → 일반 조회 오류(재시도 가능)
 */
export function classifyReconciliationError(
  httpStatus?: number | null,
  errorCode?: string | null,
  serverMessage?: string | null,
): ReconciliationErrorView {
  const code = typeof errorCode === 'string' && errorCode.trim().length > 0 ? errorCode.trim() : null;
  const cleanMsg = typeof serverMessage === 'string' && serverMessage.trim().length > 0 ? serverMessage.trim() : null;

  if (httpStatus === 404) {
    return {
      kind: 'unsupported',
      code,
      message: '현재 운영 서버가 거래소·세션 자본 대조 API를 아직 지원하지 않습니다(서버 업데이트 필요).',
    };
  }

  const isUnavailableCode =
    code === 'API_KEY_NOT_CONFIGURED' ||
    code === 'EXCHANGE_AUTH_FAILED' ||
    code === 'EXCHANGE_RATE_LIMITED' ||
    code === 'EXCHANGE_TIMEOUT' ||
    code === 'EXCHANGE_API_ERROR' ||
    code === 'EXCHANGE_UNAVAILABLE';

  if (httpStatus === 503 || isUnavailableCode) {
    return {
      kind: 'unavailable',
      code,
      message:
        cleanMsg ?? '거래소 잔고를 현재 조회할 수 없어 대조를 중단했습니다(0원으로 추정하지 않음).',
    };
  }

  return {
    kind: 'error',
    code,
    message: cleanMsg ?? '거래소·세션 자본 대조 조회 중 오류가 발생했습니다.',
  };
}

function hasOwnKey(obj: object, key: string): boolean {
  return Object.prototype.hasOwnProperty.call(obj, key);
}

export function getOverallStatusMeta(status: string | null | undefined): ReconciliationBadgeMeta {
  if (status && hasOwnKey(OVERALL_STATUS_META, status)) {
    return OVERALL_STATUS_META[status as AccountReconciliationOverallStatus];
  }
  return { label: status || '미확인', badgeClass: FALLBACK_BADGE_CLASS };
}

export function getKrwStatusMeta(status: string | null | undefined): ReconciliationBadgeMeta {
  if (status && hasOwnKey(KRW_STATUS_META, status)) {
    return KRW_STATUS_META[status as AccountReconciliationKrwStatus];
  }
  return { label: status || '미확인', badgeClass: FALLBACK_BADGE_CLASS };
}

export function getCoinStatusMeta(status: string | null | undefined): ReconciliationBadgeMeta {
  if (status && hasOwnKey(COIN_STATUS_META, status)) {
    return COIN_STATUS_META[status as AccountReconciliationCoinStatus];
  }
  return { label: status || '미확인', badgeClass: FALLBACK_BADGE_CLASS };
}

export function formatUnjudgedReason(reason: string): string {
  if (hasOwnKey(UNJUDGED_REASON_LABELS, reason)) {
    return UNJUDGED_REASON_LABELS[reason as AccountReconciliationUnjudgedReason];
  }
  return reason;
}

/**
 * 두 숫자의 합을 반환한다. 하나라도 null·undefined·비유한수면 0원으로 대체하지 않고 null을 반환한다.
 */
export function sumNullableNumbers(
  a: number | null | undefined,
  b: number | null | undefined,
): number | null {
  if (a === null || a === undefined || b === null || b === undefined) return null;
  if (!Number.isFinite(a) || !Number.isFinite(b)) return null;
  return a + b;
}

/** 숫자를 원화 문자열로 포맷한다. null/NaN은 0원으로 대체하지 않고 대시('—')를 반환한다. */
export function formatReconcileKrw(value: number | string | null | undefined): string {
  if (value === null || value === undefined || value === '') return '—';
  const n = typeof value === 'number' ? value : Number(value);
  if (!Number.isFinite(n)) return '—';
  const normalized = Object.is(n, -0) ? 0 : n;
  return `${normalized.toLocaleString('ko-KR', { maximumFractionDigits: 2 })}원`;
}

/** 부호 포함 원화 문자열을 반환한다. null/NaN은 대시('—')를 반환한다. */
export function formatSignedReconcileKrw(value: number | string | null | undefined): string {
  if (value === null || value === undefined || value === '') return '—';
  const n = typeof value === 'number' ? value : Number(value);
  if (!Number.isFinite(n)) return '—';
  const normalized = Object.is(n, -0) ? 0 : n;
  if (normalized === 0) return '0원';
  const sign = normalized > 0 ? '+' : '−';
  return `${sign}${Math.abs(normalized).toLocaleString('ko-KR', { maximumFractionDigits: 2 })}원`;
}

/** 코인 수량(최대 소수 8자리)을 포맷한다. null/NaN은 대시('—')를 반환한다. */
export function formatReconcileQty(value: number | string | null | undefined): string {
  if (value === null || value === undefined || value === '') return '—';
  const n = typeof value === 'number' ? value : Number(value);
  if (!Number.isFinite(n)) return '—';
  const normalized = Object.is(n, -0) ? 0 : n;
  return normalized.toLocaleString('ko-KR', { maximumFractionDigits: 8 });
}

/** 부호 포함 코인 수량 차이를 포맷한다. null/NaN은 대시('—')를 반환한다. */
export function formatSignedReconcileQty(value: number | string | null | undefined): string {
  if (value === null || value === undefined || value === '') return '—';
  const n = typeof value === 'number' ? value : Number(value);
  if (!Number.isFinite(n)) return '—';
  const normalized = Object.is(n, -0) ? 0 : n;
  if (normalized === 0) return '0';
  const sign = normalized > 0 ? '+' : '−';
  return `${sign}${Math.abs(normalized).toLocaleString('ko-KR', { maximumFractionDigits: 8 })}`;
}

/** ISO-8601 UTC 시각 문자열을 KST(UTC+9) 'YYYY-MM-DD HH:mm:ss' 문자열로 변환한다. */
export function formatReconcileKst(iso: string | null | undefined): string {
  if (!iso) return '—';
  const ms = Date.parse(iso);
  if (!Number.isFinite(ms)) return '—';
  const kst = new Date(ms + 9 * 60 * 60 * 1000);
  const pad = (v: number) => String(v).padStart(2, '0');
  return `${kst.getUTCFullYear()}-${pad(kst.getUTCMonth() + 1)}-${pad(kst.getUTCDate())} ${pad(kst.getUTCHours())}:${pad(kst.getUTCMinutes())}:${pad(kst.getUTCSeconds())}`;
}
