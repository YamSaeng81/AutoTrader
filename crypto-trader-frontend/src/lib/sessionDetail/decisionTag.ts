import type { StrategyLogEntry } from '../types';

const rules = [
  { code: 'ENTRY_PAUSE', label: '진입 중지', tone: 'danger', pattern: /ENTRY_PAUSED|신규 진입 일시중지|달력월 손실/ },
  { code: 'FILTER_F1', label: '필터 F1', tone: 'warn', pattern: /ENTRY_FILTER_F1/ },
  { code: 'FILTER_F2', label: '필터 F2', tone: 'warn', pattern: /ENTRY_FILTER_F2/ },
  { code: 'FILTER_F3', label: '필터 F3', tone: 'warn', pattern: /ENTRY_FILTER_F3/ },
  { code: 'VOL_TARGET', label: '변동성타겟', tone: 'info', pattern: /VOL_TARGET|VT\(|scale=/ },
  { code: 'RISK_BLOCK', label: '리스크 차단', tone: 'warn', pattern: /비용 상한|POOL_LOSS|서킷|최대 포지션|잔고 부족/ },
] as const;

export function getDecisionTags({ blockedReason, reason }: Pick<StrategyLogEntry, 'blockedReason' | 'reason'>) {
  return rules
    .filter(({ pattern }) => pattern.test(blockedReason ?? '') || pattern.test(reason ?? ''))
    .map(({ code, label, tone }) => ({ code, label, tone }));
}
