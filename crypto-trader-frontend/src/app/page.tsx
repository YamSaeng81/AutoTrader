'use client';

import { useQuery } from '@tanstack/react-query';
import { EntryPauseNotice } from '@/components/trading/EntryPauseNotice';
import {
    useTradingStatus, useTradingSessions, useExchangeHealth,
    usePositions, useOrders, useStrategies, usePaperSessions,
} from '@/hooks';
import { accountApi, tradingApi, settingsApi } from '@/lib/api';
import type { BenchmarkAlpha } from '@/lib/api';
import type { SystemMetrics, PerformanceSummary, AccountSummary } from '@/lib/types';
import { formatKrwAmount as fmt, getDashboardSummary } from '@/lib/dashboardSummary';
import { fmtOrderQuantity } from '@/lib/utils';
import {
    Activity, AlertTriangle, CheckCircle, Cpu, Database,
    DollarSign, HardDrive, MemoryStick, Server, TrendingDown,
    TrendingUp, Zap,
} from 'lucide-react';
import {
    BarChart, Bar, XAxis, YAxis, CartesianGrid,
    Tooltip, ResponsiveContainer, PieChart, Pie, Cell,
} from 'recharts';

// ─── 포맷 헬퍼 ───────────────────────────────────────────────────────────────
const fmtTime = (iso: string) =>
    new Date(iso).toLocaleTimeString('ko-KR', { hour: '2-digit', minute: '2-digit', second: '2-digit' });

const PIE_COLORS = ['#6366f1', '#22c55e', '#f59e0b', '#ef4444', '#8b5cf6', '#06b6d4', '#ec4899'];

const CHART_TOOLTIP_TEXT_STYLE = { color: 'var(--dashboard-chart-text)' };
const CHART_TOOLTIP_STYLE = {
    ...CHART_TOOLTIP_TEXT_STYLE,
    background: 'var(--dashboard-chart-surface)',
    border: '1px solid var(--dashboard-chart-grid)',
    borderRadius: 8,
    fontSize: 12,
};

// ─── 신호등 색상 ──────────────────────────────────────────────────────────────
function gaugeColor(pct: number) {
    if (pct < 60) return { bar: 'bg-emerald-500', text: 'text-emerald-700 dark:text-emerald-400', label: 'text-emerald-700 dark:text-emerald-400', ring: 'border-emerald-500/40' };
    if (pct < 85) return { bar: 'bg-amber-400',   text: 'text-amber-700 dark:text-amber-400',   label: 'text-amber-700 dark:text-amber-400',   ring: 'border-amber-400/40' };
    return              { bar: 'bg-red-500',       text: 'text-red-700 dark:text-red-400',     label: 'text-red-700 dark:text-red-400',     ring: 'border-red-500/40' };
}

// ─── 퀵 서머리 카드 ───────────────────────────────────────────────────────────
const SUMMARY_TONE_CLASSES = {
    positive: 'text-emerald-700 dark:text-emerald-400',
    negative: 'text-red-700 dark:text-red-400',
    warning: 'text-amber-700 dark:text-amber-400',
    active: 'text-indigo-700 dark:text-indigo-400',
};

function SummaryCard({
    title, value, sub, icon, tone,
}: {
    title: string; icon: React.ReactNode;
} & ReturnType<typeof getDashboardSummary>['account']) {
    const colorClass = tone ? SUMMARY_TONE_CLASSES[tone] : 'text-slate-900 dark:text-slate-100';
    return (
        <div className="bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-xl p-5 flex flex-col gap-3">
            <div className="flex items-center justify-between">
                <p className="text-xs font-medium text-slate-600 dark:text-slate-400">{title}</p>
                <span className="text-slate-600 dark:text-slate-400">{icon}</span>
            </div>
            <p className={`text-2xl font-bold tracking-tight ${colorClass}`}>{value}</p>
            {sub && <p className="text-xs text-slate-600 dark:text-slate-400">{sub}</p>}
        </div>
    );
}

