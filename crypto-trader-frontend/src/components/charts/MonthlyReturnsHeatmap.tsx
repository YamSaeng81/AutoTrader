'use client';

import { cn } from '@/lib/utils';
import { formatSignedPct, pnlSign } from '@/lib/pnlColor';

interface MonthlyReturnsHeatmapProps {
    monthlyReturns: Record<string, number>;
}

const CARD = 'rounded-2xl bg-white dark:bg-[#181a21] border border-[#e5e8eb]/80 dark:border-[#282c38] shadow-[0_2px_12px_rgba(15,23,42,0.03)]';

/** 한국식: 양수 빨강(rose), 음수 파랑(blue), 표시 자리수(1) 반올림 후 0 은 중립. */
function getColor(val: number): string {
    const s = pnlSign(val, 1);
    if (s === 'pos') {
        if (val >= 10) return 'bg-[#f04452] text-white dark:bg-[#ff5c69]';
        if (val >= 5) return 'bg-rose-400 text-white dark:bg-rose-500/70';
        if (val >= 2) return 'bg-rose-200 text-rose-800 dark:bg-rose-500/30 dark:text-rose-100';
        return 'bg-rose-50 text-[#f04452] dark:bg-rose-500/15 dark:text-[#ff5c69]';
    }
    if (s === 'neg') {
        if (val <= -10) return 'bg-[#3182f6] text-white dark:bg-[#4b94ff]';
        if (val <= -5) return 'bg-blue-400 text-white dark:bg-blue-500/70';
        if (val <= -2) return 'bg-blue-200 text-blue-800 dark:bg-blue-500/30 dark:text-blue-100';
        return 'bg-[#e8f3ff] text-[#3182f6] dark:bg-[#4b94ff]/15 dark:text-[#4b94ff]';
    }
    if (s === 'zero') return 'bg-[#f2f4f6] text-[#191f28] dark:bg-[#20232d] dark:text-white';
    return 'bg-[#f2f4f6] text-[#8b95a1] dark:bg-[#20232d]';
}

export function MonthlyReturnsHeatmap({ monthlyReturns }: MonthlyReturnsHeatmapProps) {
    if (!monthlyReturns || Object.keys(monthlyReturns).length === 0) {
        return (
            <div className={cn(CARD, 'w-full h-32 p-4 flex items-center justify-center')}>
                <p className="text-[#8b95a1] text-sm">표시할 데이터가 없습니다.</p>
            </div>
        );
    }

    const entries = Object.entries(monthlyReturns).sort(([a], [b]) => a.localeCompare(b));

    return (
        <div className={cn(CARD, 'p-5')}>
            <h3 className="text-sm font-bold text-[#191f28] dark:text-[#f3f5f8] mb-4 px-1">월별 수익률 히트맵</h3>
            <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-2.5">
                {entries.map(([month, val]) => (
                    <div
                        key={month}
                        className={cn(
                            'flex flex-col items-center justify-center p-3 rounded-xl transition-transform hover:scale-[1.03]',
                            getColor(val),
                        )}
                    >
                        <span className="text-[10px] font-medium opacity-80 mb-1 tracking-wider">{month.split('-').join('.')}</span>
                        <span className="text-sm font-bold tracking-tight tabular-nums">{formatSignedPct(val, 1)}</span>
                    </div>
                ))}
            </div>
        </div>
    );
}
