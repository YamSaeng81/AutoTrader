'use client';

import Link from 'next/link';
import { useQuery } from '@tanstack/react-query';
import { EntryPauseNotice } from '@/components/trading/EntryPauseNotice';
import {
    useTradingStatus, useTradingSessions, useDynamicSessions, useExchangeHealth,
    usePositions, useOrders, useStrategies, usePaperSessions,
} from '@/hooks';
import { accountApi, tradingApi, settingsApi } from '@/lib/api';
import type { BenchmarkAlpha } from '@/lib/api';
import type { SystemMetrics, PerformanceSummary, AccountSummary, TrialCostCapView } from '@/lib/types';
import { formatKrwAmount as fmt, getDashboardSummary } from '@/lib/dashboardSummary';
import { formatSignedKrw, formatSignedPct, pnlSign, pnlTextClass } from '@/lib/pnlColor';
import { parseWatchlist } from '@/lib/sessionDetail/model';
import { num } from '@/lib/sessionDetail/format';
import { fmtOrderQuantity } from '@/lib/utils';
import {
    SurfaceCard, PageHeader, KpiMetricCard, ExpandableRow,
} from '@/components/ui/MinimalLayout';
import {
    Activity, AlertTriangle, ArrowRight, CheckCircle, ChevronRight, Cpu, Database,
    DollarSign, HardDrive, MemoryStick, Server, ShieldAlert, TrendingDown,
    TrendingUp, Zap,
} from 'lucide-react';
import {
    BarChart, Bar, XAxis, YAxis, CartesianGrid,
    Tooltip, ResponsiveContainer, PieChart, Pie, Cell,
} from 'recharts';

// ─── 포맷 헬퍼 ───────────────────────────────────────────────────────────────
const fmtTime = (iso: string) =>
    new Date(iso).toLocaleTimeString('ko-KR', { hour: '2-digit', minute: '2-digit', second: '2-digit' });

const PIE_COLORS = ['#3182f6', '#22c55e', '#f59e0b', '#f04452', '#8b5cf6', '#06b6d4', '#ec4899'];

const CHART_TOOLTIP_TEXT_STYLE = { color: 'var(--dashboard-chart-text)' };
const CHART_TOOLTIP_STYLE = {
    ...CHART_TOOLTIP_TEXT_STYLE,
    background: 'var(--dashboard-chart-surface)',
    border: '1px solid var(--dashboard-chart-grid)',
    borderRadius: 12,
    fontSize: 12,
};

// ─── 신호등 색상 ──────────────────────────────────────────────────────────────
function gaugeColor(pct: number) {
    if (pct < 60) return { bar: 'bg-emerald-500', text: 'text-emerald-700 dark:text-emerald-400', label: 'text-emerald-700 dark:text-emerald-400', ring: 'border-emerald-500/25' };
    if (pct < 85) return { bar: 'bg-amber-400',   text: 'text-amber-700 dark:text-amber-400',   label: 'text-amber-700 dark:text-amber-400',   ring: 'border-amber-400/30' };
    return              { bar: 'bg-rose-500',      text: 'text-rose-700 dark:text-rose-400',     label: 'text-rose-700 dark:text-rose-400',     ring: 'border-rose-500/30' };
}

/** 홈 상단 실거래 시험 매수 한도(TrialCostCap) 1줄 요약 게이지. */
function TrialCostCapStrip({ cap }: { cap: TrialCostCapView | null }) {
    if (!cap || !cap.enabled || !cap.usage) return null;
    const capNum = num(cap.capKrw);
    const boundNum = num(cap.usage.boundKrw);
    const remNum = num(cap.usage.remainingBoundKrw);
    if (!capNum.ok || !boundNum.ok || capNum.v <= 0) return null;

    const pct = Math.min(100, Math.max(0, (boundNum.v / capNum.v) * 100));
    const exceeded = cap.usage.exceeded || pct >= 100;
    const nearLimit = !exceeded && pct >= 85;
    const barCls = exceeded ? 'bg-rose-500' : nearLimit ? 'bg-amber-500' : 'bg-[#3182f6]';
    const badgeCls = exceeded
        ? 'bg-rose-500/12 text-rose-700 dark:text-rose-300'
        : nearLimit
            ? 'bg-amber-500/12 text-amber-700 dark:text-amber-300'
            : 'bg-[#e8f3ff] text-[#3182f6] dark:bg-[#4b94ff]/15 dark:text-[#7db3ff]';

    return (
        <SurfaceCard padding="sm" className="space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <div className="flex items-center gap-2">
                    <ShieldAlert className={`w-4 h-4 ${exceeded ? 'text-rose-500' : nearLimit ? 'text-amber-500' : 'text-[#3182f6] dark:text-[#4b94ff]'}`} />
                    <span className="font-bold text-[#191f28] dark:text-white">실거래 시험 매수 한도</span>
                    <span className={`rounded-full px-2 py-0.5 text-[11px] font-semibold tabular-nums ${badgeCls}`}>
                        {exceeded ? '한도 도달' : `${pct.toFixed(1)}% 사용`}
                    </span>
                </div>
                <div className="flex items-center gap-3 tabular-nums text-[#4e5968] dark:text-[#b0b8c5]">
                    <span>
                        사용 <b className="text-[#191f28] dark:text-white">{fmt(boundNum.v)}원</b> / {fmt(capNum.v)}원
                    </span>
                    {remNum.ok && (
                        <span>
                            잔여 <b className={exceeded ? 'text-rose-600 dark:text-rose-400' : 'text-[#191f28] dark:text-white'}>{fmt(Math.max(0, remNum.v))}원</b>
                        </span>
                    )}
                </div>
            </div>
            <div className="h-1.5 w-full overflow-hidden rounded-full bg-[#f2f4f6] dark:bg-[#20232d]">
                <div className={`h-full rounded-full transition-all duration-500 ${barCls}`} style={{ width: `${pct}%` }} />
            </div>
        </SurfaceCard>
    );
}

