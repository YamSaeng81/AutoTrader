'use client';

import { use } from 'react';
import { InlineQueryError } from '@/components/InlineQueryError';
import { backtestDetailState } from '@/lib/backtestViewState';
import { useBacktestDetail, useBacktestTrades } from '@/hooks';
import { BacktestExperimentBadges } from '@/components/backtest/BacktestExperimentBadges';
import { MetricsCard } from '@/components/backtest/MetricsCard';
import { CumulativePnlChart } from '@/components/charts/CumulativePnlChart';
import { MonthlyReturnsHeatmap } from '@/components/charts/MonthlyReturnsHeatmap';
import { TradesTable } from '@/components/backtest/TradesTable';
import { PageHeader } from '@/components/ui/MinimalLayout';
import { formatSignedPct, pnlKpiTone } from '@/lib/pnlColor';
import { RefreshCw, Clock, Calendar, Target, TrendingUp, AlertTriangle } from 'lucide-react';
import Link from 'next/link';
import { format } from 'date-fns';

export default function BacktestDetailPage({ params }: { params: Promise<{ id: string }> }) {
    const { id } = use(params);

    const detailQuery = useBacktestDetail(id);
    const tradesQuery = useBacktestTrades(id, 0);
    const result = detailQuery.data;
    const state = backtestDetailState(detailQuery);
    const fetching = detailQuery.isFetching || tradesQuery.isFetching;
    const refresh = () => Promise.all([
        detailQuery.refetch({ cancelRefetch: false }),
        tradesQuery.refetch({ cancelRefetch: false }),
    ]);
    const tradesError = () => (
        <InlineQueryError message="거래 내역을 불러오지 못했습니다." retry={() => tradesQuery.refetch()} fetching={tradesQuery.isFetching} />
    );

    if (state === 'loading') {
        return (
            <div className="flex h-[80vh] items-center justify-center">
                <div className="flex flex-col items-center gap-5 text-slate-600 dark:text-slate-300">
                    <div className="w-10 h-10 border-4 border-[#3182f6] border-t-transparent rounded-full animate-spin"></div>
                    <p className="font-semibold text-lg tracking-tight">결과 데이터를 불러오는 중...</p>
                </div>
            </div>
        );
    }

    if (state === 'error') {
        return <InlineQueryError message="백테스트 결과를 불러오지 못했습니다." retry={refresh} fetching={fetching} />;
    }

    const trades = tradesQuery.data?.content ?? [];

    if (state === 'missing' || !result) {
        return (
            <div className="text-center py-24 rounded-2xl bg-white dark:bg-[#181a21] border border-[#e5e8eb]/80 dark:border-[#282c38] shadow-[0_2px_12px_rgba(15,23,42,0.03)]">
                <AlertTriangle className="w-16 h-16 text-[#8b95a1] mx-auto mb-5" />
                <h2 className="text-2xl font-bold text-[#191f28] dark:text-[#f3f5f8] tracking-tight">백테스트 결과를 찾을 수 없습니다</h2>
                <p className="text-slate-600 dark:text-slate-300 mt-2">삭제되었거나 유효하지 않은 ID입니다.</p>
                <Link href="/backtest" className="mt-8 inline-block font-semibold bg-[#3182f6] hover:bg-[#1b64da] text-white px-8 py-3 rounded-xl transition-colors">목록으로 돌아가기</Link>
            </div>
        );
    }

    return (
        <div className="space-y-6 animate-in fade-in duration-500 pb-12">
            {/* Header */}
            <PageHeader
                title={result.strategyType}
                backHref="/backtest"
                backLabel="백테스트 목록"
                badge={
                    <span className={`px-2.5 py-1 text-[11px] font-bold tracking-wide uppercase rounded-lg ${result.status === 'COMPLETED' ? 'bg-[#e8f8ef] text-[#0d8a4f] dark:bg-emerald-500/15 dark:text-emerald-300' :
                        result.status === 'RUNNING' ? 'bg-[#e8f3ff] text-[#3182f6] dark:bg-[#4b94ff]/15 dark:text-[#4b94ff]' : 'bg-rose-50 text-[#f04452] dark:bg-[#ff5c69]/15 dark:text-[#ff5c69]'
                    }`}>
                        {result.status}
                    </span>
                }
                actions={
                    <button className="p-2.5 text-[#4e5968] dark:text-[#c9ced6] hover:text-[#3182f6] dark:hover:text-[#4b94ff] hover:bg-[#f2f4f6] dark:hover:bg-[#20232d] rounded-xl transition-colors border border-[#e5e8eb] dark:border-[#282c38] bg-white dark:bg-[#181a21] disabled:opacity-50" title="새로고침" aria-label="새로고침" onClick={refresh} disabled={fetching}>
                        <RefreshCw className={`w-5 h-5 ${fetching ? 'animate-spin' : ''}`} />
                    </button>
                }
            />
            <div className="-mt-4">
                <p className="text-sm font-medium text-[#4e5968] dark:text-[#c9ced6] flex flex-wrap items-center gap-3">
                    <span className="flex items-center gap-1.5"><Target className="w-3.5 h-3.5" /> {result.coinPair}</span>
                    <span className="w-1 h-1 rounded-full bg-[#d1d6db] dark:bg-[#3a3f4b]"></span>
                    <span className="flex items-center gap-1.5"><Clock className="w-3.5 h-3.5" /> {result.timeframe}</span>
                    <span className="w-1 h-1 rounded-full bg-[#d1d6db] dark:bg-[#3a3f4b]"></span>
                    <span className="flex items-center gap-1.5"><Calendar className="w-3.5 h-3.5" /> {format(new Date(result.startDate), 'yyyy.MM.dd')} ~ {format(new Date(result.endDate), 'yyyy.MM.dd')}</span>
                    {result.initialCapital != null && <span className="font-semibold text-[#191f28] dark:text-white bg-[#f2f4f6] dark:bg-[#20232d] px-2 py-0.5 rounded-lg">초기 {result.initialCapital.toLocaleString()}원</span>}
                </p>
                <BacktestExperimentBadges result={result} />
            </div>

            {/* Metrics Row */}
            {result.metrics ? (
                <div className="grid grid-cols-2 md:grid-cols-4 xl:grid-cols-7 gap-4">
                    <MetricsCard title="총 수익률" value={formatSignedPct(result.metrics.totalReturn, 2)} trend={({ positive: 'up', negative: 'down', neutral: 'neutral' } as const)[pnlKpiTone(result.metrics.totalReturn, 2)]} icon={<TrendingUp className="w-4 h-4" />} />
                    <MetricsCard title="총 매매횟수" value={`${result.metrics.totalTrades}회`} subtitle={tradesQuery.isSuccess ? `실제 거래: ${trades.length}건` : undefined} />
                    <MetricsCard title="승률" value={`${result.metrics.winRate.toFixed(1)}%`} subtitle={`승 ${Math.round(result.metrics.totalTrades * result.metrics.winRate / 100)}회 / 패 ${result.metrics.totalTrades - Math.round(result.metrics.totalTrades * result.metrics.winRate / 100)}회`} />
                    <MetricsCard title="MDD" value={`${result.metrics.maxDrawdown.toFixed(2)}%`} trend="down" subtitle={`최대연속손실 ${result.metrics.maxConsecutiveLoss}회`} />
                    <MetricsCard title="Sharpe Ratio" value={result.metrics.sharpeRatio.toFixed(2)} />
                    <MetricsCard title="Sortino Ratio" value={result.metrics.sortinoRatio.toFixed(2)} />
                    <MetricsCard title="손익비" value={result.metrics.winLossRatio.toFixed(2)} />
                </div>
            ) : (
                <div className="bg-amber-50 border border-amber-600 rounded-xl px-5 py-4 text-sm text-amber-800 dark:border-amber-400 dark:bg-amber-950 dark:text-amber-200 font-medium flex items-center gap-2">
                    <AlertTriangle className="w-4 h-4 shrink-0" />
                    {result.status === 'RUNNING' ? '백테스트가 아직 진행 중입니다. 잠시 후 새로고침 하세요.' : '결과 지표를 계산할 수 없습니다.'}
                </div>
            )}

            {/* Charts */}
            <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
                <div className="lg:col-span-2 flex flex-col min-h-0 h-[400px]">
                    {tradesQuery.isError ? tradesError() : tradesQuery.isPending ? (
                        <div className="h-full rounded-2xl bg-white dark:bg-[#181a21] border border-[#e5e8eb]/80 dark:border-[#282c38] shadow-[0_2px_12px_rgba(15,23,42,0.03)] flex items-center justify-center text-slate-600 dark:text-slate-300">
                            <div className="flex flex-col items-center gap-3">
                                <div className="w-6 h-6 border-2 border-slate-300 border-t-slate-600 rounded-full animate-spin"></div>
                                차트 데이터 로딩...
                            </div>
                        </div>
                    ) : (
                        <CumulativePnlChart data={trades} />
                    )}
                </div>
                <div className="lg:col-span-1 h-full">
                    <MonthlyReturnsHeatmap monthlyReturns={result.metrics?.monthlyReturns ?? {}} />
                </div>
            </div>

            {/* Trades Table */}
            <div>
                {tradesQuery.isError ? tradesError() : tradesQuery.isPending ? (
                    <p role="status" className="text-sm text-slate-600 dark:text-slate-300">거래 내역을 불러오는 중…</p>
                ) : <TradesTable trades={trades} />}
            </div>
        </div>
    );
}
