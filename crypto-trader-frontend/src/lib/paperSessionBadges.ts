/** Alpha #6 H4 추세 확장 세션 카드에 표시할 배지 문구. */
export const ALPHA6_H4_TREND_BADGE_LABEL = 'Alpha #6 · H4 추세 확장';

/** 앞뒤 공백과 대소문자를 정규화하여 H4 추세 확장 전략 여부를 판별한다. */
export function isAlpha6H4TrendSession(strategyName?: string | null): boolean {
  return strategyName?.trim().toUpperCase() === 'H4_TREND_EXPANSION';
}

/** FD14 Gate 2 국면 선택형(SELECTOR_TREND_OR_CASH) 전략 여부를 공백·대소문자 정규화 후 판별한다. */
export function isFd14SelectorSession(strategyName?: string | null): boolean {
  return strategyName?.trim().toUpperCase() === 'SELECTOR_TREND_OR_CASH';
}

function asRecord(value: unknown): Record<string, unknown> | undefined {
  if (typeof value === 'object' && value !== null && !Array.isArray(value)) {
    return value as Record<string, unknown>;
  }
}

function readNumber(value: unknown): number | undefined {
  if (typeof value === 'string' && /^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?$/i.test(value.trim())) {
    value = Number(value);
  }

  if (typeof value === 'number' && Number.isFinite(value)) {
    return value;
  }
}

function parseEntryFilterLabels(params: Record<string, unknown>, view: 'card' | 'session') {
  // 목록의 기존 배지 규칙은 유지하고, 상세는 엔진이 읽는 평면 키를 사용한다.
  const entryFilter = view === 'card' ? asRecord(params.entryFilter) : undefined;
  const readFilter = (key: string) => {
    const flatKey = `entryFilter.${key}`;
    return flatKey in params ? params[flatKey] : entryFilter?.[key];
  };

  const btcBearMacro = readFilter('blockBtcBearMacro');
  const coinRet24hPct = readNumber(readFilter('minCoinRet24hPct'));
  const volumeRatio20 = readNumber(readFilter('minVolumeRatio20'));
  const labels: string[] = [];

  if (view === 'session' && (
    (coinRet24hPct !== undefined && (coinRet24hPct < 0 || coinRet24hPct > 20))
    || (volumeRatio20 !== undefined && (volumeRatio20 < 1 || volumeRatio20 > 10))
  )) {
    return { labels, hasF1F2: false };
  }

  const hasF1 = btcBearMacro === true || (typeof btcBearMacro === 'string' && btcBearMacro.trim().toLowerCase() === 'true');
  if (hasF1) labels.push('F1');
  if (coinRet24hPct !== undefined && (coinRet24hPct > 0 || view === 'session')) {
    labels.push(`F2 ≥${coinRet24hPct}%`);
  }
  if (volumeRatio20 !== undefined && volumeRatio20 >= 1) labels.push(`F3 ≥${volumeRatio20}×`);

  return { labels, hasF1F2: hasF1 && coinRet24hPct !== undefined && coinRet24hPct > 0 && coinRet24hPct <= 20 };
}

function parseVolTarget(params: Record<string, unknown>) {
  const target = readNumber(params['volTarget.targetDailyVolPct']);
  const minScale = readNumber(params['volTarget.minScale']) ?? 0.25;
  if (target === undefined || target < 0.5 || target > 10 || minScale < 0.1 || minScale > 1) {
    return null;
  }
  return { label: `VT ${target}%`, minScale };
}

export function parseSessionStrategyBadges(strategyParams: unknown) {
  const params = asRecord(strategyParams) ?? {};
  return {
    entryFilterLabels: parseEntryFilterLabels(params, 'session').labels,
    volTarget: parseVolTarget(params),
  };
}

function readMode(value: unknown) {
  return typeof value === 'string' && value.trim() !== '' ? value.trim() : undefined;
}

/** 세션 카드의 배지와 실험 조건을 분류한다. */
export function parsePaperSessionBadges(strategyParams: unknown) {
  const params = asRecord(strategyParams) ?? {};
  const { labels, hasF1F2 } = parseEntryFilterLabels(params, 'card');
  const volTarget = parseVolTarget(params);
  const isF1F2VolTargetSession = hasF1F2 && volTarget !== null;
  const abGroup = typeof params.abGroup === 'string' ? params.abGroup.trim() : '';
  return {
    entryFilterLabel: labels.join('+'),
    volTargetLabel: volTarget?.label ?? '',
    abGroup,
    isLiveAligned: params.executionMode === 'LIVE_ALIGNED' || params.paperExecutionMode === 'LIVE_ALIGNED',
    isF1F2AbSession: !isF1F2VolTargetSession && (labels.length > 0 || abGroup !== ''),
    isF1F2VolTargetSession,
  };
}

