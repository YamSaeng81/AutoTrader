import type { BacktestResult } from './types';

export type BacktestExperimentFilter = 'ALL' | 'ENTRY_FILTER' | 'VOL_TARGET' | 'OTHER_OVERRIDE' | 'DEFAULT_V6';

type ExperimentConfig = Pick<BacktestResult, 'configJson' | 'config'>;
type ExperimentBadge = {
  category: Exclude<BacktestExperimentFilter, 'ALL' | 'DEFAULT_V6'>;
  label: string;
};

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

function readExperimentBadges({ configJson, config }: ExperimentConfig): ExperimentBadge[] {
  const overrides = readOverrides(configJson) ?? readOverrides(config);
  if (!overrides) return [];

  const badges: ExperimentBadge[] = [];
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
  if (filters.length) badges.push({ category: 'ENTRY_FILTER', label: filters.join('+') });

  const target = readNumber(asRecord(overrides.volTarget)?.targetDailyVolPct);
  if (target !== undefined && target >= 0.5 && target <= 10) {
    badges.push({ category: 'VOL_TARGET', label: `VT ${target}%` });
  }

  const trailing = asRecord(overrides.profitTrailing);
  const activation = readNumber(trailing?.activationPct);
  const distance = readNumber(trailing?.distancePct);
  const buffer = readNumber(trailing?.breakevenBufferPct);
  if (activation !== undefined && activation >= 1 && activation <= 20
    && distance !== undefined && distance >= 1 && distance <= 5
    && buffer !== undefined && buffer >= 0.3 && buffer <= 5
    && activation - (distance + buffer) >= -Number.EPSILON * activation) {
    badges.push({ category: 'OTHER_OVERRIDE', label: `트레일링 ${activation}% / ${distance}% / ${buffer}%` });
  }

  const hours = readNumber(overrides.maxHoldHours);
  if (hours !== undefined && Number.isSafeInteger(hours) && hours >= 0) {
    badges.push({ category: 'OTHER_OVERRIDE', label: hours === 0 ? '무제한(0h)' : `최대 ${hours}h` });
  }

  const stopLoss = readNumber(overrides.stopLossPct);
  if (stopLoss !== undefined && stopLoss > 0) {
    badges.push({ category: 'OTHER_OVERRIDE', label: `손절 ${stopLoss}%` });
  }

  return badges;
}

export function getBacktestExperimentBadges(result: ExperimentConfig): string[] {
  return readExperimentBadges(result).map(badge => badge.label);
}

export function matchesBacktestExperimentFilter(result: ExperimentConfig, filter: BacktestExperimentFilter): boolean {
  if (filter === 'ALL') return true;

  const badges = readExperimentBadges(result);
  return filter === 'DEFAULT_V6'
    ? badges.length === 0
    : badges.some(badge => badge.category === filter);
}
