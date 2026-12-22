'use client';

import { useState, useMemo, useRef } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { DeleteBacktestDialog } from '@/components/backtest/DeleteBacktestDialog';
import { InlineQueryError } from '@/components/InlineQueryError';
import { apiErrorMessage, requireApiSuccess } from '@/lib/apiFeedback';
import { requireObservationData } from '@/lib/observationState';
import { BACKTEST_CHART_THEME, backtestTooltipStyle } from '@/lib/backtestChartTheme';
import { strategyApi, backtestApi, systemApi, csvExportApi } from '@/lib/api';
import { EntryFilterFields, parseEntryFilter, type EntryFilterInput } from '@/components/backtest/EntryFilterFields';
import { ExitOverrideFields, defaultExitOverrideInput, toExitOverrides } from '@/components/backtest/ExitOverrideFields';
import { VolTargetFields } from '@/components/session-create/VolTargetFields';
import { parseVolTarget, type VolTargetInput } from '@/lib/tradingFormOptions';
import { Timeframe, WalkForwardResult } from '@/lib/types';
import { isResearchStrategy, isSessionStrategy } from '@/lib/strategyAvailability';
import { ResearchStrategyBadges } from '@/components/backtest/ResearchStrategyBadges';
import { Play, Loader2, AlertTriangle, CheckCircle, History, Trash2, ChevronUp, ChevronDown, ChevronsUpDown, Download, HelpCircle, XCircle } from 'lucide-react';
import { cn } from '@/lib/utils';
import { format } from 'date-fns';
import { BacktestExperimentBadges } from '@/components/backtest/BacktestExperimentBadges';
import { BacktestExperimentFilterSelect } from '@/components/backtest/BacktestExperimentFilterSelect';
import { PageHeader } from '@/components/ui/MinimalLayout';
import { formatSignedPct, pnlTextClass } from '@/lib/pnlColor';
import { matchesBacktestExperimentFilter, type BacktestExperimentFilter } from '@/lib/backtestExperimentBadges';
import {
    BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid, Legend,
} from 'recharts';

const today = new Date().toISOString().slice(0, 10);
const HISTORY_KEY = ['walk-forward-history'] as const;
const DEFAULT_STRATEGY = 'COMPOSITE_MOMENTUM_ICHIMOKU_V2';
const DEFAULT_COIN = 'KRW-BTC';
const EMPTY_HISTORY: WalkForwardResult[] = [];
const threeYearsAgo = `${new Date().getFullYear() - 3}-01-01`;

type WFSortKey = 'createdAt' | 'overfittingScore';
type SortDir = 'asc' | 'desc';

function SortIcon({ col, sortKey, sortDir }: { col: WFSortKey; sortKey: WFSortKey; sortDir: SortDir }) {
    if (col !== sortKey) return <ChevronsUpDown className="w-3 h-3 opacity-30 inline ml-0.5" />;
    return sortDir === 'asc'
        ? <ChevronUp className="w-3 h-3 inline ml-0.5" />
        : <ChevronDown className="w-3 h-3 inline ml-0.5" />;
}

type VerdictStyle = { label: string; color: string; bg: string; icon: typeof CheckCircle };

/**
 * 판정값별 표시 설정 — **백엔드 판정 5종 전부** 있어야 한다.
 *
 * 2026-09-18: 여기에 ACCEPTABLE·CAUTION·OVERFITTING 만 있어서, INSUFFICIENT_DATA 판정이
 * 하나라도 섞이면 `VERDICT_CONFIG[h.verdict]` 가 undefined 가 되고 바로 다음 줄
 * `cfg.icon` 에서 터져 **이력 화면 전체가 흰 화면**이 됐다. 행 하나가 페이지를 죽인 것이다.
 * 모르는 판정값이 와도 화면은 살아 있어야 하므로 아래 UNKNOWN_VERDICT 로 폴백한다.
 */
const VERDICT_CONFIG: Record<WalkForwardResult['verdict'], VerdictStyle> = {
    ACCEPTABLE: { label: '과적합 낮음', color: 'text-emerald-800 dark:text-emerald-200', bg: 'bg-emerald-50 dark:bg-emerald-950 border-emerald-200 dark:border-emerald-700', icon: CheckCircle },
    CAUTION: { label: '주의', color: 'text-amber-800 dark:text-amber-200', bg: 'bg-amber-50 dark:bg-amber-950 border-amber-200 dark:border-amber-700', icon: AlertTriangle },
    OVERFITTING: { label: '과적합 경고', color: 'text-rose-800 dark:text-rose-200', bg: 'bg-rose-50 dark:bg-rose-950 border-rose-200 dark:border-rose-700', icon: AlertTriangle },
    // 표본이 판정 하한(OOS 5거래)에 못 미치거나, IS 수익이 양수인 윈도우가 하나도 없어
    // 하락률을 잴 대상 자체가 없었던 경우. "나쁘다"가 아니라 "잴 수 없다"이다.
    INSUFFICIENT_DATA: { label: '표본 부족', color: 'text-slate-600 dark:text-slate-300', bg: 'bg-slate-50 dark:bg-slate-800/50 border-slate-200 dark:border-slate-700', icon: HelpCircle },
    // 튜닝 구간 판정과 무관하게, 손대지 않은 홀드아웃 구간에서 떨어진 경우.
    HOLD_OUT_FAILED: { label: '홀드아웃 실패', color: 'text-rose-900 dark:text-rose-200', bg: 'bg-rose-100 dark:bg-rose-950 border-rose-300 dark:border-rose-700', icon: XCircle },
};

const UNKNOWN_VERDICT: VerdictStyle = {
    label: '알 수 없음', color: 'text-slate-600 dark:text-slate-300',
    bg: 'bg-slate-50 dark:bg-slate-800/50 border-slate-200 dark:border-slate-700', icon: HelpCircle,
};