// ─── 벤치마크 대비 알파 ───────────────────────────────────────────────────────
// 절대 수익률만 보면 "잘하고 있는지" 판정이 불가능하다 — 시장이 −10%일 때의 −3%는
// 좋은 성적이고, 시장이 +10%일 때의 −3%는 나쁜 성적이다. 이 비교가 없어서 수개월간
// 판정 자체를 못 했으므로 대시보드 상단에 고정 노출한다. (2026-08-07 신설)
function BenchmarkAlphaPanel({ alpha }: { alpha: BenchmarkAlpha | null }) {
    if (!alpha) return null;

    if (!alpha.available) {
        return (
            <div className="bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-xl p-5">
                <div className="flex items-center gap-2 mb-2">
                    <TrendingUp className="w-4 h-4 text-indigo-700 dark:text-indigo-400" />
                    <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-200">벤치마크 대비 알파</h2>
                </div>
                <p className="text-sm text-slate-600 dark:text-slate-400">{alpha.reason ?? '측정할 수 없습니다.'}</p>
            </div>
        );
    }

    const sys = alpha.system;
    const a = alpha.alpha;
    const vsAlt = a?.vsAltAvgPct ?? null;
    const beating = vsAlt !== null && vsAlt > 0;
    const pctStr = (v: number | null | undefined) =>
        v === null || v === undefined ? '—' : `${v >= 0 ? '+' : ''}${v.toFixed(2)}%`;

    return (
        <div className={`bg-white dark:bg-slate-800 border rounded-xl p-5 ${beating ? 'border-emerald-600/50' : 'border-red-600/50'}`}>
            <div className="flex items-center gap-2 mb-4 flex-wrap">
                <TrendingUp className="w-4 h-4 text-indigo-700 dark:text-indigo-400" />
                <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-200">벤치마크 대비 알파</h2>
                <span className="text-xs text-slate-600 dark:text-slate-400">
                    같은 기간 그냥 사서 들고 있었을 때와 비교
                </span>
                {alpha.periodStart && (
                    <span className="ml-auto text-xs text-slate-600 dark:text-slate-400">
                        기준: {new Date(alpha.periodStart).toLocaleString('ko-KR')}부터
                    </span>
                )}
            </div>

            <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-4">
                <div>
                    <p className="text-xs text-slate-600 dark:text-slate-400 mb-1">시스템 전체</p>
                    <p className={`text-2xl font-bold ${(sys?.totalReturnPct ?? 0) >= 0 ? 'text-emerald-700 dark:text-emerald-400' : 'text-red-700 dark:text-red-400'}`}>
                        {pctStr(sys?.totalReturnPct)}
                    </p>
                    <p className="text-xs text-slate-600 dark:text-slate-400 mt-0.5">
                        실전 {sys?.liveSessions ?? 0} · 동적 {sys?.dynamicSessions ?? 0} 세션
                    </p>
                </div>
                <div>
                    <p className="text-xs text-slate-600 dark:text-slate-400 mb-1">알트 평균 보유</p>
                    <p className="text-2xl font-bold text-slate-700 dark:text-slate-300">{pctStr(a?.altAvgReturnPct)}</p>
                </div>
                <div>
                    <p className="text-xs text-slate-600 dark:text-slate-400 mb-1">BTC 보유</p>
                    <p className="text-2xl font-bold text-slate-700 dark:text-slate-300">{pctStr(a?.btcReturnPct)}</p>
                </div>
                <div>
                    <p className="text-xs text-slate-600 dark:text-slate-400 mb-1">알파 (vs 알트평균)</p>
                    <p className={`text-2xl font-bold ${beating ? 'text-emerald-700 dark:text-emerald-400' : 'text-red-700 dark:text-red-400'}`}>
                        {pctStr(vsAlt)}
                    </p>
                    <p className="text-xs text-slate-600 dark:text-slate-400 mt-0.5">
                        {vsAlt === null ? '판정 불가' : beating ? '시장을 이기는 중' : '시장보다 못함'}
                    </p>
                </div>
            </div>

            <div className="flex flex-wrap gap-2 pt-3 border-t border-slate-200 dark:border-slate-700">
                {(alpha.benchmark ?? []).map(b => (
                    <span
                        key={b.coinPair}
                        className="text-xs px-2 py-1 rounded bg-slate-50 dark:bg-slate-900/60 border border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-400"
                    >
                        {b.coinPair.replace('KRW-', '')}{' '}
                        <span className={
                            b.returnPct === null ? 'text-slate-600 dark:text-slate-400'
                                : b.returnPct >= 0 ? 'text-emerald-700 dark:text-emerald-400' : 'text-red-700 dark:text-red-400'
                        }>
                            {b.returnPct === null ? '데이터 없음' : pctStr(b.returnPct)}
                        </span>
                    </span>
                ))}
            </div>
        </div>
    );
}

