'use client';

import { cn } from '@/lib/utils';
import { ReactNode } from 'react';

interface MetricsCardProps {
    title: string;
    value: string | number;
    subtitle?: string;
    icon?: ReactNode;
    trend?: 'up' | 'down' | 'neutral';
    trendValue?: string;
}

export function MetricsCard({ title, value, subtitle, icon, trend, trendValue }: MetricsCardProps) {
    const valueTone =
        trend === 'up' ? 'text-[#f04452] dark:text-[#ff5c69]' :
        trend === 'down' ? 'text-[#3182f6] dark:text-[#4b94ff]' :
        'text-[#191f28] dark:text-white';

    return (
        <div className="rounded-2xl border border-[#e5e8eb]/80 bg-white p-5 shadow-[0_2px_12px_rgba(15,23,42,0.03)] transition-colors dark:border-[#282c38] dark:bg-[#181a21] flex flex-col justify-between">
            <div className="flex justify-between items-start mb-3">
                <h3 className="text-xs font-semibold text-[#8b95a1]">{title}</h3>
                {icon && <div className="text-[#8b95a1] bg-[#f2f4f6] dark:bg-[#20232d] p-1.5 rounded-xl">{icon}</div>}
            </div>
            <div>
                <div className={cn('text-2xl font-bold tracking-tight tabular-nums', valueTone)}>{value}</div>
                {(subtitle || trendValue) && (
                    <div className="flex items-center gap-2 mt-2">
                        {trendValue && (
                            <span className={cn(
                                'text-[11px] font-semibold px-2 py-0.5 rounded-full border',
                                trend === 'up' && 'border-rose-500/25 bg-rose-500/10 text-[#f04452] dark:border-[#ff5c69]/30 dark:bg-[#ff5c69]/15 dark:text-[#ff5c69]',
                                trend === 'down' && 'border-[#3182f6]/25 bg-[#e8f3ff] text-[#3182f6] dark:border-[#4b94ff]/30 dark:bg-[#4b94ff]/15 dark:text-[#4b94ff]',
                                (!trend || trend === 'neutral') && 'border-[#e5e8eb] bg-[#f2f4f6] text-[#191f28] dark:border-[#282c38] dark:bg-[#20232d] dark:text-white',
                            )}>
                                {trend === 'up' && '↑ '}{trend === 'down' && '↓ '}{trendValue}
                            </span>
                        )}
                        {subtitle && <span className="text-xs text-[#8b95a1] font-medium">{subtitle}</span>}
                    </div>
                )}
            </div>
        </div>
    );
}
