'use client';

import { useState, useEffect, useRef } from 'react';
import { strategyApi, backtestApi, systemApi } from '@/lib/api';
import { Timeframe, StrategyType } from '@/lib/types';
import Link from 'next/link';
import { useQuery } from '@tanstack/react-query';
import { InlineQueryError } from '@/components/InlineQueryError';
import { apiErrorMessage } from '@/lib/apiFeedback';
import { requireObservationData } from '@/lib/observationState';
import { Play, Loader2, ChevronDown, ChevronUp } from 'lucide-react';
import { cn } from '@/lib/utils';
import { ExitOverrideFields, defaultExitOverrideInput, toExitOverrides } from './ExitOverrideFields';
import { EntryFilterFields, parseEntryFilter, type EntryFilterInput } from './EntryFilterFields';
import { VolTargetFields } from '@/components/session-create/VolTargetFields';
import { parseVolTarget, type VolTargetInput } from '@/lib/tradingFormOptions';
import { useRunBacktest } from '@/hooks/useBacktest';
import { isResearchStrategy, isSessionStrategy } from '@/lib/strategyAvailability';
import { ResearchStrategyBadges } from './ResearchStrategyBadges';

const today = new Date().toISOString().slice(0, 10);
const yearStart = '2025-01-01';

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
};

type Mode = 'single-coin' | 'batch';