// ─── 리소스 게이지 바 ─────────────────────────────────────────────────────────
function ResourceGauge({ label, pct, detail, icon }: { label: string; pct: number; detail: string; icon: React.ReactNode }) {
    const c = gaugeColor(pct);
    return (
        <div className={`bg-slate-50 dark:bg-slate-800/60 border ${c.ring} rounded-lg p-4 space-y-2`}>
            <div className="flex items-center justify-between">
                <div className="flex items-center gap-2 text-slate-700 dark:text-slate-300">
                    <span className={c.text}>{icon}</span>
                    <span className="text-xs font-semibold">{label}</span>
                </div>
                <span className={`text-sm font-bold ${c.label}`}>
                    {pct < 0 ? 'N/A' : `${pct.toFixed(1)}%`}
                </span>
            </div>
            <div className="w-full bg-slate-200 dark:bg-slate-700 rounded-full h-2">
                <div
                    className={`h-2 rounded-full transition-all duration-500 ${c.bar}`}
                    style={{ width: pct < 0 ? '0%' : `${Math.min(100, pct)}%` }}
                />
            </div>
            <p className="text-[11px] text-slate-600 dark:text-slate-400">{detail}</p>
        </div>
    );
}

// ─── 시스템 상태 배지 ─────────────────────────────────────────────────────────
function StatusBadge({ health, metrics }: { health: string | undefined; metrics: SystemMetrics | null }) {
    const isWarning =
        health === 'DEGRADED' || health === 'DOWN' ||
        (metrics && (metrics.cpuUsagePct > 85 || metrics.memUsagePct > 90 || metrics.diskUsagePct > 90));

    if (isWarning) {
        return (
            <div className="flex items-center gap-1.5 px-2.5 py-1 bg-amber-500/10 border border-amber-500/30 rounded-lg">
                <AlertTriangle className="w-3.5 h-3.5 text-amber-700 dark:text-amber-400" />
                <span className="text-xs font-semibold text-amber-700 dark:text-amber-400">Warning</span>
            </div>
        );
    }
    return (
        <div className="flex items-center gap-1.5 px-2.5 py-1 bg-emerald-500/10 border border-emerald-500/30 rounded-lg">
            <CheckCircle className="w-3.5 h-3.5 text-emerald-700 dark:text-emerald-400" />
            <span className="text-xs font-semibold text-emerald-700 dark:text-emerald-400">Normal</span>
        </div>
    );
}

