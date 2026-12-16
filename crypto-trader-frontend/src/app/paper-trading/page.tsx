'use client';

import { usePaperSessions, useStartPaperSession, useStopPaperSession, useStopAllPaperSessions } from '@/hooks';
import { PaperSession, PaperTradingStartRequest, MultiStrategyPaperRequest, StrategyInfo } from '@/lib/types';
import { strategyApi, systemApi, paperTradingApi } from '@/lib/api';
import { useState, useEffect } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import Link from 'next/link';
import { Loader2, Play, Square, Plus, TrendingUp, TrendingDown, Activity, Settings, History, Bell } from 'lucide-react';
import { cn } from '@/lib/utils';
import { ALPHA6_H4_TREND_BADGE_LABEL, isAlpha6H4TrendSession, parsePaperSessionBadges } from '@/lib/paperSessionBadges';
import { isPaperExperimentSummaryCandidate, summarizePaperExperiment, type PaperExperimentMetrics } from '@/lib/paperExperimentSummary';
import { getPaperStrategyAvailability, isSessionStrategy } from '@/lib/strategyAvailability';
import { parseEntryFilter, parseMaxHoldHours, parseVolTarget, sessionCreationOptions, type EntryFilterInput, type VolTargetInput } from '@/lib/tradingFormOptions';
import { EntryFilterFields } from '@/components/backtest/EntryFilterFields';
import { MaxHoldHoursField } from '@/components/session-create/MaxHoldHoursField';
import { VolTargetFields } from '@/components/session-create/VolTargetFields';
import { isPendingValuation, krwOrDash, pctOrNull, PENDING_VALUATION_LABEL, stopResultText, PaperStopResult } from '@/lib/paperValuation';
import { ConfirmStopDialog } from '@/components/AccessibleDialog';
import { apiErrorMessage, requireApiSuccess } from '@/lib/apiFeedback';
import { runningUnprotectedPaperSessions } from '@/lib/paperSessionProtection.mjs';
import { paperKeys } from '@/hooks/usePaperTrading';
import { format } from 'date-fns';

const TIMEFRAMES = [
    { value: 'M1', label: '1분' },
    { value: 'M5', label: '5분' },
    { value: 'M15', label: '15분' },
    { value: 'H1', label: '1시간' },
    { value: 'H4', label: '4시간' },
    { value: 'D1', label: '일봉' },
];

const MAX_SESSIONS = 120;
const DEFAULT_TIMEFRAME = 'M15';
const SESSION_FILTERS = [
    { value: 'all', label: '전체' },
    { value: 'ab', label: 'F1+F2 A/B' },
    { value: 'f1f2-vt', label: 'F1+F2+VT' },
    { value: 'general', label: '일반' },
] as const;
type SessionFilter = typeof SESSION_FILTERS[number]['value'];

const ALL_STRATEGIES = [
    'DAILY_SMA20',
    'COMPOSITE_MOMENTUM_ICHIMOKU_V2',
    'COMPOSITE_BREAKOUT',
    'COMPOSITE_REGIME_ROUTER',
    'COMPOSITE_MTF_BTC',
    'COMPOSITE_MTF_MOMENTUM',
    'COMPOSITE_MTF_CONFIRMED',
    'COMPOSITE_MEANREV_BB',
    'COMPOSITE_PULLBACK_MTF',
    'HEIKIN_ASHI_STOCH',
];
const STRATEGY_LABELS: Record<string, string> = {
    DAILY_SMA20: 'DAILY_SMA20 (일봉 20일 SMA · H1 전용)',
    HEIKIN_ASHI_STOCH: 'HEIKIN_ASHI_STOCH (하이키나시+200EMA+StochRSI)',
    H4_TREND_EXPANSION: 'H4_TREND_EXPANSION (H4 추세 확장 · Alpha #6 · H4 전용)',
};

