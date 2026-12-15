import { getBacktestExperimentBadges } from '@/lib/backtestExperimentBadges';
import type { BacktestResult } from '@/lib/types';

export function BacktestExperimentBadges({ result }: { result: Pick<BacktestResult, 'configJson' | 'config'> }) {
  const badges = getBacktestExperimentBadges(result);
  if (!badges.length) return null;

  return (
    <ul aria-label="실험 조건" className="mt-1.5 flex flex-wrap gap-1">
      {badges.map(label => (
        <li
          key={label}
          title={label.startsWith('트레일링 ') ? '트레일링 활성 수익률 / 추적 간격 / 본전 버퍼' : undefined}
          className="whitespace-nowrap rounded-md bg-indigo-50 px-2 py-0.5 text-xs font-medium text-indigo-800 dark:bg-indigo-950 dark:text-indigo-200"
        >
          {label}
        </li>
      ))}
    </ul>
  );
}
