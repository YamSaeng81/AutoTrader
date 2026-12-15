import type { BacktestResult } from './types';

function asRecord(value: unknown): Record<string, unknown> | undefined {
  if (typeof value === 'object' && value !== null && !Array.isArray(value)) {
    return value as Record<string, unknown>;
  }
}

function readOverrides(config: unknown) {
  if (typeof config === 'string') {
    try {
      config = JSON.parse(config) as unknown;
    } catch {
      return undefined;
    }
  }
  return asRecord(asRecord(config)?._exitOverrides);
}

function readNumber(value: unknown): number | undefined {
  if (typeof value === 'string' && /^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?$/i.test(value.trim())) {
    value = Number(value);
  }
  if (typeof value === 'number' && Number.isFinite(value)) {
    return value;
  }
}

export function getBacktestExperimentBadges({ configJson, config }: Pick<BacktestResult, 'configJson' | 'config'>): string[] {
  const overrides = readOverrides(configJson) ?? readOverrides(config);
  if (!overrides) return [];

  const badges: string[] = [];
  const entryFilter = asRecord(overrides.entryFilter);
  const filters: string[] = [];
  if (entryFilter?.blockBtcBearMacro === true) filters.push('F1');
  const minReturn = readNumber(entryFilter?.minCoinRet24hPct);
  if (minReturn !== undefined && minReturn >= 0 && minReturn <= 20) {
    filters.push(`F2 ≥${minReturn}%`);
  }
  const minVolume = readNumber(entryFilter?.minVolumeRatio20);
  if (minVolume !== undefined && minVolume >= 1 && minVolume <= 10) {
    filters.push(`F3 ≥${minVolume}×`);
  }
  if (filters.length) badges.push(filters.join('+'));

  const target = readNumber(asRecord(overrides.volTarget)?.targetDailyVolPct);
  if (target !== undefined && target >= 0.5 && target <= 10) {
    badges.push(`VT ${target}%`);
  }

  const trailing = asRecord(overrides.profitTrailing);
  const activation = readNumber(trailing?.activationPct);
  const distance = readNumber(trailing?.distancePct);
  const buffer = readNumber(trailing?.breakevenBufferPct);
  if (activation !== undefined && activation >= 1 && activation <= 20
    && distance !== undefined && distance >= 1 && distance <= 5
    && buffer !== undefined && buffer >= 0.3 && buffer <= 5
    && activation - (distance + buffer) >= -Number.EPSILON * activation) {
    badges.push(`트레일링 ${activation}% / ${distance}% / ${buffer}%`);
  }

  const hours = readNumber(overrides.maxHoldHours);
  if (hours !== undefined && Number.isSafeInteger(hours) && hours >= 0) {
    badges.push(hours === 0 ? '무제한(0h)' : `최대 ${hours}h`);
  }

  const stopLoss = readNumber(overrides.stopLossPct);
  if (stopLoss !== undefined && stopLoss > 0) badges.push(`손절 ${stopLoss}%`);

  return badges;
}
