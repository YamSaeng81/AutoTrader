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
    return labels;
  }

  if (btcBearMacro === true || (typeof btcBearMacro === 'string' && btcBearMacro.trim().toLowerCase() === 'true')) {
    labels.push('F1');
  }
  if (coinRet24hPct !== undefined && (coinRet24hPct > 0 || view === 'session')) {
    labels.push(`F2 ≥${coinRet24hPct}%`);
  }
  if (volumeRatio20 !== undefined && volumeRatio20 >= 1) labels.push(`F3 ≥${volumeRatio20}×`);

  return labels;
}

function parseVolTarget(params: Record<string, unknown>) {
  const target = readNumber(params['volTarget.targetDailyVolPct']);
  const minScale = readNumber(params['volTarget.minScale']) ?? 0.25;
  if (target === undefined || target < 0.5 || target > 10 || minScale < 0.1 || minScale > 1) {
    return null;
  }
  return { label: `VT ${target}%`, minScale };
}

function readMode(value: unknown) {
  return typeof value === 'string' && value.trim() !== '' ? value.trim() : undefined;
}

/** 세션 카드의 배지와 A/B 분류를 계산한다. */
export function parsePaperSessionBadges(strategyParams: unknown) {
  const params = asRecord(strategyParams) ?? {};
  const labels = parseEntryFilterLabels(params, 'card');
  const abGroup = typeof params.abGroup === 'string' ? params.abGroup.trim() : '';
  return {
    entryFilterLabel: labels.join('+'),
    volTargetLabel: parseVolTarget(params)?.label ?? '',
    abGroup,
    isLiveAligned: params.executionMode === 'LIVE_ALIGNED' || params.paperExecutionMode === 'LIVE_ALIGNED',
    isF1F2AbSession: labels.length > 0 || abGroup !== '',
  };
}

export interface SessionConfigInput {
  strategyParams?: unknown;
  maxHoldHours?: unknown;
  stopLossPct?: unknown;
}

export function getSessionConfigSummary(
  { strategyParams, maxHoldHours, stopLossPct }: SessionConfigInput,
  kind: 'PAPER' | 'LIVE',
) {
  const params = asRecord(strategyParams) ?? {};
  const holdHours = readNumber(maxHoldHours);
  const stopLoss = readNumber(stopLossPct);
  const paperMode = readMode(params.paperExecutionMode);
  const executionMode = readMode(params.executionMode);

  // 응답에서 누락된 필드(undefined)는 명시적인 null과 구분한다.
  return {
    entryFilterLabels: parseEntryFilterLabels(params, 'session'),
    volTarget: parseVolTarget(params),
    maxHoldLabel: maxHoldHours === null ? '기본(24h)'
      : holdHours === 0 ? '무제한(0h)'
      : holdHours !== undefined && Number.isSafeInteger(holdHours) && holdHours > 0 ? `${holdHours}h`
      : '미확인',
    stopLossLabel: stopLossPct === null ? '전역 기본'
      : stopLoss !== undefined && stopLoss >= 0 ? `${stopLoss}%`
      : '미확인',
    executionMode: kind === 'PAPER'
      ? paperMode ?? executionMode ?? 'PAPER (기본)'
      : executionMode ?? 'LIVE (기본)',
  };
}