export default function PaperTradingPage() {
    const [showNewForm, setShowNewForm] = useState(false);
    const [entryFilter, setEntryFilter] = useState<EntryFilterInput | null>(null);
    const [volTarget, setVolTarget] = useState<VolTargetInput | null>(null);
    const [maxHoldHours, setMaxHoldHours] = useState('');
    const [sessionFilter, setSessionFilter] = useState<SessionFilter>('all');
    // v1.153 G: 정지 응답의 청산 대기 수를 그대로 보인다(대기가 있으면 정산 완료가 아니다).
    const [stopNotice, setStopNotice] = useState<{ text: string; pending: boolean } | null>(null);
    const showStop = (r: PaperStopResult | undefined, kind: 'single' | 'all') =>
        setStopNotice({ text: stopResultText(r, kind), pending: r?.pendingCloseCount !== 0 });
    const [strategyCatalog, setStrategyCatalog] = useState<StrategyInfo[]>([]);
    const [coins, setCoins] = useState<string[]>([]);
    const [selectedStrategies, setSelectedStrategies] = useState<string[]>([]);
    const [config, setConfig] = useState<Omit<PaperTradingStartRequest, 'strategyType'>>({
        coinPair: 'KRW-BTC',
        timeframe: DEFAULT_TIMEFRAME,
        initialCapital: 10000000,
        enableTelegram: false,
    });

    const [catalogError, setCatalogError] = useState('');
    const [coinsError, setCoinsError] = useState('');
    const [stopError, setStopError] = useState('');
    const [stopSelection, setStopSelection] = useState<{ ids: number[]; bulk: boolean } | null>(null);

    useEffect(() => {
        let active = true;
        strategyApi.list().then(res => {
            requireApiSuccess(res, '전략 목록을 불러오지 못했습니다.');
            if (!res.data) throw new Error('전략 목록을 불러오지 못했습니다.');
            if (!active) return;
            const catalog = res.data.filter(isSessionStrategy);
            setStrategyCatalog(catalog);
            const first = catalog.find(s => getPaperStrategyAvailability(s, DEFAULT_TIMEFRAME).selectable);
            if (first) setSelectedStrategies([first.name]);
        }).catch(error => {
            if (active) setCatalogError(apiErrorMessage(error, '전략 목록을 불러오지 못했습니다.'));
        });
        systemApi.coins().then(res => {
            requireApiSuccess(res, '코인 목록을 불러오지 못했습니다.');
            if (!res.data) throw new Error('코인 목록을 불러오지 못했습니다.');
            if (!active) return;
            setCoins(res.data);
            const first = res.data[0];
            if (first) setConfig(c => ({ ...c, coinPair: first }));
        }).catch(error => {
            if (active) setCoinsError(apiErrorMessage(error, '코인 목록을 불러오지 못했습니다.'));
        });
        return () => { active = false; };
    }, []);

    const { data: sessions = [], isLoading, isError: sessionsError, refetch } = usePaperSessions();
    const queryClient = useQueryClient();

    const startMutation = useStartPaperSession();
    const startMultiMutation = useMutation({
        mutationFn: (req: MultiStrategyPaperRequest) => paperTradingApi.startMulti(req),
        onSuccess: () => queryClient.invalidateQueries({ queryKey: paperKeys.sessions() }),
    });

    const stopMutation = useStopPaperSession();
    const stopAllMutation = useStopAllPaperSessions();
    const runningSessions = sessionsError ? [] : runningUnprotectedPaperSessions(sessions);
    const stopping = stopMutation.isPending || stopAllMutation.isPending;
    const handleStop = () => {
        if (!stopSelection || stopping) return;
        const { ids, bulk } = stopSelection;
        setStopSelection(null);
        setStopNotice(null);
        setStopError('');
        if (!ids.every(id => runningSessions.some(session => session.id === id))) {
            setStopError('실행 세션 목록이 변경되었습니다. 중단 대상을 다시 확인하세요.');
            return;
        }
        const onError = (error: unknown) => setStopError(apiErrorMessage(error, '세션 중단에 실패했습니다.'));
        if (bulk) {
            stopAllMutation.mutate(ids, {
                onError,
                onSuccess: responses => {
                    const counts = responses.map(response => (response.data as PaperStopResult | null)?.pendingCloseCount);
                    const pendingCloseCount = counts.reduce<number | null>(
                        (sum, count) => sum === null || count == null ? null : sum + count, 0,
                    );
                    showStop({ stoppedCount: responses.length, pendingCloseCount }, 'all');
                },
            });
        } else {
            stopMutation.mutate(ids[0], {
                onError,
                onSuccess: res => showStop(res.data as PaperStopResult, 'single'),
            });
        }
    };
    const runningCards = runningSessions.map(session => {
        const badges = parsePaperSessionBadges(session.strategyParams);
        const group: Exclude<SessionFilter, 'all'> = badges.isF1F2VolTargetSession ? 'f1f2-vt' : badges.isF1F2AbSession ? 'ab' : 'general';
        return { session, badges, group };
    });
    const visibleCards = runningCards.filter(({ group }) =>
        sessionFilter === 'all' || group === sessionFilter
    );
    const experimentSummary = sessionFilter === 'ab' || sessionFilter === 'f1f2-vt'
        ? summarizePaperExperiment(sessionFilter, visibleCards.filter(card =>
            isPaperExperimentSummaryCandidate(sessionFilter, card)
        ))
        : null;
    const occupiedSlots = sessions.filter(session => session.status === 'RUNNING').length;
    const canAddMore = !sessionsError && occupiedSlots < MAX_SESSIONS;

    const strategyChoices = (strategyCatalog.length > 0
        ? strategyCatalog
        : ALL_STRATEGIES.map(name => ({ name, recommendedCoins: [] }))
    ).map(strategy => ({
        ...strategy,
        ...getPaperStrategyAvailability(strategy, config.timeframe),
        label: STRATEGY_LABELS[strategy.name] ?? strategy.name,
    }));
    const strategyList = strategyChoices.filter(s => s.selectable);
    const blockedStrategies = strategyChoices.filter(s => !s.selectable);
    const hasBlockedSelection = selectedStrategies.some(name => !strategyList.some(s => s.name === name));

    const isDailySmaIncluded = selectedStrategies.includes('DAILY_SMA20');
    const isDailySmaOnly = isDailySmaIncluded && selectedStrategies.length === 1;
    const isMulti = selectedStrategies.length >= 2;
    const entryFilterResult = parseEntryFilter(entryFilter, config.timeframe, isDailySmaIncluded);
    const volTargetResult = parseVolTarget(volTarget, config.timeframe, isDailySmaIncluded);
    const holdHoursResult = parseMaxHoldHours(maxHoldHours, isMulti);
    const hasOptionError = Boolean(entryFilterResult.error || holdHoursResult.error || volTargetResult.error);

    // DAILY_SMA20 단독 선택으로 전환되면(복수 선택 해제 포함) 항상 H1로 보정한다.
    if (isDailySmaOnly && config.timeframe !== 'H1') {
        setConfig({ ...config, timeframe: 'H1' });
    }

    const toggleStrategy = (name: string) => setSelectedStrategies(prev =>
        prev.includes(name) ? prev.filter(s => s !== name) : [...prev, name],
    );

    const selectAll = () => setSelectedStrategies(prev => [...new Set([...prev, ...strategyList.map(s => s.name)])]);
    const clearAll = () => setSelectedStrategies([]);

    const isPending = startMutation.isPending || startMultiMutation.isPending;
    const isError = startMutation.isError || startMultiMutation.isError;

    const closeNewForm = () => {
        setShowNewForm(false);
        setEntryFilter(null);
        setVolTarget(null);
        setMaxHoldHours('');
    };

    const handleStart = () => {
        if (selectedStrategies.length === 0 || hasBlockedSelection || hasOptionError) return;
        // 신규 모의투자 세션은 백테스트·실전과 동일한 Phase 0 정합성(LIVE_ALIGNED)으로 기본 생성한다.
        // 기존 운영 중인 66개 검증 세션(522~587)은 키가 없는 상태로 유지되어 종전 경로를 보존한다.
        const alignedParams = { ...(config.strategyParams ?? {}), paperExecutionMode: 'LIVE_ALIGNED' };
        const options = sessionCreationOptions(entryFilterResult.value, holdHoursResult.value, alignedParams, volTargetResult.value);
        if (isMulti) {
            startMultiMutation.mutate(
                { ...config, strategyTypes: selectedStrategies, strategyParams: options.strategyParams },
                { onSuccess: closeNewForm }
            );
        } else {
            startMutation.mutate(
                { ...config, strategyType: selectedStrategies[0], ...options },
                { onSuccess: closeNewForm }
            );
        }
    };

    if (isLoading) {
        return (
            <div className="flex flex-col items-center justify-center p-20 text-slate-600 dark:text-slate-300 gap-4">
                <Loader2 className="w-8 h-8 animate-spin text-indigo-500" />
                <p>세션 목록 로딩 중...</p>
            </div>
        );
    }

    return (
        <div className="space-y-6 animate-in fade-in duration-500">
            {stopSelection && (
                <ConfirmStopDialog
                    message={stopSelection.bulk
                        ? '선택된 비보호 실행 세션 ' + stopSelection.ids.length + '개를 정지하시겠습니까?'
                        : '세션 #' + stopSelection.ids[0] + '을 중단하시겠습니까?'}
                    onClose={() => setStopSelection(null)}
                    onConfirm={handleStop}
                />
            )}
            {stopError && <p role="alert" className="text-sm text-rose-800 dark:text-rose-200">{stopError}</p>}
            {stopNotice && (
                <div
                    role="status"
                    data-testid="paper-stop-result"
                    className={cn(
                        'px-4 py-3 rounded-xl border text-sm font-medium',
                        stopNotice.pending
                            ? 'bg-amber-50 text-amber-800 border-amber-200 dark:bg-amber-900/20 dark:text-amber-200 dark:border-amber-800'
                            : 'bg-emerald-50 text-emerald-800 border-emerald-200 dark:bg-emerald-900/20 dark:text-emerald-200 dark:border-emerald-800'
                    )}
                >
                    {stopNotice.text}
                </div>
            )}
            {/* Header */}
            <div className="flex items-center justify-between flex-wrap gap-3">
                <div>
                    <div className="flex flex-wrap items-center gap-2">
                        <Activity className="w-6 h-6 text-indigo-500" />
                        <h1 className="text-2xl font-bold text-slate-800 dark:text-slate-100 tracking-tight">모의투자</h1>
                        {!sessionsError && <span className="ml-1 px-2.5 py-0.5 text-xs font-bold rounded-full bg-indigo-50 text-indigo-800 dark:bg-indigo-950 dark:text-indigo-200 border border-indigo-100">
                            전체 슬롯 {occupiedSlots}/{MAX_SESSIONS} (보호 세션 포함)
                        </span>}
                    </div>
                    <p className="text-sm text-slate-600 dark:text-slate-300 mt-1">최대 {MAX_SESSIONS}개 세션을 동시에 운영할 수 있습니다.</p>
                </div>
                <div className="flex flex-wrap gap-2">
                    <Link
                        href="/paper-trading/history"
                        className="flex items-center gap-2 px-4 py-2 text-slate-600 dark:text-slate-300 bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 hover:bg-slate-50 dark:hover:bg-slate-700 text-sm font-semibold rounded-xl transition-colors"
                    >
                        <History className="w-4 h-4" />
                        이력
                    </Link>
                    {runningSessions.length > 0 && (
                        <button
                            onClick={() => {
                                if (!stopping) setStopSelection({ ids: runningSessions.map(session => session.id), bulk: true });
                            }}
                            aria-disabled={stopping}
                            className="flex items-center gap-2 px-4 py-2 bg-rose-700 hover:bg-rose-800 text-white text-sm font-semibold rounded-xl shadow-sm transition-colors aria-disabled:cursor-not-allowed"
                        >
                            {stopAllMutation.isPending ? <Loader2 className="w-4 h-4 animate-spin" /> : <Square className="w-4 h-4" fill="currentColor" />}
                            일괄 정지
                        </button>
                    )}
                    {canAddMore && (
                        <button
                            onClick={() => showNewForm ? closeNewForm() : setShowNewForm(true)}
                            className="flex items-center gap-2 px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white text-sm font-semibold rounded-xl shadow-sm transition-colors"
                        >
                            <Plus className="w-4 h-4" />
                            새 세션
                        </button>
                    )}
                </div>
            </div>

            <p className="rounded-xl border border-slate-200 bg-slate-50 px-4 py-3 text-sm text-slate-700 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200">
                보호 세션은 비열람 정책에 따라 목록과 집계에서 숨김 처리됩니다. 일괄 정지는 비보호 실행 세션에만 적용됩니다.
            </p>
            {catalogError && <p role="alert" className="text-sm text-amber-800 dark:text-amber-200">전략 조회 실패 · {catalogError}</p>}
            {coinsError && <p role="alert" className="text-sm text-amber-800 dark:text-amber-200">코인 조회 실패 · {coinsError}</p>}

            {/* New session form */}
            {showNewForm && (
                <div className="bg-white dark:bg-slate-900 rounded-2xl shadow-sm border border-indigo-100 dark:border-slate-700 p-6 space-y-5">
                    <div className="flex items-center justify-between flex-wrap gap-2">
                        <div className="flex items-center gap-2">
                            <Settings className="w-5 h-5 text-slate-600 dark:text-slate-300" />
                            <h2 className="text-lg font-bold text-slate-800 dark:text-slate-100">새 모의투자 세션</h2>
                        </div>
                        <span className="px-2.5 py-1 text-[11px] font-semibold rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200 dark:bg-emerald-950/40 dark:text-emerald-300 dark:border-emerald-800">
                            실전·백테스트 정합 모드 (LIVE_ALIGNED)
                        </span>
                    </div>

                    <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
                        {/* 전략 선택 — 멀티 체크박스 */}
                        <div className="md:col-span-2 space-y-2">
                            <div className="flex items-center justify-between">
                                <label className="text-sm font-semibold text-slate-700 dark:text-slate-200">
                                    전략 선택
                                    <span className="ml-2 px-1.5 py-0.5 text-[11px] font-bold rounded bg-indigo-100 text-indigo-700 dark:bg-indigo-900 dark:text-indigo-300">
                                        {selectedStrategies.length}개 선택
                                    </span>
                                    {selectedStrategies.length >= 2 && (
                                        <span className="ml-1.5 text-[11px] text-indigo-500 font-normal">→ 전략별 독립 세션 {selectedStrategies.length}개 생성</span>
                                    )}
                                </label>
                                <div className="flex gap-2 text-xs">
                                    <button type="button" onClick={selectAll} className="text-indigo-700 hover:text-indigo-900 dark:text-indigo-300 dark:hover:text-indigo-100 font-semibold">전체 선택</button>
                                    <span className="text-slate-300">|</span>
                                    <button type="button" onClick={clearAll} className="text-slate-600 hover:text-slate-800 dark:text-slate-300 dark:hover:text-slate-100 font-semibold">전체 해제</button>
                                </div>
                            </div>
                            <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-2">
                                {strategyList.map(s => {
                                    const checked = selectedStrategies.includes(s.name);
                                    const recCoins = s.recommendedCoins ?? [];
                                    return (
                                        <button
                                            key={s.name}
                                            type="button"
                                            aria-pressed={checked}
                                            onClick={() => toggleStrategy(s.name)}
                                            className={cn(
                                                'flex flex-col gap-1 px-3 py-2 rounded-xl border text-xs font-semibold transition-all text-left',
                                                checked
                                                    ? 'bg-indigo-600 text-white border-indigo-600 shadow-sm'
                                                    : 'bg-white dark:bg-slate-800 text-slate-600 dark:text-slate-300 border-slate-200 dark:border-slate-600 hover:border-indigo-300'
                                            )}
                                        >
                                            <span className="flex items-center gap-2">
                                                <span className={cn(
                                                    'w-3.5 h-3.5 rounded border-2 flex-shrink-0 flex items-center justify-center',
                                                    checked ? 'bg-white border-white' : 'border-slate-400'
                                                )}>
                                                    {checked && <span className="w-1.5 h-1.5 rounded-sm bg-indigo-600" />}
                                                </span>
                                                <span className="truncate">{s.label}</span>
                                            </span>
                                            <span className={checked ? 'text-white' : 'text-slate-700 dark:text-slate-200'}>
                                                {s.codeReadiness ?? '코드 분류 미확인'} · DB 활성
                                            </span>
                                            {recCoins.length > 0 && (
                                                <span className="flex flex-wrap gap-1 pl-5">
                                                    {recCoins.map(coin => (
                                                        <span
                                                            key={coin}
                                                            className={cn(
                                                                'px-1.5 py-0.5 rounded text-[10px] font-bold',
                                                                checked
                                                                    ? 'bg-indigo-800 text-white'
                                                                    : 'bg-indigo-50 text-indigo-600 dark:bg-indigo-900/40 dark:text-indigo-300'
                                                            )}
                                                        >
                                                            {coin}
                                                        </span>
                                                    ))}
                                                </span>
                                            )}
                                        </button>
                                    );
                                })}
                            </div>
                            {strategyList.length === 0 && (
                                <p className="text-sm text-slate-700 dark:text-slate-200">현재 주기에 선택 가능한 전략이 없습니다.</p>
                            )}
                            {blockedStrategies.length > 0 && (
                                <details className="rounded-xl border border-amber-300 bg-amber-50 p-3 text-amber-950 dark:border-amber-700 dark:bg-amber-950 dark:text-amber-100">
                                    <summary className="cursor-pointer text-sm font-semibold">
                                        선택 불가 전략 {blockedStrategies.length}개
                                        {hasBlockedSelection && ' · 차단된 선택을 확인하세요'}
                                    </summary>
                                    <ul className="mt-2 space-y-2 text-xs">
                                        {blockedStrategies.map(s => (
                                            <li key={s.name}>
                                                <span className="font-semibold break-words">{s.label}</span>
                                                <p>{s.blockReasons.join(' · ')}</p>
                                                {selectedStrategies.includes(s.name) && (
                                                    <button type="button" onClick={() => toggleStrategy(s.name)} className="font-semibold underline">
                                                        {s.name} 선택 해제
                                                    </button>
                                                )}
                                            </li>
                                        ))}
                                    </ul>
                                </details>
                            )}
                        </div>

                        <div className="space-y-1.5">
                            <label className="text-sm font-semibold text-slate-700 dark:text-slate-200">코인 페어</label>
                            <select
                                value={config.coinPair}
                                onChange={e => setConfig(c => ({ ...c, coinPair: e.target.value }))}
                                className="w-full border border-slate-200 dark:border-slate-600 rounded-xl px-4 py-2.5 text-sm bg-slate-50 dark:bg-slate-800 dark:text-slate-200 focus:outline-none focus:ring-2 focus:ring-indigo-500"
                            >
                                {coins.length > 0
                                    ? coins.map(coin => <option key={coin} value={coin}>{coin}</option>)
                                    : <option value="KRW-BTC">KRW-BTC</option>
                                }
                            </select>
                        </div>
                        <div className="space-y-1.5">
                            <label className="text-sm font-semibold text-slate-700 dark:text-slate-200">타임프레임</label>
                            <div className="grid grid-cols-5 gap-2">
                                {TIMEFRAMES.map(tf => (
                                    <button
                                        key={tf.value}
                                        type="button"
                                        disabled={isDailySmaOnly && tf.value !== 'H1'}
                                        onClick={() => setConfig(c => ({ ...c, timeframe: tf.value }))}
                                        className={cn(
                                            'py-2 rounded-xl text-sm font-semibold border transition-all disabled:opacity-40 disabled:cursor-not-allowed',
                                            config.timeframe === tf.value
                                                ? 'bg-indigo-600 text-white border-indigo-600 shadow-sm'
                                                : 'bg-white dark:bg-slate-800 text-slate-600 dark:text-slate-300 border-slate-200 dark:border-slate-600 hover:border-slate-400 dark:hover:border-slate-500'
                                        )}
                                    >
                                        {tf.label}
                                    </button>
                                ))}
                            </div>
                            {isDailySmaIncluded && (
                                <p className="text-xs text-amber-800 dark:text-amber-200">
                                    DAILY_SMA20은 H1(1시간) 전용입니다.
                                    {isDailySmaOnly
                                        ? ' H1로 자동 고정되었습니다.'
                                        : config.timeframe !== 'H1'
                                            ? ' H1 외 타임프레임에서는 DAILY_SMA20 생성이 거부됩니다. H1을 선택하거나 DAILY_SMA20을 해제하세요.'
                                            : ' H1로 실행됩니다.'}
                                </p>
                            )}
                        </div>
                        <div className="space-y-1.5">
                            <label className="text-sm font-semibold text-slate-700 dark:text-slate-200">초기 자금 (원)</label>
                            <div className="relative">
                                <input
                                    type="number"
                                    min={100000}
                                    step={100000}
                                    value={config.initialCapital}
                                    onChange={e => setConfig(c => ({ ...c, initialCapital: Number(e.target.value) }))}
                                    className="w-full border border-slate-200 dark:border-slate-600 rounded-xl px-4 py-2.5 text-sm bg-slate-50 dark:bg-slate-800 text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-indigo-500 pr-16"
                                />
                                <span className="absolute inset-y-0 right-4 flex items-center text-xs font-medium text-slate-600 dark:text-slate-300">KRW</span>
                            </div>
                        </div>
                        <MaxHoldHoursField
                            value={maxHoldHours}
                            onChange={setMaxHoldHours}
                            error={holdHoursResult.error}
                            hint={isMulti ? '모의투자 일괄 생성에서는 최대 보유시간을 비워 두세요.' : undefined}
                        />
                    </div>

                    <EntryFilterFields
                        values={entryFilter}
                        onChange={setEntryFilter}
                        timeframe={config.timeframe}
                        includesDailySma={isDailySmaIncluded}
                        error={entryFilterResult.error}
                    />
                    <VolTargetFields values={volTarget} onChange={setVolTarget} error={volTargetResult.error} />

                    {/* Telegram notification toggle */}
                    <label className="flex items-center gap-3 cursor-pointer select-none w-fit">
                        <div className="relative">
                            <input
                                type="checkbox"
                                className="sr-only"
                                checked={!!config.enableTelegram}
                                onChange={e => setConfig(c => ({ ...c, enableTelegram: e.target.checked }))}
                            />
                            <div className={cn(
                                'w-10 h-6 rounded-full transition-colors',
                                config.enableTelegram ? 'bg-indigo-600' : 'bg-slate-300 dark:bg-slate-600'
                            )}>
                                <div className={cn(
                                    'absolute top-1 w-4 h-4 bg-white rounded-full shadow transition-transform',
                                    config.enableTelegram ? 'translate-x-5' : 'translate-x-1'
                                )} />
                            </div>
                        </div>
                        <div className="flex items-center gap-1.5 text-sm font-semibold text-slate-700 dark:text-slate-200">
                            <Bell className="w-4 h-4 text-indigo-500" />
                            텔레그램 알림 받기
                        </div>
                        <span className="text-xs text-slate-600 dark:text-slate-300">(매수·매도·시작·종료 시 알림)</span>
                    </label>

                    <div className="flex items-center gap-3 pt-2">
                        <button
                            onClick={handleStart}
                            disabled={isPending || selectedStrategies.length === 0 || hasBlockedSelection || hasOptionError}
                            className="flex items-center gap-2 px-6 py-2.5 bg-emerald-700 hover:bg-emerald-800 text-white text-sm font-semibold rounded-xl shadow-sm transition-colors disabled:cursor-not-allowed"
                        >
                            {isPending ? <Loader2 className="w-4 h-4 animate-spin" /> : <Play className="w-4 h-4" fill="currentColor" />}
                            {selectedStrategies.length >= 2 ? `${selectedStrategies.length}개 세션 시작` : '시작'}
                        </button>
                        <button
                            onClick={closeNewForm}
                            className="px-4 py-2.5 text-sm font-semibold text-slate-600 dark:text-slate-300 hover:text-slate-800 dark:hover:text-slate-100 transition-colors"
                        >
                            취소
                        </button>
                        {selectedStrategies.length === 0 && (
                            <span className="text-sm text-amber-600">전략을 1개 이상 선택하세요.</span>
                        )}
                        {isError && (
                            <span className="text-sm text-rose-600">시작 실패. 백엔드 연결을 확인하세요.</span>
                        )}
                    </div>
                </div>
            )}

            {/* Running sessions */}
            <div role="group" aria-label="실행 중인 세션 필터" className="flex flex-wrap gap-2">
                {SESSION_FILTERS.map(({ value, label }) => {
                    const selected = sessionFilter === value;
                    return (
                        <button
                            key={value}
                            type="button"
                            aria-pressed={selected}
                            onClick={() => setSessionFilter(value)}
                            className={cn(
                                'inline-flex items-center gap-2 rounded-full border px-3 py-1.5 text-sm font-semibold transition-colors focus-visible:ring-2 focus-visible:ring-indigo-500',
                                selected
                                    ? 'border-indigo-600 bg-indigo-600 text-white dark:border-indigo-400'
                                    : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-100 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200 dark:hover:bg-slate-800'
                            )}
                        >
                            {label}
                            {(value === 'ab' || value === 'f1f2-vt') && (
                                <span className={cn(
                                    'rounded-full px-1.5 text-xs tabular-nums',
                                    selected ? 'bg-indigo-800 text-white' : 'bg-indigo-100 text-indigo-800 dark:bg-indigo-900 dark:text-indigo-100'
                                )}>
                                    {runningCards.filter(({ group }) => group === value).length}
                                </span>
                            )}
                        </button>
                    );
                })}
            </div>
            {!sessionsError && experimentSummary && (
                <section aria-label="전향 실험 요약" className="rounded-xl border border-slate-300 bg-slate-50 p-4 dark:border-slate-600 dark:bg-slate-900">
                    <div className={cn('grid gap-3', sessionFilter === 'ab' && 'md:grid-cols-2')}>
                        {sessionFilter === 'ab' ? (
                            <>
                                <ExperimentSummaryCard title="실험군 (F1+F2 ON)" metrics={experimentSummary.on} />
                                <ExperimentSummaryCard title="대조군 (A/B OFF)" metrics={experimentSummary.off} />
                            </>
                        ) : (
                            <ExperimentSummaryCard title="Arm C (F1+F2+VT)" metrics={experimentSummary.armC} />
                        )}
                    </div>
                    <p className="mt-3 text-xs text-slate-700 dark:text-slate-300">
                        화면 참고용 실시간 스냅샷 — 공식 판정은 공통 T0 이후 체결 원장 리포트 기준
                    </p>
                </section>
            )}
            {sessionsError ? (
                <div className="rounded-xl border border-slate-200 p-4 dark:border-slate-700">
                    <p role="alert" className="text-rose-800 dark:text-rose-200">세션 목록을 불러오지 못했습니다.</p>
                    <button type="button" onClick={() => void refetch()} className="mt-2 text-sm font-semibold text-indigo-700 underline dark:text-indigo-300">재시도</button>
                </div>
            ) : runningSessions.length === 0 && !showNewForm ? (
                <div className="bg-white dark:bg-slate-900 rounded-2xl shadow-sm border border-slate-200 dark:border-slate-700 p-16 text-center">
                    <Activity className="w-12 h-12 text-slate-300 dark:text-slate-600 mx-auto mb-4" />
                    <p className="text-slate-600 dark:text-slate-300 font-medium">실행 중인 세션이 없습니다.</p>
                    <p className="text-slate-600 dark:text-slate-300 text-sm mt-1">상단의 &quot;새 세션&quot; 버튼으로 모의투자를 시작하세요.</p>
                </div>
            ) : runningSessions.length > 0 && visibleCards.length === 0 ? (
                <p role="status" className="py-8 text-center text-sm text-slate-600 dark:text-slate-300">
                    선택한 필터에 해당하는 실행 중인 세션이 없습니다.
                </p>
            ) : (
                <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
                    {visibleCards.map(({ session, badges }) => (
                        <SessionCard
                            key={session.id}
                            session={session}
                            badges={badges}
                            onStop={() => {
                                if (!stopping) setStopSelection({ ids: [session.id], bulk: false });
                            }}
                            isStopping={stopping}
                        />
                    ))}
                </div>
            )}
        </div>
    );
}

