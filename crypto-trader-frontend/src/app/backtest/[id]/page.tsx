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
import { ArrowLeft, RefreshCw, Clock, Calendar, Target, TrendingUp, AlertTriangle } from 'lucide-react';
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
                    <div className="w-10 h-10 border-4 border-indigo-500 border-t-transparent rounded-full animate-spin"></div>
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
            <div className="text-center py-24 bg-white dark:bg-slate-900 rounded-2xl shadow-sm border border-slate-200 dark:border-slate-700">
                <AlertTriangle className="w-16 h-16 text-rose-500 mx-auto mb-5" />
                <h2 className="text-2xl font-bold text-slate-800 dark:text-slate-100 tracking-tight">백테스트 결과를 찾을 수 없습니다</h2>
                <p className="text-slate-600 dark:text-slate-300 mt-2">삭제되었거나 유효하지 않은 ID입니다.</p>
                <Link href="/backtest" className="mt-8 inline-block font-semibold bg-indigo-700 text-white px-8 py-3 rounded-xl shadow-md hover:bg-indigo-800 hover:-translate-y-0.5 transition-all">목록으로 돌아가기</Link>
            </div>
        );
    }

    return (
        <div className="space-y-8 animate-in fade-in duration-500 pb-12">
            {/* Header */}
            <div className="flex items-center justify-between flex-wrap gap-3">
                <div className="flex items-center gap-4">
                    <Link href="/backtest" className="p-2.5 -ml-2 text-slate-400 hover:text-indigo-600 hover:bg-indigo-50 dark:hover:bg-indigo-900/20 hover:shadow-sm rounded-xl transition-all">
                        <ArrowLeft className="w-6 h-6" />
                    </Link>
                    <div>
                        <div className="flex items-center gap-3">
                            <h1 className="text-2xl font-bold text-slate-800 dark:text-slate-100 tracking-tight">{result.strategyType}</h1>
                            <span className={`px-3 py-1 text-[11px] font-bold tracking-widest uppercase rounded-md border ${result.status === 'COMPLETED' ? 'border-emerald-600 bg-emerald-50 text-emerald-800 dark:border-emerald-400 dark:bg-emerald-950 dark:text-emerald-200' :
                                    result.status === 'RUNNING' ? 'border-blue-600 bg-blue-50 text-blue-800 dark:border-blue-400 dark:bg-blue-950 dark:text-blue-200' : 'border-rose-600 bg-rose-50 text-rose-800 dark:border-rose-400 dark:bg-rose-950 dark:text-rose-200'
                                }`}>
                                {result.status}
                            </span>
                        </div>
                        <p className="text-sm font-medium text-slate-600 dark:text-slate-300 mt-2 flex flex-wrap items-center gap-3">
                            <span className="flex items-center gap-1.5"><Target className="w-3.5 h-3.5" /> {result.coinPair}</span>
                            <span className="w-1.5 h-1.5 rounded-full bg-slate-300"></span>
                            <span className="flex items-center gap-1.5"><Clock className="w-3.5 h-3.5" /> {result.timeframe}</span>
                            <span className="w-1.5 h-1.5 rounded-full bg-slate-300"></span>
                            <span className="flex items-center gap-1.5"><Calendar className="w-3.5 h-3.5" /> {format(new Date(result.startDate), 'yyyy.MM.dd')} ~ {format(new Date(result.endDate), 'yyyy.MM.dd')}</span>
                            <span className="w-1.5 h-1.5 rounded-full bg-slate-300"></span>
                            {result.initialCapital != null && <span className="font-semibold text-indigo-900 bg-indigo-50 px-2 py-0.5 rounded-md border border-indigo-600 dark:border-indigo-400 dark:bg-indigo-950 dark:text-indigo-200">초기 {result.initialCapital.toLocaleString()}원</span>}
                        </p>
                        <BacktestExperimentBadges result={result} />
                    </div>
                </div>
                <div className="flex gap-2">
                    <button className="p-2.5 text-slate-600 dark:text-slate-300 hover:text-indigo-600 hover:bg-indigo-50 dark:hover:bg-indigo-900/20 rounded-xl transition-all border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 hover:shadow-sm shadow-sm" title="새로고침" aria-label="새로고침" onClick={refresh} disabled={fetching}>
                        <RefreshCw className={`w-5 h-5 ${fetching ? 'animate-spin' : ''}`} />
                    </button>
                </div>
            </div>

            {/* Metrics Row */}
            {result.metrics ? (
                <div className="grid grid-cols-2 md:grid-cols-4 xl:grid-cols-7 gap-4">
                    <MetricsCard title="총 수익률" value={`${result.metrics.totalReturn > 0 ? '+' : ''}${result.metrics.totalReturn.toFixed(2)}%`} trend={result.metrics.totalReturn > 0 ? 'up' : 'down'} icon={<TrendingUp className="w-4 h-4" />} />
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
                        <div className="h-full bg-white dark:bg-slate-900 rounded-xl shadow-sm border border-slate-200 dark:border-slate-700 flex items-center justify-center text-slate-600 dark:text-slate-300">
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