export function BacktestForm() {
    const { mutateAsync: runBacktest } = useRunBacktest();
    const [loading, setLoading] = useState(false);
    const [mode, setMode] = useState<Mode>('single-coin');
    const submitLock = useRef(false);
    const [submitError, setSubmitError] = useState('');
    const [submitted, setSubmitted] = useState(false);
    const [strategySelection, setSelectedStrategies] = useState<string[]>([]);
    const [selectedCoins, setSelectedCoins] = useState<string[]>([]);
    const [coinSearchOpen, setCoinSearchOpen] = useState(false);
    const [coinFilter, setCoinFilter] = useState('');
    const [singleCoinOpen, setSingleCoinOpen] = useState(false);
    const [singleCoinSearch, setSingleCoinSearch] = useState('');
    const [exitOverrides, setExitOverrides] = useState(defaultExitOverrideInput);
    const [entryFilter, setEntryFilter] = useState<EntryFilterInput | null>(null);
    const [volTarget, setVolTarget] = useState<VolTargetInput | null>(null);
    const singleCoinRef = useRef<HTMLDivElement>(null);

    const [form, setForm] = useState({
        coinPair: 'KRW-BTC',
        timeframe: 'M15' as Timeframe,
        startDate: yearStart,
        endDate: today,
        initialCapital: 10000000,
    });

    useEffect(() => {
        const handler = (e: MouseEvent) => {
            if (singleCoinRef.current && !singleCoinRef.current.contains(e.target as Node)) {
                setSingleCoinOpen(false);
                setSingleCoinSearch('');
            }
        };
        document.addEventListener('mousedown', handler);
        return () => document.removeEventListener('mousedown', handler);
    }, []);

    const strategyQuery = useQuery({
        queryKey: ['backtest-form-strategies'],
        queryFn: async () => requireObservationData(await strategyApi.list()),
    });
    const strategies = strategyQuery.data ?? [];
    const coinQuery = useQuery({
        queryKey: ['backtest-available-coins', form.timeframe],
        queryFn: async () => {
            const available = await backtestApi.availableCoins(form.timeframe).then(requireObservationData).catch(() => []);
            if (available.length > 0) return { coins: available, fallback: false };
            return { coins: requireObservationData(await systemApi.coins()), fallback: true };
        },
    });
    const coins = coinQuery.isError ? [] : coinQuery.data?.coins ?? [];
    const coinsLoading = coinQuery.isPending;
    const singleCoin = coins.includes(form.coinPair) ? form.coinPair : coins[0];
    const batchCoins = selectedCoins.filter(coin => coins.includes(coin));

    const researchNames = strategies.filter(isResearchStrategy).map(s => s.name);
    const hasExistingChoices = strategies.some(s => isSessionStrategy(s) && s.isActive);
    const strategyList = hasExistingChoices
        ? researchNames
        : [...new Set([...ALL_STRATEGIES, ...researchNames])];

    const selectedStrategies = strategySelection.filter(name => strategyList.includes(name));

    const filteredCoins = coins.filter(c => c.toLowerCase().includes(coinFilter.toLowerCase()));
    const filteredSingleCoins = coins.filter(c => c.toLowerCase().includes(singleCoinSearch.toLowerCase()));

    const isDailySmaIncluded = selectedStrategies.includes('DAILY_SMA20');
    const isDailySmaOnly = isDailySmaIncluded && selectedStrategies.length === 1;
    if (isDailySmaOnly && form.timeframe !== 'H1') {
        setForm({ ...form, timeframe: 'H1' });
        setSelectedCoins([]);
    }
    const entryFilterResult = parseEntryFilter(entryFilter, form.timeframe, isDailySmaIncluded);
    const volTargetResult = parseVolTarget(volTarget, form.timeframe, isDailySmaIncluded);
    const hasOptionError = Boolean(entryFilterResult.error || volTargetResult.error);

    const changeTimeframe = (timeframe: Timeframe) => {
        if (timeframe === form.timeframe) return;
        setSelectedCoins([]);
        setForm(prev => ({ ...prev, timeframe }));
    };

    const changeStrategies = (next: string[]) => {
        if (next.includes('DAILY_SMA20') && (!isDailySmaIncluded || next.length === 1)) {
            changeTimeframe('H1');
        }
        setSelectedStrategies(next);
    };

    const toggleStrategy = (name: string) => changeStrategies(
        selectedStrategies.includes(name)
            ? selectedStrategies.filter(strategy => strategy !== name)
            : [...selectedStrategies, name],
    );

    const toggleCoin = (coin: string) =>
        setSelectedCoins(prev => prev.includes(coin) ? prev.filter(c => c !== coin) : [...prev, coin]);

    // 배치 모드: 예상 조합 수
    const batchTotal = batchCoins.length * selectedStrategies.length;

    const handleSubmit = async (e: React.FormEvent) => {
        e.preventDefault();
        if (submitLock.current || coinQuery.isError || coinsLoading || strategyQuery.isPending) return;
        setSubmitError('');
        setSubmitted(false);
        if (selectedStrategies.length === 0 || hasOptionError) return;
        if (!singleCoin || (mode === 'batch' && batchCoins.length === 0)) {
            setSubmitError('코인을 1개 이상 선택하세요.');
            return;
        }
        const overrides = toExitOverrides(exitOverrides);
        if (!overrides) return;
        const volTargetRequest = volTargetResult.value;
        const hasCustomRules = overrides.maxHoldHours !== undefined || overrides.stopLossPct !== undefined
            || overrides.profitTrailing !== undefined || entryFilterResult.value !== undefined || volTargetRequest !== undefined;
        submitLock.current = true;
        setLoading(true);

        try {
            let res;

            // The batch endpoint supports custom rules for multi-strategy runs.
            if (mode === 'batch' || (selectedStrategies.length > 1 && hasCustomRules)) {
                const coinPairs = mode === 'batch' ? batchCoins : [singleCoin];
                res = await backtestApi.runBatch({
                    coinPairs,
                    strategyTypes: selectedStrategies,
                    timeframe: form.timeframe,
                    startDate: form.startDate,
                    endDate: form.endDate,
                    initialCapital: form.initialCapital,
                    ...overrides,
                    entryFilter: entryFilterResult.value,
                    volTarget: volTargetRequest,
                });
            } else if (selectedStrategies.length === 1) {
                res = await runBacktest({
                    ...form,
                    coinPair: singleCoin,
                    strategyType: selectedStrategies[0] as StrategyType,
                    ...overrides,
                    entryFilter: entryFilterResult.value,
                    volTarget: volTargetRequest,
                });
            } else {
                res = await backtestApi.runMultiStrategy({
                    strategyTypes: selectedStrategies,
                    coinPair: singleCoin,
                    timeframe: form.timeframe,
                    startDate: form.startDate,
                    endDate: form.endDate,
                    initialCapital: form.initialCapital,
                });
            }

            if (res.success) {
                setSubmitted(true);
            } else {
                setSubmitError(res.error?.message || '백테스트 실행 요청에 실패했습니다.');
            }
        } catch (error) {
            setSubmitError(apiErrorMessage(error, '백테스트 실행 요청에 실패했습니다.'));
        } finally {
            submitLock.current = false;
            setLoading(false);
        }
    };

    const selectInput = 'w-full p-3 bg-slate-50 dark:bg-slate-800 border border-slate-500 rounded-xl text-sm font-medium text-slate-800 dark:text-slate-100 transition-shadow focus:outline-none focus:ring-2 focus:ring-indigo-500/50 appearance-none cursor-pointer';

    return (
        <form onSubmit={handleSubmit} className="bg-white dark:bg-slate-900 p-4 sm:p-8 rounded-2xl shadow-sm border border-slate-500 space-y-8">
            <div>
                <h2 className="text-xl font-bold text-slate-800 dark:text-slate-100 tracking-tight">새 백테스트 설정</h2>
                <p className="text-sm text-slate-600 dark:text-slate-300 mt-1">전략과 기간을 선택하여 과거 데이터 기반 시뮬레이션을 실행하세요.</p>
            </div>

            {strategyQuery.isError && <InlineQueryError message="전략 목록을 불러오지 못했습니다. 화면에 표시된 전략을 사용할 수 있습니다."
                retry={() => strategyQuery.refetch()} fetching={strategyQuery.isFetching} />}
            {coinQuery.isError ? (
                <InlineQueryError message="코인 목록을 불러오지 못했습니다." retry={() => coinQuery.refetch()} fetching={coinQuery.isFetching} />
            ) : coinQuery.data?.fallback && (
                <div className="flex flex-wrap items-center gap-2 text-sm text-amber-900 dark:text-amber-200">
                    <p role="status">타임프레임별 코인 목록을 사용할 수 없어 기본 코인 목록을 표시합니다.</p>
                    <button type="button" className="underline" disabled={coinQuery.isFetching} onClick={() => coinQuery.refetch()}>코인 목록 재시도</button>
                </div>
            )}

            {/* ── 모드 선택 탭 ── */}
            <div className="flex flex-wrap gap-2 p-1 bg-slate-100 dark:bg-slate-800 rounded-xl w-fit">
                {([['single-coin', '단일 코인'], ['batch', '다중 코인 × 다중 전략 배치']] as [Mode, string][]).map(([m, label]) => (
                    <button
                        key={m}
                        type="button"
                        onClick={() => setMode(m)}
                        aria-pressed={mode === m}
                        className={cn(
                            'px-4 py-2 rounded-lg text-sm font-semibold transition-all',
                            mode === m
                                ? 'bg-white dark:bg-slate-700 text-indigo-700 dark:text-indigo-300 shadow-sm'
                                : 'text-slate-600 dark:text-slate-300 hover:text-slate-700 dark:hover:text-slate-100'
                        )}
                    >
                        {label}
                    </button>
                ))}
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-x-8 gap-y-6">

                {/* ── 전략 선택 ── */}
                <div className="md:col-span-2 space-y-2">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                        <label className="text-sm font-semibold text-slate-700 dark:text-slate-200 ml-1">
                            전략 선택
                            <span className="ml-2 px-1.5 py-0.5 text-[11px] font-bold rounded bg-indigo-100 text-indigo-700 dark:bg-indigo-950 dark:text-indigo-200">
                                {selectedStrategies.length}개 선택
                            </span>
                            {mode === 'single-coin' && selectedStrategies.length >= 2 && (
                                <span className="ml-1.5 text-[11px] text-indigo-800 dark:text-indigo-200 font-normal">→ 전략 비교 결과 표시</span>
                            )}
                        </label>
                        <div className="flex flex-wrap gap-2 text-xs">
                            <button type="button" onClick={() => changeStrategies(strategyList)} className="text-indigo-800 dark:text-indigo-200 hover:text-indigo-700 dark:hover:text-indigo-100 font-semibold">전체 선택</button>
                            <span className="text-slate-300">|</span>
                            <button type="button" onClick={() => changeStrategies([])} className="text-slate-600 dark:text-slate-300 hover:text-slate-600 font-semibold">전체 해제</button>
                        </div>
                    </div>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                        {strategyList.map(name => {
                            const checked = selectedStrategies.includes(name);
                            return (
                                <div key={name} className="space-y-1">
                                    <button
                                        type="button"
                                        aria-pressed={checked}
                                        onClick={() => toggleStrategy(name)}
                                        className={cn(
                                            'flex w-full items-center gap-2 px-3 py-2 rounded-xl border text-xs font-semibold transition-all text-left',
                                            checked
                                                ? 'bg-indigo-700 text-white border-indigo-700 shadow-sm'
                                                : 'bg-slate-50 dark:bg-slate-800 text-slate-600 dark:text-slate-300 border-slate-500 hover:border-indigo-300'
                                        )}
                                    >
                                        <span className={cn(
                                            'w-3.5 h-3.5 rounded border-2 flex-shrink-0 flex items-center justify-center',
                                            checked ? 'bg-white border-white' : 'border-slate-400'
                                        )}>
                                            {checked && <span className="w-1.5 h-1.5 rounded-sm bg-indigo-600" />}
                                        </span>
                                        <span className="min-w-0 break-all">{STRATEGY_LABELS[name] ?? name}</span>
                                    </button>
                                    {checked && <ResearchStrategyBadges strategy={strategies.find(s => s.name === name)} />}
                                </div>
                            );
                        })}
                    </div>
                </div>

                {/* ── 단일 코인 모드: 검색 콤보박스 ── */}
                {mode === 'single-coin' && (
                    <div className="space-y-2">
                        <label htmlFor="bt-coinPair" className="text-sm font-semibold text-slate-700 dark:text-slate-200 ml-1">코인 페어</label>
                        <div className="relative" ref={singleCoinRef}>
                            <input
                                type="text"
                                id="bt-coinPair"
                                value={singleCoinOpen ? singleCoinSearch : (singleCoin ?? '')}
                                onChange={e => { setSingleCoinSearch(e.target.value); setSingleCoinOpen(true); }}
                                onFocus={() => { setSingleCoinOpen(true); setSingleCoinSearch(''); }}
                                placeholder={coinsLoading ? '데이터 조회 중...' : coins.length === 0 ? '데이터 없음' : '코인 검색...'}
                                className="w-full placeholder:text-slate-600 dark:placeholder:text-slate-300 p-3 pr-10 bg-slate-50 dark:bg-slate-800 border border-slate-500 rounded-xl text-sm font-medium text-slate-800 dark:text-slate-100 transition-shadow focus:outline-none focus:ring-2 focus:ring-indigo-500/50"
                            />
                            <div className="absolute inset-y-0 right-0 flex items-center px-4 pointer-events-none text-slate-600 dark:text-slate-300">
                                <svg className="w-4 h-4" viewBox="0 0 20 20" fill="currentColor"><path fillRule="evenodd" d="M5.293 7.293a1 1 0 011.414 0L10 10.586l3.293-3.293a1 1 0 111.414 1.414l-4 4a1 1 0 01-1.414 0l-4-4a1 1 0 010-1.414z" clipRule="evenodd" /></svg>
                            </div>
                            {singleCoinOpen && filteredSingleCoins.length > 0 && (
                                <div className="absolute z-20 mt-1 w-full bg-white dark:bg-slate-800 border border-slate-500 rounded-xl shadow-lg max-h-56 overflow-y-auto">
                                    {filteredSingleCoins.map(c => (
                                        <button
                                            key={c}
                                            type="button"
                                            onClick={() => { setForm({ ...form, coinPair: c }); setSingleCoinOpen(false); setSingleCoinSearch(''); }}
                                            className={cn(
                                                'w-full text-left px-3 py-2 text-sm font-medium transition-colors hover:bg-indigo-50 dark:hover:bg-slate-700',
                                                singleCoin === c
                                                    ? 'text-indigo-800 dark:text-indigo-200 bg-indigo-50/50 dark:bg-slate-700/50'
                                                    : 'text-slate-700 dark:text-slate-200'
                                            )}
                                        >
                                            {c}
                                        </button>
                                    ))}
                                </div>
                            )}
                            {singleCoinOpen && filteredSingleCoins.length === 0 && (
                                <div className="absolute z-20 mt-1 w-full bg-white dark:bg-slate-800 border border-slate-500 rounded-xl shadow-lg px-3 py-2 text-sm text-slate-600 dark:text-slate-300">
                                    검색 결과 없음
                                </div>
                            )}
                        </div>
                    </div>
                )}

                {/* ── 배치 모드: 코인 다중 선택 ── */}
                {mode === 'batch' && (
                    <div className="md:col-span-2 space-y-2">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                            <label className="text-sm font-semibold text-slate-700 dark:text-slate-200 ml-1">
                                코인 선택
                                <span className="ml-2 px-1.5 py-0.5 text-[11px] font-bold rounded bg-emerald-100 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-200">
                                    {selectedCoins.length}개 선택
                                </span>
                                {coinsLoading ? (
                                    <span className="ml-2 text-[11px] text-slate-600 dark:text-slate-300 font-normal">데이터 조회 중...</span>
                                ) : (
                                    <span className="ml-2 text-[11px] text-slate-600 dark:text-slate-300 font-normal">
                                        {coinQuery.data?.fallback ? '기본 목록' : `${form.timeframe} 데이터 보유`} {coins.length}개 코인
                                    </span>
                                )}
                                {batchTotal > 0 && (
                                    <span className="ml-2 text-[11px] text-slate-600 dark:text-slate-300 font-normal">
                                        → 총 {batchTotal}개 조합 백테스트
                                    </span>
                                )}
                            </label>
                            <div className="flex flex-wrap gap-2 text-xs">
                                <button type="button" onClick={() => setSelectedCoins([...coins])} className="text-emerald-800 dark:text-emerald-200 hover:text-emerald-700 dark:hover:text-emerald-100 font-semibold">전체 선택</button>
                                <span className="text-slate-300">|</span>
                                <button type="button" onClick={() => setSelectedCoins([])} className="text-slate-600 dark:text-slate-300 hover:text-slate-600 font-semibold">전체 해제</button>
                                <span className="text-slate-300">|</span>
                                <button
                                    type="button"
                                    onClick={() => setCoinSearchOpen(v => !v)}
                                    className="flex items-center gap-1 text-slate-600 dark:text-slate-300 hover:text-slate-700 dark:hover:text-slate-100 font-semibold"
                                >
                                    {coinSearchOpen ? <ChevronUp className="w-3 h-3" /> : <ChevronDown className="w-3 h-3" />}
                                    {coinSearchOpen ? '접기' : '펼치기'}
                                </button>
                            </div>
                        </div>

                        {/* 선택된 코인 태그 */}
                        {selectedCoins.length > 0 && (
                            <div className="flex flex-wrap gap-1.5">
                                {selectedCoins.map(c => (
                                    <span
                                        key={c}
                                        onClick={() => toggleCoin(c)}
                                        className="flex items-center gap-1 px-2 py-0.5 bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200 dark:hover:bg-emerald-900 text-xs font-semibold rounded-full cursor-pointer hover:bg-emerald-200 transition-colors"
                                    >
                                        {c}
                                        <span className="text-emerald-800 dark:text-emerald-200">×</span>
                                    </span>
                                ))}
                            </div>
                        )}

                        {/* 코인 목록 (접기/펼치기) */}
                        {coinSearchOpen && (
                            <div className="border border-slate-500 rounded-xl p-3 space-y-2 bg-slate-50 dark:bg-slate-800/50">
                                <input
                                    type="text"
                                    aria-label="배치 코인 검색"
                                    placeholder="코인 검색..."
                                    value={coinFilter}
                                    onChange={e => setCoinFilter(e.target.value)}
                                    className="w-full placeholder:text-slate-600 dark:placeholder:text-slate-300 px-3 py-1.5 text-sm bg-white dark:bg-slate-800 border border-slate-500 rounded-lg focus:outline-none focus:ring-1 focus:ring-indigo-500"
                                />
                                <div className="grid grid-cols-2 sm:grid-cols-4 md:grid-cols-6 gap-1.5 max-h-48 overflow-y-auto">
                                    {filteredCoins.map(coin => {
                                        const checked = selectedCoins.includes(coin);
                                        return (
                                            <button
                                                key={coin}
                                                type="button"
                                                onClick={() => toggleCoin(coin)}
                                                aria-pressed={checked}
                                                className={cn(
                                                    'px-2 py-1.5 rounded-lg border text-xs font-semibold transition-all text-center',
                                                    checked
                                                        ? 'bg-emerald-700 text-white border-emerald-700'
                                                        : 'bg-white dark:bg-slate-800 text-slate-600 dark:text-slate-300 border-slate-200 dark:border-slate-600 hover:border-emerald-300'
                                                )}
                                            >
                                                {coin.replace('KRW-', '')}
                                            </button>
                                        );
                                    })}
                                </div>
                            </div>
                        )}
                    </div>
                )}

                {/* ── 타임프레임 ── */}
                <div className="space-y-2">
                    <label htmlFor="bt-timeframe" className="text-sm font-semibold text-slate-700 dark:text-slate-200 ml-1">타임프레임</label>
                    <div className="relative">
                        <select
                            className={cn(selectInput, isDailySmaOnly && 'opacity-70 cursor-not-allowed')}
                            id="bt-timeframe"
                            value={form.timeframe}
                            disabled={isDailySmaOnly}
                            onChange={(e) => changeTimeframe(e.target.value as Timeframe)}
                        >
                            <option value="M1">1분 (M1)</option>
                            <option value="M5">5분 (M5)</option>
                            <option value="M15">15분 (M15)</option>
                            <option value="M30">30분 (M30)</option>
                            <option value="H1">1시간 (H1)</option>
                            <option value="H4">4시간 (H4)</option>
                            <option value="D1">1일 (D1)</option>
                        </select>
                        <div className="absolute inset-y-0 right-0 flex items-center px-4 pointer-events-none text-slate-600 dark:text-slate-300">
                            <svg className="w-4 h-4" viewBox="0 0 20 20" fill="currentColor"><path fillRule="evenodd" d="M5.293 7.293a1 1 0 011.414 0L10 10.586l3.293-3.293a1 1 0 111.414 1.414l-4 4a1 1 0 01-1.414 0l-4-4a1 1 0 010-1.414z" clipRule="evenodd" /></svg>
                        </div>
                    </div>
                    {isDailySmaIncluded && (
                        <p className="text-xs text-amber-800 dark:text-amber-200 ml-1">
                            DAILY_SMA20 전략은 H1(1시간봉) 전용입니다.
                            {isDailySmaOnly
                                ? ' H1로 자동 고정되었습니다.'
                                : form.timeframe !== 'H1'
                                    ? ' 복수 전략 백테스트에서 H1 외 타임프레임으로 실행하면 DAILY_SMA20은 HOLD(거래 0건)로 처리됩니다.'
                                    : ' H1로 실행됩니다.'}
                        </p>
                    )}
                </div>

                {/* ── 초기 자금 ── */}
                <div className="space-y-2">
                    <label htmlFor="bt-initialCapital" className="text-sm font-semibold text-slate-700 dark:text-slate-200 ml-1">초기 자금 (원)</label>
                    <div className="relative">
                        <input
                            type="number"
                            className="w-full p-3 pr-14 bg-white dark:bg-slate-900 border border-slate-500 rounded-xl text-sm font-medium text-slate-800 dark:text-slate-100 transition-shadow focus:outline-none focus:ring-2 focus:ring-indigo-500/50"
                            id="bt-initialCapital"
                            value={form.initialCapital}
                            onChange={(e) => setForm({ ...form, initialCapital: Number(e.target.value) })}
                        />
                        <div className="absolute inset-y-0 right-0 flex items-center px-4 pointer-events-none font-medium text-slate-600 dark:text-slate-300">KRW</div>
                    </div>
                </div>

                {/* ── 기간 ── */}
                <div className="space-y-2">
                    <label htmlFor="bt-startDate" className="text-sm font-semibold text-slate-700 dark:text-slate-200 ml-1">시작일</label>
                    <input id="bt-startDate" type="date" className="w-full p-3 bg-white dark:bg-slate-900 border border-slate-500 rounded-xl text-sm font-medium text-slate-800 dark:text-slate-100 transition-shadow focus:outline-none focus:ring-2 focus:ring-indigo-500/50 cursor-pointer" value={form.startDate} onChange={(e) => setForm({ ...form, startDate: e.target.value })} />
                </div>
                <div className="space-y-2">
                    <label htmlFor="bt-endDate" className="text-sm font-semibold text-slate-700 dark:text-slate-200 ml-1">종료일</label>
                    <input id="bt-endDate" type="date" className="w-full p-3 bg-white dark:bg-slate-900 border border-slate-500 rounded-xl text-sm font-medium text-slate-800 dark:text-slate-100 transition-shadow focus:outline-none focus:ring-2 focus:ring-indigo-500/50 cursor-pointer" value={form.endDate} onChange={(e) => setForm({ ...form, endDate: e.target.value })} />
                </div>
            </div>

            <ExitOverrideFields values={exitOverrides} onChange={setExitOverrides} includesDailySma={isDailySmaIncluded} />
            <EntryFilterFields
                values={entryFilter}
                onChange={setEntryFilter}
                timeframe={form.timeframe}
                includesDailySma={isDailySmaIncluded}
                error={entryFilterResult.error}
            />
            <VolTargetFields values={volTarget} onChange={setVolTarget} error={volTargetResult.error} />

            {/* ── 제출 ── */}
            {submitError && <p role="alert" className="rounded-lg bg-rose-50 p-3 text-sm text-rose-900 dark:bg-rose-950 dark:text-rose-200">{submitError}</p>}
            {submitted && (
                <div role="status" className="flex flex-wrap items-center gap-2 rounded-lg bg-emerald-50 p-3 text-sm text-emerald-900 dark:bg-emerald-950 dark:text-emerald-200">
                    백테스트 실행 요청을 접수했습니다.
                    <Link href="/backtest" className="font-semibold underline">백테스트 이력 보기</Link>
                </div>
            )}
            <div className="pt-6 border-t border-slate-100 dark:border-slate-800 flex flex-wrap items-center justify-between gap-2">
                <div className="text-sm text-slate-600 dark:text-slate-300">
                    {mode === 'batch' && batchTotal > 0 && (
                        <span className="font-medium text-indigo-800 dark:text-indigo-200">
                            {selectedCoins.length}개 코인 × {selectedStrategies.length}개 전략 = {batchTotal}개 조합
                        </span>
                    )}
                    {selectedStrategies.length === 0 && (
                        <span className="text-amber-800 dark:text-amber-200 font-medium">전략을 1개 이상 선택하세요.</span>
                    )}
                    {mode === 'batch' && selectedStrategies.length > 0 && selectedCoins.length === 0 && (
                        <span className="text-amber-800 dark:text-amber-200 font-medium">코인을 1개 이상 선택하세요.</span>
                    )}
                </div>
                <button
                    type="submit"
                    disabled={loading || strategyQuery.isPending || coinsLoading || !singleCoin || hasOptionError || selectedStrategies.length === 0 || (mode === 'batch' && batchCoins.length === 0)}
                    className="flex items-center gap-2 bg-indigo-700 hover:bg-indigo-800 text-white font-semibold py-3 px-8 rounded-xl shadow-md shadow-indigo-600/20 transition-all active:scale-[0.98] disabled:opacity-70 disabled:pointer-events-none"
                >
                    {loading ? (
                        <><Loader2 className="w-5 h-5 animate-spin" /> 제출 중...</>
                    ) : mode === 'batch' ? (
                        <><Play className="w-5 h-5 fill-current" /> {batchTotal}개 배치 실행</>
                    ) : selectedStrategies.length >= 2 ? (
                        <><Play className="w-5 h-5 fill-current" /> {selectedStrategies.length}개 전략 비교 실행</>
                    ) : (
                        <><Play className="w-5 h-5 fill-current" /> 백테스트 실행</>
                    )}
                </button>
            </div>
        </form>
    );
}