const verdictStyle = (verdict: WalkForwardResult['verdict']): VerdictStyle =>
    Object.prototype.hasOwnProperty.call(VERDICT_CONFIG, verdict) ? VERDICT_CONFIG[verdict] : UNKNOWN_VERDICT;

// 이전 API 응답에도 WalkForwardTestRunner.evaluateEligibility의 승격 기준을 적용한다.
const MIN_OOS_TRADES_FOR_ELIGIBILITY = 5;

function isPromotionEligible(result: WalkForwardResult): boolean {
    if (typeof result.promotionEligible === 'boolean') return result.promotionEligible;

    const { verdict, aggregatedOutSample } = result;
    if ((verdict !== 'ACCEPTABLE' && verdict !== 'CAUTION') || !aggregatedOutSample) return false;

    const { expectancyPct, totalTrades } = aggregatedOutSample;
    return Number.isFinite(expectancyPct) && expectancyPct > 0
        && Number.isInteger(totalTrades) && totalTrades >= MIN_OOS_TRADES_FOR_ELIGIBILITY;
}

function EligibilityBadge({ result }: { result: WalkForwardResult }) {
    const eligible = isPromotionEligible(result);
    const lowOverfitting = result.verdict === 'ACCEPTABLE';
    const label = eligible ? '승격 적격' : lowOverfitting ? 'OOS 손실/부적격' : '승격 부적격';
    return (
        <div>
            <span className={cn('inline-flex whitespace-nowrap rounded-full border px-2.5 py-1 text-xs font-semibold', eligible
                ? 'border-emerald-200 bg-emerald-50 text-emerald-800 dark:border-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-200'
                : 'border-rose-200 bg-rose-50 text-rose-800 dark:border-rose-700 dark:bg-rose-950 dark:text-rose-200')}>
                {label}
            </span>
            {result.eligibilityReason && (
                <p className="mt-1 text-xs text-slate-600 dark:text-slate-300">{result.eligibilityReason}</p>
            )}
        </div>
    );
}

function formatOosPercent(value?: number, digits = 2): string {
    if (value === undefined || !Number.isFinite(value)) return '—';
    return formatSignedPct(value, digits);
}

