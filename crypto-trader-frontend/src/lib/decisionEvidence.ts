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

/**
 * FD13 — 차단 사유 코드/접두어 → 한국어 설명 라벨.
 * 백엔드(web-api, 2026-12-21 기준)에서 실제 grep 으로 확인한 코드만 등록한다.
 * 긴 접두어가 먼저 매칭되도록 정렬해 둔다(EXCHANGE_OUTAGE_HOLD_RELEASED > EXCHANGE_OUTAGE_HOLD 등).
 */
export const BLOCKED_REASON_LABELS: ReadonlyArray<readonly [prefix: string, label: string]> = [
  ['TRIAL_COST_CAP_REACHED', '시험 비용 한도 도달'],
  ['TRIAL_COST_CAP_READ_FAILED', '시험 비용 한도 조회 실패'],
  ['TRIAL_COST_CAP_NON_MEMBER', '시험 비용 한도 대상 아님'],
  ['TRIAL_COST_CAP_', '시험 비용 한도 설정 오류'],
  ['SUPERVISION_LEASE_EXPIRED', '감독 임대 만료'],
  ['SUPERVISION_LEASE_ABSENT', '감독 임대 없음'],
  ['SUPERVISION_LEASE_DISABLED', '감독 임대 꺼짐'],
  ['SUPERVISION_LEASE_HELD_BY_OTHER', '다른 감독자가 임대 보유'],
  ['SUPERVISION_LEASE_', '감독 임대 검증 실패'],
  ['EXCHANGE_OUTAGE_HOLD_RELEASED', '거래소 시세 장애 보류 해제'],
  ['EXCHANGE_OUTAGE_HOLD', '거래소 시세 장애로 진입 보류'],
  ['ENTRY_FILTER_GATE', '진입 필터 게이트 차단'],
  ['ENTRY_PAUSED', '신규 진입 일시 중지'],
  ['BLACK_SWAN_GUARD', '급락 방어(블랙스완) 발동'],
  ['BLACK_SWAN 쿨다운', '급락 차단 종목 대기 시간'],
  ['BLACK_SWAN 진입가 가드', '급락 차단 시점가 초과 진입 방지'],
  ['EMA200', 'EMA200 하락 국면 필터'],
];

/**
 * 차단 사유 원문을 읽기 쉬운 한국어 라벨로 바꾼다.
 * 미등록 코드는 원문(trim)을 그대로 돌려주고, 비어 있으면 '사유 미기록'.
 * 원문 자체는 화면에서 함께 보이므로 정보가 사라지지 않는다.
 */
export function formatBlockedReasonLabel(reason: string | null | undefined): string {
  const raw = typeof reason === 'string' ? reason.trim() : '';
  if (raw === '') return '사유 미기록';
  const hit = BLOCKED_REASON_LABELS.find(([prefix]) => raw.startsWith(prefix));
  return hit ? hit[1] : raw;
}

/** 등록된 한국어 라벨이 있는지(미등록이면 원문만 표시). */
export function hasBlockedReasonLabel(reason: string | null | undefined): boolean {
  const raw = typeof reason === 'string' ? reason.trim() : '';
  return raw !== '' && BLOCKED_REASON_LABELS.some(([prefix]) => raw.startsWith(prefix));
}
