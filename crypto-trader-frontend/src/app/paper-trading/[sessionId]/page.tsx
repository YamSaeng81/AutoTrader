'use client';

import { ExitReason, isTrailingExit } from '@/components/ExitReason';
import { SessionConfigSummary } from '@/components/session-detail/SessionConfigSummary';
import { SessionEquityCurveCard } from '@/components/session-detail/SessionEquityCurveCard';
import { DecisionEvidenceCard } from '@/components/DecisionEvidenceCard';

import { useState } from 'react';
import { isAxiosError } from 'axios';
import { ConfirmStopDialog } from '@/components/AccessibleDialog';
import { apiErrorMessage, requireApiSuccess } from '@/lib/apiFeedback';
import { canStopPaperSession, isProtectedPaper } from '@/lib/paperSessionProtection.mjs';
import { stopUnprotectedPaperSession } from '@/hooks/usePaperTrading';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { paperTradingApi, logApi } from '@/lib/api';
import {
    PaperOrder, PaperPosition, PageResponse,
    StrategyLogEntry, SessionChartOrder, SessionChartPoint, SessionChartResponse,
    ChartTooltipProps, ChartDotProps,
} from '@/lib/types';
import Link from 'next/link';
import { useRouter, useParams } from 'next/navigation';
import { Loader2, Square, TrendingUp, TrendingDown, Clock, Briefcase, ShoppingCart, DollarSign, Receipt, Trophy, ChevronDown, ChevronRight } from 'lucide-react';
import { cn } from '@/lib/utils';
import { isPendingValuation, krwOrDash, pctOrNull, positionStatusLabel, PENDING_VALUATION_LABEL, stopResultText, PaperStopResult } from '@/lib/paperValuation';
import { format } from 'date-fns';
import { PageHeader, KpiMetricCard, SegmentTabs } from '@/components/ui/MinimalLayout';
import {
    ComposedChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid,
} from 'recharts';

function ChartTooltip({ active, payload, label }: ChartTooltipProps) {
    if (!active || !payload?.length) return null;
    const d = payload[0]?.payload;
    const order = d?.buyOrder || d?.sellOrder;
    const isBuy = !!d?.buyOrder;
    return (
        <div className="bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-xl shadow-lg p-3 text-xs min-w-[180px]">
            <div className="text-slate-600 dark:text-slate-300 mb-1">{label ? format(new Date(label), 'yyyy-MM-dd HH:mm') : ''}</div>
            <div className="font-semibold text-slate-700 dark:text-slate-200">종가: {Number(d?.close).toLocaleString()} KRW</div>
            {order && (
                <div className={cn('mt-2 pt-2 border-t border-slate-300 dark:border-slate-700 space-y-1', isBuy ? 'text-emerald-700 dark:text-emerald-300' : 'text-rose-700 dark:text-rose-300')}>
                    <div className="font-bold">{isBuy ? '▲ 매수 체결' : '▼ 매도 체결'}</div>
                    <div>가격: <span className="font-semibold">{Number(order.price).toLocaleString()} KRW</span></div>
                    <div>수량: <span className="font-semibold">{Number(order.quantity).toFixed(6)}</span></div>
                    <div>금액: <span className="font-semibold">{(Number(order.price) * Number(order.quantity)).toLocaleString()} KRW</span></div>
                    {order.signalReason && (
                        <div className="text-slate-600 dark:text-slate-300 pt-1 border-t border-slate-300 dark:border-slate-700 leading-relaxed"><ExitReason reason={order.signalReason} /></div>
                    )}
                </div>
            )}
        </div>
    );
}

const SIGNAL_STYLE: Record<string, string> = {
    BUY:  'bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200',
    SELL: 'bg-rose-100 text-rose-800 dark:bg-rose-950 dark:text-rose-200',
    HOLD: 'bg-slate-100 text-slate-800 dark:bg-slate-800 dark:text-slate-200',
};

