import type { ReactNode } from 'react';

export const trailingExitLabel = '트레일링 익절';

export function isTrailingExit(reason: unknown): boolean {
    return typeof reason === 'string' && reason.includes('TRAILING_STOP');
}

export function ExitReason({ reason, fallback }: { reason: unknown; fallback?: ReactNode }) {
    if (typeof reason === 'string' && isTrailingExit(reason)) {
        return (
            <span
                className="inline-flex whitespace-nowrap rounded-full bg-emerald-100 px-2 py-0.5 text-xs font-semibold text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300"
                title={reason}
            >
                {trailingExitLabel}
            </span>
        );
    }

    return <>{fallback ?? (typeof reason === 'string' ? reason : '—')}</>;
}