export default function WalkForwardPage() {
    const [tab, setTab] = useState<'run' | 'history'>('run');
    const [loading, setLoading] = useState(false);
    const queryClient = useQueryClient();
    const historyQuery = useQuery({
        queryKey: HISTORY_KEY,
        queryFn: async () => requireObservationData(await backtestApi.walkForwardHistory()),
        enabled: tab === 'history',
    });
    const strategyQuery = useQuery({
        queryKey: ['walk-forward-strategies'],
        queryFn: async () => requireObservationData(await strategyApi.list()),
    });
    const coinQuery = useQuery({
        queryKey: ['walk-forward-coins'],
        queryFn: async () => requireObservationData(await systemApi.coins()),
    });
    const strategies = strategyQuery.data ?? [];
    const coins = coinQuery.data?.length ? coinQuery.data : [DEFAULT_COIN];
    const history = historyQuery.data ?? EMPTY_HISTORY;
    const [result, setResult] = useState<WalkForwardResult | null>(null);
    const [selectedHistory, setSelectedHistory] = useState<WalkForwardResult | null>(null);
    const [deleteId, setDeleteId] = useState<number | null>(null);
    const [deleting, setDeleting] = useState(false);
    const historyHeadingRef = useRef<HTMLHeadingElement>(null);
    const deleteLock = useRef(false);
    const submitLock = useRef(false);
    const [deleteError, setDeleteError] = useState('');
    const [submitError, setSubmitError] = useState('');
    const [csvError, setCsvError] = useState('');
    const [filterStrategy, setFilterStrategy] = useState('');
    const [filterCoin, setFilterCoin] = useState('');
    const [filterVerdict, setFilterVerdict] = useState('');
    const [filterRunId, setFilterRunId] = useState('');
    const [experimentFilter, setExperimentFilter] = useState<BacktestExperimentFilter>('ALL');
    const [eligibleOnly, setEligibleOnly] = useState(false);
    const [sortKey, setSortKey] = useState<WFSortKey>('createdAt');
    const [sortDir, setSortDir] = useState<SortDir>('desc');
    const [exitOverrides, setExitOverrides] = useState(defaultExitOverrideInput);
    const [entryFilter, setEntryFilter] = useState<EntryFilterInput | null>(null);
    const [volTarget, setVolTarget] = useState<VolTargetInput | null>(null);

    const historyStrategies = useMemo(() => [...new Set(history.map(h => h.strategyType ?? ''))].filter(Boolean).sort(), [history]);
    const historyCoins = useMemo(() => [...new Set(history.map(h => h.coinPair ?? ''))].filter(Boolean).sort(), [history]);

    const filteredHistory = useMemo(() => {
        let list = history;
        if (filterStrategy) list = list.filter(h => h.strategyType === filterStrategy);
        if (filterCoin) list = list.filter(h => h.coinPair === filterCoin);
        if (filterVerdict) list = list.filter(h => h.verdict === filterVerdict);
        if (filterRunId) list = list.filter(h => String(h.id ?? '').includes(filterRunId.trim()));
        if (eligibleOnly) list = list.filter(isPromotionEligible);
        if (experimentFilter !== 'ALL') {
            list = list.filter(h => matchesBacktestExperimentFilter(h, experimentFilter));
        }
        return [...list].sort((a, b) => {
            const av = sortKey === 'createdAt'
                ? new Date(a.createdAt ?? 0).getTime()
                : Number(a.overfittingScore ?? 0);
            const bv = sortKey === 'createdAt'
                ? new Date(b.createdAt ?? 0).getTime()
                : Number(b.overfittingScore ?? 0);
            return sortDir === 'asc' ? av - bv : bv - av;
        });
    }, [history, filterStrategy, filterCoin, filterVerdict, filterRunId, eligibleOnly, experimentFilter, sortKey, sortDir]);

    function toggleSort(key: WFSortKey) {
        if (sortKey === key) setSortDir(d => d === 'asc' ? 'desc' : 'asc');
        else { setSortKey(key); setSortDir('desc'); }
    }

    const [draft, setForm] = useState({
        strategyType: '',
        coinPair: DEFAULT_COIN,
        timeframe: 'M15' as Timeframe,
        startDate: threeYearsAgo,
        endDate: today,
        inSampleRatio: 0.7,
        windowCount: 3,
    });
    const strategyType = draft.strategyType || strategies.find(s => isSessionStrategy(s) && s.isActive)?.name || DEFAULT_STRATEGY;
    const includesDailySma = strategyType === 'DAILY_SMA20';
    const form = {
        ...draft,
        strategyType,
        coinPair: coins.includes(draft.coinPair) ? draft.coinPair : coins[0],
        timeframe: includesDailySma ? 'H1' as const : draft.timeframe,
    };
    const entryFilterResult = parseEntryFilter(entryFilter, form.timeframe, includesDailySma);
    const volTargetResult = parseVolTarget(volTarget, form.timeframe, includesDailySma);
    const hasOptionError = Boolean(entryFilterResult.error || volTargetResult.error);

    const confirmDelete = async () => {
        if (deleteId === null || deleteLock.current) return;
        deleteLock.current = true;
        setDeleting(true);
        setDeleteError('');
        try {
            requireApiSuccess(await backtestApi.delete(deleteId), '삭제에 실패했습니다.');
            await queryClient.cancelQueries({ queryKey: HISTORY_KEY });
            queryClient.setQueryData<WalkForwardResult[]>(HISTORY_KEY, prev => prev?.filter(h => h.id !== deleteId));
            if (selectedHistory?.id === deleteId) setSelectedHistory(null);
            void queryClient.invalidateQueries({ queryKey: HISTORY_KEY });
        } catch (error) {
            setDeleteError(apiErrorMessage(error, '삭제에 실패했습니다.'));
        } finally {
            deleteLock.current = false;
            setDeleting(false);
            setDeleteId(null);
        }
    };

    const handleSubmit = async (e: React.FormEvent) => {
        e.preventDefault();
        if (submitLock.current || strategyQuery.isPending || coinQuery.isPending || hasOptionError) return;
        const overrides = toExitOverrides(exitOverrides);
        if (!overrides) return;
        submitLock.current = true;
        setSubmitError('');
        setLoading(true);
        setResult(null);

        try {
            const res = await backtestApi.walkForward({
                ...form,
                ...overrides,
                entryFilter: entryFilterResult.value,
                volTarget: volTargetResult.value,
            });

            if (res.success && res.data) {
                setResult(res.data as WalkForwardResult);
            } else {
                setSubmitError(res.error?.message || 'Walk Forward 실행에 실패했습니다.');
            }
        } catch (error) {
            setSubmitError(apiErrorMessage(error, 'Walk Forward 실행에 실패했습니다.'));
        } finally {
            submitLock.current = false;
            setLoading(false);
        }
    };

    const displayResult = selectedHistory ?? result;

    const buildChartData = (r: WalkForwardResult | null) =>
        r?.windows?.map((w, i) => ({
            name: `#${i + 1}`,
            inSample: Number(w.inSample?.totalReturn ?? 0),
            outSample: Number(w.outSample?.totalReturn ?? 0),
        })) ?? [];

    const chartData = buildChartData(displayResult);
    const oos = displayResult?.aggregatedOutSample;
    const verdictCfg = displayResult ? verdictStyle(displayResult.verdict) : null;
    const VerdictIcon = verdictCfg?.icon ?? CheckCircle;

    return (
        <div className="max-w-4xl mx-auto space-y-6 animate-in fade-in slide-in-from-bottom-4 duration-500">
            <PageHeader
                title="워크포워드 검증"
                subtitle="구간별 인샘플·아웃오브샘플 성과로 과적합 여부를 확인합니다."
                backHref="/backtest"
                backLabel="백테스트 목록"
            />
            {/* 탭 */}
            <div className="flex gap-1 bg-[#f2f4f6] dark:bg-[#20232d] p-1 rounded-xl w-fit">
                <button aria-pressed={tab === 'run'} onClick={() => { setTab('run'); setSelectedHistory(null); }}
                    className={cn('px-5 py-2 rounded-lg text-sm font-semibold transition-all',
                        tab === 'run' ? 'bg-white dark:bg-[#2c303c] shadow-sm text-[#191f28] dark:text-white' : 'text-[#4e5968] dark:text-[#c9ced6] hover:text-[#191f28] dark:hover:text-white')}>
                    <span className="flex items-center gap-1.5"><Play className="w-3.5 h-3.5" /> 실행</span>
                </button>
                <button aria-pressed={tab === 'history'} onClick={() => setTab('history')}
                    className={cn('px-5 py-2 rounded-lg text-sm font-semibold transition-all',
                        tab === 'history' ? 'bg-white dark:bg-[#2c303c] shadow-sm text-[#191f28] dark:text-white' : 'text-[#4e5968] dark:text-[#c9ced6] hover:text-[#191f28] dark:hover:text-white')}>
                    <span className="flex items-center gap-1.5"><History className="w-3.5 h-3.5" /> 이력</span>
                </button>
            </div>

            {deleteId !== null && <DeleteBacktestDialog focusFallback={historyHeadingRef} message="이 이력을 삭제하시겠습니까?" busy={deleting}
                onClose={() => { if (!deleteLock.current) setDeleteId(null); }} onDelete={confirmDelete} />}
            {deleteError && <p role="alert" className="rounded-lg bg-rose-50 p-3 text-sm text-rose-900 dark:bg-rose-950 dark:text-rose-200">{deleteError}</p>}
            {csvError && <p role="alert" className="rounded-lg bg-rose-50 p-3 text-sm text-rose-900 dark:bg-rose-950 dark:text-rose-200">{csvError}</p>}
            {submitError && <p role="alert" className="rounded-lg bg-rose-50 p-3 text-sm text-rose-900 dark:bg-rose-950 dark:text-rose-200">{submitError}</p>}

            {/* 이력 탭 */}
            {tab === 'history' && (
                <div className="rounded-2xl bg-white dark:bg-[#181a21] border border-[#e5e8eb]/80 dark:border-[#282c38] shadow-[0_2px_12px_rgba(15,23,42,0.03)] overflow-hidden">
                    <div className="px-6 py-4 border-b border-slate-100 dark:border-slate-800 bg-slate-50/50 dark:bg-slate-800/50">
                        <h2 ref={historyHeadingRef} tabIndex={-1} className="text-sm font-bold text-slate-700 dark:text-slate-200">Walk Forward 실행 이력</h2>
                    </div>
                    {historyQuery.isError ? (
                        <InlineQueryError message="Walk Forward 실행 이력을 불러오지 못했습니다."
                            retry={() => historyQuery.refetch()} fetching={historyQuery.isFetching} />
                    ) : historyQuery.isPending ? (
                        <div className="p-10 flex justify-center"><Loader2 className="w-6 h-6 animate-spin text-[#3182f6] dark:text-[#4b94ff]" /></div>
                    ) : history.length === 0 ? (
                        <div className="p-10 text-center text-slate-600 dark:text-slate-300 text-sm">이력이 없습니다.</div>
                    ) : (
                        <>
                        {/* 필터 바 */}
                        <div className="px-5 py-3 border-b border-slate-100 dark:border-slate-800 flex flex-wrap items-center gap-3 bg-slate-50/30 dark:bg-slate-800/30">
                            <select
                                value={filterStrategy}
                                onChange={e => setFilterStrategy(e.target.value)}
                                className="max-w-full px-3 py-1.5 text-xs bg-white dark:bg-slate-800 border border-slate-500 rounded-lg text-slate-700 dark:text-slate-200 focus:outline-none focus:ring-2 focus:ring-[#3182f6]/40"
                            >
                                <option value="">전체 전략</option>
                                {historyStrategies.map(s => <option key={s} value={s}>{s}</option>)}
                            </select>
                            <select
                                value={filterCoin}
                                onChange={e => setFilterCoin(e.target.value)}
                                className="max-w-full px-3 py-1.5 text-xs bg-white dark:bg-slate-800 border border-slate-500 rounded-lg text-slate-700 dark:text-slate-200 focus:outline-none focus:ring-2 focus:ring-[#3182f6]/40"
                            >
                                <option value="">전체 코인</option>
                                {historyCoins.map(c => <option key={c} value={c}>{c}</option>)}
                            </select>
                            <select
                                value={filterVerdict}
                                onChange={e => setFilterVerdict(e.target.value)}
                                className="max-w-full px-3 py-1.5 text-xs bg-white dark:bg-slate-800 border border-slate-500 rounded-lg text-slate-700 dark:text-slate-200 focus:outline-none focus:ring-2 focus:ring-[#3182f6]/40"
                            >
                                <option value="">전체 판정</option>
                                {Object.entries(VERDICT_CONFIG).map(([verdict, cfg]) => (
                                    <option key={verdict} value={verdict}>{cfg.label}</option>
                                ))}
                            </select>
                            <BacktestExperimentFilterSelect
                                value={experimentFilter}
                                onChange={setExperimentFilter}
                                className="py-1.5 text-xs"
                            />
                            <label className="flex items-center gap-1.5 text-xs font-medium text-slate-700 dark:text-slate-200">
                                <input
                                    type="checkbox"
                                    checked={eligibleOnly}
                                    onChange={e => setEligibleOnly(e.target.checked)}
                                    className="accent-emerald-600 dark:accent-emerald-400"
                                />
                                승격 적격만
                            </label>
                            <input
                                type="text"
                                value={filterRunId}
                                onChange={e => setFilterRunId(e.target.value)}
                                placeholder="ID 검색"
                                className="w-24 px-3 py-1.5 text-xs bg-white dark:bg-slate-800 border border-slate-500 rounded-lg text-slate-700 dark:text-slate-200 focus:outline-none focus:ring-2 focus:ring-[#3182f6]/40"
                            />
                            {(filterStrategy || filterCoin || filterVerdict || filterRunId || eligibleOnly || experimentFilter !== 'ALL') && (
                                <button
                                    onClick={() => {
                                        setFilterStrategy('');
                                        setFilterCoin('');
                                        setFilterVerdict('');
                                        setFilterRunId('');
                                        setEligibleOnly(false);
                                        setExperimentFilter('ALL');
                                    }}
                                    className="text-xs text-slate-600 dark:text-slate-300 hover:text-slate-600 dark:hover:text-slate-300"
                                >
                                    초기화
                                </button>
                            )}
                            <span className="ml-auto text-xs text-slate-600 dark:text-slate-300">
                                {filteredHistory.length} / {history.length}건
                            </span>
                            <button
                                onClick={async () => {
                                    setCsvError('');
                                    try { await csvExportApi.walkForwardHistory(); }
                                    catch { setCsvError('CSV 다운로드 중 오류가 발생했습니다.'); }
                                }}
                                className="flex shrink-0 items-center gap-1.5 px-3 py-1.5 text-xs bg-emerald-700 hover:bg-emerald-800 text-white font-semibold rounded-lg transition-colors"
                                title="Walk Forward 이력 CSV 다운로드"
                            >
                                <Download className="w-3.5 h-3.5" /> CSV
                            </button>
                        </div>
                        <div className="overflow-x-auto focus-visible:outline focus-visible:-outline-offset-2" role="region" tabIndex={0} aria-label="Walk Forward 실행 이력 표">
                            <table className="w-full whitespace-nowrap text-sm">
                                <thead className="bg-slate-50 dark:bg-slate-800 border-b border-slate-100 dark:border-slate-700 text-xs font-semibold text-slate-600 dark:text-slate-300 uppercase tracking-wider">
                                    <tr>
                                        <th className="px-4 py-3 text-right">#</th>
                                        <th className="px-5 py-3 text-left">전략</th>
                                        <th className="px-5 py-3 text-left">코인</th>
                                        <th className="px-5 py-3 text-left">타임프레임</th>
                                        <th className="px-5 py-3 text-right cursor-pointer select-none hover:text-slate-700 dark:hover:text-slate-200" aria-sort={sortKey === 'overfittingScore' ? (sortDir === 'asc' ? 'ascending' : 'descending') : 'none'}>
                                            <button type="button" onClick={() => toggleSort('overfittingScore')}>과적합 점수 <SortIcon col="overfittingScore" sortKey={sortKey} sortDir={sortDir} /></button>
                                        </th>
                                        <th className="px-5 py-3 text-left">판정</th>
                                        <th className="px-5 py-3 text-right whitespace-nowrap">OOS 수익률</th>
                                        <th className="px-5 py-3 text-right whitespace-nowrap">OOS 기대값</th>
                                        <th className="px-5 py-3 text-right whitespace-nowrap">OOS 거래수</th>
                                        <th className="px-5 py-3 text-left whitespace-nowrap">승격 적격성</th>
                                        <th className="px-5 py-3 text-left cursor-pointer select-none hover:text-slate-700 dark:hover:text-slate-200" aria-sort={sortKey === 'createdAt' ? (sortDir === 'asc' ? 'ascending' : 'descending') : 'none'}>
                                            <button type="button" onClick={() => toggleSort('createdAt')}>실행일 <SortIcon col="createdAt" sortKey={sortKey} sortDir={sortDir} /></button>
                                        </th>
                                        <th className="px-5 py-3"></th>
                                    </tr>
                                </thead>
                                <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                                    {filteredHistory.length === 0 ? (
                                        <tr><td colSpan={12} className="px-5 py-10 text-center text-slate-600 dark:text-slate-300 text-sm">필터 조건에 맞는 이력이 없습니다.</td></tr>
                                    ) : filteredHistory.map((h, i) => {
                                        const cfg = verdictStyle(h.verdict);
                                        const Icon = cfg.icon;
                                        const metrics = h.aggregatedOutSample;
                                        return (
                                            <tr key={h.id ?? i} className="hover:bg-slate-50/50 dark:hover:bg-slate-800/50">
                                                <td className="px-4 py-3 text-right font-mono text-xs text-slate-600 dark:text-slate-300">{h.id ?? '-'}</td>
                                                <td className="px-5 py-3 font-medium text-slate-700 dark:text-slate-200">{h.strategyType}
                                                    <BacktestExperimentBadges result={h} />
                                                </td>
                                                <td className="px-5 py-3 text-slate-600 dark:text-slate-300">{h.coinPair}</td>
                                                <td className="px-5 py-3 text-slate-600 dark:text-slate-300">{h.timeframe}</td>
                                                <td className="px-5 py-3 text-right font-mono font-bold text-slate-700 dark:text-slate-200">
                                                    {(Number(h.overfittingScore) * 100).toFixed(1)}%
                                                </td>
                                                <td className="px-5 py-3">
                                                    <span className={cn('flex items-center gap-1 text-xs font-bold', cfg.color)}>
                                                        <Icon className="w-3.5 h-3.5" />{cfg.label}
                                                    </span>
                                                </td>
                                                <td className={cn('px-5 py-3 text-right font-mono', pnlTextClass(metrics?.totalReturn, 2))}>
                                                    {formatOosPercent(metrics?.totalReturn)}
                                                </td>
                                                <td className="px-5 py-3 text-right font-mono text-slate-700 dark:text-slate-200">
                                                    {formatOosPercent(metrics?.expectancyPct, 4)}
                                                </td>
                                                <td className="px-5 py-3 text-right font-mono text-slate-700 dark:text-slate-200">
                                                    {metrics?.totalTrades ?? '—'}
                                                </td>
                                                <td className="min-w-44 px-5 py-3">
                                                    <EligibilityBadge result={h} />
                                                </td>
                                                <td className="px-5 py-3 text-slate-600 dark:text-slate-300 text-xs">
                                                    {h.createdAt ? format(new Date(h.createdAt), 'yyyy.MM.dd HH:mm') : '-'}
                                                </td>
                                                <td className="px-5 py-3">
                                                    <div className="flex items-center gap-3">
                                                        <button onClick={() => { setSelectedHistory(h); setTab('run'); }}
                                                            className="text-xs text-[#3182f6] dark:text-[#4b94ff] hover:text-indigo-700 font-semibold">
                                                            상세보기
                                                        </button>
                                                        <button
                                                            onClick={() => { if (h.id != null) setDeleteId(h.id); }}
                                                            aria-label={`Walk Forward 이력 #${h.id} 삭제`}
                                                            disabled={h.id == null || deleting}
                                                            className="text-slate-600 dark:text-slate-300 hover:text-rose-800 dark:hover:text-rose-200 transition-colors disabled:opacity-40"
                                                        >
                                                            {deleting && deleteId === h.id
                                                                ? <Loader2 className="w-3.5 h-3.5 animate-spin" />
                                                                : <Trash2 className="w-3.5 h-3.5" />}
                                                        </button>
                                                    </div>
                                                </td>
                                            </tr>
                                        );
                                    })}
                                </tbody>
                            </table>
                        </div>
                        </>
                    )}
                </div>
            )}

            {/* Form */}
            {tab === 'run' && <form onSubmit={handleSubmit} className="p-4 sm:p-8 rounded-2xl bg-white dark:bg-[#181a21] border border-[#e5e8eb]/80 dark:border-[#282c38] shadow-[0_2px_12px_rgba(15,23,42,0.03)] space-y-8">
                <div>
                    <h2 className="text-xl font-bold text-slate-800 dark:text-slate-100 tracking-tight">Walk Forward Test</h2>
                    <p className="text-sm text-slate-600 dark:text-slate-300 mt-1">데이터를 학습/검증 구간으로 분할하여 과적합 여부를 검증합니다.</p>
                </div>

                {strategyQuery.isError && <InlineQueryError message="전략 목록을 불러오지 못했습니다. 화면에 표시된 전략으로 실행할 수 있습니다."
                    retry={() => strategyQuery.refetch()} fetching={strategyQuery.isFetching} />}
                {coinQuery.isError && <InlineQueryError message="코인 목록을 불러오지 못했습니다. 화면에 표시된 코인을 사용할 수 있습니다."
                    retry={() => coinQuery.refetch()} fetching={coinQuery.isFetching} />}
                {coinQuery.isSuccess && !coinQuery.data.length && <p role="status" className="text-sm text-slate-600 dark:text-slate-300">코인 목록이 비어 있어 KRW-BTC를 기본값으로 제공합니다.</p>}

                <div className="grid grid-cols-1 md:grid-cols-2 gap-x-8 gap-y-6">
                    <div className="space-y-2">
                        <label htmlFor="wf-strategyType" className="text-sm font-semibold text-slate-700 dark:text-slate-200 ml-1">전략 유형</label>
                        <select
                            className="w-full p-3 bg-slate-50 dark:bg-slate-800 border border-slate-500 rounded-xl text-sm font-medium text-slate-800 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-[#3182f6]/40"
                            id="wf-strategyType"
                            value={form.strategyType}
                            onChange={(e) => {
                                const nextStrategy = e.target.value;
                                setForm(f => ({
                                    ...f,
                                    strategyType: nextStrategy,
                                    timeframe: nextStrategy === 'DAILY_SMA20' ? 'H1' : f.timeframe,
                                }));
                            }}
                        >
                            {!strategies.some(s => s.name === form.strategyType && isResearchStrategy(s)) && (
                                <option value={form.strategyType}>{form.strategyType}</option>
                            )}
                            {strategies.filter(isResearchStrategy).map(s => <option key={s.name} value={s.name}>{s.name}</option>)}
                        </select>
                        <ResearchStrategyBadges strategy={strategies.find(s => s.name === form.strategyType)} />
                    </div>

                    <div className="space-y-2">
                        <label htmlFor="wf-coinPair" className="text-sm font-semibold text-slate-700 dark:text-slate-200 ml-1">코인 페어</label>
                        <select
                            className="w-full p-3 bg-slate-50 dark:bg-slate-800 border border-slate-500 rounded-xl text-sm font-medium text-slate-800 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-[#3182f6]/40"
                            id="wf-coinPair"
                            value={form.coinPair}
                            onChange={(e) => setForm({ ...form, coinPair: e.target.value })}
                        >
                            {coins.map(c => <option key={c} value={c}>{c}</option>)}
                        </select>
                    </div>

                    <div className="space-y-2">
                        <label htmlFor="wf-timeframe" className="text-sm font-semibold text-slate-700 dark:text-slate-200 ml-1">타임프레임</label>
                        <select
                            className="w-full p-3 bg-slate-50 dark:bg-slate-800 border border-slate-500 rounded-xl text-sm font-medium text-slate-800 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-[#3182f6]/40 disabled:opacity-70 disabled:cursor-not-allowed"
                            id="wf-timeframe"
                            value={form.timeframe}
                            disabled={form.strategyType === 'DAILY_SMA20'}
                            onChange={(e) => setForm({ ...form, timeframe: e.target.value as Timeframe })}
                        >
                            <option value="M1">1분 (M1)</option>
                            <option value="M5">5분 (M5)</option>
                            <option value="M15">15분 (M15)</option>
                            <option value="M30">30분 (M30)</option>
                            <option value="H1">1시간 (H1)</option>
                            <option value="H4">4시간 (H4)</option>
                            <option value="D1">1일 (D1)</option>
                        </select>
                        {form.strategyType === 'DAILY_SMA20' && (
                            <p className="text-xs text-amber-800 dark:text-amber-200 ml-1">
                                DAILY_SMA20 전략은 H1(1시간봉) 전용으로 자동 고정됩니다.
                            </p>
                        )}
                    </div>

                    <div className="space-y-2">
                        <label htmlFor="wf-windowCount" className="text-sm font-semibold text-slate-700 dark:text-slate-200 ml-1">윈도우 수</label>
                        <input
                            type="number"
                            min={2}
                            max={10}
                            className="w-full p-3 bg-white dark:bg-slate-800 border border-slate-500 rounded-xl text-sm font-medium text-slate-800 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-[#3182f6]/40"
                            id="wf-windowCount"
                            value={form.windowCount}
                            onChange={(e) => setForm({ ...form, windowCount: Number(e.target.value) })}
                        />
                    </div>

                    <div className="space-y-2">
                        <label htmlFor="wf-inSampleRatio" className="text-sm font-semibold text-slate-700 dark:text-slate-200 ml-1">In-Sample 비율</label>
                        <input
                            type="number"
                            step={0.05}
                            min={0.5}
                            max={0.9}
                            className="w-full p-3 bg-white dark:bg-slate-800 border border-slate-500 rounded-xl text-sm font-medium text-slate-800 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-[#3182f6]/40"
                            id="wf-inSampleRatio"
                            value={form.inSampleRatio}
                            onChange={(e) => setForm({ ...form, inSampleRatio: Number(e.target.value) })}
                        />
                    </div>

                    <div className="space-y-2">
                        <label htmlFor="wf-startDate" className="text-sm font-semibold text-slate-700 dark:text-slate-200 ml-1">시작일</label>
                        <input
                            type="date"
                            className="w-full p-3 bg-white dark:bg-slate-800 border border-slate-500 rounded-xl text-sm font-medium text-slate-800 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-[#3182f6]/40"
                            id="wf-startDate"
                            value={form.startDate}
                            onChange={(e) => setForm({ ...form, startDate: e.target.value })}
                        />
                    </div>

                    <div className="space-y-2">
                        <label htmlFor="wf-endDate" className="text-sm font-semibold text-slate-700 dark:text-slate-200 ml-1">종료일</label>
                        <input
                            type="date"
                            className="w-full p-3 bg-white dark:bg-slate-800 border border-slate-500 rounded-xl text-sm font-medium text-slate-800 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-[#3182f6]/40"
                            id="wf-endDate"
                            value={form.endDate}
                            onChange={(e) => setForm({ ...form, endDate: e.target.value })}
                        />
                    </div>
                </div>

                <ExitOverrideFields
                    values={exitOverrides}
                    onChange={setExitOverrides}
                    includesDailySma={includesDailySma}
                />
                <EntryFilterFields
                    values={entryFilter}
                    onChange={setEntryFilter}
                    timeframe={form.timeframe}
                    includesDailySma={includesDailySma}
                    error={entryFilterResult.error}
                />
                <VolTargetFields values={volTarget} onChange={setVolTarget} error={volTargetResult.error} />

                <div className="pt-6 border-t border-slate-100 dark:border-slate-800 flex justify-end">
                    <button
                        type="submit"
                        disabled={loading || strategyQuery.isPending || coinQuery.isPending || hasOptionError}
                        className="flex items-center gap-2 bg-[#3182f6] hover:bg-[#1b64da] text-white font-semibold py-3 px-8 rounded-xl transition-colors active:scale-[0.98] disabled:opacity-70 disabled:pointer-events-none"
                    >
                        {loading ? (
                            <><Loader2 className="w-5 h-5 animate-spin" /> 분석 중...</>
                        ) : (
                            <><Play className="w-5 h-5 fill-current" /> Walk Forward 실행</>
                        )}
                    </button>
                </div>
            </form>}

            {/* Result (실행 결과 or 이력에서 선택한 결과) */}
            {tab === 'run' && displayResult && (
                <>
                    {selectedHistory && (
                        <div className="flex items-center gap-2 text-sm text-[#3182f6] dark:text-[#4b94ff] font-medium">
                            <History className="w-4 h-4" />
                            이력에서 불러온 결과 — {selectedHistory.strategyType} / {selectedHistory.coinPair}
                            <button onClick={() => setSelectedHistory(null)} className="ml-2 text-xs text-slate-600 dark:text-slate-300 hover:text-slate-600">✕ 닫기</button>
                        </div>
                    )}
                    {/* Verdict */}
                    <div className={cn('rounded-2xl border p-6 space-y-4', verdictCfg?.bg)}>
                        <div className="flex flex-wrap items-start justify-between gap-4">
                            <div className="flex items-center gap-3">
                                <VerdictIcon className={cn('w-8 h-8 shrink-0', verdictCfg?.color)} />
                                <div>
                                    <div className={cn('text-lg font-bold', verdictCfg?.color)}>
                                        {verdictCfg?.label}
                                    </div>
                                    <div className="text-sm text-slate-600 dark:text-slate-300">
                                        과적합 점수 <span className="font-mono font-bold">{(Number(displayResult.overfittingScore) * 100).toFixed(1)}%</span>
                                        <p className="mt-1 text-xs">30% 미만 과적합 낮음 · 30~50% 주의 · 50% 초과 과적합 경고</p>
                                    </div>
                                </div>
                            </div>
                            <EligibilityBadge result={displayResult} />
                        </div>
                        <dl className="grid grid-cols-1 gap-4 text-sm sm:grid-cols-3">
                            <div>
                                <dt className="text-slate-600 dark:text-slate-300">OOS 수익률</dt>
                                <dd className={cn('font-mono font-bold', pnlTextClass(oos?.totalReturn, 2))}>{formatOosPercent(oos?.totalReturn)}</dd>
                            </div>
                            <div>
                                <dt className="text-slate-600 dark:text-slate-300">OOS 기대값</dt>
                                <dd className="font-mono font-bold text-slate-900 dark:text-slate-100">{formatOosPercent(oos?.expectancyPct, 4)}</dd>
                            </div>
                            <div>
                                <dt className="text-slate-600 dark:text-slate-300">OOS 거래수</dt>
                                <dd className="font-mono font-bold text-slate-900 dark:text-slate-100">{oos?.totalTrades ?? '—'}</dd>
                            </div>
                        </dl>
                    </div>

                    {/* Chart */}
                    <div className="rounded-2xl bg-white dark:bg-[#181a21] border border-[#e5e8eb]/80 dark:border-[#282c38] shadow-[0_2px_12px_rgba(15,23,42,0.03)] overflow-hidden">
                        <div className="px-6 py-4 border-b border-slate-100 dark:border-slate-800 bg-slate-50/50 dark:bg-slate-800/50">
                            <h2 className="text-sm font-bold text-slate-700 dark:text-slate-200">In-Sample vs Out-Sample 수익률</h2>
                        </div>
                        <div className={`p-2 sm:p-4 ${BACKTEST_CHART_THEME}`} style={{ height: 300 }}>
                            <ResponsiveContainer width="100%" height="100%">
                                <BarChart data={chartData} margin={{ top: 10, right: 8, bottom: 0, left: 0 }}>
                                    <CartesianGrid strokeDasharray="3 3" stroke="var(--chart-grid)" />
                                    <XAxis axisLine={{ stroke: 'var(--chart-grid)' }} tickLine={false} dataKey="name" tick={{ fontSize: 12, fill: 'var(--chart-text)' }} />
                                    <YAxis width={52} axisLine={{ stroke: 'var(--chart-grid)' }} tickLine={false} tickFormatter={v => `${v}%`} tick={{ fontSize: 12, fill: 'var(--chart-text)' }} />
                                    <Tooltip contentStyle={backtestTooltipStyle} labelStyle={{ color: 'var(--chart-text)' }}
                                        itemStyle={{ color: 'var(--chart-text)' }} cursor={{ fill: 'var(--chart-grid)', opacity: 0.18 }} formatter={(v: number | undefined) => [`${Number(v ?? 0).toFixed(2)}%`]} />
                                    <Legend formatter={value => <span style={{ color: 'var(--chart-text)' }}>{value}</span>} wrapperStyle={{ fontSize: '0.75rem' }} />
                                    <Bar dataKey="inSample" name="In-Sample (학습)" fill="var(--chart-in)" radius={[4, 4, 0, 0]} />
                                    <Bar dataKey="outSample" name="Out-Sample (검증)" fill="var(--chart-out)" radius={[4, 4, 0, 0]} />
                                </BarChart>
                            </ResponsiveContainer>
                        </div>
                    </div>

                    {/* Window Details */}
                    <div className="rounded-2xl bg-white dark:bg-[#181a21] border border-[#e5e8eb]/80 dark:border-[#282c38] shadow-[0_2px_12px_rgba(15,23,42,0.03)] overflow-hidden">
                        <div className="px-6 py-4 border-b border-slate-100 dark:border-slate-800 bg-slate-50/50 dark:bg-slate-800/50">
                            <h2 className="text-sm font-bold text-slate-700 dark:text-slate-200">윈도우 상세</h2>
                        </div>
                        <div className="overflow-x-auto focus-visible:outline focus-visible:-outline-offset-2" role="region" tabIndex={0} aria-label="Walk Forward 윈도우 상세 표">
                            <table className="w-full whitespace-nowrap text-sm">
                                <thead className="bg-slate-50 dark:bg-slate-800 border-b border-slate-100 dark:border-slate-700 text-xs font-semibold text-slate-600 dark:text-slate-300 uppercase tracking-wider">
                                    <tr>
                                        <th className="px-5 py-3 text-left">윈도우</th>
                                        <th className="px-5 py-3 text-left">In-Sample 기간</th>
                                        <th className="px-5 py-3 text-right">In-Sample 수익률</th>
                                        <th className="px-5 py-3 text-left">Out-Sample 기간</th>
                                        <th className="px-5 py-3 text-right">Out-Sample 수익률</th>
                                        <th className="px-5 py-3 text-right">하락률</th>
                                    </tr>
                                </thead>
                                <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                                    {displayResult.windows?.map((w, i) => {
                                        const inPct  = Number(w.inSample?.totalReturn  ?? 0);
                                        const outPct = Number(w.outSample?.totalReturn ?? 0);
                                        const dropoff = inPct !== 0
                                            ? ((inPct - outPct) / Math.abs(inPct)) * 100
                                            : 0;
                                        const fmtDate = (s?: string) => s ? format(new Date(s), 'yy.MM.dd') : '-';
                                        return (
                                            <tr key={i} className="hover:bg-slate-50/50 dark:hover:bg-slate-800/50">
                                                <td className="px-5 py-3 font-medium text-slate-700 dark:text-slate-200">Window {i + 1}</td>
                                                <td className="px-5 py-3 text-slate-600 dark:text-slate-300 text-xs">{fmtDate(w.inSample?.start)} ~ {fmtDate(w.inSample?.end)}</td>
                                                <td className={cn('px-5 py-3 text-right font-mono font-bold', pnlTextClass(inPct, 2))}>
                                                    {formatSignedPct(inPct, 2)}
                                                </td>
                                                <td className="px-5 py-3 text-slate-600 dark:text-slate-300 text-xs">{fmtDate(w.outSample?.start)} ~ {fmtDate(w.outSample?.end)}</td>
                                                <td className={cn('px-5 py-3 text-right font-mono font-bold', pnlTextClass(outPct, 2))}>
                                                    {formatSignedPct(outPct, 2)}
                                                </td>
                                                <td className={cn('px-5 py-3 text-right font-mono text-sm', dropoff > 50 ? 'text-rose-800 dark:text-rose-200 font-bold' : dropoff > 30 ? 'text-amber-800 dark:text-amber-200' : 'text-slate-600 dark:text-slate-300')}>
                                                    {dropoff.toFixed(1)}%
                                                </td>
                                            </tr>
                                        );
                                    })}
                                </tbody>
                            </table>
                        </div>
                    </div>
                </>
            )}
        </div>
    );
}