/** 비교 요약에 포함할 실험군을 실제 필터 설정과 대조군 표식으로 식별한다. */
export function getPaperExperimentArm(strategyParams: unknown): 'on' | 'off' | 'armC' | null {
  const params = asRecord(strategyParams) ?? {};
  const { labels, hasF1F2 } = parseEntryFilterLabels(params, 'card');
  const volTarget = parseVolTarget(params);
  if (hasF1F2) return volTarget ? 'armC' : 'on';
  if (labels.length === 0 && !volTarget && readMode(params.abGroup) === 'F1F2_CTRL_20261215') return 'off';
  return null;
}

export interface SessionConfigInput {
  strategyParams?: unknown;
  maxHoldHours?: unknown;
  stopLossPct?: unknown;
  investRatio?: unknown;
  maxCandidateSize?: unknown;
  targetWatchSize?: unknown;
  minAtrPct?: unknown;
  maxSpreadPct?: unknown;
  watchlistRefreshMin?: unknown;
}

export type SessionConfigKind = 'PAPER' | 'LIVE' | 'DYNAMIC';

const ratioFormat = new Intl.NumberFormat('ko-KR', { style: 'percent', maximumFractionDigits: 10 });

function watchFilterValue(raw: unknown, unit: '%' | '개' | '분') {
  const value = readNumber(raw);
  if (value === undefined || value < 0 || (unit !== '%' && !Number.isSafeInteger(value))) {
    return '미확인';
  }
  return `${value}${unit}`;
}

export function getSessionConfigSummary(
  session: SessionConfigInput,
  kind: SessionConfigKind,
) {
  const { strategyParams, maxHoldHours, stopLossPct, investRatio } = session;
  const params = asRecord(strategyParams) ?? {};
  const holdHours = readNumber(maxHoldHours);
  const stopLoss = readNumber(stopLossPct);
  const ratio = readNumber(investRatio);
  const paperMode = readMode(params.paperExecutionMode);
  const executionMode = readMode(params.executionMode);

  // 응답에서 누락된 필드(undefined)는 명시적인 null과 구분한다.
  return {
    ...parseSessionStrategyBadges(strategyParams),
    inactiveFilterLabel: kind === 'DYNAMIC' && strategyParams === undefined ? '미확인' : '미적용',
    maxHoldLabel: maxHoldHours === null ? (kind === 'DYNAMIC' ? '무제한(미설정)' : '기본(24h)')
      : holdHours === 0 ? '무제한(0h)'
      : holdHours !== undefined && Number.isSafeInteger(holdHours) && holdHours > 0 ? `${holdHours}h`
      : '미확인',
    stopLossLabel: stopLossPct === null && kind !== 'DYNAMIC' ? '전역 기본'
      : stopLoss !== undefined && stopLoss >= 0 ? `${stopLoss}%`
      : '미확인',
    investRatioLabel: investRatio === null && kind !== 'DYNAMIC' ? '전역 기본'
      : ratio !== undefined && ratio >= 0 && ratio <= 100 ? ratioFormat.format(ratio > 1 ? ratio / 100 : ratio)
      : '미확인',
    executionMode: kind === 'DYNAMIC' ? null
      : kind === 'PAPER' ? paperMode ?? executionMode ?? 'PAPER (기본)'
        : executionMode ?? 'LIVE (기본)',
    watchFilters: kind === 'DYNAMIC' ? [
      { label: '최소 24시간 거래대금', value: '전역 설정 · 미확인' },
      { label: '최소 ATR(14)', value: watchFilterValue(session.minAtrPct, '%') },
      { label: '최대 스프레드', value: watchFilterValue(session.maxSpreadPct, '%') },
      { label: '거래대금 상위 후보', value: watchFilterValue(session.maxCandidateSize, '개') },
      { label: '최종 감시 최대', value: watchFilterValue(session.targetWatchSize, '개') },
      { label: '감시목록 설정 갱신 주기', value: watchFilterValue(session.watchlistRefreshMin, '분') },
    ] : [],
  };
}
