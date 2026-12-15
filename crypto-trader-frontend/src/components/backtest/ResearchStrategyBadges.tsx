import { getResearchStrategyBadges } from '@/lib/strategyAvailability';
import type { StrategyInfo } from '@/lib/types';

export function ResearchStrategyBadges({ strategy }: { strategy?: StrategyInfo }) {
    const { codeLabel, dbLabel, notice } = getResearchStrategyBadges(strategy);
    return (
        <div className="space-y-1 text-xs">
            <div className="flex flex-wrap gap-1.5 font-semibold">
                <span className="rounded bg-slate-200 px-2 py-0.5 text-slate-950 dark:bg-slate-700 dark:text-slate-50">
                    {codeLabel}
                </span>
                <span className="rounded bg-slate-200 px-2 py-0.5 text-slate-950 dark:bg-slate-700 dark:text-slate-50">
                    {dbLabel}
                </span>
            </div>
            {notice && <p className="text-amber-900 dark:text-amber-200">{notice}</p>}
        </div>
    );
}