function StrategyLogAccordion({ logs }: { logs: StrategyLogEntry[] | undefined }) {
    const [openGroups, setOpenGroups] = useState<Set<string>>(new Set());

    if (!logs || logs.length === 0) {
        return (
            <div className="bg-white dark:bg-slate-900 rounded-2xl shadow-sm border border-slate-200 dark:border-slate-700 overflow-hidden">
                <div className="px-6 py-5 border-b border-slate-100 dark:border-slate-800 bg-slate-50/50 dark:bg-slate-800/50">
                    <h2 className="text-lg font-bold text-slate-800 dark:text-slate-100">전략 분석 로그</h2>
                </div>
                <div className="px-6 py-8 text-center text-slate-600 dark:text-slate-300 text-sm">전략 로그가 없습니다.</div>
            </div>
        );
    }

    // 전략명 기준으로 그룹화 (순서 유지)
    const groups: Record<string, StrategyLogEntry[]> = {};
    for (const log of logs) {
        const key = log.strategyName ?? '알 수 없음';
        if (!groups[key]) groups[key] = [];
        groups[key].push(log);
    }

    const toggle = (key: string) => {
        setOpenGroups(prev => {
            const next = new Set(prev);
            if (next.has(key)) next.delete(key);
            else next.add(key);
            return next;
        });
    };

    return (
        <div className="bg-white dark:bg-slate-900 rounded-2xl shadow-sm border border-slate-200 dark:border-slate-700 overflow-hidden">
            <div className="px-6 py-5 border-b border-slate-100 dark:border-slate-800 bg-slate-50/50 dark:bg-slate-800/50 flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-lg font-bold text-slate-800 dark:text-slate-100">전략 분석 로그</h2>
                <span className="text-xs text-slate-600 dark:text-slate-300">{Object.keys(groups).length}개 전략</span>
            </div>
            <div className="divide-y divide-slate-100 dark:divide-slate-800">
                {Object.entries(groups).map(([strategyName, groupLogs]) => {
                    const isOpen = openGroups.has(strategyName);
                    const latest = groupLogs[0];
                    const signalCounts = groupLogs.reduce((acc: Record<string, number>, l: StrategyLogEntry) => {
                        const key = l.signal ?? 'UNKNOWN';
                        acc[key] = (acc[key] ?? 0) + 1;
                        return acc;
                    }, {});

                    return (
                        <div key={strategyName}>
                            {/* 그룹 헤더 (클릭하여 펼치기) */}
                            <button
                                onClick={() => toggle(strategyName)}
                                className="w-full flex flex-wrap items-center gap-3 px-6 py-4 text-left hover:bg-slate-50 dark:hover:bg-slate-800/50 transition-colors"
                            >
                                <span className="shrink-0 text-slate-600 dark:text-slate-300">
                                    {isOpen ? <ChevronDown className="w-4 h-4" /> : <ChevronRight className="w-4 h-4" />}
                                </span>
                                <span className="font-semibold text-sm text-slate-700 dark:text-slate-200 flex-1 text-left">
                                    {strategyName}
                                </span>
                                <span className="flex flex-wrap items-center gap-1.5 text-xs">
                                    {Object.entries(signalCounts).map(([sig, cnt]) => (
                                        <span key={sig} className={cn('px-2 py-0.5 rounded-full font-bold', SIGNAL_STYLE[sig] ?? 'bg-slate-100 text-slate-800 dark:bg-slate-800 dark:text-slate-200')}>
                                            {sig} {cnt}
                                        </span>
                                    ))}
                                </span>
                                <span className="text-xs text-slate-600 dark:text-slate-300 shrink-0 ml-2">
                                    {latest?.createdAt ? format(new Date(latest.createdAt), 'MM/dd HH:mm') : ''}
                                </span>
                                <span className="text-xs text-slate-600 dark:text-slate-300 shrink-0 ml-3 tabular-nums">
                                    총 {groupLogs.length}건
                                </span>
                            </button>

                            {/* 펼쳐진 로그 목록 */}
                            {isOpen && (
                                <div className="border-t border-slate-100 dark:border-slate-800 bg-slate-50/50 dark:bg-slate-800/30 overflow-x-auto">
                                    <table className="w-full text-left text-xs text-slate-600 dark:text-slate-300">
                                        <thead className="text-slate-600 dark:text-slate-300 border-b border-slate-100 dark:border-slate-700 uppercase tracking-wide">
                                            <tr>
                                                <th className="px-6 py-2">시간</th>
                                                <th className="px-6 py-2">신호</th>
                                                <th className="px-6 py-2">마켓 상태</th>
                                                <th className="px-6 py-2">판단 이유</th>
                                            </tr>
                                        </thead>
                                        <tbody className="divide-y divide-slate-100 dark:divide-slate-700/50">
                                            {groupLogs.map((log: StrategyLogEntry) => (
                                                <tr key={log.id} className="hover:bg-slate-100/50 dark:hover:bg-slate-700/30 transition-colors">
                                                    <td className="px-6 py-2.5 whitespace-nowrap text-slate-600 dark:text-slate-300">
                                                        {log.createdAt ? new Date(log.createdAt).toLocaleString('ko-KR') : '-'}
                                                    </td>
                                                    <td className="px-6 py-2.5">
                                                        <span className={cn('px-2 py-0.5 rounded-full font-bold', SIGNAL_STYLE[log.signal ?? ''] ?? 'bg-slate-100 text-slate-800 dark:bg-slate-800 dark:text-slate-200')}>
                                                            {log.signal}
                                                        </span>
                                                    </td>
                                                    <td className="px-6 py-2.5 text-slate-600 dark:text-slate-300">{log.marketRegime ?? '-'}</td>
                                                    <td className="px-6 py-2.5 text-slate-600 dark:text-slate-300 max-w-sm truncate" title={log.reason ?? undefined}>
                                                        {log.reason ?? '-'}
                                                    </td>
                                                </tr>
                                            ))}
                                        </tbody>
                                    </table>
                                </div>
                            )}
                        </div>
                    );
                })}
            </div>
        </div>
    );
}

type DetailTab = 'summary' | 'positions' | 'evidence' | 'settings';