function ExperimentSummaryCard({ title, metrics }: { title: string; metrics: PaperExperimentMetrics }) {
    const { runCount, confirmedCount, pendingCount, pnlKrw, averageReturnPct } = metrics;
    return (
        <div className="rounded-lg border border-slate-300 bg-white px-4 py-3 text-slate-900 dark:border-slate-600 dark:bg-slate-800 dark:text-slate-100">
            <h2 className="text-sm font-bold">{title}</h2>
            <dl className="mt-2 flex flex-wrap gap-x-4 gap-y-2 text-sm tabular-nums">
                {[
                    ['실행', `${runCount}건`],
                    ['확정', `${confirmedCount}건`],
                    ['평가 미확정', `${pendingCount}건`],
                    ['합산 평가손익', pnlKrw === null ? '—' : `${krwOrDash(pnlKrw)} KRW`],
                    ['평균 수익률', averageReturnPct === null ? '—' : `${averageReturnPct.toFixed(2)}%`],
                ].map(([label, value]) => (
                    <div key={label} className="flex items-baseline gap-1.5">
                        <dt className="text-slate-700 dark:text-slate-300">{label}</dt>
                        <dd className="font-semibold">{value}</dd>
                    </div>
                ))}
            </dl>
        </div>
    );
}

function SessionCard({ session, badges, onStop, isStopping }: {
    session: PaperSession;
    badges: ReturnType<typeof parsePaperSessionBadges>;
    onStop: () => void;
    isStopping: boolean;
}) {
    const pending = isPendingValuation(session);
    const returnPct = pctOrNull(session.totalReturnPct);
    const isPositive = (returnPct ?? 0) >= 0;

    return (
        <div className="bg-white dark:bg-slate-900 rounded-2xl shadow-sm border border-slate-200 dark:border-slate-700 overflow-hidden flex flex-col">
            {/* Card header */}
            <div className="px-5 py-4 bg-slate-50/80 dark:bg-slate-800/50 border-b border-slate-100 dark:border-slate-800">
                <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                        <div className="break-words font-bold text-slate-800 dark:text-slate-100 text-sm">{session.strategyName}</div>
                        <div className="text-xs text-slate-600 dark:text-slate-300 mt-0.5">
                            {session.coinPair} · {session.timeframe}
                        </div>
                    </div>
                    <span className="shrink-0 px-2 py-0.5 text-[10px] font-bold tracking-wider uppercase rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200 dark:bg-emerald-950 dark:text-emerald-300 dark:border-emerald-800">
                        ● 실행 중
                    </span>
                </div>
                {(isAlpha6H4TrendSession(session.strategyName) || badges.entryFilterLabel || badges.abGroup || badges.isLiveAligned || badges.volTargetLabel) && (
                    <div className="mt-2 flex flex-wrap items-center gap-1.5">
                        {isAlpha6H4TrendSession(session.strategyName) && (
                            <span className="rounded-full border border-sky-200 bg-sky-50 px-2 py-0.5 text-xs font-semibold text-sky-900 dark:border-sky-800 dark:bg-sky-950/50 dark:text-sky-200">
                                {ALPHA6_H4_TREND_BADGE_LABEL}
                            </span>
                        )}
                        {badges.entryFilterLabel ? (
                            <span className="rounded-full border border-indigo-200 bg-indigo-50 px-2 py-0.5 text-xs font-semibold text-indigo-800 dark:border-indigo-800 dark:bg-indigo-950 dark:text-indigo-200">
                                {badges.entryFilterLabel}
                            </span>
                        ) : badges.abGroup && (
                            <span
                                title={`A/B 대조군 (OFF) · ${badges.abGroup}`}
                                className="rounded-full border border-amber-200 bg-amber-50 px-2 py-0.5 text-xs font-semibold text-amber-900 dark:border-amber-800 dark:bg-amber-950 dark:text-amber-200"
                            >
                                A/B 대조군
                            </span>
                        )}
                        {badges.volTargetLabel && (
                            <span className="rounded-full border border-teal-200 bg-teal-50 px-2 py-0.5 text-xs font-semibold text-teal-800 dark:border-teal-800 dark:bg-teal-950 dark:text-teal-200">
                                {badges.volTargetLabel}
                            </span>
                        )}
                        {badges.isLiveAligned && (
                            <span className="rounded-full border border-slate-300 bg-slate-100 px-2 py-0.5 text-[10px] font-semibold text-slate-700 dark:border-slate-600 dark:bg-slate-800 dark:text-slate-200">
                                LIVE_ALIGNED
                            </span>
                        )}
                    </div>
                )}
            </div>

            {/* Metrics */}
            <div className="p-5 flex-1 space-y-3">
                <div>
                    <div className="text-xs text-slate-600 dark:text-slate-300 mb-0.5">총 평가 자산</div>
                    <div className="text-xl font-extrabold text-slate-800 dark:text-slate-100">
                        {pending || session.totalAssetKrw === null ? PENDING_VALUATION_LABEL : krwOrDash(session.totalAssetKrw)}
                        {!pending && session.totalAssetKrw !== null && <span className="text-sm font-bold text-slate-600 dark:text-slate-300 ml-1">KRW</span>}
                    </div>
                </div>
                <div className="flex items-center gap-2">
                    <span className={cn(
                        'flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-bold',
                        isPositive ? 'bg-emerald-50 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200' : 'bg-rose-50 text-rose-800 dark:bg-rose-950 dark:text-rose-200'
                    )}>
                        {returnPct === null ? '수익률 평가 불가' : <>
                            {isPositive ? <TrendingUp className="w-3 h-3" /> : <TrendingDown className="w-3 h-3" />}
                            {isPositive ? '+' : ''}{returnPct.toFixed(2)}%
                        </>}
                    </span>
                    <span className="text-xs text-slate-600 dark:text-slate-300">
                        초기 {Number(session.initialCapital).toLocaleString()}원
                    </span>
                </div>
                <div className="grid grid-cols-2 gap-2 pt-1">
                    <div>
                        <div className="text-[10px] text-slate-600 dark:text-slate-300">실현 손익</div>
                        <div className={cn(
                            'text-sm font-bold',
                            Number(session.realizedPnl) >= 0 ? 'text-emerald-800 dark:text-emerald-200' : 'text-rose-800 dark:text-rose-200'
                        )}>
                            {Number(session.realizedPnl) >= 0 ? '+' : ''}{Number(session.realizedPnl).toLocaleString()}
                            <span className="text-[10px] font-normal text-slate-600 dark:text-slate-300 ml-0.5">KRW</span>
                        </div>
                    </div>
                    <div>
                        <div className="text-[10px] text-slate-600 dark:text-slate-300">누적 수수료</div>
                        <div className="text-sm font-bold text-slate-600 dark:text-slate-300">
                            {Number(session.totalFee).toLocaleString()}
                            <span className="text-[10px] font-normal text-slate-600 dark:text-slate-300 ml-0.5">KRW</span>
                        </div>
                    </div>
                </div>
                {session.startedAt && (
                    <div className="text-xs text-slate-600 dark:text-slate-300">
                        시작: {format(new Date(session.startedAt), 'yyyy.MM.dd HH:mm')}
                    </div>
                )}
            </div>

            {/* Actions */}
            <div className="px-5 py-4 border-t border-slate-100 dark:border-slate-800 flex gap-2">
                <Link
                    href={`/paper-trading/${session.id}`}
                    className="flex-1 text-center py-2 text-sm font-semibold text-indigo-800 bg-indigo-50 hover:bg-indigo-100 dark:text-indigo-200 dark:bg-indigo-950 dark:hover:bg-indigo-900 rounded-lg transition-colors"
                >
                    상세보기
                </Link>
                <button
                    onClick={onStop}
                    aria-disabled={isStopping}
                    className="flex items-center justify-center gap-1.5 px-3 py-2 text-sm font-semibold text-rose-800 bg-rose-50 hover:bg-rose-100 dark:text-rose-200 dark:bg-rose-950 dark:hover:bg-rose-900 rounded-lg transition-colors aria-disabled:cursor-not-allowed"
                >
                    {isStopping ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Square className="w-3.5 h-3.5" fill="currentColor" />}
                    중단
                </button>
            </div>
        </div>
    );
}
