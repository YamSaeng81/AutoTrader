interface BlockedStrategy {
    name: string;
    blockReasons: string[];
}

export function BlockedStrategyList({ strategies }: { strategies: BlockedStrategy[] }) {
    if (strategies.length === 0) return null;

    return (
        <details className="mt-2 rounded-lg border border-slate-300 bg-slate-50 p-2 text-sm text-slate-900 dark:border-slate-600 dark:bg-slate-800 dark:text-slate-100">
            <summary className="cursor-pointer font-semibold">
                선택할 수 없는 전략 ({strategies.length}개)
            </summary>
            <ul className="mt-2 max-h-40 space-y-2 overflow-y-auto">
                {strategies.map(({ name, blockReasons }) => (
                    <li key={name}>
                        <span className="font-medium break-all">{name}</span>
                        <p className="text-xs text-slate-700 dark:text-slate-200">{blockReasons.join(' · ')}</p>
                    </li>
                ))}
            </ul>
        </details>
    );
}