export default function SessionDetailPage() {
    const { sessionId: routeId } = useParams<{ sessionId: string }>();
    const id = Number(routeId);
    const sessionId = String(id);
    const enabled = /^\+?\d+$/.test(routeId) && canStopPaperSession(id);
    const router = useRouter();
    const queryClient = useQueryClient();
    const [confirmStop, setConfirmStop] = useState(false);
    const [stopError, setStopError] = useState('');
    const [stopNotice, setStopNotice] = useState<string | null>(null);
    const [tab, setTab] = useState<DetailTab>('summary');

    const { data: balanceRes, isLoading: balanceLoading, isError: balanceError, refetch: retryBalance } = useQuery({
        enabled,
        queryKey: ['paper-trading', 'session', sessionId],
        queryFn: async () => {
            try {
                return requireApiSuccess(await paperTradingApi.getSession(sessionId), '세션 조회에 실패했습니다.');
            } catch (error) {
                if (isAxiosError(error) && error.response?.status === 404) return null;
                throw error;
            }
        },
        refetchInterval: 5000,
    });

    const { data: positionsRes, isError: positionsError, isLoading: positionsLoading, refetch: retryPositions } = useQuery({
        enabled,
        queryKey: ['paper-trading', 'session', sessionId, 'positions'],
        queryFn: async () => requireApiSuccess(await paperTradingApi.positions(sessionId, 'ALL'), '조회에 실패했습니다.'),
        refetchInterval: 5000,
    });

    const { data: ordersRes, isError: ordersError, isLoading: ordersLoading, refetch: retryOrders } = useQuery({
        enabled,
        queryKey: ['paper-trading', 'session', sessionId, 'orders'],
        queryFn: async () => requireApiSuccess(await paperTradingApi.orders(sessionId, 0), '조회에 실패했습니다.'),
        refetchInterval: 10000,
    });

    const { data: chartRes, isError: chartError, isLoading: chartLoading, refetch: retryChart } = useQuery({
        enabled,
        queryKey: ['paper-trading', 'session', sessionId, 'chart'],
        queryFn: async () => requireApiSuccess(await paperTradingApi.chart(sessionId), '조회에 실패했습니다.'),
        refetchInterval: 60000,
    });

    const { data: strategyLogsRes, isError: strategyLogsError, isLoading: strategyLogsLoading, refetch: retryStrategyLogs } = useQuery({
        enabled,
        queryKey: ['logs', 'strategy', 'paper', sessionId],
        queryFn: async () => requireApiSuccess(await logApi.strategyLogs(0, 20, 'PAPER', Number(sessionId)), '조회에 실패했습니다.'),
        refetchInterval: 10000,
    });

    const stopMutation = useMutation({
        mutationFn: () => stopUnprotectedPaperSession(id),
        onError: error => setStopError(apiErrorMessage(error, '세션 중단에 실패했습니다.')),
        onSuccess: (res) => {
            queryClient.invalidateQueries({ queryKey: ['paper-trading'] });
            // v1.153 G: 청산 대기가 남았거나 대기 수를 모르면 이 화면에 머물러 결과(대기 수·확정 아님)를 보인다. 정산 완료면 종전대로 목록으로.
            const r = res?.data as PaperStopResult | undefined;
            if (r?.pendingCloseCount === 0) {
                router.push('/paper-trading');
            } else {
                setStopNotice(stopResultText(r, 'single'));
            }
        },
    });

    const balance = balanceRes?.data;
    const allPositions = (positionsRes?.data as unknown as (PaperPosition & { status?: string; realizedPnl?: number; closedAt?: string; entryPrice?: number })[]) || [];
    // v1.150 §3-4: 청산 대기(CLOSING)는 아직 소유한 미정산 보유다 — 보유 표에 남기고 상태를 표시한다(종전에는 OPEN 만 걸러 사라졌다).
    const positions = allPositions.filter(p => !p.status || p.status === 'OPEN' || p.status === 'CLOSING');
    const closedPositions = allPositions.filter(p => p.status === 'CLOSED');
    const orders = ordersRes?.data as unknown as PageResponse<PaperOrder> | undefined;
    const isRunning = balance?.status === 'RUNNING';

    const chart = chartRes?.data as unknown as SessionChartResponse | undefined;
    const chartCandles = chart?.candles;
    const chartOrders = chart?.orders;

    // 매매 요약 통계 (chartOrders = 전체 체결 내역)
    const tradeSummary = (() => {
        if (!chartOrders || chartOrders.length === 0) return null;
        const buys = chartOrders.filter(o => o.side === 'BUY');
        const sells = chartOrders.filter(o => o.side === 'SELL');
        const totalFee = chartOrders.reduce((sum: number, o) => sum + Number(o.fee ?? 0), 0);
        const totalRealizedPnl = sells.reduce((sum: number, o) => sum + Number(o.realizedPnl ?? 0), 0);
        const winCount = sells.filter(o => Number(o.realizedPnl ?? 0) > 0).length;
        const winRate = sells.length > 0 ? (winCount / sells.length) * 100 : 0;
        return { buyCount: buys.length, sellCount: sells.length, totalFee, totalRealizedPnl, winCount, winRate };
    })();

    // Build chart data: merge order info into nearest candle point
    const toMs = (t: string | number | null | undefined) =>
        t ? (typeof t === 'number' ? t : new Date(t).getTime()) : null;
    const chartData = (() => {
        const candles: SessionChartPoint[] = chartCandles?.map(c => ({
            time: c.time,
            close: Number(c.close),
            buyOrder: null as SessionChartOrder | null,
            sellOrder: null as SessionChartOrder | null,
        })) ?? [];
        if (!chartOrders || candles.length === 0) return candles;
        for (const o of chartOrders) {
            const ms = toMs(o.filledAt);
            if (!ms) continue;
            // find nearest candle index
            let best = 0, bestDiff = Infinity;
            for (let i = 0; i < candles.length; i++) {
                const d = Math.abs(candles[i].time - ms);
                if (d < bestDiff) { bestDiff = d; best = i; }
            }
            if (o.side === 'BUY') candles[best].buyOrder = o;
            else candles[best].sellOrder = o;
        }
        return candles;
    })();

    if (isProtectedPaper(id)) {
        return (
            <div className="space-y-3 p-8 text-center text-slate-800 dark:text-slate-100">
                <p>보호 세션은 비열람 정책에 따라 숨김 처리됩니다.</p>
                <Link href="/paper-trading" className="text-sm font-semibold text-indigo-700 underline dark:text-indigo-300">
                    목록으로 돌아가기
                </Link>
            </div>
        );
    }

    if (balanceError) return <QueryFeedback label="세션 정보" retry={retryBalance} />;

    if (balanceLoading) {
        return (
            <div className="flex flex-col items-center justify-center p-20 text-slate-600 dark:text-slate-300 gap-4">
                <Loader2 className="w-8 h-8 animate-spin text-indigo-500" />
                <p>세션 정보 로딩 중...</p>
            </div>
        );
    }

    if (!enabled || !balance) {
        return (
            <div className="p-8 text-center">
                <p className="text-slate-600 dark:text-slate-300">세션을 찾을 수 없습니다.</p>
                <Link href="/paper-trading" className="text-indigo-600 hover:underline text-sm mt-2 inline-block">
                    목록으로 돌아가기
                </Link>
            </div>
        );
    }

    const pending = isPendingValuation(balance);
    const returnPct = pctOrNull(balance.totalReturnPct);
    const isPositive = (returnPct ?? 0) >= 0;

    return (
        <div className="space-y-6 animate-in fade-in duration-500">
            {confirmStop && (
                <ConfirmStopDialog
                    message="이 세션을 중단하시겠습니까? 보유 포지션의 청산을 요청합니다."
                    onClose={() => setConfirmStop(false)}
                    onConfirm={() => {
                        if (!enabled || !isRunning || stopMutation.isPending) return;
                        setConfirmStop(false);
                        setStopError('');
                        setStopNotice(null);
                        stopMutation.mutate();
                    }}
                />
            )}
            {stopError && <p role="alert" className="text-sm text-rose-800 dark:text-rose-200">{stopError}</p>}
            {stopNotice && (
                <div role="status" data-testid="paper-stop-result"
                    className="px-4 py-3 rounded-xl border text-sm font-medium bg-amber-50 text-amber-800 border-amber-200 dark:bg-amber-900/20 dark:text-amber-200 dark:border-amber-800">
                    {stopNotice}
                </div>
            )}
            <PageHeader
                title={`${balance.strategyName} · ${balance.coinPair}`}
                subtitle={`세션 #${sessionId} · ${balance.timeframe || '-'} · ${balance.startedAt ? format(new Date(balance.startedAt), 'yyyy.MM.dd HH:mm') + ' 시작' : ''}`}
                backHref="/paper-trading"
                backLabel="모의투자 목록"
                badge={<span className={cn(
                    'px-2 py-0.5 text-xs font-bold rounded-full',
                    isRunning
                        ? 'bg-emerald-50 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200'
                        : 'bg-[#f2f4f6] text-[#4e5968] dark:bg-[#20232d] dark:text-[#b0b8c5]'
                )}>
                    {isRunning ? '● 실행 중' : '○ 종료'}
                </span>}
                actions={isRunning ? (
                    <button
                        onClick={() => { if (!stopMutation.isPending) setConfirmStop(true); }}
                        aria-disabled={stopMutation.isPending}
                        className="flex items-center gap-2 px-4 py-2.5 bg-rose-600 hover:bg-rose-700 text-white text-sm font-bold rounded-xl transition-colors disabled:cursor-not-allowed"
                    >
                        {stopMutation.isPending ? <Loader2 className="w-4 h-4 animate-spin" /> : <Square className="w-4 h-4" fill="currentColor" />}
                        세션 중단
                    </button>
                ) : undefined}
            />

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <KpiMetricCard label="총 평가 자산"
                    value={pending || balance.totalAssetKrw === null ? PENDING_VALUATION_LABEL : `${krwOrDash(balance.totalAssetKrw)} KRW`}
                    tone={pending ? 'warning' : 'neutral'}
                    sub={returnPct === null ? '수익률 평가 불가' : `${isPositive ? '+' : ''}${returnPct.toFixed(2)}% · 초기 ${Number(balance.initialCapital).toLocaleString()} KRW`} />
                <KpiMetricCard label="실현 손익"
                    value={`${Number(balance.realizedPnl) >= 0 ? '+' : ''}${Number(balance.realizedPnl).toLocaleString()} KRW`}
                    tone={Number(balance.realizedPnl) > 0 ? 'positive' : Number(balance.realizedPnl) < 0 ? 'negative' : 'neutral'}
                    sub={`누적 수수료 ${Number(balance.totalFee).toLocaleString()} KRW`} />
                <KpiMetricCard label="가용 현금"
                    value={`${Number(balance.availableKrw).toLocaleString()} KRW`}
                    sub={`보유 자산 가치 ${krwOrDash(balance.positionValueKrw)}${balance.positionValueKrw !== null ? ' KRW' : ''}`} />
            </div>

            <SegmentTabs<DetailTab> active={tab} onChange={setTab} tabs={[
                { id: 'summary', label: '요약' },
                { id: 'positions', label: '포지션·주문', count: positions.length },
                { id: 'evidence', label: '판단 근거' },
                { id: 'settings', label: '설정·위험' },
            ]} />

            {tab === 'summary' && (<div className="space-y-6">
                <SessionEquityCurveCard detailKind="PAPER" sessionId={Number(sessionId)} />
            {/* Balance cards */}
            <div className="bg-white dark:bg-slate-900 rounded-2xl shadow-sm border border-slate-200 dark:border-slate-700 overflow-hidden">
                <div className="grid grid-cols-1 md:grid-cols-2 divide-y md:divide-y-0 md:divide-x divide-slate-100 dark:divide-slate-800">
                    <div className="p-6 md:p-8">
                        <div className="text-sm font-medium text-slate-600 dark:text-slate-300 mb-1">총 평가 자산</div>
                        <div className="text-3xl md:text-4xl font-extrabold text-slate-800 dark:text-slate-100 tracking-tight">
                            {pending || balance.totalAssetKrw === null ? PENDING_VALUATION_LABEL : krwOrDash(balance.totalAssetKrw)}
                            {!pending && balance.totalAssetKrw !== null && (
                                <span className="text-lg md:text-2xl text-slate-600 dark:text-slate-300 font-bold ml-1">KRW</span>
                            )}
                        </div>
                        {pending && (
                            <div className="mt-2 text-xs text-amber-700 dark:text-amber-400">
                                청산 대기 {balance.pendingCloseCount}건 — 유효 시세가 없어 현재 평가를 할 수 없습니다.
                                {balance.lastRecordedTotalKrw != null && (
                                    <> 마지막 기록 총자산 {krwOrDash(balance.lastRecordedTotalKrw)} KRW ({balance.lastRecordedNote ?? '기록 시각 미상, 현재 평가 아님'})</>
                                )}
                            </div>
                        )}
                        <div className="flex items-center gap-2 mt-4 text-sm font-medium">
                            {returnPct === null ? (
                                <span className="px-2 py-0.5 rounded-full bg-slate-100 text-slate-800 dark:bg-slate-950 dark:text-slate-200">수익률 평가 불가</span>
                            ) : (
                                <span className={cn(
                                    'px-2 py-0.5 rounded-full flex items-center gap-1',
                                    isPositive ? 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200' : 'bg-rose-100 text-rose-800 dark:bg-rose-950 dark:text-rose-200'
                                )}>
                                    {isPositive ? <TrendingUp className="w-3.5 h-3.5" /> : <TrendingDown className="w-3.5 h-3.5" />}
                                    {isPositive ? '+' : ''}{returnPct.toFixed(2)}%
                                </span>
                            )}
                            <span className="text-slate-600 dark:text-slate-300">
                                (수익금: {balance.unrealizedPnl === null ? '-' : `${Number(balance.unrealizedPnl) > 0 ? '+' : ''}${krwOrDash(balance.unrealizedPnl)} KRW`})
                            </span>
                        </div>
                    </div>
                    <div className="p-6 md:p-8 bg-slate-50/50 dark:bg-slate-800/50 space-y-4">
                        <div className="grid grid-cols-2 gap-4">
                            <div>
                                <div className="text-xs font-medium text-slate-600 dark:text-slate-300 mb-1 flex items-center gap-1">
                                    <Briefcase className="w-3.5 h-3.5" /> 보유 자산 가치
                                </div>
                                <div className="text-lg font-bold text-slate-700 dark:text-slate-200">
                                    {krwOrDash(balance.positionValueKrw)}
                                    {balance.positionValueKrw !== null && <span className="text-xs text-slate-600 dark:text-slate-300 ml-1">KRW</span>}
                                </div>
                            </div>
                            <div>
                                <div className="text-xs font-medium text-slate-600 dark:text-slate-300 mb-1 flex items-center gap-1">
                                    <Clock className="w-3.5 h-3.5" /> 가용 현금
                                </div>
                                <div className="text-lg font-bold text-slate-700 dark:text-slate-200">
                                    {Number(balance.availableKrw).toLocaleString()}
                                    <span className="text-xs text-slate-600 dark:text-slate-300 ml-1">KRW</span>
                                </div>
                            </div>
                        </div>
                        <div className="grid grid-cols-2 gap-4">
                            <div>
                                <div className="text-xs font-medium text-slate-600 dark:text-slate-300 mb-1 flex items-center gap-1">
                                    <DollarSign className="w-3.5 h-3.5" /> 실현 손익
                                </div>
                                <div className={cn(
                                    'text-lg font-bold leading-none',
                                    Number(balance.realizedPnl) >= 0 ? 'text-emerald-800 dark:text-emerald-200' : 'text-rose-800 dark:text-rose-200'
                                )}>
                                    {Number(balance.realizedPnl) >= 0 ? '+' : ''}{Number(balance.realizedPnl).toLocaleString()}
                                    <span className="text-xs text-slate-600 dark:text-slate-300 ml-1">KRW</span>
                                </div>
                            </div>
                            <div>
                                <div className="text-xs font-medium text-slate-600 dark:text-slate-300 mb-1 flex items-center gap-1">
                                    <Receipt className="w-3.5 h-3.5" /> 누적 수수료
                                </div>
                                <div className="text-lg font-bold text-slate-700 dark:text-slate-200 leading-none">
                                    {Number(balance.totalFee).toLocaleString()}
                                    <span className="text-xs text-slate-600 dark:text-slate-300 ml-1">KRW</span>
                                </div>
                            </div>
                        </div>
                        <div className="text-xs text-slate-600 dark:text-slate-300">
                            초기 자금: <strong className="text-slate-600 dark:text-slate-300">{Number(balance.initialCapital).toLocaleString()} KRW</strong>
                        </div>
                    </div>
                </div>
            </div>

            {/* Trade Summary */}
            {!chartError && tradeSummary && (
                <div className="bg-white dark:bg-slate-900 rounded-2xl shadow-sm border border-slate-200 dark:border-slate-700 overflow-hidden">
                    <div className="px-6 py-4 border-b border-slate-100 dark:border-slate-800 bg-slate-50/50 dark:bg-slate-800/50">
                        <h2 className="text-base font-bold text-slate-800 dark:text-slate-100">매매 요약</h2>
                    </div>
                    <div className="grid grid-cols-2 md:grid-cols-4 divide-y md:divide-y-0 md:divide-x divide-slate-100 dark:divide-slate-800">
                        {/* 매수/매도 횟수 */}
                        <div className="p-5 flex items-start gap-3">
                            <div className="mt-0.5 p-2 rounded-lg bg-indigo-50 dark:bg-indigo-900/30">
                                <ShoppingCart className="w-4 h-4 text-indigo-500" />
                            </div>
                            <div>
                                <div className="text-xs text-slate-600 dark:text-slate-300 mb-1">매수 / 매도</div>
                                <div className="text-lg font-extrabold text-slate-800 dark:text-slate-100 leading-none">
                                    <span className="text-emerald-600">{tradeSummary.buyCount}</span>
                                    <span className="text-slate-300 dark:text-slate-600 mx-1">/</span>
                                    <span className="text-rose-500">{tradeSummary.sellCount}</span>
                                    <span className="text-xs font-medium text-slate-600 dark:text-slate-300 ml-1">회</span>
                                </div>
                                <div className="text-xs text-slate-600 dark:text-slate-300 mt-1">
                                    총 {tradeSummary.buyCount + tradeSummary.sellCount}회 체결
                                </div>
                            </div>
                        </div>

                        {/* 누적 수수료 */}
                        <div className="p-5 flex items-start gap-3">
                            <div className="mt-0.5 p-2 rounded-lg bg-amber-50 dark:bg-amber-900/30">
                                <Receipt className="w-4 h-4 text-amber-500" />
                            </div>
                            <div>
                                <div className="text-xs text-slate-600 dark:text-slate-300 mb-1">누적 수수료</div>
                                <div className="text-lg font-extrabold text-slate-800 dark:text-slate-100 leading-none">
                                    {tradeSummary.totalFee.toLocaleString('ko-KR', { maximumFractionDigits: 0 })}
                                    <span className="text-xs font-medium text-slate-600 dark:text-slate-300 ml-1">KRW</span>
                                </div>
                                <div className="text-xs text-slate-600 dark:text-slate-300 mt-1">
                                    거래당 평균 {tradeSummary.buyCount + tradeSummary.sellCount > 0
                                        ? Math.round(tradeSummary.totalFee / (tradeSummary.buyCount + tradeSummary.sellCount)).toLocaleString()
                                        : 0} KRW
                                </div>
                            </div>
                        </div>

                        {/* 실현 손익 */}
                        <div className="p-5 flex items-start gap-3">
                            <div className={cn(
                                'mt-0.5 p-2 rounded-lg',
                                tradeSummary.totalRealizedPnl >= 0
                                    ? 'bg-emerald-50 dark:bg-emerald-900/30'
                                    : 'bg-rose-50 dark:bg-rose-900/30'
                            )}>
                                <DollarSign className={cn(
                                    'w-4 h-4',
                                    tradeSummary.totalRealizedPnl >= 0 ? 'text-emerald-500' : 'text-rose-500'
                                )} />
                            </div>
                            <div>
                                <div className="text-xs text-slate-600 dark:text-slate-300 mb-1">실현 손익 합계</div>
                                <div className={cn(
                                    'text-lg font-extrabold leading-none',
                                    tradeSummary.totalRealizedPnl >= 0 ? 'text-emerald-800 dark:text-emerald-200' : 'text-rose-800 dark:text-rose-200'
                                )}>
                                    {tradeSummary.totalRealizedPnl >= 0 ? '+' : ''}
                                    {tradeSummary.totalRealizedPnl.toLocaleString('ko-KR', { maximumFractionDigits: 0 })}
                                    <span className="text-xs font-medium text-slate-600 dark:text-slate-300 ml-1">KRW</span>
                                </div>
                                <div className="text-xs text-slate-600 dark:text-slate-300 mt-1">
                                    매도 {tradeSummary.sellCount}회 기준
                                </div>
                            </div>
                        </div>

                        {/* 승률 */}
                        <div className="p-5 flex items-start gap-3">
                            <div className={cn(
                                'mt-0.5 p-2 rounded-lg',
                                tradeSummary.winRate >= 50
                                    ? 'bg-emerald-50 dark:bg-emerald-900/30'
                                    : 'bg-slate-100 dark:bg-slate-800'
                            )}>
                                <Trophy className={cn(
                                    'w-4 h-4',
                                    tradeSummary.winRate >= 50 ? 'text-emerald-500' : 'text-slate-600 dark:text-slate-300'
                                )} />
                            </div>
                            <div className="flex-1 min-w-0">
                                <div className="text-xs text-slate-600 dark:text-slate-300 mb-1">승률</div>
                                <div className="text-lg font-extrabold text-slate-800 dark:text-slate-100 leading-none">
                                    {tradeSummary.winRate.toFixed(1)}
                                    <span className="text-xs font-medium text-slate-600 dark:text-slate-300 ml-0.5">%</span>
                                </div>
                                <div className="mt-2 h-1.5 rounded-full bg-slate-100 dark:bg-slate-800 overflow-hidden">
                                    <div
                                        className={cn(
                                            'h-full rounded-full transition-all duration-500',
                                            tradeSummary.winRate >= 50 ? 'bg-emerald-400' : 'bg-rose-400'
                                        )}
                                        style={{ width: `${tradeSummary.winRate}%` }}
                                    />
                                </div>
                                <div className="text-xs text-slate-600 dark:text-slate-300 mt-1">
                                    {tradeSummary.winCount}/{tradeSummary.sellCount}회 수익 실현
                                </div>
                            </div>
                        </div>
                    </div>
                </div>
            )}

            {/* Chart */}
            {(chartError || chartLoading) && (
                <QueryFeedback label="가격 차트" retry={chartError ? retryChart : undefined} />
            )}
            {!chartError && chartData.length > 0 && (() => {
                const CHART_HEIGHT = 300;
                const PX_PER_POINT = 14;
                const SCROLL_THRESHOLD = 60;
                const MAX_WIDTH = 4000;
                const needsScroll = chartData.length > SCROLL_THRESHOLD;
                const fixedWidth = needsScroll
                    ? Math.min(MAX_WIDTH, Math.max(800, chartData.length * PX_PER_POINT))
                    : undefined;

                const chartInner = (w?: number) => (
                    <ComposedChart
                        width={w}
                        height={CHART_HEIGHT}
                        data={chartData}
                        margin={{ top: 10, right: 20, bottom: 0, left: 10 }}
                    >
                        <CartesianGrid strokeDasharray="3 3" stroke="var(--dashboard-chart-grid)" />
                        <XAxis
                            dataKey="time"
                            type="number"
                            domain={['dataMin', 'dataMax']}
                            scale="time"
                            tickFormatter={(t) => format(new Date(t), 'MM/dd HH:mm')}
                            tick={{ fontSize: 11, fill: 'var(--dashboard-chart-text)' }}
                            tickCount={6}
                            minTickGap={40}
                        />
                        <YAxis
                            domain={['auto', 'auto']}
                            tickFormatter={(v) => Number(v).toLocaleString()}
                            tick={{ fontSize: 11, fill: 'var(--dashboard-chart-text)' }}
                            width={80}
                        />
                        <Tooltip content={<ChartTooltip />} />
                        <Line
                            type="monotone"
                            dataKey="close"
                            stroke="#6366f1"
                            strokeWidth={1.5}
                            dot={(props: ChartDotProps) => {
                                const { cx, cy, payload } = props;
                                if (!payload) return <g key={`no-dot-${cx}`} />;
                                if (payload.buyOrder) {
                                    return <circle key={`buy-dot-${cx}`} cx={cx} cy={cy} r={7} fill="#10b981" stroke="#fff" strokeWidth={2} />;
                                }
                                if (payload.sellOrder) {
                                    return <circle key={`sell-dot-${cx}`} cx={cx} cy={cy} r={7} fill="#f43f5e" stroke="#fff" strokeWidth={2} />;
                                }
                                return <g key={`empty-${cx}`} />;
                            }}
                            activeDot={{ r: 5, stroke: '#6366f1', strokeWidth: 2, fill: '#fff' }}
                            isAnimationActive={false}
                        />
                    </ComposedChart>
                );

                return (
                    <div className="bg-white dark:bg-slate-900 rounded-2xl shadow-sm border border-slate-200 dark:border-slate-700 overflow-hidden">
                        <div className="px-6 py-5 border-b border-slate-100 dark:border-slate-800 bg-slate-50/50 dark:bg-slate-800/50 flex flex-wrap items-center justify-between gap-2">
                            <h2 className="text-lg font-bold text-slate-800 dark:text-slate-100">가격 차트 (매수/매도 시점)</h2>
                            {needsScroll && (
                                <span className="text-xs text-slate-600 dark:text-slate-300">← 좌우 스크롤 →</span>
                            )}
                        </div>
                        <div className="p-4">
                            {needsScroll ? (
                                // 데이터가 많으면 고정 픽셀 너비로 가로 스크롤
                                <div className="overflow-x-auto">
                                    <div style={{ width: fixedWidth }}>
                                        {chartInner(fixedWidth)}
                                    </div>
                                </div>
                            ) : (
                                // 데이터가 적으면 컨테이너에 맞게 반응형
                                <div style={{ height: CHART_HEIGHT }}>
                                    <ResponsiveContainer width="100%" height="100%">
                                        {chartInner()}
                                    </ResponsiveContainer>
                                </div>
                            )}
                        </div>
                    </div>
                );
            })()}

            </div>)}

            {tab === 'positions' && (<div className="space-y-6">
            {positionsError || positionsLoading ? (
                <QueryFeedback label="포지션" retry={positionsError ? retryPositions : undefined} />
            ) : (<>
            {/* Positions */}
            <div className="bg-white dark:bg-slate-900 rounded-2xl shadow-sm border border-slate-200 dark:border-slate-700 overflow-hidden">
                <div className="px-6 py-5 border-b border-slate-100 dark:border-slate-800 bg-slate-50/50 dark:bg-slate-800/50 flex justify-between items-center">
                    <h2 className="text-lg font-bold text-slate-800 dark:text-slate-100">현재 보유 포지션</h2>
                    <span className="py-1 px-2.5 bg-indigo-50 text-indigo-800 dark:bg-indigo-950 dark:text-indigo-200 rounded-md text-xs font-bold border border-indigo-100">
                        {positions.length}개
                    </span>
                </div>
                <div className="overflow-x-auto">
                    <table className="w-full text-left text-sm text-slate-600 dark:text-slate-300">
                        <thead className="bg-slate-50 dark:bg-slate-800 border-b border-slate-100 dark:border-slate-700 text-xs font-semibold uppercase tracking-wider text-slate-600 dark:text-slate-300">
                            <tr>
                                <th className="px-6 py-4">코인</th>
                                <th className="px-6 py-4 text-right">보유 수량</th>
                                <th className="px-6 py-4 text-right">평균매수단가</th>
                                <th className="px-6 py-4 text-right">평가손익 (KRW)</th>
                                <th className="px-6 py-4 text-right">수익률</th>
                            </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                            {positions.length === 0 ? (
                                <tr>
                                    <td colSpan={5} className="px-6 py-10 text-center text-slate-600 dark:text-slate-300 bg-slate-50/50 dark:bg-slate-800/30">
                                        현재 보유 중인 포지션이 없습니다.
                                    </td>
                                </tr>
                            ) : positions.map(pos => (
                                <tr key={pos.id} className="hover:bg-slate-50/50 dark:hover:bg-slate-800/50 transition-colors">
                                    <td className="px-6 py-4 font-bold text-slate-800 dark:text-slate-100">
                                        {pos.coinPair.replace('KRW-', '')}
                                        {pos.status === 'CLOSING' && (
                                            <div className="text-[11px] font-medium text-amber-700 dark:text-amber-400">
                                                {positionStatusLabel(pos.status, isTrailingExit(pos.pendingExitReason) ? null : pos.pendingExitReason)}
                                                {isTrailingExit(pos.pendingExitReason) && <> <ExitReason reason={pos.pendingExitReason} /></>}
                                                {pos.exitDecidedAt ? ` · 판단 ${format(new Date(pos.exitDecidedAt), 'MM.dd HH:mm')}` : ' · 판단 시각 미상'}
                                            </div>
                                        )}
                                    </td>
                                    <td className="px-6 py-4 text-right font-medium">{Number(pos.quantity).toFixed(8)}</td>
                                    <td className="px-6 py-4 text-right font-medium">{Number(pos.avgEntryPrice).toLocaleString()}</td>
                                    <td className="px-6 py-4 text-right font-medium">{krwOrDash(pos.unrealizedPnl)}</td>
                                    <td className="px-6 py-4 text-right">
                                        {pos.unrealizedPnlPct === null || pos.unrealizedPnlPct === undefined ? (
                                            <span className="inline-flex items-center px-2 py-0.5 rounded-full text-xs font-semibold bg-slate-100 text-slate-800 dark:bg-slate-950 dark:text-slate-200">평가 불가</span>
                                        ) : (
                                            <span className={cn(
                                                'inline-flex items-center gap-1 font-semibold px-2 py-0.5 rounded-full text-xs',
                                                Number(pos.unrealizedPnlPct) >= 0
                                                    ? 'bg-emerald-50 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200 border border-emerald-100'
                                                    : 'bg-rose-50 text-rose-800 dark:bg-rose-950 dark:text-rose-200 border border-rose-100'
                                            )}>
                                                {Number(pos.unrealizedPnlPct) > 0 ? '+' : ''}{Number(pos.unrealizedPnlPct).toFixed(2)}%
                                            </span>
                                        )}
                                    </td>
                                </tr>
                            ))}
                        </tbody>
                    </table>
                </div>
            </div>

            {/* 종료된 거래 이력 */}
            {closedPositions.length > 0 && (
                <div className="bg-white dark:bg-slate-900 rounded-2xl shadow-sm border border-slate-200 dark:border-slate-700 overflow-hidden">
                    <div className="px-6 py-5 border-b border-slate-100 dark:border-slate-800 bg-slate-50/50 dark:bg-slate-800/50 flex justify-between items-center">
                        <h2 className="text-lg font-bold text-slate-800 dark:text-slate-100">종료된 거래 이력</h2>
                        <span className="py-1 px-2.5 bg-slate-100 text-slate-800 dark:bg-slate-950 dark:text-slate-200 rounded-md text-xs font-bold border border-slate-200">{closedPositions.length}건</span>
                    </div>
                    <div className="overflow-x-auto">
                        <table className="w-full text-left text-sm text-slate-600 dark:text-slate-300">
                            <thead className="bg-slate-50 dark:bg-slate-800 border-b border-slate-100 dark:border-slate-700 text-xs font-semibold uppercase tracking-wider text-slate-600 dark:text-slate-300">
                                <tr>
                                    <th className="px-6 py-4">코인</th>
                                    <th className="px-6 py-4 text-right">진입가</th>
                                    <th className="px-6 py-4 text-right">수량</th>
                                    <th className="px-6 py-4 text-right">실현 손익</th>
                                    <th className="px-6 py-4 text-right">수익률</th>
                                    <th className="px-6 py-4">진입 시각</th>
                                    <th className="px-6 py-4">청산 시각</th>
                                </tr>
                            </thead>
                            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                                {closedPositions.map(pos => {
                                    const pnl = Number(pos.realizedPnl ?? 0);
                                    const avgPrice = Number(pos.avgEntryPrice ?? 0);
                                    const qty = Number(pos.quantity ?? 0);
                                    const costBasis = avgPrice * qty;
                                    const pnlPct = costBasis > 0 ? (pnl / costBasis * 100) : 0;
                                    return (
                                        <tr key={pos.id} className="hover:bg-slate-50/50 dark:hover:bg-slate-800/50 transition-colors">
                                            <td className="px-6 py-4 font-bold text-slate-800 dark:text-slate-100">{pos.coinPair.replace('KRW-', '')}</td>
                                            <td className="px-6 py-4 text-right font-medium">{avgPrice.toLocaleString()}</td>
                                            <td className="px-6 py-4 text-right font-medium">{qty.toFixed(8)}</td>
                                            <td className={cn('px-6 py-4 text-right font-bold', pnl >= 0 ? 'text-emerald-800 dark:text-emerald-200' : 'text-rose-800 dark:text-rose-200')}>
                                                {pnl >= 0 ? '+' : ''}{pnl.toLocaleString(undefined, { maximumFractionDigits: 0 })}
                                            </td>
                                            <td className="px-6 py-4 text-right">
                                                <span className={cn('inline-flex items-center font-semibold px-2 py-0.5 rounded-full text-xs', pnlPct >= 0 ? 'bg-emerald-50 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200 border border-emerald-100' : 'bg-rose-50 text-rose-800 dark:bg-rose-950 dark:text-rose-200 border border-rose-100')}>
                                                    {pnlPct >= 0 ? '+' : ''}{pnlPct.toFixed(2)}%
                                                </span>
                                            </td>
                                            <td className="px-6 py-4 text-xs text-slate-600 dark:text-slate-300">{pos.openedAt ? new Date(pos.openedAt).toLocaleString() : '-'}</td>
                                            <td className="px-6 py-4 text-xs text-slate-600 dark:text-slate-300">{pos.closedAt ? new Date(pos.closedAt).toLocaleString() : '-'}</td>
                                        </tr>
                                    );
                                })}
                            </tbody>
                        </table>
                    </div>
                </div>
            )}

            </>)}

            {ordersError || ordersLoading ? (
                <QueryFeedback label="체결 내역" retry={ordersError ? retryOrders : undefined} />
            ) : (<>
            {/* Orders */}
            <div className="bg-white dark:bg-slate-900 rounded-2xl shadow-sm border border-slate-200 dark:border-slate-700 overflow-hidden">
                <div className="px-6 py-5 border-b border-slate-100 dark:border-slate-800 bg-slate-50/50 dark:bg-slate-800/50">
                    <h2 className="text-lg font-bold text-slate-800 dark:text-slate-100">체결 내역</h2>
                </div>
                <div className="p-6">
                    {(orders?.content?.length ?? 0) > 0 ? (
                        <ul className="divide-y divide-slate-100 dark:divide-slate-800 border border-slate-100 dark:border-slate-800 rounded-xl">
                            {orders!.content.map((ord: PaperOrder) => (
                                <li key={ord.id} className="p-4 flex flex-wrap items-center justify-between gap-3 hover:bg-slate-50 dark:hover:bg-slate-800/50 transition-colors">
                                    <div className="flex items-center gap-4 min-w-0">
                                        <span className={cn(
                                            'w-12 h-12 shrink-0 flex items-center justify-center rounded-xl font-bold text-xs',
                                            ord.side === 'BUY' ? 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200' : 'bg-rose-100 text-rose-800 dark:bg-rose-950 dark:text-rose-200'
                                        )}>
                                            {ord.side === 'BUY' ? '매수' : '매도'}
                                        </span>
                                        <div className="min-w-0">
                                            <div className="font-bold text-slate-800 dark:text-slate-100">{ord.coinPair}</div>
                                            <div className="text-xs text-slate-600 dark:text-slate-300 mt-0.5">
                                                {new Date(ord.filledAt ?? ord.createdAt).toLocaleString()} 체결
                                            </div>
                                            {ord.signalReason && (
                                                <div className="text-xs text-indigo-500 mt-0.5 truncate max-w-xs" title={ord.signalReason}>
                                                    <ExitReason reason={ord.signalReason} />
                                                </div>
                                            )}
                                        </div>
                                    </div>
                                    <div className="text-right shrink-0 space-y-0.5">
                                        {ord.side === 'BUY' ? (
                                            <>
                                                <div className="font-bold text-slate-700 dark:text-slate-200">{Number(ord.price).toLocaleString()} KRW</div>
                                                <div className="text-xs text-slate-600 dark:text-slate-300">수량: {Number(ord.quantity).toFixed(6)}</div>
                                                <div className="text-xs text-slate-600 dark:text-slate-300">수수료: {Number(ord.fee ?? 0).toLocaleString()} KRW</div>
                                            </>
                                        ) : (
                                            <>
                                                <div className="text-xs text-slate-600 dark:text-slate-300">
                                                    매수가 <span className="font-medium text-slate-600 dark:text-slate-300">{Number(ord.buyPrice ?? 0).toLocaleString()}</span>
                                                    {' → '}
                                                    매도가 <span className="font-medium text-slate-600 dark:text-slate-300">{Number(ord.price).toLocaleString()}</span> KRW
                                                </div>
                                                <div className="text-xs text-slate-600 dark:text-slate-300">수량: {Number(ord.quantity).toFixed(6)} · 수수료: {Number(ord.fee ?? 0).toLocaleString()} KRW</div>
                                                {ord.realizedPnl != null && (
                                                    <div className={cn(
                                                        'text-sm font-bold',
                                                        Number(ord.realizedPnl) >= 0 ? 'text-emerald-800 dark:text-emerald-200' : 'text-rose-800 dark:text-rose-200'
                                                    )}>
                                                        {Number(ord.realizedPnl) >= 0 ? '+' : ''}{Number(ord.realizedPnl).toLocaleString()} KRW
                                                        <span className="text-xs font-semibold ml-1">
                                                            ({Number(ord.realizedPnlPct) >= 0 ? '+' : ''}{Number(ord.realizedPnlPct ?? 0).toFixed(2)}%)
                                                        </span>
                                                    </div>
                                                )}
                                            </>
                                        )}
                                    </div>
                                </li>
                            ))}
                        </ul>
                    ) : (
                        <div className="text-center py-10 text-slate-600 dark:text-slate-300">체결된 내역이 없습니다.</div>
                    )}
                </div>
            </div>

            </>)}

            </div>)}

            {tab === 'evidence' && (<div className="space-y-6">
                <DecisionEvidenceCard detailKind="PAPER" sessionId={Number(sessionId)} />
            {/* Strategy Logs */}
            {strategyLogsError || strategyLogsLoading ? (
                <QueryFeedback label="전략 로그" retry={strategyLogsError ? retryStrategyLogs : undefined} />
            ) : (
                <StrategyLogAccordion
                    logs={(strategyLogsRes?.data as unknown as PageResponse<StrategyLogEntry> | undefined)?.content}
                />
            )}
            </div>)}

            {tab === 'settings' && (<div className="space-y-6">
            <SessionConfigSummary
                kind="PAPER"
                session={{
                    strategyParams: balance.strategyParams,
                    maxHoldHours: balance.maxHoldHours,
                    stopLossPct: balance.stopLossPct,
                    investRatio: balance.investRatio,
                }}
            />


            </div>)}
        </div>
    );
}


function QueryFeedback({ label, retry }: { label: string; retry?: () => unknown }) {
    return (
        <div className="space-y-2 rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-700 dark:bg-slate-900">
            {retry ? (
                <>
                    <p role="alert" className="text-rose-800 dark:text-rose-200">{label} 조회에 실패했습니다.</p>
                    <button type="button" onClick={() => void retry()} className="text-sm font-semibold text-indigo-700 underline dark:text-indigo-300">재시도</button>
                </>
            ) : (
                <p role="status" className="text-slate-700 dark:text-slate-200">{label} 불러오는 중…</p>
            )}
        </div>
    );
}
