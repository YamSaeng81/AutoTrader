export const BACKTEST_CHART_THEME = [
    '[--chart-text:var(--color-slate-700)] dark:[--chart-text:var(--color-slate-200)]',
    '[--chart-grid:var(--color-slate-500)] dark:[--chart-grid:var(--color-slate-500)]',
    '[--chart-surface:var(--color-white)] dark:[--chart-surface:var(--color-slate-900)]',
    '[--chart-in:var(--color-indigo-700)] dark:[--chart-in:var(--color-indigo-400)]',
    '[--chart-out:var(--color-emerald-700)] dark:[--chart-out:var(--color-emerald-400)]',
    '[--chart-amber:var(--color-amber-700)] dark:[--chart-amber:var(--color-amber-400)]',
    '[--chart-rose:var(--color-rose-700)] dark:[--chart-rose:var(--color-rose-400)]',
    '[--chart-violet:var(--color-violet-700)] dark:[--chart-violet:var(--color-violet-400)]',
    '[--chart-cyan:var(--color-cyan-700)] dark:[--chart-cyan:var(--color-cyan-400)]',
].join(' ');

export const backtestTooltipStyle = {
    backgroundColor: 'var(--chart-surface)',
    borderColor: 'var(--chart-grid)',
    color: 'var(--chart-text)',
    borderRadius: '0.5rem',
    fontSize: '0.75rem',
    maxWidth: 'min(65vw, 18rem)',
    whiteSpace: 'normal',
    overflowWrap: 'anywhere',
} as const;