// ─── 벤치마크 대비 알파 (Depth 2 펼침 내부) ───────────────────────────────────
function BenchmarkAlphaPanel({ alpha }: { alpha: BenchmarkAlpha | null }) {
    if (!alpha) return null;

    if (!alpha.available) {
        return (
            <div className="rounded-2xl border border-[#e5e8eb] dark:border-[#282c38] bg-white dark:bg-[#181a21] p-4">
                <div className="flex items-center gap-2 mb-1.5">
                    <TrendingUp className="w-4 h-4 text-[#3182f6] dark:text-[#4b94ff]" />
                    <h3 className="text-sm font-bold text-[#191f28] dark:text-[#f3f5f8]">벤치마크 대비 알파</h3>
                </div>
                <p className="text-xs text-[#8b95a1]">{alpha.reason ?? '측정할 수 없습니다.'}</p>
            </div>
        );
    }

    const sys = alpha.system;
    const a = alpha.alpha;
    const vsAlt = a?.vsAltAvgPct ?? null;
    const beating = vsAlt !== null && vsAlt > 0;
    const pctStr = (v: number | null | undefined) =>
        v === null || v === undefined ? '—' : formatSignedPct(v);

    return (
        <div className={`rounded-2xl border bg-white dark:bg-[#181a21] p-5 ${vsAlt === null || vsAlt === 0 ? 'border-[#e5e8eb] dark:border-[#282c38]' : beating ? 'border-rose-500/35' : 'border-[#3182f6]/35'}`}>
            <div className="flex items-center gap-2 mb-4 flex-wrap">
                <TrendingUp className="w-4 h-4 text-[#3182f6] dark:text-[#4b94ff]" />
                <h3 className="text-sm font-bold text-[#191f28] dark:text-[#f3f5f8]">벤치마크 대비 알파</h3>
                <span className="text-xs text-[#8b95a1]">
                    같은 기간 단순 보유와 비교
                </span>
                {alpha.periodStart && (
                    <span className="ml-auto text-xs text-[#8b95a1] tabular-nums">
                        기준: {new Date(alpha.periodStart).toLocaleString('ko-KR')}부터
                    </span>
                )}
            </div>

            <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-4">
                <div>
                    <p className="text-xs text-[#8b95a1] mb-1">시스템 전체</p>
                    <p className={`text-xl font-bold tabular-nums ${pnlTextClass(sys?.totalReturnPct)}`}>
                        {pctStr(sys?.totalReturnPct)}
                    </p>
                    <p className="text-[11px] text-[#8b95a1] mt-0.5">
                        실전 {sys?.liveSessions ?? 0} · 동적 {sys?.dynamicSessions ?? 0} 세션
                    </p>
                </div>
                <div>
                    <p className="text-xs text-[#8b95a1] mb-1">알트 평균 보유</p>
                    <p className={`text-xl font-bold tabular-nums ${pnlTextClass(a?.altAvgReturnPct)}`}>{pctStr(a?.altAvgReturnPct)}</p>
                </div>
                <div>
                    <p className="text-xs text-[#8b95a1] mb-1">BTC 보유</p>
                    <p className={`text-xl font-bold tabular-nums ${pnlTextClass(a?.btcReturnPct)}`}>{pctStr(a?.btcReturnPct)}</p>
                </div>
                <div>
                    <p className="text-xs text-[#8b95a1] mb-1">알파 (vs 알트평균)</p>
                    <p className={`text-xl font-bold tabular-nums ${pnlTextClass(vsAlt)}`}>
                        {pctStr(vsAlt)}
                    </p>
                    <p className="text-[11px] text-[#8b95a1] mt-0.5">
                        {vsAlt === null ? '판정 불가' : vsAlt === 0 ? '시장과 동일' : beating ? '시장을 이기는 중' : '시장보다 못함'}
                    </p>
                </div>
            </div>

            <div className="flex flex-wrap gap-2 pt-3 border-t border-[#f2f4f6] dark:border-[#222632]">
                {(alpha.benchmark ?? []).map(b => (
                    <span
                        key={b.coinPair}
                        className="text-xs px-2.5 py-1 rounded-full bg-[#f2f4f6] dark:bg-[#20232d] text-[#4e5968] dark:text-[#b0b8c5] tabular-nums"
                    >
                        {b.coinPair.replace('KRW-', '')}{' '}
                        <span className={b.returnPct === null ? 'text-[#8b95a1]' : `${pnlTextClass(b.returnPct)} font-semibold`}>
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
        <div className={`bg-white dark:bg-[#181a21] border ${c.ring} rounded-2xl p-4 space-y-2`}>
            <div className="flex items-center justify-between">
                <div className="flex items-center gap-2 text-[#4e5968] dark:text-[#d1d6db]">
                    <span className={c.text}>{icon}</span>
                    <span className="text-xs font-semibold">{label}</span>
                </div>
                <span className={`text-sm font-bold tabular-nums ${c.label}`}>
                    {pct < 0 ? 'N/A' : `${pct.toFixed(1)}%`}
                </span>
            </div>
            <div className="w-full bg-[#f2f4f6] dark:bg-[#20232d] rounded-full h-2">
                <div
                    className={`h-2 rounded-full transition-all duration-500 ${c.bar}`}
                    style={{ width: pct < 0 ? '0%' : `${Math.min(100, pct)}%` }}
                />
            </div>
            <p className="text-[11px] text-[#8b95a1] tabular-nums">{detail}</p>
        </div>
    );
}

interface UnifiedActiveSession {
    key: string;
    kind: 'LIVE' | 'DYNAMIC';
    id: number;
    href: string;
    strategyType: string;
    timeframe: string;
    subtitleRight: string;
    totalAssetKrw: number | null;
    retPct: number | null;
}

/**
 * 대시보드 메인 (Depth 1 모던 미니멀 통합 요약 + Depth 2/3 점진적 펼침).
 * 첫 화면에 시스템 상태 · 시험 매수 한도 · 3 KPI · 운용 중인 실전 세션(LIVE + DYNAMIC 통합)을 보여주고,
 * 벤치마크/차트/체결/서버 리소스는 ExpandableRow 로 접어 두고 클릭 시 펼쳐 본다.
 */
export default function DashboardPage() {
    // ── 데이터 페칭 ──────────────────────────────────────────────────────────
    const trading = useTradingStatus();
    const live = useTradingSessions();
    const dynamic = useDynamicSessions();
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

    const { data: trialCap = null } = useQuery<TrialCostCapView | null>({
        queryKey: ['dashboard-trial-cost-cap'],
        queryFn: async () => {
            const res = await tradingApi.getTrialCostCap();
            return (res.success && res.data) ? res.data : null;
        },
        refetchInterval: 30000,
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
    const summary = getDashboardSummary({
        account: accountQuery,
        trading,
        live,
        dynamic,
        performance,
        paper,
        strategies,
        health,
    });
    const { data: account } = accountQuery;
    const { data: livePerfRaw } = performance;

    const runningLiveSessions: UnifiedActiveSession[] = (live.data ?? [])
        .filter(s => s.status === 'RUNNING')
        .map(s => {
            const retPct = s.initialCapital > 0
                ? ((s.totalAssetKrw - s.initialCapital) / s.initialCapital) * 100
                : null;
            return {
                key: `LIVE-${s.id}`,
                kind: 'LIVE',
                id: s.id,
                href: `/trading/${s.id}`,
                strategyType: s.strategyType,
                timeframe: s.timeframe,
                subtitleRight: s.coinPair,
                totalAssetKrw: s.totalAssetKrw,
                retPct,
            };
        });

    const runningDynamicRealSessions: UnifiedActiveSession[] = (dynamic.data ?? [])
        .filter(s => s.status === 'RUNNING' && s.tradingMode === 'REAL')
        .map(s => {
            const id = Number(s.id);
            const init = num(s.initialCapital);
            const total = num(s.totalAssetKrw);
            const retPct = init.ok && total.ok && init.v > 0
                ? ((total.v - init.v) / init.v) * 100
                : null;
            const wl = parseWatchlist(s.watchlistJson);
            const watchText = wl.state === 'ok'
                ? `동적 · 감시 ${wl.coins.length}종목`
                : `동적 · 최대 ${num(s.targetWatchSize).ok ? String(s.targetWatchSize) : '?'}종목`;
            return {
                key: `DYNAMIC-${id}`,
                kind: 'DYNAMIC',
                id,
                href: `/trading/dynamic/${id}`,
                strategyType: typeof s.strategyType === 'string' ? s.strategyType : '미확인',
                timeframe: typeof s.timeframe === 'string' ? s.timeframe : '?',
                subtitleRight: watchText,
                totalAssetKrw: total.ok ? total.v : null,
                retPct,
            };
        });

    const unifiedRunningReal = [...runningDynamicRealSessions, ...runningLiveSessions];
    const runningPaperCount = (paper.data ?? []).filter(s => s.status === 'RUNNING').length
        + (dynamic.data ?? []).filter(s => s.status === 'RUNNING' && s.tradingMode === 'PAPER').length;

    const isSystemWarning =
        health.data?.status === 'DEGRADED' || health.data?.status === 'DOWN' ||
        Boolean(metrics && (metrics.cpuUsagePct > 85 || metrics.memUsagePct > 90 || metrics.diskUsagePct > 90));

    // 실전 세션별 수익률 바 차트
    const perfChartData = (livePerfRaw?.sessions ?? []).flatMap(s => s.returnRatePct == null ? [] : [{
        name: `${s.strategyType} / ${s.coinPair}`,
        returnPct: Number(s.returnRatePct.toFixed(2)),
        status: s.status,
    }]);
    const CHART_BAR_WIDTH = 72;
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
        <div className="space-y-6 animate-in fade-in duration-300">
            <EntryPauseNotice />

            {/* ━━━ 상단 헤더 + 1줄 시스템 상태 스트립 ━━━ */}
            <PageHeader
                title="홈"
                subtitle="실시간 운용 현황 · 핵심 요약만 먼저 보고 필요한 상세는 펼쳐서 확인합니다"
                badge={
                    <span className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-semibold ${
                        isSystemWarning
                            ? 'bg-amber-500/12 text-amber-700 dark:text-amber-300'
                            : 'bg-emerald-500/12 text-emerald-700 dark:text-emerald-300'
                    }`}>
                        {isSystemWarning ? <AlertTriangle className="w-3.5 h-3.5" /> : <CheckCircle className="w-3.5 h-3.5" />}
                        <span>{summary.health.value}</span>
                        {summary.health.sub && (
                            <span className="hidden sm:inline opacity-80">· {summary.health.sub}</span>
                        )}
                    </span>
                }
                actions={
                    <div className="flex items-center gap-2">
                        <Link
                            href="/admin/briefing"
                            className="inline-flex items-center gap-1.5 rounded-xl bg-[#3182f6] hover:bg-[#1b64da] px-3.5 py-2 text-xs font-bold text-white transition-colors"
                        >
                            <ShieldAlert className="w-3.5 h-3.5" />
                            <span>아침 안전관제</span>
                        </Link>
                        <Link
                            href="/paper-trading/forward"
                            className="inline-flex items-center gap-1.5 rounded-xl border border-[#e5e8eb] dark:border-[#282c38] bg-white dark:bg-[#181a21] px-3.5 py-2 text-xs font-semibold text-[#4e5968] dark:text-[#d1d6db] hover:bg-[#f2f4f6] dark:hover:bg-[#20232d] transition-colors"
                        >
                            <Zap className="w-3.5 h-3.5 text-[#3182f6] dark:text-[#4b94ff]" />
                            <span>전향 비교 보드</span>
                        </Link>
                    </div>
                }
            />

            {/* ━━━ 실거래 시험 매수 한도 게이지 (설정 활성 시에만 1줄 표시) ━━━ */}
            <TrialCostCapStrip cap={trialCap} />

            {/* ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
                ① Depth 1 핵심 KPI 카드 (3개)
            ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━ */}
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                <KpiMetricCard
                    label="운용 자산 총액"
                    value={summary.account.value}
                    sub={summary.account.sub}
                    tone={summary.account.tone}
                    icon={<DollarSign className="w-4 h-4" />}
                />
                <KpiMetricCard
                    label="실전 총 손익"
                    value={summary.livePnl.value}
                    sub={summary.livePnl.sub}
                    tone={summary.livePnl.tone}
                    icon={summary.livePnl.tone === 'negative'
                        ? <TrendingDown className="w-4 h-4" />
                        : <TrendingUp className="w-4 h-4" />}
                />
                <KpiMetricCard
                    label="활성 전략 수"
                    value={summary.active.value}
                    sub={summary.active.sub}
                    tone={summary.active.tone}
                    icon={<Activity className="w-4 h-4" />}
                />
            </div>

            {/* ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
                ② Depth 1 운용 중인 실전 세션 (LIVE + DYNAMIC 통합 리스트)
            ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━ */}
            <SurfaceCard padding="none" className="overflow-hidden">
                <div className="px-6 py-4 border-b border-[#f2f4f6] dark:border-[#222632] flex flex-wrap items-center justify-between gap-3">
                    <div>
                        <h2 className="text-[15px] font-bold text-[#191f28] dark:text-[#f3f5f8]">
                            운용 중인 실전 세션 <span className="ml-1 text-xs font-semibold text-[#8b95a1] tabular-nums">{unifiedRunningReal.length}개</span>
                        </h2>
                        <p className="text-xs text-[#8b95a1] mt-0.5">고정 코인(LIVE)과 동적 멀티코인(DYNAMIC 실전)을 함께 표시합니다 · 행을 눌러 상세 확인</p>
                    </div>
                    <div className="flex items-center gap-3 shrink-0">
                        <Link
                            href="/trading"
                            className="inline-flex items-center gap-1 text-xs font-bold text-[#3182f6] dark:text-[#4b94ff] hover:underline"
                        >
                            <span>LIVE 목록</span>
                            <ArrowRight className="w-3.5 h-3.5" />
                        </Link>
                        <Link
                            href="/trading/dynamic"
                            className="inline-flex items-center gap-1 text-xs font-bold text-[#3182f6] dark:text-[#4b94ff] hover:underline"
                        >
                            <span>동적 목록</span>
                            <ArrowRight className="w-3.5 h-3.5" />
                        </Link>
                    </div>
                </div>

                {live.isPending && dynamic.isPending ? (
                    <div className="px-6 py-10 text-center text-sm text-[#8b95a1]">세션 목록 불러오는 중…</div>
                ) : live.isError && dynamic.isError ? (
                    <div className="px-6 py-10 text-center text-sm text-rose-600 dark:text-rose-400">실전 세션 목록 조회 실패</div>
                ) : unifiedRunningReal.length === 0 ? (
                    <div className="px-6 py-10 text-center text-sm text-[#8b95a1]">
                        현재 운용 중인 실전(LIVE · DYNAMIC) 세션이 없습니다.
                    </div>
                ) : (
                    <div className="divide-y divide-[#f2f4f6] dark:divide-[#222632]">
                        {unifiedRunningReal.slice(0, 8).map(s => (
                            <Link
                                key={s.key}
                                href={s.href}
                                className="px-6 py-4 flex items-center justify-between gap-4 hover:bg-[#f9fafb] dark:hover:bg-[#20232d]/70 transition-colors"
                            >
                                <div className="min-w-0">
                                    <div className="flex items-center gap-2 flex-wrap">
                                        <span className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
                                            s.kind === 'DYNAMIC'
                                                ? 'bg-violet-500/12 text-violet-700 dark:text-violet-300'
                                                : 'bg-[#e8f3ff] text-[#3182f6] dark:bg-[#4b94ff]/15 dark:text-[#7db3ff]'
                                        }`}>
                                            {s.kind}
                                        </span>
                                        <span className="text-sm font-bold text-[#191f28] dark:text-[#f3f5f8]">
                                            {s.kind} #{s.id}
                                        </span>
                                        <span className="rounded-full bg-emerald-500/12 px-2 py-0.5 text-[11px] font-semibold text-emerald-700 dark:text-emerald-300">
                                            운용 중
                                        </span>
                                        <span className="text-xs font-semibold text-[#4e5968] dark:text-[#b0b8c5]">
                                            {s.subtitleRight}
                                        </span>
                                    </div>
                                    <p className="text-xs text-[#8b95a1] mt-1 truncate">
                                        {s.strategyType} · {s.timeframe}
                                    </p>
                                </div>
                                <div className="flex items-center gap-3 shrink-0">
                                    <div className="text-right tabular-nums">
                                        <p className="text-sm font-bold text-[#191f28] dark:text-[#f3f5f8]">
                                            {s.totalAssetKrw !== null ? `${fmt(s.totalAssetKrw)}원` : '미확인'}
                                        </p>
                                        {s.retPct !== null && (
                                            <p className={`text-xs font-semibold ${pnlTextClass(s.retPct, 2)}`}>
                                                {formatSignedPct(s.retPct)}
                                            </p>
                                        )}
                                    </div>
                                    <ChevronRight className="w-4 h-4 text-[#8b95a1]" />
                                </div>
                            </Link>
                        ))}
                    </div>
                )}
            </SurfaceCard>

            {/* ━━━ 빠른 이동 (동적 매매 · 모의투자 · 손익/이력) ━━━ */}
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                <Link
                    href="/trading/dynamic"
                    className="rounded-2xl bg-white dark:bg-[#181a21] border border-[#e5e8eb]/80 dark:border-[#282c38] px-5 py-4 flex items-center justify-between hover:border-[#3182f6]/50 transition-colors shadow-[0_2px_12px_rgba(15,23,42,0.03)]"
                >
                    <div>
                        <p className="text-sm font-bold text-[#191f28] dark:text-[#f3f5f8]">동적 매매 (DYNAMIC)</p>
                        <p className="text-xs text-[#8b95a1] mt-0.5 tabular-nums">
                            실전 {runningDynamicRealSessions.length}개 운용 중 · 자동 스캔
                        </p>
                    </div>
                    <ChevronRight className="w-4 h-4 text-[#8b95a1]" />
                </Link>
                <Link
                    href="/paper-trading"
                    className="rounded-2xl bg-white dark:bg-[#181a21] border border-[#e5e8eb]/80 dark:border-[#282c38] px-5 py-4 flex items-center justify-between hover:border-[#3182f6]/50 transition-colors shadow-[0_2px_12px_rgba(15,23,42,0.03)]"
                >
                    <div>
                        <p className="text-sm font-bold text-[#191f28] dark:text-[#f3f5f8]">모의투자 (PAPER)</p>
                        <p className="text-xs text-[#8b95a1] mt-0.5 tabular-nums">
                            {paper.isSuccess ? `현재 ${runningPaperCount}개 구동 중 · 전향 검증` : '모의투자 세션 목록 보기'}
                        </p>
                    </div>
                    <ChevronRight className="w-4 h-4 text-[#8b95a1]" />
                </Link>
                <Link
                    href="/performance"
                    className="rounded-2xl bg-white dark:bg-[#181a21] border border-[#e5e8eb]/80 dark:border-[#282c38] px-5 py-4 flex items-center justify-between hover:border-[#3182f6]/50 transition-colors shadow-[0_2px_12px_rgba(15,23,42,0.03)]"
                >
                    <div>
                        <p className="text-sm font-bold text-[#191f28] dark:text-[#f3f5f8]">손익 대시보드</p>
                        <p className="text-xs text-[#8b95a1] mt-0.5">LIVE·DYNAMIC 성과 및 레짐 이력</p>
                    </div>
                    <ChevronRight className="w-4 h-4 text-[#8b95a1]" />
                </Link>
            </div>

            {/* ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
                ③ Depth 2/3 점진적 공개 (기본 접힘 — 클릭 시 펼침)
            ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━ */}
            <div className="space-y-3">
                <p className="text-xs font-bold text-[#8b95a1] px-1">상세 분석 및 모니터링 (클릭해서 펼치기)</p>

                {/* 펼침 1: 벤치마크 알파 · 성과 차트 · 자산 배분 */}
                <ExpandableRow
                    summary={
                        <div className="flex items-center gap-2.5">
                            <TrendingUp className="w-4 h-4 text-[#3182f6] dark:text-[#4b94ff]" />
                            <div>
                                <p className="text-sm font-bold text-[#191f28] dark:text-[#f3f5f8]">성과 차트 · 벤치마크 알파 · 자산 배분</p>
                                <p className="text-xs text-[#8b95a1]">세션별 수익률 비교와 계좌 코인 비중</p>
                            </div>
                        </div>
                    }
                    right={
                        <span className="text-xs font-semibold text-[#8b95a1] tabular-nums">
                            세션 {perfChartData.length} · 자산 {pieData.length}
                        </span>
                    }
                >
                    <div className="space-y-4">
                        <BenchmarkAlphaPanel alpha={alpha} />

                        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
                            <div className="lg:col-span-2 rounded-2xl bg-white dark:bg-[#181a21] border border-[#e5e8eb] dark:border-[#282c38] p-5">
                                <div className="flex items-center gap-2 mb-4">
                                    <TrendingUp className="w-4 h-4 text-[#3182f6] dark:text-[#4b94ff]" />
                                    <h3 className="text-sm font-bold text-[#191f28] dark:text-[#f3f5f8]">실전 세션별 수익률</h3>
                                    {perfChartData.length > 0 && (
                                        <span className="ml-auto text-xs text-[#8b95a1]">
                                            {perfChartData.length}개 세션{perfChartData.length > 6 && ' · 좌우 스크롤'}
                                        </span>
                                    )}
                                </div>
                                {perfChartData.length === 0 ? (
                                    <div className="h-48 flex items-center justify-center text-[#8b95a1] text-sm">실전 세션이 없습니다.</div>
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
                                                    formatter={(v) => [formatSignedPct(v as number), '수익률']}
                                                    contentStyle={CHART_TOOLTIP_STYLE}
                                                    itemStyle={CHART_TOOLTIP_TEXT_STYLE}
                                                    labelStyle={CHART_TOOLTIP_TEXT_STYLE}
                                                />
                                                <Bar dataKey="returnPct" name="수익률" radius={[6, 6, 0, 0]} maxBarSize={48}>
                                                    {perfChartData.map((entry, i) => (
                                                        <Cell
                                                            key={i}
                                                            fill={
                                                                pnlSign(entry.returnPct) === 'pos' ? '#f04452'
                                                                    : pnlSign(entry.returnPct) === 'neg' ? '#3182f6'
                                                                        : '#94a3b8'
                                                            }
                                                        />
                                                    ))}
                                                </Bar>
                                            </BarChart>
                                        </div>
                                    </div>
                                )}
                            </div>

                            <div className="rounded-2xl bg-white dark:bg-[#181a21] border border-[#e5e8eb] dark:border-[#282c38] p-5">
                                <div className="flex items-center gap-2 mb-4">
                                    <Database className="w-4 h-4 text-[#3182f6] dark:text-[#4b94ff]" />
                                    <h3 className="text-sm font-bold text-[#191f28] dark:text-[#f3f5f8]">자산 배분 현황</h3>
                                </div>
                                {pieData.length === 0 ? (
                                    <div className="h-44 flex items-center justify-center text-[#8b95a1] text-sm">계좌 정보 없음</div>
                                ) : (
                                    <>
                                        <ResponsiveContainer width="100%" height={175}>
                                            <PieChart>
                                                <Pie
                                                    data={pieData} cx="50%" cy="50%"
                                                    innerRadius={46} outerRadius={70}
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
                                                <div key={d.name} className="flex items-center justify-between text-xs tabular-nums">
                                                    <span className="flex items-center gap-1.5">
                                                        <span className="w-2 h-2 rounded-full" style={{ background: PIE_COLORS[i % PIE_COLORS.length] }} />
                                                        <span className="text-[#4e5968] dark:text-[#d1d6db] font-medium">{d.name}</span>
                                                    </span>
                                                    <span className="text-[#8b95a1]">
                                                        {((d.value / (account?.totalAssetKrw ?? 1)) * 100).toFixed(1)}%
                                                    </span>
                                                </div>
                                            ))}
                                        </div>
                                    </>
                                )}
                            </div>
                        </div>
                    </div>
                </ExpandableRow>

                {/* 펼침 2: 최근 체결 · 보유 포지션 */}
                <ExpandableRow
                    summary={
                        <div className="flex items-center gap-2.5">
                            <Activity className="w-4 h-4 text-[#3182f6] dark:text-[#4b94ff]" />
                            <div>
                                <p className="text-sm font-bold text-[#191f28] dark:text-[#f3f5f8]">최근 체결 내역 · 진행 중인 포지션</p>
                                <p className="text-xs text-[#8b95a1]">최근 주문 체결 기록과 현재 오픈 포지션</p>
                            </div>
                        </div>
                    }
                    right={
                        <span className="text-xs font-semibold text-[#8b95a1] tabular-nums">
                            체결 {recentOrders.length} · 포지션 {positions.length}
                        </span>
                    }
                >
                    <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                        <div className="rounded-2xl bg-white dark:bg-[#181a21] border border-[#e5e8eb] dark:border-[#282c38] overflow-hidden">
                            <div className="px-4 py-3 border-b border-[#f2f4f6] dark:border-[#222632] flex items-center justify-between">
                                <span className="text-xs font-bold text-[#191f28] dark:text-[#f3f5f8]">최근 체결 내역</span>
                                <span className="text-xs text-[#8b95a1] tabular-nums">{recentOrders.length}건</span>
                            </div>
                            {recentOrders.length === 0 ? (
                                <div className="p-6 text-center text-[#8b95a1] text-xs">체결 내역이 없습니다.</div>
                            ) : (
                                <div className="divide-y divide-[#f2f4f6] dark:divide-[#222632]">
                                    {recentOrders.map(order => {
                                        const isBuy = order.side === 'BUY';
                                        return (
                                            <div key={order.id} className="px-4 py-2.5 flex items-center justify-between">
                                                <div className="flex flex-col gap-0.5">
                                                    <div className="flex items-center gap-2">
                                                        <span className={`text-[10px] font-bold px-2 py-0.5 rounded-full ${isBuy ? 'bg-rose-500/12 text-[#f04452] dark:text-[#ff5c69]' : 'bg-[#e8f3ff] text-[#3182f6] dark:bg-[#4b94ff]/15 dark:text-[#7db3ff]'}`}>
                                                            {isBuy ? '매수' : '매도'}
                                                        </span>
                                                        <span className="text-xs font-semibold text-[#191f28] dark:text-[#f3f5f8]">{order.coinPair}</span>
                                                    </div>
                                                    <span className="text-[11px] text-[#8b95a1] tabular-nums">
                                                        {order.filledAt ? fmtTime(order.filledAt) : '-'}
                                                    </span>
                                                </div>
                                                <div className="text-right tabular-nums">
                                                    <p className="text-xs font-semibold text-[#191f28] dark:text-[#f3f5f8]">{fmt(order.price)} KRW</p>
                                                    <p className="text-[11px] text-[#8b95a1]">{fmtOrderQuantity(order)}</p>
                                                </div>
                                            </div>
                                        );
                                    })}
                                </div>
                            )}
                        </div>

                        <div className="rounded-2xl bg-white dark:bg-[#181a21] border border-[#e5e8eb] dark:border-[#282c38] overflow-hidden">
                            <div className="px-4 py-3 border-b border-[#f2f4f6] dark:border-[#222632] flex items-center justify-between">
                                <span className="text-xs font-bold text-[#191f28] dark:text-[#f3f5f8]">진행 중인 포지션</span>
                                <span className="text-xs text-[#8b95a1] tabular-nums">{positions.length}건</span>
                            </div>
                            {positions.length === 0 ? (
                                <div className="p-6 text-center text-[#8b95a1] text-xs">보유 포지션이 없습니다.</div>
                            ) : (
                                <div className="divide-y divide-[#f2f4f6] dark:divide-[#222632]">
                                    {positions.slice(0, 6).map(pos => (
                                        <div key={pos.id} className="px-4 py-2.5 flex items-center justify-between">
                                            <div className="flex flex-col gap-0.5">
                                                <span className="text-xs font-semibold text-[#191f28] dark:text-[#f3f5f8]">{pos.coinPair}</span>
                                                <span className="text-[11px] text-[#8b95a1] tabular-nums">
                                                    진입 {fmt(pos.entryPrice)} · {pos.size.toFixed(6)}
                                                </span>
                                            </div>
                                            <div className="text-right tabular-nums">
                                                <p className={`text-xs font-bold ${pnlTextClass(pos.unrealizedPnl, 0)}`}>
                                                    {formatSignedKrw(pos.unrealizedPnl, ' KRW')}
                                                </p>
                                                <p className="text-[11px] text-[#8b95a1]">미실현 손익</p>
                                            </div>
                                        </div>
                                    ))}
                                </div>
                            )}
                        </div>
                    </div>
                </ExpandableRow>

                {/* 펼침 3: 서버 리소스 상태 */}
                <ExpandableRow
                    summary={
                        <div className="flex items-center gap-2.5">
                            <Server className="w-4 h-4 text-[#3182f6] dark:text-[#4b94ff]" />
                            <div>
                                <p className="text-sm font-bold text-[#191f28] dark:text-[#f3f5f8]">서버 리소스 상태</p>
                                <p className="text-xs text-[#8b95a1]">CPU · 시스템 RAM · JVM Heap · 디스크 사용률</p>
                            </div>
                        </div>
                    }
                    right={
                        metrics ? (
                            <span className="text-xs font-semibold text-[#8b95a1] tabular-nums">
                                CPU {metrics.cpuUsagePct < 0 ? 'N/A' : `${metrics.cpuUsagePct.toFixed(0)}%`} · Disk {metrics.diskUsagePct.toFixed(0)}%
                            </span>
                        ) : (
                            <span className="text-xs text-[#8b95a1]">수집 중…</span>
                        )
                    }
                >
                    {!metrics ? (
                        <div className="py-6 text-center text-xs text-[#8b95a1]">메트릭 수집 중...</div>
                    ) : (
                        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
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
                </ExpandableRow>
            </div>
        </div>
    );
}
