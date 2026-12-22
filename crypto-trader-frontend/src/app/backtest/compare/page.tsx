'use client';

import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { backtestApi } from '@/lib/api';
import { useBacktests } from '@/hooks';
import { InlineQueryError } from '@/components/InlineQueryError';
import { requireObservationData } from '@/lib/observationState';
import { BACKTEST_CHART_THEME, backtestTooltipStyle } from '@/lib/backtestChartTheme';
import { Loader2, GitCompare, Check } from 'lucide-react';
import { cn } from '@/lib/utils';
import { PageHeader } from '@/components/ui/MinimalLayout';
import { formatSignedPct, pnlTextClass } from '@/lib/pnlColor';
import {
    BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid, Cell,
} from 'recharts';

const COLORS = [
    'var(--chart-in)', 'var(--chart-out)', 'var(--chart-amber)',
    'var(--chart-rose)', 'var(--chart-violet)', 'var(--chart-cyan)',
];

export default function ComparePage() {
    const [selectedIds, setSelectedIds] = useState<string[]>([]);

    const listQuery = useBacktests();
    const compareQuery = useQuery({
        queryKey: ['backtests', 'compare', selectedIds],
        queryFn: async () => requireObservationData(await backtestApi.compare(selectedIds)),
        enabled: selectedIds.length >= 2,
    });

    const allResults = (listQuery.data ?? []).filter(result => result.status === 'COMPLETED');
    const compared = compareQuery.data ?? [];

    const toggle = (id: string) => {
        setSelectedIds(prev =>
            prev.includes(id) ? prev.filter(x => x !== id) : prev.length < 6 ? [...prev, id] : prev
        );
    };

    const chartData = compared.map((r, i) => ({
        name: `${r.strategyType} (${r.coinPair})`,
        index: `#${r.id}`,
        totalReturn: r.metrics?.totalReturn ?? 0,
        color: COLORS[i % COLORS.length],
    }));

    return (
        <div className={`space-y-6 animate-in fade-in duration-500 ${BACKTEST_CHART_THEME}`}>
            <PageHeader
                title="전략 비교 분석"
                subtitle="2~6개 백테스트 결과를 선택하여 성과를 비교합니다."
                backHref="/backtest"
                backLabel="백테스트 목록"
            />

            {/* Selection */}
            <div className="rounded-2xl bg-white dark:bg-[#181a21] border border-[#e5e8eb]/80 dark:border-[#282c38] shadow-[0_2px_12px_rgba(15,23,42,0.03)] overflow-hidden">
                <div className="px-6 py-4 border-b border-[#f2f4f6] dark:border-[#282c38] flex justify-between items-center">
                    <h2 className="text-sm font-bold text-[#191f28] dark:text-[#f3f5f8]">백테스트 선택 ({selectedIds.length}/6)</h2>
                    {selectedIds.length > 0 && (
                        <button onClick={() => setSelectedIds([])} className="text-xs font-semibold text-[#4e5968] dark:text-[#c9ced6] hover:text-[#3182f6] dark:hover:text-[#4b94ff]">
                            선택 초기화
                        </button>
                    )}
                </div>
                {listQuery.isError ? (
                    <InlineQueryError message="백테스트 목록을 불러오지 못했습니다." retry={() => listQuery.refetch()} fetching={listQuery.isFetching} />
                ) : listQuery.isPending ? (
                    <div className="flex items-center justify-center p-12">
                        <Loader2 className="w-6 h-6 animate-spin text-[#3182f6] dark:text-[#4b94ff]" />
                    </div>
                ) : allResults.length === 0 ? (
                    <div className="p-12 text-center text-slate-600 dark:text-slate-300">
                        <GitCompare className="w-10 h-10 mx-auto mb-3 opacity-50" />
                        <p>비교할 백테스트 결과가 없습니다. 먼저 백테스트를 실행하세요.</p>
                    </div>
                ) : (
                    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3 p-4">
                        {allResults.map(r => {
                            const sel = selectedIds.includes(r.id);
                            return (
                                <button
                                    key={r.id}
                                    onClick={() => toggle(r.id)}
                                    aria-pressed={sel}
                                    disabled={!sel && selectedIds.length >= 6}
                                    className={cn(
                                        'text-left p-3 rounded-xl border-2 transition-colors text-sm',
                                        sel
                                            ? 'border-[#3182f6] bg-[#e8f3ff] dark:border-[#4b94ff] dark:bg-[#4b94ff]/15'
                                            : 'border-[#e5e8eb] dark:border-[#282c38] hover:border-[#3182f6] dark:hover:border-[#4b94ff] bg-white dark:bg-[#20232d] disabled:opacity-50'
                                    )}
                                >
                                    <div className="flex justify-between items-start gap-2">
                                        <div>
                                            <div className="font-bold break-all text-[#191f28] dark:text-white">{r.strategyType}</div>
                                            <div className="text-xs text-slate-600 dark:text-slate-300 mt-0.5">{r.coinPair} · {r.timeframe}</div>
                                        </div>
                                        {sel && (
                                            <div className="w-5 h-5 shrink-0 rounded-full bg-[#3182f6] flex items-center justify-center">
                                                <Check className="w-3 h-3 text-white" />
                                            </div>
                                        )}
                                    </div>
                                    <div className="mt-2 text-xs text-slate-600 dark:text-slate-300">
                                        수익률: <span className={cn('font-bold', pnlTextClass(r.metrics?.totalReturn ?? 0, 2))}>
                                            {formatSignedPct(r.metrics?.totalReturn ?? 0, 2)}
                                        </span>
                                        {' · '}승률: {(r.metrics?.winRate ?? 0).toFixed(1)}%
                                    </div>
                                </button>
                            );
                        })}
                    </div>
                )}
            </div>

            {/* Comparison Results */}
            {selectedIds.length >= 2 && (
                <>
                    {compareQuery.isError ? (
                        <InlineQueryError message="백테스트 비교 결과를 불러오지 못했습니다." retry={() => compareQuery.refetch()} fetching={compareQuery.isFetching} />
                    ) : compareQuery.isPending ? (
                        <div className="flex items-center justify-center p-12">
                            <Loader2 className="w-6 h-6 animate-spin text-[#3182f6] dark:text-[#4b94ff]" />
                        </div>
                    ) : compared.length === 0 ? (
                        <p className="text-center text-sm text-slate-600 dark:text-slate-300">선택한 비교 결과가 없습니다.</p>
                    ) : (
                        <>
                            {/* Chart */}
                            <div className="rounded-2xl bg-white dark:bg-[#181a21] border border-[#e5e8eb]/80 dark:border-[#282c38] shadow-[0_2px_12px_rgba(15,23,42,0.03)] overflow-hidden">
                                <div className="px-6 py-4 border-b border-[#f2f4f6] dark:border-[#282c38]">
                                    <h2 className="text-sm font-bold text-[#191f28] dark:text-[#f3f5f8]">수익률 비교</h2>
                                </div>
                                <div className="p-2 sm:p-4" style={{ height: 280 }}>
                                    <ResponsiveContainer width="100%" height="100%">
                                        <BarChart data={chartData} margin={{ top: 10, right: 8, bottom: 0, left: 0 }}>
                                            <CartesianGrid strokeDasharray="3 3" stroke="var(--chart-grid)" />
                                            <XAxis axisLine={{ stroke: 'var(--chart-grid)' }} tickLine={false} dataKey="index" tick={{ fontSize: 11, fill: 'var(--chart-text)' }} />
                                            <YAxis width={52} axisLine={{ stroke: 'var(--chart-grid)' }} tickLine={false} tickFormatter={v => `${v}%`} tick={{ fontSize: 11, fill: 'var(--chart-text)' }} />
                                            <Tooltip labelFormatter={label => chartData.find(row => row.index === label)?.name ?? label} contentStyle={backtestTooltipStyle} labelStyle={{ color: 'var(--chart-text)' }}
                                                itemStyle={{ color: 'var(--chart-text)' }} cursor={{ fill: 'var(--chart-grid)', opacity: 0.18 }} formatter={(v: number | string | undefined) => [`${Number(v ?? 0).toFixed(2)}%`]} />
                                            <Bar dataKey="totalReturn" name="수익률" radius={[6, 6, 0, 0]}>
                                                {chartData.map((d, i) => (
                                                    <Cell key={i} fill={d.color} />
                                                ))}
                                            </Bar>
                                        </BarChart>
                                    </ResponsiveContainer>
                                </div>
                            </div>

                            {/* Table */}
                            <div className="rounded-2xl bg-white dark:bg-[#181a21] border border-[#e5e8eb]/80 dark:border-[#282c38] shadow-[0_2px_12px_rgba(15,23,42,0.03)] overflow-hidden">
                                <div className="px-6 py-4 border-b border-[#f2f4f6] dark:border-[#282c38]">
                                    <h2 className="text-sm font-bold text-[#191f28] dark:text-[#f3f5f8]">성과 지표 비교</h2>
                                </div>
                                <div className="overflow-x-auto focus-visible:outline focus-visible:-outline-offset-2" role="region" tabIndex={0} aria-label="백테스트 성과 지표 비교 표">
                                    <table className="w-full whitespace-nowrap text-sm">
                                        <thead className="bg-[#f9fafb] dark:bg-[#20232d] border-b border-[#f2f4f6] dark:border-[#282c38] text-xs font-semibold text-slate-600 dark:text-slate-300 uppercase tracking-wider">
                                            <tr>
                                                <th className="px-5 py-3 text-left">지표</th>
                                                {compared.map((r, i) => (
                                                    <th key={r.id} className="px-5 py-3 text-right">
                                                        <span className="inline-block w-2 h-2 rounded-full mr-1.5" style={{ backgroundColor: COLORS[i % COLORS.length] }} />
                                                        #{r.id} {r.strategyType}
                                                    </th>
                                                ))}
                                            </tr>
                                        </thead>
                                        <tbody className="divide-y divide-[#f2f4f6] dark:divide-[#282c38]">
                                            {[
                                                { label: '총 수익률 (%)', key: 'totalReturn', fmt: (v: number) => formatSignedPct(v, 2), pnl: true },
                                                { label: '승률 (%)', key: 'winRate', fmt: (v: number) => `${v.toFixed(1)}%` },
                                                { label: '최대 낙폭 (%)', key: 'maxDrawdown', fmt: (v: number) => `${v.toFixed(2)}%` },
                                                { label: '샤프 비율', key: 'sharpeRatio', fmt: (v: number) => v.toFixed(3) },
                                                { label: '소르티노 비율', key: 'sortinoRatio', fmt: (v: number) => v.toFixed(3) },
                                                { label: '총 거래 수', key: 'totalTrades', fmt: (v: number) => v.toLocaleString() },
                                                { label: '최대 연속 손실', key: 'maxConsecutiveLoss', fmt: (v: number) => `${v}회` },
                                            ].map(row => (
                                                <tr key={row.key} className="hover:bg-[#f9fafb] dark:hover:bg-[#20232d]">
                                                    <td className="px-5 py-3 font-medium text-slate-600 dark:text-slate-300">{row.label}</td>
                                                    {compared.map(r => {
                                                        const val = (r.metrics as unknown as Record<string, number> | undefined)?.[row.key] ?? 0;
                                                        return (
                                                            <td key={r.id} className={cn('px-5 py-3 text-right font-mono', 'pnl' in row && row.pnl ? pnlTextClass(val, 2) : 'text-[#333d4b] dark:text-[#e5e8eb]')}>
                                                                {row.fmt(val)}
                                                            </td>
                                                        );
                                                    })}
                                                </tr>
                                            ))}
                                        </tbody>
                                    </table>
                                </div>
                            </div>
                        </>
                    )}
                </>
            )}

            {selectedIds.length > 0 && selectedIds.length < 2 && (
                <div className="text-center py-8 text-slate-600 dark:text-slate-300 text-sm">
                    비교하려면 최소 2개 이상 선택해 주세요.
                </div>
            )}
        </div>
    );
}
