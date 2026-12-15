// PoolLossGuard.riskConfigProblem (LIVE_ENTRY_PREREG.md §6, registered stages 1 and 2).
export const REGISTERED_RISK_LIMITS = {
  maxDailyLossPct: 3.0,
  maxPortfolioDrawdownPct: 15.0,
} as const;

type RegisteredRiskField = keyof typeof REGISTERED_RISK_LIMITS;

export function getRegisteredRiskMismatches(config: Partial<Record<RegisteredRiskField, number | null>>) {
  const fields = Object.keys(REGISTERED_RISK_LIMITS) as RegisteredRiskField[];
  return fields.filter(field => config[field] !== REGISTERED_RISK_LIMITS[field]);
}

export function getRiskConfigLoadState({ config, isLoading, isError }: {
  config: object | null | undefined;
  isLoading: boolean;
  isError: boolean;
}) {
  if (isError) return 'error';
  if (isLoading) return 'loading';
  return config ? 'ready' : 'error';
}
