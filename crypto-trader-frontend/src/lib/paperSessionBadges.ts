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

/**
 * 세션 전략 파라미터에서 카드 배지와 A/B 분류를 계산한다.
 * 모의투자 API가 저장하는 `entryFilter.*` 키를 우선하고 중첩 객체도 읽는다.
 * 실행 모드만 지정된 세션은 일반 세션으로 분류한다.
 */
export function parsePaperSessionBadges(strategyParams: unknown) {
  const params = asRecord(strategyParams) ?? {};
  const entryFilter = asRecord(params.entryFilter);
  const readFilter = (key: string) => {
    const flatKey = `entryFilter.${key}`;
    return flatKey in params ? params[flatKey] : entryFilter?.[key];
  };

  const btcBearMacro = readFilter('blockBtcBearMacro');
  const coinRet24hPct = readNumber(readFilter('minCoinRet24hPct'));
  const volumeRatio20 = readNumber(readFilter('minVolumeRatio20'));
  const targetDailyVolPct = readNumber(params['volTarget.targetDailyVolPct']);
  const labels: string[] = [];

  if (btcBearMacro === true || btcBearMacro === 'true') labels.push('F1');
  if (coinRet24hPct !== undefined && coinRet24hPct > 0) labels.push(`F2 ≥${coinRet24hPct}%`);
  if (volumeRatio20 !== undefined && volumeRatio20 >= 1) labels.push(`F3 ≥${volumeRatio20}×`);

  const abGroup = typeof params.abGroup === 'string' ? params.abGroup.trim() : '';

  return {
    entryFilterLabel: labels.join('+'),
    volTargetLabel: targetDailyVolPct !== undefined && targetDailyVolPct > 0 ? `VT ${targetDailyVolPct}%` : '',
    abGroup,
    isLiveAligned: params.executionMode === 'LIVE_ALIGNED' || params.paperExecutionMode === 'LIVE_ALIGNED',
    isF1F2AbSession: labels.length > 0 || abGroup !== '',
  };
}
