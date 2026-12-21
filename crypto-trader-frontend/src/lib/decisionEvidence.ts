import { isProtectedPaper } from './paperSessionProtection.mjs';
import type {
  DecisionEvidenceSessionType, DecisionEvidenceSettingSource,
  DecisionEvidenceDrift,
} from './types';

/** FD13 — 판단 근거 요약 조회 기간(백엔드 허용 1..90일 중 화면 선택지). */
export const DECISION_EVIDENCE_DAYS = [7, 30, 90] as const;
export type DecisionEvidenceDays = (typeof DECISION_EVIDENCE_DAYS)[number];

export const DECISION_EVIDENCE_PROTECTED_MESSAGE =
  '보호 검증 세션(522~587)은 중간 성과/판단 근거를 열람하지 않습니다';

const VALID_DECISION_EVIDENCE_TYPES = new Set<DecisionEvidenceSessionType>(['LIVE', 'DYNAMIC', 'DYN_PAPER', 'PAPER']);

/** 런타임 문자열을 trim/대문자 정규화해 허용 4종 세션 타입으로 검증한다. */
export function normalizeDecisionEvidenceSessionType(sessionType: string): DecisionEvidenceSessionType | null {
  const normalized = String(sessionType ?? '').trim().toUpperCase();
  return VALID_DECISION_EVIDENCE_TYPES.has(normalized as DecisionEvidenceSessionType)
    ? (normalized as DecisionEvidenceSessionType)
    : null;
}

/** 보호 66세션(PAPER #522..587)은 일반 모의거래 세션에만 적용한다(소문자·공백 입력 포함 정규화). */
export function isDecisionEvidenceProtected(sessionType: string, sessionId: number): boolean {
  return String(sessionType ?? '').trim().toUpperCase() === 'PAPER' && isProtectedPaper(sessionId);
}

/** 상세 화면 종류·자금 모드를 백엔드 sessionType 으로 정확히 매핑한다. 모드를 모르면 null(조회 안 함). */
export function resolveDecisionEvidenceSessionType(
  detailKind: 'LIVE' | 'DYNAMIC' | 'PAPER', tradingMode?: string | null,
): DecisionEvidenceSessionType | null {
  if (detailKind === 'PAPER') return 'PAPER';
  if (detailKind === 'LIVE') return 'LIVE';
  if (tradingMode === 'REAL') return 'DYNAMIC';
  if (tradingMode === 'PAPER') return 'DYN_PAPER';
  return null;
}

export const SETTING_SOURCE_LABEL: Record<DecisionEvidenceSettingSource, string> = {
  SESSION_OVERRIDE: '세션 지정',
  GLOBAL_DB: '전역 DB',
  CODE_DEFAULT: '코드 기본값',
  UNSET: '미설정',
};

/** 미설정(UNSET)·null 값은 '—' 로 표시한다. 0 으로 위장하지 않는다. */
export function formatSettingValue(value: unknown, source: DecisionEvidenceSettingSource): string {
  if (source === 'UNSET' || value === null || value === undefined) return '—';
  if (typeof value === 'boolean') return value ? '켜짐' : '꺼짐';
  if (typeof value === 'object') return JSON.stringify(value);
  return String(value);
}

export type DriftView =
  | { kind: 'no-samples'; label: '표본 없음' }
  | { kind: 'samples'; sampleCount: number; avgSlippage: string; maxAbsSlippage: string; latency: string };

function bps(v: number | null): string {
  return v === null ? '미계측' : `${v.toFixed(2)} bps`;
}

/** 표본 0건/NO_SAMPLES 는 수치를 보이지 않는다(0 bps 위장 금지). 지연 null 은 '미계측'. */
export function driftView(d: DecisionEvidenceDrift): DriftView {
  if (d.status === 'NO_SAMPLES' || d.sampleCount === 0) return { kind: 'no-samples', label: '표본 없음' };
  return {
    kind: 'samples',
    sampleCount: d.sampleCount,
    avgSlippage: bps(d.avgSlippageBps),
    maxAbsSlippage: bps(d.maxAbsSlippageBps),
    latency: d.avgLatencyMs === null ? '미계측' : `${d.avgLatencyMs} ms`,
  };
}

/** 분포 맵을 건수 내림차순(동률은 키 순)으로 정렬. UNSPECIFIED/UNKNOWN 은 분리해 따로 돌려준다. */
export function splitDistribution(map: Record<string, number>, unknownKey: 'UNSPECIFIED' | 'UNKNOWN') {
  const known = Object.entries(map)
    .filter(([k]) => k !== unknownKey)
    .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
    .map(([key, count]) => ({ key, count }));
  return { known, unknownCount: map[unknownKey] ?? 0 };
}