// ─── 메인 ────────────────────────────────────────────────────────────────────
export default function DashboardPage() {
    // ── 데이터 페칭 ──────────────────────────────────────────────────────────
    const trading = useTradingStatus();
    const live = useTradingSessions();
    const paper = usePaperSessions();
    const health = useExchangeHealth();
    const { data: positions = [] } = usePositions();
    const { data: ordersPage } = useOrders(0, 8);
    const strategies = useStrategies();

    const accountQuery = useQuery<AccountSummary>({
        queryKey: ['account-summary'],
        queryFn: async () => {
            const res = await accountApi.summary();
            if (!res.success || !res.data) throw new Error('계좌 조회 실패');
            return res.data;
        },
        refetchInterval: 30000,
    });

    const performance = useQuery<PerformanceSummary>({
        queryKey: ['live-performance'],
        queryFn: async () => {
            const res = await tradingApi.getPerformance();
            if (!res.success || !res.data) throw new Error('실전 성과 조회 실패');
            return res.data;
        },
        refetchInterval: 10000,
    });

    const { data: alpha = null } = useQuery<BenchmarkAlpha | null>({
        queryKey: ['benchmark-alpha'],
        queryFn: async () => {
            const res = await tradingApi.getBenchmarkAlpha();
            return (res.success && res.data) ? res.data : null;
        },
        refetchInterval: 60000,
    });

    const { data: metrics = null } = useQuery<SystemMetrics | null>({
        queryKey: ['system-metrics'],
        queryFn: async () => {
            const res = await settingsApi.systemMetrics();
            return (res.success && res.data) ? res.data : null;
        },
        refetchInterval: 10000,
    });

    // ── 계산 ─────────────────────────────────────────────────────────────────
    const summary = getDashboardSummary({ account: accountQuery, trading, live, performance, paper, strategies, health });
    const { data: account } = accountQuery;
    const { data: livePerfRaw } = performance;

    // 실전 세션별 수익률 바 차트
    const perfChartData = (livePerfRaw?.sessions ?? []).flatMap(s => s.returnRatePct == null ? [] : [{
        name: `${s.strategyType} / ${s.coinPair}`,
        returnPct: Number(s.returnRatePct.toFixed(2)),
        status: s.status,
    }]);
    const CHART_BAR_WIDTH = 72; // 세션 1개당 픽셀 폭
    const chartScrollWidth = Math.max(500, perfChartData.length * CHART_BAR_WIDTH);

    // 자산 배분 파이
    const pieData = (() => {
        if (!account?.totalAssetKrw) return [];
        const data: { name: string; value: number }[] = [];
        if ((account.totalKrwBalance ?? 0) > 0)
            data.push({ name: 'KRW', value: account.totalKrwBalance! });
        (account.holdings ?? []).forEach(h => {
            if (h.evalValue > 0) data.push({ name: h.currency, value: h.evalValue });
        });
        return data;
    })();

    const recentOrders = ordersPage?.content ?? [];

    // ── 렌더 ─────────────────────────────────────────────────────────────────
    return (
        <div className="space-y-8 animate-in fade-in duration-500 max-w-[1600px]">
            <EntryPauseNotice />

            {/* ━━━ 페이지 헤더 ━━━ */}
            <div className="flex items-center justify-between flex-wrap gap-3">
                <div>
                    <h1 className="text-2xl font-bold text-slate-900 dark:text-slate-100 tracking-tight">대시보드</h1>
                    <p className="text-sm text-slate-600 dark:text-slate-400 mt-0.5">실시간 운용 현황 · 자동 갱신</p>
                </div>
                {health.isSuccess && health.data && <StatusBadge health={health.data.status} metrics={metrics} />}
            </div>

            {/* ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
                ① 상단: 퀵 서머리 카드 (4개)
            ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━ */}
            <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
                <SummaryCard title="운용 자산 총액" {...summary.account} icon={<DollarSign className="w-4 h-4" />} />
                <SummaryCard
                    title="실전 총 손익"
                    {...summary.livePnl}
                    icon={summary.livePnl.tone === 'negative'
                        ? <TrendingDown className="w-4 h-4" />
                        : <TrendingUp className="w-4 h-4" />}
                />
                <SummaryCard title="활성 전략 수" {...summary.active} icon={<Activity className="w-4 h-4" />} />
                <SummaryCard title="시스템 상태" {...summary.health} icon={<Zap className="w-4 h-4" />} />
            </div>

            {/* ━━━ 벤치마크 대비 알파 ━━━ */}
            <BenchmarkAlphaPanel alpha={alpha} />

            {/* ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
                ② 중앙: 성과 시각화 (차트)
            ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━ */}
            <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">

                {/* 실전 세션별 수익률 바 차트 (2/3 너비, 좌우 스크롤) */}
                <div className="lg:col-span-2 bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-xl p-5">
                    <div className="flex items-center gap-2 mb-5">
                        <TrendingUp className="w-4 h-4 text-indigo-700 dark:text-indigo-400" />
                        <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-200">실전 세션별 수익률</h2>
                        {perfChartData.length > 0 && (
                            <span className="ml-auto text-xs text-slate-600 dark:text-slate-400">
                                {perfChartData.length}개 세션
                                {perfChartData.length > 6 && ' · 좌우 스크롤'}
                            </span>
                        )}
                    </div>

                    {perfChartData.length === 0 ? (
                        <div className="h-52 flex items-center justify-center text-slate-600 dark:text-slate-400 text-sm">
                            실전 세션이 없습니다.
                        </div>
                    ) : (
                        <div className="overflow-x-auto">
                            <div style={{ width: chartScrollWidth, minWidth: '100%' }}>
                                <BarChart
                                    width={chartScrollWidth}
                                    height={220}
                                    data={perfChartData}
                                    margin={{ top: 8, right: 16, left: 8, bottom: 36 }}
                                >
                                    <CartesianGrid strokeDasharray="3 3" stroke="var(--dashboard-chart-grid)" vertical={false} />
                                    <XAxis
                                        dataKey="name"
                                        tick={{ fontSize: 10, fill: 'var(--dashboard-chart-text)' }}
                                        tickLine={false} axisLine={false}
                                        angle={-25} textAnchor="end" interval={0}
                                    />
                                    <YAxis
                                        tickFormatter={v => `${v}%`}
                                        tick={{ fontSize: 10, fill: 'var(--dashboard-chart-text)' }}
                                        tickLine={false} axisLine={false}
                                    />
                                    <Tooltip
                                        cursor={{ fill: 'var(--dashboard-chart-grid)', opacity: 0.35 }}
                                        formatter={(v) => [`${(v as number) >= 0 ? '+' : ''}${v}%`, '수익률']}
                                        contentStyle={CHART_TOOLTIP_STYLE}
                                        itemStyle={CHART_TOOLTIP_TEXT_STYLE}
                                        labelStyle={CHART_TOOLTIP_TEXT_STYLE}
                                    />
                                    <Bar
                                        dataKey="returnPct"
                                        name="수익률"
                                        radius={[4, 4, 0, 0]}
                                        maxBarSize={52}
                                    >
                                        {perfChartData.map((entry, i) => (
                                            <Cell
                                                key={i}
                                                fill={entry.returnPct >= 0 ? '#6366f1' : '#ef4444'}
                                            />
                                        ))}
                                    </Bar>
                                </BarChart>
                            </div>
                        </div>
                    )}
                </div>

                {/* 자산 배분 파이 차트 (1/3 너비) */}
                <div className="bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-xl p-5">
                    <div className="flex items-center gap-2 mb-4">
                        <Database className="w-4 h-4 text-indigo-700 dark:text-indigo-400" />
                        <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-200">자산 배분 현황</h2>
                    </div>

                    {pieData.length === 0 ? (
                        <div className="h-48 flex items-center justify-center text-slate-600 dark:text-slate-400 text-sm">
                            계좌 정보 없음
                        </div>
                    ) : (
                        <>
                            <ResponsiveContainer width="100%" height={180}>
                                <PieChart>
                                    <Pie
                                        data={pieData} cx="50%" cy="50%"
                                        innerRadius={48} outerRadius={72}
                                        paddingAngle={2} dataKey="value" stroke="var(--dashboard-chart-surface)"
                                    >
                                        {pieData.map((_, i) => (
                                            <Cell key={i} fill={PIE_COLORS[i % PIE_COLORS.length]} />
                                        ))}
                                    </Pie>
                                    <Tooltip
                                        formatter={(v) => [`${fmt(v as number)} KRW`]}
                                        contentStyle={CHART_TOOLTIP_STYLE}
                                        itemStyle={CHART_TOOLTIP_TEXT_STYLE}
                                        labelStyle={CHART_TOOLTIP_TEXT_STYLE}
                                    />
                                </PieChart>
                            </ResponsiveContainer>
                            <div className="space-y-1.5 mt-1">
                                {pieData.map((d, i) => (
                                    <div key={d.name} className="flex items-center justify-between text-xs">
                                        <span className="flex items-center gap-1.5">
                                            <span className="w-2 h-2 rounded-full" style={{ background: PIE_COLORS[i % PIE_COLORS.length] }} />
                                            <span className="text-slate-700 dark:text-slate-300">{d.name}</span>
                                        </span>
                                        <span className="text-slate-600 dark:text-slate-400">
                                            {((d.value / (account?.totalAssetKrw ?? 1)) * 100).toFixed(1)}%
                                        </span>
                                    </div>
                                ))}
                            </div>
                        </>
                    )}
                </div>
            </div>

            {/* ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
                ③ 하단: 실시간 모니터링
            ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━ */}
            <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">

                {/* 최근 체결 내역 */}
                <div className="bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-xl overflow-hidden">
                    <div className="px-5 py-4 border-b border-slate-200 dark:border-slate-700 flex items-center gap-2">
                        <Activity className="w-4 h-4 text-indigo-700 dark:text-indigo-400" />
                        <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-200">최근 체결 내역</h2>
                        <span className="ml-auto text-xs text-slate-600 dark:text-slate-400">{recentOrders.length}건</span>
                    </div>
                    {recentOrders.length === 0 ? (
                        <div className="p-8 text-center text-slate-600 dark:text-slate-400 text-sm">
                            체결 내역이 없습니다.
                        </div>
                    ) : (
                        <div className="divide-y divide-slate-200 dark:divide-slate-700/50">
                            {recentOrders.map(order => {
                                const isBuy = order.side === 'BUY';
                                return (
                                    <div key={order.id} className="px-5 py-3 flex items-center justify-between hover:bg-slate-50 dark:hover:bg-slate-700/30 transition-colors">
                                        <div className="flex flex-col gap-0.5">
                                            <div className="flex items-center gap-2">
                                                <span className={`text-[10px] font-bold px-1.5 py-0.5 rounded ${isBuy ? 'bg-indigo-500/20 text-indigo-700 dark:text-indigo-400' : 'bg-rose-500/20 text-rose-700 dark:text-rose-400'}`}>
                                                    {isBuy ? '매수' : '매도'}
                                                </span>
                                                <span className="text-xs font-semibold text-slate-900 dark:text-slate-200">{order.coinPair}</span>
                                            </div>
                                            <span className="text-[11px] text-slate-600 dark:text-slate-400">
                                                {order.filledAt ? fmtTime(order.filledAt) : '-'}
                                            </span>
                                        </div>
                                        <div className="text-right">
                                            <p className="text-xs font-semibold text-slate-900 dark:text-slate-200">{fmt(order.price)} KRW</p>
                                            <p className="text-[11px] text-slate-600 dark:text-slate-400">{fmtOrderQuantity(order)}</p>
                                        </div>
                                    </div>
                                );
                            })}
                        </div>
                    )}
                </div>

                {/* 진행 중인 포지션 */}
                <div className="bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-xl overflow-hidden">
                    <div className="px-5 py-4 border-b border-slate-200 dark:border-slate-700 flex items-center gap-2">
                        <TrendingUp className="w-4 h-4 text-indigo-700 dark:text-indigo-400" />
                        <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-200">진행 중인 포지션</h2>
                        <span className="ml-auto text-xs text-slate-600 dark:text-slate-400">{positions.length}건</span>
                    </div>
                    {positions.length === 0 ? (
                        <div className="p-8 text-center text-slate-600 dark:text-slate-400 text-sm">
                            보유 포지션이 없습니다.
                        </div>
                    ) : (
                        <div className="divide-y divide-slate-200 dark:divide-slate-700/50">
                            {positions.slice(0, 6).map(pos => {
                                const pnlColor = pos.unrealizedPnl >= 0 ? 'text-emerald-700 dark:text-emerald-400' : 'text-red-700 dark:text-red-400';
                                return (
                                    <div key={pos.id} className="px-5 py-3 flex items-center justify-between hover:bg-slate-50 dark:hover:bg-slate-700/30 transition-colors">
                                        <div className="flex flex-col gap-0.5">
                                            <span className="text-xs font-semibold text-slate-900 dark:text-slate-200">{pos.coinPair}</span>
                                            <span className="text-[11px] text-slate-600 dark:text-slate-400">
                                                진입 {fmt(pos.entryPrice)} · {pos.size.toFixed(6)}
                                            </span>
                                        </div>
                                        <div className="text-right">
                                            <p className={`text-xs font-bold ${pnlColor}`}>
                                                {pos.unrealizedPnl >= 0 ? '+' : ''}{fmt(pos.unrealizedPnl)} KRW
                                            </p>
                                            <p className="text-[11px] text-slate-600 dark:text-slate-400">미실현 손익</p>
                                        </div>
                                    </div>
                                );
                            })}
                        </div>
                    )}
                </div>

                {/* 서버 리소스 상태 */}
                <div className="bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-xl p-5">
                    <div className="flex items-center gap-2 mb-4">
                        <Server className="w-4 h-4 text-indigo-700 dark:text-indigo-400" />
                        <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-200">서버 리소스 상태</h2>
                    </div>

                    {!metrics ? (
                        <div className="h-48 flex items-center justify-center text-slate-600 dark:text-slate-400 text-sm">
                            메트릭 수집 중...
                        </div>
                    ) : (
                        <div className="space-y-3">
                            <ResourceGauge
                                label="CPU"
                                pct={metrics.cpuUsagePct}
                                detail={metrics.cpuUsagePct < 0 ? '측정 불가' : `${metrics.cpuUsagePct.toFixed(1)}% 사용 중`}
                                icon={<Cpu className="w-3.5 h-3.5" />}
                            />
                            <ResourceGauge
                                label="RAM (시스템)"
                                pct={metrics.memUsagePct}
                                detail={`${metrics.memUsedMb.toLocaleString()} MB / ${metrics.memTotalMb.toLocaleString()} MB`}
                                icon={<MemoryStick className="w-3.5 h-3.5" />}
                            />
                            <ResourceGauge
                                label="JVM Heap"
                                pct={metrics.heapUsagePct}
                                detail={`${metrics.heapUsedMb} MB / ${metrics.heapMaxMb} MB`}
                                icon={<Activity className="w-3.5 h-3.5" />}
                            />
                            <ResourceGauge
                                label="Disk"
                                pct={metrics.diskUsagePct}
                                detail={`${metrics.diskUsedGb} GB / ${metrics.diskTotalGb} GB`}
                                icon={<HardDrive className="w-3.5 h-3.5" />}
                            />
                        </div>
                    )}
                </div>
            </div>
        </div>
    );
}
