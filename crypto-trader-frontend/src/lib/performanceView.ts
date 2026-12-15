import type { ApiResponse } from './types';

export type PerformanceTab = 'live' | 'paper';
export const PERFORMANCE_DEFAULT_DATE = '2026-06-23';
export const REGIME_HISTORY_SIZE = 50;

export function shouldLoadPerformance(tab: PerformanceTab): boolean {
  return tab === 'live';
}

/** 평가 대기 값에는 부호와 단위를 붙이지 않고, 실제 0은 숫자로 표시한다. */
export function formatPerformanceValue(
  value: number | null | undefined,
  { decimals = 0, unit = '', signed = false } = {},
): string {
  if (value == null || !Number.isFinite(value)) return '—';
  const sign = signed && value > 0 ? '+' : '';
  return sign + value.toLocaleString('ko-KR', {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  }) + unit;
}

export function performanceRangeLabel(closedSince: string): string {
  return closedSince ? `청산일 ${closedSince} 이후` : '전체 기간';
}

export function requirePerformanceData<T>(response: ApiResponse<T>): T {
  if (response.success && response.data != null) return response.data;
  throw new Error(response.error?.message || '조회 응답에 데이터가 없습니다.');
}

/** 로그의 전략 변경 목록이 잘못된 형식이면 그 목록만 생략한다. */
export function parseRegimeStrategyChanges(raw: string | null | undefined): string[] {
  if (!raw) return [];
  try {
    const parsed: unknown = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed.filter((value): value is string => typeof value === 'string') : [];
  } catch {
    return [];
  }
}
