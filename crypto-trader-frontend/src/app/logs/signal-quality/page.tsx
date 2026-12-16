'use client';

import { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { logApi, logsApi, csvExportApi } from '@/lib/api';
import type { SignalStatsByStrategy, SignalStatsByRegime, BlockedVsExecutedStats, BlockedReasonStat, FilterVerdict, SignalStatsByHour } from '@/lib/types';
import { Loader2, TrendingUp, Target, Activity, BarChart2, RefreshCw, Download } from 'lucide-react';
import { cn } from '@/lib/utils';
import { evaluatedMetric, formatSignalMetric, observationState, requireObservationData } from '@/lib/observationState';
import { ObservationQueryError } from '@/components/ObservationQueryError';

const DAYS_OPTIONS = [
    { value: 7,  label: '7일' },
    { value: 14, label: '14일' },
    { value: 30, label: '30일' },
    { value: 90, label: '90일' },
];

const SESSION_FILTERS = [
    { value: 'ALL',   label: '전체' },
    { value: 'LIVE',  label: '실전' },
    { value: 'PAPER', label: '모의' },
];

const REGIME_COLOR: Record<string, string> = {
    TREND:      'bg-emerald-100 text-emerald-900 dark:bg-emerald-500/20 dark:text-emerald-300',
    RANGE:      'bg-blue-100 text-blue-900 dark:bg-blue-500/20 dark:text-blue-300',
    VOLATILITY: 'bg-orange-100 text-orange-900 dark:bg-orange-500/20 dark:text-orange-300',
    UNKNOWN:    'bg-slate-100 text-slate-700 dark:bg-slate-700 dark:text-slate-300',
};

function pct(value: number | null, evaluated: number) {
    return formatSignalMetric(evaluatedMetric(value, evaluated), 'rate');
}

function ret(value: number | null, evaluated: number) {
    return formatSignalMetric(evaluatedMetric(value, evaluated), 'return');
}

function retClass(value: number | null) {
    if (value === null || value === 0) return 'text-slate-700 dark:text-slate-300';
    return value > 0 ? 'text-emerald-800 dark:text-emerald-300' : 'text-rose-800 dark:text-rose-300';
}

function rateClass(value: number | null) {
    if (value === null) return 'text-slate-700 dark:text-slate-300';
    return value >= 0.5 ? 'text-emerald-800 dark:text-emerald-300' : 'text-rose-800 dark:text-rose-300';
}

const MIN_RELIABLE_SAMPLE = 15;

// ── 차단 신호 판정 배지 ───────────────────────────────────────────────────────

const VERDICT_META: Record<FilterVerdict, { label: string; className: string }> = {
    FILTER_HURTING:  { label: '⚠ 기회 손실',  className: 'bg-amber-100 text-amber-900 dark:bg-amber-500/20 dark:text-amber-300' },
    FILTER_HELPING:  { label: '✅ 필터 효과',  className: 'bg-emerald-100 text-emerald-900 dark:bg-emerald-500/20 dark:text-emerald-300' },
    NEUTRAL:         { label: '— 중립',        className: 'bg-slate-100 text-slate-700 dark:bg-slate-700 dark:text-slate-300' },
    INSUFFICIENT:    { label: '샘플 부족',      className: 'bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300' },
};

function VerdictBadge({ verdict }: { verdict: FilterVerdict }) {
    const meta = VERDICT_META[verdict] ?? VERDICT_META.NEUTRAL;
    return (
        <span className={cn('inline-flex items-center px-2 py-0.5 rounded text-[10px] font-semibold', meta.className)}>
            {meta.label}
        </span>
    );
}

// ── 차단 vs 실행 비교 섹션 ────────────────────────────────────────────────────

function CompareBar({ executedRate, blockedRate }: { executedRate: number | null; blockedRate: number | null }) {
    return (
        <div className="space-y-2">
            <div className="grid grid-cols-[2rem_minmax(0,1fr)] items-center gap-2 text-xs">
                <span>실행</span>
                <WinRateBar rate={executedRate} />
                <span>차단</span>
                <WinRateBar rate={blockedRate} />
            </div>
        </div>
    );
}

function BlockedVsExecutedSection({ data }: { data: BlockedVsExecutedStats }) {
    const { executed, blocked, byBlockReason } = data;

    const hasData = blocked.totalSignals > 0;
    const blockedRate = evaluatedMetric(blocked.winRate4h, blocked.evaluated4h);
    const executedRate = evaluatedMetric(executed.winRate4h, executed.evaluated4h);
    const blockedHigher = blockedRate !== null && executedRate !== null && blockedRate > executedRate + 0.05;

    return (
        <div className="bg-white dark:bg-slate-900 rounded-2xl border border-slate-200 dark:border-slate-700 min-w-0 shadow-sm overflow-hidden">
            {/* 헤더 */}
            <div className="px-4 py-4 border-b border-slate-100 dark:border-slate-800 flex flex-wrap items-center justify-between gap-2 sm:px-6">
                <div>
                    <h2 className="text-sm font-semibold text-slate-700 dark:text-slate-200">차단 신호 사후 성과</h2>
                    <p className="text-[11px] text-slate-700 dark:text-slate-300 mt-0.5">리스크 필터가 막은 신호가 실제로 맞았는지 추적</p>
                </div>
                {blockedRate !== null && executedRate !== null && blocked.evaluated4h >= 5 && (
                    <span className={cn(
                        'text-xs font-semibold px-2.5 py-1 rounded-full',
                        blockedHigher
                            ? 'bg-amber-100 text-amber-900 dark:bg-amber-500/20 dark:text-amber-300'
                            : 'bg-emerald-100 text-emerald-900 dark:bg-emerald-500/20 dark:text-emerald-300'
                    )}>
                        {blockedHigher ? '⚠ 필터 조정 검토' : '✅ 필터 정상'}
                    </span>
                )}
            </div>

            {!hasData ? (
                <div className="px-6 py-8 text-center text-slate-700 dark:text-slate-300 text-xs">차단된 신호 데이터 없음</div>
            ) : (
                <div className="divide-y divide-slate-100 dark:divide-slate-800">
                    {/* 실행 vs 차단 4h 적중률 비교 */}
                    <div className="px-6 py-5 grid grid-cols-1 md:grid-cols-2 gap-6">
                        {/* 4h 비교 */}
                        <div>
                            <p className="text-xs font-medium text-slate-700 dark:text-slate-300 mb-3">4h 방향 적중률 비교</p>
                            <CompareBar executedRate={executedRate} blockedRate={blockedRate} />
                            <div className="mt-2 grid grid-cols-2 gap-2 text-[11px] text-slate-700 dark:text-slate-300">
                                <span>실행 {executed.evaluated4h}건 평가 · avg <span className={retClass(evaluatedMetric(executed.avgReturn4h, executed.evaluated4h))}>{ret(executed.avgReturn4h, executed.evaluated4h)}</span></span>
                                <span>차단 {blocked.evaluated4h}건 평가 · avg <span className={retClass(evaluatedMetric(blocked.avgReturn4h, blocked.evaluated4h))}>{ret(blocked.avgReturn4h, blocked.evaluated4h)}</span></span>
                            </div>
                        </div>
                        {/* 24h 비교 */}
                        <div>
                            <p className="text-xs font-medium text-slate-700 dark:text-slate-300 mb-3">24h 방향 적중률 비교</p>
                            <CompareBar executedRate={evaluatedMetric(executed.winRate24h, executed.evaluated24h)} blockedRate={evaluatedMetric(blocked.winRate24h, blocked.evaluated24h)} />
                            <div className="mt-2 grid grid-cols-2 gap-2 text-[11px] text-slate-700 dark:text-slate-300">
                                <span>실행 {executed.evaluated24h}건 평가 · avg <span className={retClass(evaluatedMetric(executed.avgReturn24h, executed.evaluated24h))}>{ret(executed.avgReturn24h, executed.evaluated24h)}</span></span>
                                <span>차단 {blocked.evaluated24h}건 평가 · avg <span className={retClass(evaluatedMetric(blocked.avgReturn24h, blocked.evaluated24h))}>{ret(blocked.avgReturn24h, blocked.evaluated24h)}</span></span>
                            </div>
                        </div>
                    </div>

                    {/* 차단 사유별 상세 */}
                    {byBlockReason.length > 0 && (
                        <div role="region" aria-label="차단 사유별 성과 표" tabIndex={0} className="overflow-x-auto focus-visible:outline-2 focus-visible:-outline-offset-2">
                            <table className="w-full min-w-[44rem] text-xs">
                                <thead className="text-slate-700 dark:text-slate-300 border-b border-slate-100 dark:border-slate-800 uppercase tracking-wide">
                                    <tr>
                                        <th className="px-5 py-3 text-left">차단 사유</th>
                                        <th className="px-3 py-3 text-right">총 차단</th>
                                        <th className="px-3 py-3 text-right">4h 평가</th>
                                        <th className="px-3 py-3 text-right">4h 적중률</th>
                                        <th className="px-3 py-3 text-right">4h 평균</th>
                                        <th className="px-3 py-3 text-right">24h 적중률</th>
                                        <th className="px-3 py-3 text-right">24h 평균</th>
                                        <th className="px-3 py-3 text-right">판정</th>
                                    </tr>
                                </thead>
                                <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                                    {byBlockReason.map((row: BlockedReasonStat) => (
                                        <tr key={row.reason}
                                            className="hover:bg-slate-50/50 dark:hover:bg-slate-800/30 transition-colors">
                                            <td className="px-5 py-3 font-medium text-slate-700 dark:text-slate-200 max-w-[200px] [overflow-wrap:anywhere]"
                                                title={row.reason}>
                                                {row.reason}
                                            </td>
                                            <td className="px-3 py-3 text-right tabular-nums text-slate-700 dark:text-slate-300">{row.totalBlocked}</td>
                                            <td className="px-3 py-3 text-right tabular-nums text-slate-700 dark:text-slate-300">
                                                {row.evaluated4h}
                                                {row.evaluated4h < 5 && row.evaluated4h > 0 && (
                                                    <span className="ml-1 text-[9px] text-amber-700 dark:text-amber-300">n={row.evaluated4h}</span>
                                                )}
                                            </td>
                                            <td className={cn('px-3 py-3 text-right font-semibold tabular-nums',
                                                rateClass(evaluatedMetric(row.winRate4h, row.evaluated4h)))}>
                                                {pct(row.winRate4h, row.evaluated4h)}
                                            </td>
                                            <td className={cn('px-3 py-3 text-right tabular-nums', retClass(evaluatedMetric(row.avgReturn4h, row.evaluated4h)))}>
                                                {ret(row.avgReturn4h, row.evaluated4h)}
                                            </td>
                                            <td className={cn('px-3 py-3 text-right font-semibold tabular-nums',
                                                rateClass(evaluatedMetric(row.winRate24h, row.evaluated24h)))}>
                                                {pct(row.winRate24h, row.evaluated24h)}
                                            </td>
                                            <td className={cn('px-3 py-3 text-right tabular-nums', retClass(evaluatedMetric(row.avgReturn24h, row.evaluated24h)))}>
                                                {ret(row.avgReturn24h, row.evaluated24h)}
                                            </td>
                                            <td className="px-3 py-3 text-right">
                                                <VerdictBadge verdict={row.verdict} />
                                            </td>
                                        </tr>
                                    ))}
                                </tbody>
                            </table>
                        </div>
                    )}
                </div>
            )}
        </div>
    );
}

// ── 전략 가중치 패널 ──────────────────────────────────────────────────────────

const REGIME_LABEL: Record<string, string> = {
    TREND: '📈 추세 (TREND)',
    RANGE: '↔️ 횡보 (RANGE)',
    VOLATILITY: '⚡ 변동성 (VOLATILITY)',
};

function StrategyWeightsPanel() {
    const queryClient = useQueryClient();
    const weightsQuery = useQuery({
        queryKey: ['strategy-weights', 'checked'],
        queryFn: async () => requireObservationData(await logsApi.strategyWeights()),
        staleTime: 60_000,
    });

    const { mutate: optimize, isPending, isError: optimizeFailed } = useMutation({
        mutationFn: async () => {
            if (!(await logsApi.optimizeWeights()).success) throw new Error('전략 가중치 최적화 실패');
        },
        onSuccess: () => queryClient.invalidateQueries({ queryKey: ['strategy-weights'] }),
    });

    const weights = weightsQuery.data as Record<string, {
        hasOverride: boolean;
        strategies: { name: string; weight: number; defaultWeight: number; overridden: boolean }[];
    }> | undefined;

    return (
        <div className="bg-white dark:bg-slate-900 rounded-2xl border border-slate-200 dark:border-slate-700 min-w-0 shadow-sm overflow-hidden">
            <div className="px-4 py-4 border-b border-slate-100 dark:border-slate-800 flex flex-wrap items-center justify-between gap-2 sm:px-6">
                <div>
                    <h2 className="text-sm font-semibold text-slate-700 dark:text-slate-200">전략 가중치 (자동 조정)</h2>
                    <p className="text-[11px] text-slate-700 dark:text-slate-300 mt-0.5">30일 신호 품질 기반 · 매일 06:00 자동 갱신 · 기본값 30% 혼합</p>
                </div>
                <button
                    onClick={() => optimize()}
                    disabled={isPending}
                    className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg bg-indigo-50 text-indigo-700 hover:bg-indigo-100 dark:bg-indigo-500/10 dark:text-indigo-300 dark:hover:bg-indigo-500/20 transition-colors disabled:opacity-50"
                >
                    <RefreshCw className={cn('w-3.5 h-3.5', isPending && 'animate-spin')} />
                    즉시 최적화
                </button>
            </div>

            {optimizeFailed && <p role="alert" className="px-4 py-2 text-sm text-rose-800 dark:text-rose-200">전략 가중치 최적화에 실패했습니다.</p>}
            {weightsQuery.isError ? (
                <ObservationQueryError message="전략 가중치를 불러오지 못했습니다." retry={() => void weightsQuery.refetch()} fetching={weightsQuery.isFetching} />
            ) : weightsQuery.isPending ? (
                <div className="flex items-center justify-center h-24">
                    <Loader2 className="w-5 h-5 animate-spin text-indigo-700 dark:text-indigo-300" />
                </div>
            ) : !weights || Object.keys(weights).length === 0 ? (
                <div className="px-6 py-6 text-center text-slate-700 dark:text-slate-300 text-xs">가중치 데이터 없음</div>
            ) : (
                <div className="grid grid-cols-1 md:grid-cols-3 divide-y md:divide-y-0 md:divide-x divide-slate-100 dark:divide-slate-800">
                    {Object.entries(weights).map(([regime, data]) => (
                        <div key={regime} className="px-5 py-4">
                            <div className="flex items-center justify-between gap-2 mb-3">
                                <span className="text-xs font-semibold text-slate-700 dark:text-slate-300">
                                    {REGIME_LABEL[regime] ?? regime}
                                </span>
                                {data.hasOverride ? (
                                    <span className="text-[9px] px-1.5 py-0.5 rounded bg-indigo-100 text-indigo-900 dark:bg-indigo-500/20 dark:text-indigo-300 font-semibold">
                                        최적화됨
                                    </span>
                                ) : (
                                    <span className="text-[9px] px-1.5 py-0.5 rounded bg-slate-100 text-slate-700 dark:text-slate-300 dark:bg-slate-800 font-semibold">
                                        기본값
                                    </span>
                                )}
                            </div>
                            <div className="space-y-2.5">
                                {data.strategies.map(s => {
                                    const pctVal = Math.round(s.weight * 100);
                                    const defPct = Math.round(s.defaultWeight * 100);
                                    const diff   = pctVal - defPct;
                                    return (
                                        <div key={s.name}>
                                            <div className="flex items-center justify-between text-[11px] mb-1">
                                                <span className="font-medium text-slate-700 dark:text-slate-300">{s.name}</span>
                                                <div className="flex items-center gap-1.5">
                                                    {data.hasOverride && diff !== 0 && (
                                                        <span className={cn('text-[9px] font-semibold',
                                                            diff > 0 ? 'text-emerald-800 dark:text-emerald-300' : 'text-rose-800 dark:text-rose-300')}>
                                                            {diff > 0 ? '+' : ''}{diff}%p
                                                        </span>
                                                    )}
                                                    <span className="font-bold text-slate-700 dark:text-slate-200 tabular-nums">
                                                        {pctVal}%
                                                    </span>
                                                </div>
                                            </div>
                                            <div className="h-1.5 bg-slate-100 dark:bg-slate-800 rounded-full overflow-hidden">
                                                <div
                                                    className="h-full bg-indigo-400 dark:bg-indigo-500 rounded-full transition-all duration-500"
                                                    style={{ width: `${pctVal}%` }}
                                                />
                                            </div>
                                            {data.hasOverride && (
                                                <div className="text-[9px] text-slate-700 dark:text-slate-300 mt-0.5">
                                                    기본 {defPct}%
                                                </div>
                                            )}
                                        </div>
                                    );
                                })}
                            </div>
                        </div>
                    ))}
                </div>
            )}
        </div>
    );
}

// ── 시간대별 히트맵 ───────────────────────────────────────────────────────────

const HEAT_LEVELS = [
    { min: 0.65, label: '65% 이상', color: 'bg-emerald-800 text-white dark:bg-emerald-200 dark:text-emerald-950' },
    { min: 0.55, label: '55~65% 미만', color: 'bg-emerald-200 text-emerald-950 dark:bg-emerald-800 dark:text-emerald-50' },
    { min: 0.45, label: '45~55% 미만', color: 'bg-slate-200 text-slate-950 dark:bg-slate-600 dark:text-white' },
    { min: 0.35, label: '35~45% 미만', color: 'bg-rose-200 text-rose-950 dark:bg-rose-800 dark:text-rose-50' },
    { min: 0, label: '35% 미만', color: 'bg-rose-800 text-white dark:bg-rose-200 dark:text-rose-950' },
];
const HEAT_UNAVAILABLE = { label: '미확정 또는 3건 미만', color: 'bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-200' };

function HourlyHeatmap({ data }: { data: SignalStatsByHour[] }) {
    const [selectedHour, setSelectedHour] = useState<number | null>(null);
    const [previewHour, setPreviewHour] = useState<number | null>(null);
    const selected = data.find(row => row.hour === (previewHour ?? selectedHour));
    const ranked = data.flatMap(row => {
        const rate = evaluatedMetric(row.winRate4h, row.evaluated4h);
        return rate !== null && row.evaluated4h >= 5 ? [{ row, rate }] : [];
    }).sort((a, b) => b.rate - a.rate);

    return (
        <section aria-labelledby="hourly-heatmap" className="min-w-0 rounded-2xl border border-slate-200 bg-white shadow-sm dark:border-slate-700 dark:bg-slate-900">
            <header className="border-b border-slate-100 px-4 py-4 dark:border-slate-800 sm:px-6">
                <h2 id="hourly-heatmap" className="text-sm font-semibold text-slate-700 dark:text-slate-200">시간대별 신호 품질 (KST)</h2>
                <p className="mt-0.5 text-xs text-slate-700 dark:text-slate-300">4h 적중률 · 시간대를 선택하면 평가 건수와 평균 수익을 확인할 수 있습니다.</p>
            </header>
            <div className="p-3 sm:p-5">
                <div className="grid grid-cols-6 gap-1 md:grid-cols-12">
                    {data.map(row => {
                        const rate = evaluatedMetric(row.winRate4h, row.evaluated4h);
                        const level = rate !== null && row.evaluated4h >= 3
                            ? HEAT_LEVELS.find(level => rate >= level.min) ?? HEAT_UNAVAILABLE
                            : HEAT_UNAVAILABLE;
                        const visibleRate = row.evaluated4h >= 3 ? rate : null;
                        return (
                            <button
                                key={row.hour}
                                type="button"
                                aria-label={`${row.hour}시, 4h 적중률 ${visibleRate === null ? '미표시' : formatSignalMetric(visibleRate, 'rounded-rate')}, 신호 ${row.totalSignals}건`}
                                aria-pressed={selectedHour === row.hour}
                                aria-controls="hourly-heatmap-details"
                                onMouseEnter={() => setPreviewHour(row.hour)}
                                onMouseLeave={() => setPreviewHour(null)}
                                onFocus={() => setPreviewHour(row.hour)}
                                onBlur={() => setPreviewHour(null)}
                                onClick={() => setSelectedHour(row.hour === selectedHour ? null : row.hour)}
                                className={cn('min-w-0 rounded-md p-1 text-center text-xs tabular-nums focus-visible:outline-2 focus-visible:outline-offset-2 aria-pressed:ring-2 aria-pressed:ring-indigo-700 dark:aria-pressed:ring-indigo-300', level.color)}
                            >
                                <span className="block font-semibold">{row.hour}시</span>
                                <span className="block">{formatSignalMetric(visibleRate, 'rounded-rate')}</span>
                            </button>
                        );
                    })}
                </div>

                <div id="hourly-heatmap-details" role="status" className="mt-2 min-h-5">
                    {selected && (
                        <p className="rounded-md bg-slate-100 p-2 text-xs text-slate-800 dark:bg-slate-800 dark:text-slate-100">
                            {selected.hour}시 · 신호 {selected.totalSignals}건 · 4h 평가 {selected.evaluated4h}건 · 적중률 {pct(selected.winRate4h, selected.evaluated4h)} · 평균 수익 {ret(selected.avgReturn4h, selected.evaluated4h)}
                        </p>
                    )}
                </div>
                <ul aria-label="4h 적중률 범례" className="mt-2 flex flex-wrap gap-2 text-xs text-slate-700 dark:text-slate-200">
                    {[...HEAT_LEVELS, HEAT_UNAVAILABLE].map(({ color, label }) => (
                        <li key={label} className="flex items-center gap-1">
                            <span aria-hidden className={cn('h-3 w-3 rounded-sm border border-slate-500', color)} />
                            {label}
                        </li>
                    ))}
                </ul>

                {ranked.length > 0 && (
                    <div className="mt-4 grid grid-cols-1 gap-3 text-xs sm:grid-cols-2">
                        {[
                            { label: '적중률 상위 시간대', entries: ranked.slice(0, 3) },
                            { label: '적중률 하위 시간대', entries: ranked.slice(-3).reverse() },
                        ].map(({ label, entries }) => (
                            <div key={label}>
                                <p className="mb-1.5 font-semibold text-slate-700 dark:text-slate-200">{label}</p>
                                {entries.map(({ row, rate }) => (
                                    <div key={row.hour} className="flex flex-wrap justify-between gap-x-2 py-0.5 text-slate-700 dark:text-slate-300">
                                        <span>{row.hour}시 (평가 {row.evaluated4h}건)</span>
                                        <span className={rateClass(rate)}>{formatSignalMetric(rate, 'rounded-rate')} · 평균 {ret(row.avgReturn4h, row.evaluated4h)}</span>
                                    </div>
                                ))}
                            </div>
                        ))}
                    </div>
                )}
            </div>
        </section>
    );
}

function WinRateBar({ rate }: { rate: number | null }) {
    if (rate === null) return <span className="text-xs text-slate-700 dark:text-slate-300">—</span>;
    const width = Math.max(0, Math.min(100, rate * 100));
    return (
        <div className="flex items-center gap-2">
            <div aria-hidden className="h-1.5 flex-1 overflow-hidden rounded-full bg-slate-200 dark:bg-slate-700">
                <div
                    className={cn('h-full rounded-full', rate >= 0.5 ? 'bg-emerald-800 dark:bg-emerald-300' : 'bg-rose-800 dark:bg-rose-300')}
                    style={{ width: `${width}%` }}
                />
            </div>
            <span className={cn('shrink-0 text-right text-xs font-semibold tabular-nums', rateClass(rate))}>
                {formatSignalMetric(rate, 'rounded-rate')}
            </span>
        </div>
    );
}

function EvalProgress({ evaluated, total }: { evaluated: number; total: number }) {
    if (total === 0) return null;
    const ratio = Math.round((evaluated / total) * 100);
    return (
        <span className="text-[10px] text-slate-700 dark:text-slate-300 tabular-nums">
            {ratio}% 평가완료
        </span>
    );
}

function LowSampleBadge({ n }: { n: number }) {
    if (n <= 0 || n >= MIN_RELIABLE_SAMPLE) return null;
    return (
        <span className="ml-1 inline-flex items-center px-1.5 py-0.5 rounded text-[9px] font-semibold bg-amber-100 text-amber-900 dark:bg-amber-500/20 dark:text-amber-300">
            n={n}
        </span>
    );
}

function SummaryCard({ label, value, sub, icon: Icon, accent }: {
    label: string; value: string; sub?: string;
    icon: React.ComponentType<{ className?: string }>; accent: string;
}) {
    return (
        <div className="bg-white dark:bg-slate-900 rounded-2xl border border-slate-200 dark:border-slate-700 min-w-0 p-3 shadow-sm sm:p-5">
            <div className="flex items-center justify-between gap-2 mb-3">
                <span className="text-xs text-slate-700 dark:text-slate-300 font-medium">{label}</span>
                <div className={cn('p-2 rounded-lg', accent)}>
                    <Icon className="w-4 h-4" />
                </div>
            </div>
            <p className="text-2xl font-bold text-slate-800 dark:text-slate-100">{value}</p>
            {sub && <p className="text-xs text-slate-700 dark:text-slate-300 mt-1">{sub}</p>}
        </div>
    );
}

export default function SignalQualityPage() {
    const [days, setDays] = useState(30);
    const [sessionType, setSessionType] = useState('ALL');

    const statsQuery = useQuery({
        queryKey: ['signal-stats', days, sessionType],
        queryFn: async () => {
            const result = requireObservationData(await logApi.signalStats(days, sessionType));
            if (!result.overall || !Number.isSafeInteger(result.overall.totalSignals) || result.overall.totalSignals < 0) {
                throw new Error('신호 집계를 확인할 수 없습니다.');
            }
            return result;
        },
    });

    const stats = statsQuery.data;
    const overall = stats?.overall;
    const byStrategy: SignalStatsByStrategy[] = stats?.byStrategy ?? [];
    const byRegime: SignalStatsByRegime[] = stats?.byRegime ?? [];
    const blockedVsExecuted: BlockedVsExecutedStats | undefined = stats?.blockedVsExecuted;
    const byHour: SignalStatsByHour[] = stats?.byHour ?? [];
    const state = observationState({
        isError: statsQuery.isError,
        isPending: statsQuery.isPending,
        total: overall?.totalSignals ?? 0,
        visible: overall?.totalSignals ?? 0,
    });
    const rate4h = overall ? evaluatedMetric(overall.winRate4h, overall.evaluated4h) : null;
    const rate24h = overall ? evaluatedMetric(overall.winRate24h, overall.evaluated24h) : null;

    const [csvLoading, setCsvLoading] = useState(false);
    const [csvError, setCsvError] = useState('');
    async function handleCsvDownload() {
        setCsvLoading(true);
        setCsvError('');
        try { await csvExportApi.signalQuality(days, sessionType); }
        catch { setCsvError('CSV 다운로드 중 오류가 발생했습니다.'); }
        finally { setCsvLoading(false); }
    }

    return (
        <div className="min-w-0 space-y-6 [overflow-wrap:anywhere] animate-in fade-in duration-500">
            {/* 헤더 */}
            <div className="flex items-center justify-between flex-wrap gap-3">
                <div>
                    <h1 className="text-2xl font-bold text-slate-800 dark:text-slate-100 tracking-tight">신호 품질 분석</h1>
                    <p className="text-sm text-slate-700 dark:text-slate-300 mt-1">
                        BUY/SELL 신호 발생 후 4h·24h 실제 수익률 기반 적중률 집계
                    </p>
                </div>
                <div className="flex items-center gap-2 flex-wrap">
                    <a href="/admin/health-check#data-quality-observation" className="rounded-lg bg-slate-100 px-3 py-2 text-sm font-medium text-slate-800 underline underline-offset-2 dark:bg-slate-800 dark:text-slate-200">데이터 품질·404 격리</a>
                    {/* 세션 필터 */}
                    <div role="group" aria-label="세션 유형" className="flex flex-wrap items-center gap-1 bg-slate-100 dark:bg-slate-800 p-1 rounded-lg">
                        {SESSION_FILTERS.map(f => (
                            <button
                                key={f.value}
                                onClick={() => setSessionType(f.value)}
                                aria-pressed={sessionType === f.value}
                                className={cn(
                                    'px-3 py-1.5 rounded-md text-xs font-medium transition-colors',
                                    sessionType === f.value
                                        ? 'bg-white dark:bg-slate-700 text-slate-800 dark:text-slate-100 shadow-sm'
                                        : 'text-slate-700 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white'
                                )}
                            >
                                {f.label}
                            </button>
                        ))}
                    </div>
                    {/* 기간 필터 */}
                    <div role="group" aria-label="조회 기간" className="flex flex-wrap items-center gap-1 bg-slate-100 dark:bg-slate-800 p-1 rounded-lg">
                        {DAYS_OPTIONS.map(d => (
                            <button
                                key={d.value}
                                onClick={() => setDays(d.value)}
                                aria-pressed={days === d.value}
                                className={cn(
                                    'px-3 py-1.5 rounded-md text-xs font-medium transition-colors',
                                    days === d.value
                                        ? 'bg-white dark:bg-slate-700 text-slate-800 dark:text-slate-100 shadow-sm'
                                        : 'text-slate-700 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white'
                                )}
                            >
                                {d.label}
                            </button>
                        ))}
                    </div>
                    {/* CSV 다운로드 */}
                    <button
                        onClick={handleCsvDownload}
                        disabled={csvLoading}
                        className="flex items-center gap-1.5 px-3 py-2 bg-emerald-800 hover:bg-emerald-900 disabled:opacity-50 text-white text-xs font-semibold rounded-lg transition-colors"
                        title="신호 품질 원본 데이터 CSV 다운로드"
                    >
                        <Download className="w-3.5 h-3.5" />
                        {csvLoading ? '다운로드 중...' : 'CSV'}
                    </button>
                </div>
            </div>

            {csvError && <p role="alert" className="text-sm text-rose-800 dark:text-rose-200">{csvError}</p>}
            {state === 'error' ? (
                <ObservationQueryError message="신호 품질 데이터를 불러오지 못했습니다." retry={() => void statsQuery.refetch()} fetching={statsQuery.isFetching} />
            ) : state === 'loading' ? (
                <div role="status" className="flex h-40 items-center justify-center gap-2 text-sm text-slate-700 dark:text-slate-200">
                    <Loader2 className="h-5 w-5 animate-spin" aria-hidden /> 신호 품질 불러오는 중…
                </div>
            ) : !overall || state === 'empty' ? (
                <div role="status" className="flex min-h-40 flex-col items-center justify-center px-4 text-center text-slate-700 dark:text-slate-300">
                    <BarChart2 className="w-12 h-12 mb-4 opacity-40" />
                    <p className="text-lg font-medium">선택한 범위에 기록된 신호가 없습니다.</p>
                </div>
            ) : (
                <>
                    {/* 전체 요약 카드 */}
                    <div className="grid grid-cols-2 gap-2 sm:gap-4 md:grid-cols-4">
                        <SummaryCard
                            label="총 신호"
                            value={String(overall.totalSignals)}
                            sub={`4h 평가: ${overall.evaluated4h}건 (${Math.round(overall.evaluated4h / overall.totalSignals * 100)}%)`}
                            icon={Activity}
                            accent="bg-indigo-50 text-indigo-700 dark:bg-indigo-500/10 dark:text-indigo-300"
                        />
                        <SummaryCard
                            label="4h 적중률"
                            value={formatSignalMetric(rate4h, 'rate')}
                            sub={`평균 수익 ${ret(overall.avgReturn4h, overall.evaluated4h)} · ${overall.evaluated4h}건${rate4h !== null && overall.evaluated4h < MIN_RELIABLE_SAMPLE ? ' (표본 적음)' : ''}`}
                            icon={Target}
                            accent={rate4h === null ? 'bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-200' : rate4h >= 0.5
                                ? 'bg-emerald-50 text-emerald-700 dark:bg-emerald-500/10 dark:text-emerald-300'
                                : 'bg-rose-50 text-rose-700 dark:bg-rose-500/10 dark:text-rose-300'}
                        />
                        <SummaryCard
                            label="24h 적중률"
                            value={formatSignalMetric(rate24h, 'rate')}
                            sub={`평균 수익 ${ret(overall.avgReturn24h, overall.evaluated24h)} · ${overall.evaluated24h}건${rate24h !== null && overall.evaluated24h < MIN_RELIABLE_SAMPLE ? ' (표본 적음)' : ''}`}
                            icon={TrendingUp}
                            accent={rate24h === null ? 'bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-200' : rate24h >= 0.5
                                ? 'bg-emerald-50 text-emerald-700 dark:bg-emerald-500/10 dark:text-emerald-300'
                                : 'bg-rose-50 text-rose-700 dark:bg-rose-500/10 dark:text-rose-300'}
                        />
                        <SummaryCard
                            label="24h 평균 수익"
                            value={ret(overall.avgReturn24h, overall.evaluated24h)}
                            sub={`24h 평가: ${overall.evaluated24h}건 (${Math.round(overall.evaluated24h / overall.totalSignals * 100)}%)`}
                            icon={BarChart2}
                            accent="bg-slate-50 text-slate-700 dark:bg-slate-700 dark:text-slate-300"
                        />
                    </div>

                    {/* 전략 가중치 */}
                    <StrategyWeightsPanel />

                    {/* 차단 신호 사후 성과 */}
                    {blockedVsExecuted && (
                        <BlockedVsExecutedSection data={blockedVsExecuted} />
                    )}

                    {/* 시간대별 히트맵 */}
                    {byHour.length > 0 && <HourlyHeatmap data={byHour} />}

                    <div className="grid min-w-0 grid-cols-1 gap-6 lg:grid-cols-3">
                        {/* 전략별 성과 테이블 */}
                        <div className="lg:col-span-2 bg-white dark:bg-slate-900 rounded-2xl border border-slate-200 dark:border-slate-700 min-w-0 shadow-sm overflow-hidden">
                            <div className="px-6 py-4 border-b border-slate-100 dark:border-slate-800">
                                <h2 className="text-sm font-semibold text-slate-700 dark:text-slate-200">전략별 신호 품질</h2>
                            </div>
                            <div role="region" aria-label="전략별 신호 품질 표" tabIndex={0} className="overflow-x-auto focus-visible:outline-2 focus-visible:-outline-offset-2">
                                <table className="w-full min-w-[36rem] text-xs">
                                    <thead className="text-slate-700 dark:text-slate-300 border-b border-slate-100 dark:border-slate-800 uppercase tracking-wide">
                                        <tr>
                                            <th className="px-5 py-3 text-left">전략</th>
                                            <th className="px-3 py-3 text-right">신호</th>
                                            <th className="px-3 py-3 text-left min-w-[120px]">4h 적중률</th>
                                            <th className="px-3 py-3 text-right">4h 평균</th>
                                            <th className="px-3 py-3 text-left min-w-[120px]">24h 적중률</th>
                                            <th className="px-3 py-3 text-right">24h 평균</th>
                                        </tr>
                                    </thead>
                                    <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                                        {byStrategy.length === 0 ? (
                                            <tr>
                                                <td colSpan={6} className="px-5 py-8 text-center text-slate-700 dark:text-slate-300">데이터 없음</td>
                                            </tr>
                                        ) : byStrategy.map(s => (
                                            <tr key={`${s.strategyName}-${s.coinPair}`}
                                                className="hover:bg-slate-50/50 dark:hover:bg-slate-800/30 transition-colors">
                                                <td className="px-5 py-3">
                                                    <div className="font-semibold text-slate-700 dark:text-slate-200">{s.strategyName}</div>
                                                    <div className="text-slate-700 dark:text-slate-300 text-[10px] mt-0.5">{s.coinPair}</div>
                                                </td>
                                                <td className="px-3 py-3 text-right text-slate-700 dark:text-slate-300 tabular-nums">
                                                    <div>{s.totalSignals}</div>
                                                    <EvalProgress evaluated={s.evaluated4h} total={s.totalSignals} />
                                                </td>
                                                <td className="px-3 py-3">
                                                    {s.evaluated4h > 0 ? (
                                                        <div className="space-y-1">
                                                            <WinRateBar rate={evaluatedMetric(s.winRate4h, s.evaluated4h)} />
                                                            <LowSampleBadge n={s.evaluated4h} />
                                                        </div>
                                                    ) : <span className="text-slate-700 dark:text-slate-300">—</span>}
                                                </td>
                                                <td className={cn('px-3 py-3 text-right font-medium tabular-nums', retClass(evaluatedMetric(s.avgReturn4h, s.evaluated4h)))}>
                                                    {ret(s.avgReturn4h, s.evaluated4h)}
                                                </td>
                                                <td className="px-3 py-3">
                                                    {s.evaluated24h > 0 ? (
                                                        <div className="space-y-1">
                                                            <WinRateBar rate={evaluatedMetric(s.winRate24h, s.evaluated24h)} />
                                                            <LowSampleBadge n={s.evaluated24h} />
                                                        </div>
                                                    ) : <span className="text-slate-700 dark:text-slate-300">—</span>}
                                                </td>
                                                <td className={cn('px-3 py-3 text-right font-medium tabular-nums', retClass(evaluatedMetric(s.avgReturn24h, s.evaluated24h)))}>
                                                    {ret(s.avgReturn24h, s.evaluated24h)}
                                                </td>
                                            </tr>
                                        ))}
                                    </tbody>
                                </table>
                            </div>
                        </div>

                        {/* 레짐별 성과 */}
                        <div className="bg-white dark:bg-slate-900 rounded-2xl border border-slate-200 dark:border-slate-700 min-w-0 shadow-sm overflow-hidden">
                            <div className="px-6 py-4 border-b border-slate-100 dark:border-slate-800">
                                <h2 className="text-sm font-semibold text-slate-700 dark:text-slate-200">레짐별 신호 품질</h2>
                            </div>
                            <div className="divide-y divide-slate-100 dark:divide-slate-800">
                                {byRegime.length === 0 ? (
                                    <div className="px-6 py-8 text-center text-slate-700 dark:text-slate-300 text-xs">데이터 없음</div>
                                ) : byRegime.map(r => (
                                    <div key={r.regime} className="px-6 py-4 space-y-3">
                                        <div className="flex items-center justify-between">
                                            <div className="flex items-center gap-1.5">
                                                <span className={cn(
                                                    'px-2.5 py-1 rounded-full text-xs font-semibold',
                                                    REGIME_COLOR[r.regime] ?? REGIME_COLOR.UNKNOWN
                                                )}>
                                                    {r.regime}
                                                </span>
                                            </div>
                                            <span className="text-xs text-slate-700 dark:text-slate-300">{r.totalSignals}건</span>
                                        </div>
                                        <div className="space-y-1.5">
                                            <div className="flex flex-wrap items-center justify-between gap-1 text-xs text-slate-700 dark:text-slate-300">
                                                <div className="flex items-center gap-1">
                                                    <span>4h 적중률</span>
                                                    <LowSampleBadge n={r.evaluated4h} />
                                                </div>
                                                <div className="flex items-center gap-1.5">
                                                    <EvalProgress evaluated={r.evaluated4h} total={r.totalSignals} />
                                                    <span className={cn('font-medium', retClass(evaluatedMetric(r.avgReturn4h, r.evaluated4h)))}>
                                                        avg {ret(r.avgReturn4h, r.evaluated4h)}
                                                    </span>
                                                </div>
                                            </div>
                                            {r.evaluated4h > 0
                                                ? <WinRateBar rate={evaluatedMetric(r.winRate4h, r.evaluated4h)} />
                                                : <span className="text-xs text-slate-700 dark:text-slate-300">—</span>}
                                        </div>
                                        <div className="space-y-1.5">
                                            <div className="flex flex-wrap items-center justify-between gap-1 text-xs text-slate-700 dark:text-slate-300">
                                                <div className="flex items-center gap-1">
                                                    <span>24h 적중률</span>
                                                    <LowSampleBadge n={r.evaluated24h} />
                                                </div>
                                                <div className="flex items-center gap-1.5">
                                                    <EvalProgress evaluated={r.evaluated24h} total={r.totalSignals} />
                                                    <span className={cn('font-medium', retClass(evaluatedMetric(r.avgReturn24h, r.evaluated24h)))}>
                                                        avg {ret(r.avgReturn24h, r.evaluated24h)}
                                                    </span>
                                                </div>
                                            </div>
                                            {r.evaluated24h > 0
                                                ? <WinRateBar rate={evaluatedMetric(r.winRate24h, r.evaluated24h)} />
                                                : <span className="text-xs text-slate-700 dark:text-slate-300">—</span>}
                                        </div>
                                    </div>
                                ))}
                            </div>
                        </div>
                    </div>
                </>
            )}
        </div>
    );
}
