'use client';

import { useStrategies, useToggleStrategyActive } from '@/hooks';
import { getStrategyAvailability } from '@/lib/strategyAvailability';
import { strategyApi } from '@/lib/api';
import { LiveReadiness } from '@/lib/types';
import {
    Loader2, Settings, AlertCircle, Power, Layers, Cpu, Archive,
    ShieldCheck, FlaskConical, Ban, Clock, CheckCircle2, XCircle,
} from 'lucide-react';
import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { apiErrorMessage, requireApiSuccess } from '@/lib/apiFeedback';
import { collectionViewState, walkForwardGateState } from '@/lib/operationsViewState.mjs';
import StrategyConfigForm from '@/components/features/strategy/StrategyConfigForm';

type Tab = 'tradable' | 'component' | 'legacy';

const tabClass = (active: boolean) =>
    `flex items-center gap-2 px-4 py-2 rounded-lg text-sm font-semibold transition-all ${
        active
            ? 'bg-white dark:bg-slate-900 text-indigo-600 shadow-sm'
            : 'text-slate-500 hover:text-slate-700 dark:hover:text-slate-300'
    }`;

const READINESS_META: Record<LiveReadiness | 'UNKNOWN', string> = {
    ENABLED:      'border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-800 dark:bg-emerald-950/50 dark:text-emerald-300',
    EXPERIMENTAL: 'border-amber-200 bg-amber-50 text-amber-700 dark:border-amber-800 dark:bg-amber-950/50 dark:text-amber-300',
    BLOCKED:      'border-rose-200 bg-rose-50 text-rose-700 dark:border-rose-800 dark:bg-rose-950/50 dark:text-rose-300',
    DEPRECATED:   'border-slate-200 bg-slate-100 text-slate-600 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200',
    UNKNOWN:      'border-slate-300 bg-slate-100 text-slate-800 dark:border-slate-600 dark:bg-slate-800 dark:text-slate-200',
};

/**
 * 전략 관리 및 승격 현황 페이지 (Phase 1 개편).
 *
 * - 핵심 전략(TRADABLE) / 내부 부품(COMPONENT_ONLY) / 보존·숨김(LEGACY_HIDDEN) 3티어로 구분
 * - 실전 등급(ENABLED/EXPERIMENTAL/BLOCKED/DEPRECATED), 허용 타임프레임(H1 전용 등),
 *   Walk Forward 게이트 통과 현황을 한 화면에 표시
 */
export default function StrategiesPage() {
    const [selectedStrategyName, setSelectedStrategyName] = useState<string | null>(null);
    const [activeTab, setActiveTab] = useState<Tab>('tradable');

    const strategiesQuery = useStrategies();
    const strategies = strategiesQuery.data ?? [];
    const selectedStrategy = strategies.find(strategy => strategy.name === selectedStrategyName);
    const toggleActive = useToggleStrategyActive();

    const wfQuery = useQuery({
        queryKey: ['walk-forward-gate-status'],
        queryFn: async () => {
            const res = requireApiSuccess(await strategyApi.walkForwardGateStatus(), 'WF 게이트를 조회하지 못했습니다.');
            if (typeof res.data?.gateEnabled !== 'boolean' || !Array.isArray(res.data.strategies)) {
                throw new Error('WF 게이트 응답을 확인할 수 없습니다.');
            }
            return res.data;
        },
    });
    const wfState = walkForwardGateState(wfQuery);
    const wfLabel = {
        on: 'ON (통과 필수)',
        off: 'OFF (모니터링)',
        loading: '조회 중',
        error: '미확인(조회 실패)',
    }[wfState];
    const wfMap = Object.fromEntries(
        (wfQuery.isError ? [] : wfQuery.data?.strategies ?? []).map(status => [status.name, status]),
    );

    const tradableStrategies = strategies.filter(s => (s.visibility ?? (s.tradable ? 'TRADABLE' : 'LEGACY_HIDDEN')) === 'TRADABLE');
    const componentStrategies = strategies.filter(s => s.visibility === 'COMPONENT_ONLY');
    const legacyStrategies = strategies.filter(s => s.visibility === 'LEGACY_HIDDEN');

    const visibleStrategies = activeTab === 'tradable'
        ? tradableStrategies
        : activeTab === 'component'
            ? componentStrategies
            : legacyStrategies;

    const listState = collectionViewState(strategiesQuery, visibleStrategies);
    const listAvailable = listState === 'empty' || listState === 'ready';

    const handleToggleActive = (e: React.MouseEvent, strategyName: string) => {
        e.stopPropagation();
        toggleActive.mutate(strategyName);
    };

    const handleTabChange = (tab: Tab) => {
        setActiveTab(tab);
        setSelectedStrategyName(null);
    };

    return (
        <div className="space-y-6 animate-in fade-in duration-500 max-w-6xl mx-auto">
            <div>
                <h1 className="text-2xl font-bold text-slate-800 dark:text-slate-100 tracking-tight">전략 관리</h1>
                <p className="text-sm text-slate-500 dark:text-slate-400 mt-1">
                    핵심 운용 전략의 실전 등급·허용 타임프레임·Walk Forward 검증 현황을 관리합니다.
                    매매·백테스트 화면에는 <strong>핵심 전략</strong> 중 활성화된 항목만 표시됩니다.
                </p>
            </div>

            {/* 승격 파이프라인 안내 배너 */}
            <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 bg-indigo-50 dark:bg-indigo-950/40 border border-indigo-200 dark:border-indigo-800 rounded-xl text-xs text-indigo-800 dark:text-indigo-200">
                <div className="flex items-center gap-2">
                    <ShieldCheck className="w-4 h-4 shrink-0" />
                    <span>
                        <strong>승격 파이프라인:</strong> 백테스트 · Walk Forward 검증 (기본 M15, DAILY_SMA20은 H1 전용) → 운영 서버 장기 모의투자(48~72h+) → 실전 · 동적 매매
                    </span>
                </div>
                <span className={`px-2 py-0.5 rounded-full font-semibold border ${
                    wfState === 'on'
                        ? 'bg-emerald-100 text-emerald-800 border-emerald-300 dark:bg-emerald-950 dark:text-emerald-300 dark:border-emerald-700'
                        : 'bg-white/70 text-slate-600 border-slate-300 dark:bg-slate-900 dark:text-slate-300 dark:border-slate-700'
                }`}>
                    WF 강제 게이트: {wfLabel}
                </span>
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-3 gap-8 items-start">
                {/* 전략 목록 */}
                <div className="lg:col-span-2 space-y-4">
                    {/* 3-티어 탭 */}
                    <div className="flex flex-wrap gap-1 p-1 bg-slate-100 dark:bg-slate-800 rounded-xl w-fit">
                        <button
                            onClick={() => handleTabChange('tradable')}
                            className={tabClass(activeTab === 'tradable')}
                        >
                            <Layers className="w-4 h-4" />
                            핵심 전략
                            {listAvailable && (
                                <span className="text-[10px] font-bold px-1.5 py-0.5 rounded-full bg-slate-100 dark:bg-slate-700 text-slate-600 dark:text-slate-300">
                                    {tradableStrategies.length}
                                </span>
                            )}
                        </button>
                        <button
                            onClick={() => handleTabChange('component')}
                            className={tabClass(activeTab === 'component')}
                        >
                            <Cpu className="w-4 h-4" />
                            내부 부품
                            {listAvailable && (
                                <span className="text-[10px] font-bold px-1.5 py-0.5 rounded-full bg-slate-100 dark:bg-slate-700 text-slate-500">
                                    {componentStrategies.length}
                                </span>
                            )}
                        </button>
                        <button
                            onClick={() => handleTabChange('legacy')}
                            className={tabClass(activeTab === 'legacy')}
                        >
                            <Archive className="w-4 h-4" />
                            보존·숨김
                            {listAvailable && (
                                <span className="text-[10px] font-bold px-1.5 py-0.5 rounded-full bg-slate-100 dark:bg-slate-700 text-slate-500">
                                    {legacyStrategies.length}
                                </span>
                            )}
                        </button>
                    </div>

                    {activeTab === 'component' && listAvailable && (
                        <div className="px-4 py-3 bg-slate-50 dark:bg-slate-800/60 border border-slate-200 dark:border-slate-700 rounded-xl text-xs text-slate-600 dark:text-slate-300">
                            복합 전략 내부 조합에 사용되는 단일 지표 컴포넌트입니다. 단독 매매 선택 화면에서는 숨겨집니다.
                        </div>
                    )}
                    {activeTab === 'legacy' && listAvailable && (
                        <div className="px-4 py-3 bg-amber-50 dark:bg-amber-950/30 border border-amber-200 dark:border-amber-800 rounded-xl text-xs text-amber-800 dark:text-amber-300">
                            기존 실행 중인 모의세션·과거 DB 이력·스케줄러 호환을 위해 등록만 유지한 전략입니다. 신규 실전·동적 세션 생성이 차단되며 매매 UI에서 숨겨집니다.
                        </div>
                    )}

                    {toggleActive.isError && (
                        <p role="alert" className="rounded-lg bg-rose-50 p-3 text-sm text-rose-800 dark:bg-rose-950 dark:text-rose-300">
                            {apiErrorMessage(toggleActive.error, '전략 활성 상태를 변경하지 못했습니다.')}
                        </p>
                    )}

                    {listState === 'error' ? (
                        <div role="alert" className="flex flex-wrap items-center gap-3 rounded-lg bg-rose-50 p-4 text-sm text-rose-800 dark:bg-rose-950 dark:text-rose-300">
                            전략 목록을 불러오지 못했습니다.
                            <button type="button" onClick={() => strategiesQuery.refetch()} disabled={strategiesQuery.isFetching} className="underline">재시도</button>
                        </div>
                    ) : listState === 'loading' ? (
                        <div className="p-12 text-center text-slate-500 dark:text-slate-400 flex flex-col items-center gap-3 bg-white dark:bg-slate-900 rounded-2xl shadow-sm border border-slate-200 dark:border-slate-700">
                            <Loader2 className="w-6 h-6 animate-spin text-indigo-500" />
                            <span>전략 목록을 불러오는 중...</span>
                        </div>
                    ) : listState === 'empty' ? (
                        <div className="p-12 text-center text-slate-500 dark:text-slate-400 bg-white dark:bg-slate-900 rounded-2xl shadow-sm border border-slate-200 dark:border-slate-700">
                            표시할 전략이 없습니다.
                        </div>
                    ) : (
                        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                            {[...visibleStrategies]
                                .sort((a, b) => {
                                    if (a.isActive !== b.isActive) return a.isActive ? -1 : 1;
                                    const rank = (r?: LiveReadiness) =>
                                        r === 'ENABLED' ? 0 : r === 'EXPERIMENTAL' ? 1 : r === 'BLOCKED' ? 2 : 3;
                                    const rd = rank(a.liveReadiness) - rank(b.liveReadiness);
                                    if (rd !== 0) return rd;
                                    return a.name.localeCompare(b.name);
                                })
                                .map(s => {
                                    const { codeReadiness, codeReadinessLabel, dbActive } = getStrategyAvailability(s, undefined);
                                    const dbLabel = dbActive === null ? 'DB 활성 여부 미확인' : dbActive ? 'DB 활성' : 'DB 비활성';
                                    const showDbBlock = dbActive === false
                                        && (codeReadiness === 'ENABLED' || codeReadiness === 'EXPERIMENTAL');
                                    const wf = wfMap[s.name];
                                    const tfRestrictions = s.allowedTimeframes ?? [];
                                    return (
                                        <div
                                            key={s.name}
                                            onClick={() => setSelectedStrategyName(s.name)}
                                            className={`group bg-white dark:bg-slate-900 rounded-xl shadow-sm border transition-all cursor-pointer p-5 flex flex-col justify-between ${
                                                selectedStrategy?.name === s.name
                                                    ? 'border-indigo-500 ring-1 ring-indigo-500 shadow-md'
                                                    : 'border-slate-200 dark:border-slate-700 hover:border-indigo-300 hover:shadow-md'
                                            }`}
                                        >
                                            <div>
                                                <div className="flex justify-between items-start gap-2 mb-2">
                                                    <h3 className="text-base font-bold text-slate-800 dark:text-slate-100 tracking-tight break-all">
                                                        {s.name}
                                                    </h3>
                                                    <div className="flex items-center gap-1.5 shrink-0">
                                                        {s.status === 'LIMITED_TEST' && (
                                                            <span className="px-2 py-0.5 text-[10px] font-bold rounded-md border border-amber-200 bg-amber-50 text-amber-700 dark:border-amber-800 dark:bg-amber-950/50 dark:text-amber-300">
                                                                제한 시험
                                                            </span>
                                                        )}
                                                        {s.status === 'TEST_TOOL' && (
                                                            <span className="px-2 py-0.5 text-[10px] font-bold rounded-md border border-slate-200 bg-slate-100 text-slate-600 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-400">
                                                                시험 도구
                                                            </span>
                                                        )}
                                                    </div>
                                                </div>

                                                <div className="mb-2 flex flex-wrap gap-1.5">
                                                    <span className={`rounded-md border px-2 py-0.5 text-xs font-semibold ${READINESS_META[codeReadiness ?? 'UNKNOWN']}`}>
                                                        코드 운영 분류 {codeReadiness ? `${codeReadiness} (${codeReadinessLabel})` : codeReadinessLabel}
                                                    </span>
                                                    <span className={`rounded-md border px-2 py-0.5 text-xs font-semibold ${READINESS_META[dbActive ? 'ENABLED' : 'UNKNOWN']}`}>
                                                        {dbLabel}
                                                    </span>
                                                </div>
                                                {showDbBlock && (
                                                    <p className="mb-2 text-xs font-semibold text-amber-900 dark:text-amber-200">
                                                        DB 비활성으로 신규 세션 생성이 차단됨
                                                    </p>
                                                )}

                                                {/* 허용 타임프레임 · 추천 코인 · WF 상태 배지 */}
                                                <div className="flex flex-wrap gap-1.5 mb-3">
                                                    {tfRestrictions.length > 0 && (
                                                        <span className="inline-flex items-center gap-1 px-1.5 py-0.5 text-[10px] font-bold rounded bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-300">
                                                            <Clock className="w-3 h-3" /> 허용 주기 {tfRestrictions.join('/')}
                                                        </span>
                                                    )}
                                                    {wf && activeTab === 'tradable' && (
                                                        <span
                                                            title={wf.reason}
                                                            className={`inline-flex items-center gap-1 px-1.5 py-0.5 text-[10px] font-semibold rounded ${
                                                                wf.passed
                                                                    ? 'bg-emerald-100 text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300'
                                                                    : 'bg-slate-100 text-slate-500 dark:bg-slate-800 dark:text-slate-400'
                                                            }`}
                                                        >
                                                            {wf.passed
                                                                ? <><CheckCircle2 className="w-3 h-3" /> WF PASS</>
                                                                : <><XCircle className="w-3 h-3" /> WF 미검증</>}
                                                        </span>
                                                    )}
                                                    {(s.recommendedCoins ?? []).map(coin => (
                                                        <span key={coin} className="px-1.5 py-0.5 text-[10px] font-semibold rounded bg-indigo-50 text-indigo-700 dark:bg-indigo-950/50 dark:text-indigo-300">
                                                            {coin}
                                                        </span>
                                                    ))}
                                                </div>

                                                <p className="text-xs text-slate-500 dark:text-slate-400 leading-relaxed font-medium mb-4 min-h-[36px]">
                                                    {s.description}
                                                </p>
                                            </div>

                                            <div className="flex items-center justify-between pt-2 border-t border-slate-100 dark:border-slate-800">
                                                <span className="text-[11px] text-slate-400 font-medium">
                                                    최소 {s.minimumCandleCount}봉
                                                </span>
                                                {(s.status === 'AVAILABLE' || s.status === 'LIMITED_TEST') && activeTab === 'tradable' && (
                                                    <button
                                                        onClick={(e) => handleToggleActive(e, s.name)}
                                                        disabled={toggleActive.isPending}
                                                        title={s.isActive ? 'DB 비활성화' : 'DB 활성화'}
                                                        className={`flex items-center gap-1.5 px-3 py-1 rounded-lg text-xs font-semibold border transition-all disabled:opacity-50 ${
                                                            s.isActive
                                                                ? 'bg-emerald-50 text-emerald-700 border-emerald-200 hover:bg-emerald-100 dark:bg-emerald-950/50 dark:text-emerald-300 dark:border-emerald-800'
                                                                : 'bg-slate-100 text-slate-500 border-slate-200 hover:bg-slate-200 dark:bg-slate-800 dark:text-slate-400 dark:border-slate-700'
                                                        }`}
                                                    >
                                                        <Power className="w-3 h-3" />
                                                        {s.isActive ? '비활성화' : '활성화'}
                                                    </button>
                                                )}
                                            </div>
                                        </div>
                                    );
                                })}
                        </div>
                    )}
                </div>

                {/* 우측 상세·파라미터 패널 */}
                <div className="bg-white dark:bg-slate-900 rounded-2xl shadow-sm border border-slate-200 dark:border-slate-700 overflow-hidden sticky top-6">
                    <div className="p-5 border-b border-slate-100 dark:border-slate-800 bg-slate-50/50 dark:bg-slate-800/50 flex items-center justify-between">
                        <h2 className="font-semibold text-slate-800 dark:text-slate-100 flex items-center gap-2">
                            <Settings className="w-4 h-4 text-slate-500" /> 전략 상세 · 파라미터
                        </h2>
                    </div>
                    <div className="p-6 space-y-4">
                        {!selectedStrategy || strategiesQuery.isError ? (
                            <div className="text-center py-10 text-slate-400 flex flex-col items-center">
                                <AlertCircle className="w-10 h-10 mb-3 opacity-20" />
                                <p className="text-sm font-medium">좌측에서 전략을 선택해주세요.</p>
                            </div>
                        ) : (
                            <>
                                {/* 등급·WF 사유 요약 */}
                                <div className="space-y-2 text-xs bg-slate-50 dark:bg-slate-800/60 border border-slate-200 dark:border-slate-700 rounded-xl p-3">
                                    <div className="flex items-center gap-1.5 font-semibold text-slate-700 dark:text-slate-200">
                                        {selectedStrategy.liveReadiness === 'ENABLED' && <ShieldCheck className="w-4 h-4 text-emerald-500" />}
                                        {selectedStrategy.liveReadiness === 'EXPERIMENTAL' && <FlaskConical className="w-4 h-4 text-amber-500" />}
                                        {(selectedStrategy.liveReadiness === 'BLOCKED' || selectedStrategy.liveReadiness === 'DEPRECATED') && (
                                            <Ban className="w-4 h-4 text-rose-500" />
                                        )}
                                        <span>등급: {getStrategyAvailability(selectedStrategy, undefined).codeReadinessLabel}</span>
                                    </div>
                                    {selectedStrategy.liveReadinessReason && (
                                        <p className="text-slate-500 dark:text-slate-400 leading-relaxed">
                                            {selectedStrategy.liveReadinessReason}
                                        </p>
                                    )}
                                    {wfMap[selectedStrategy.name] && (
                                        <p className={`pt-1 border-t border-slate-200 dark:border-slate-700 ${
                                            wfMap[selectedStrategy.name].passed ? 'text-emerald-600 dark:text-emerald-400' : 'text-slate-500 dark:text-slate-400'
                                        }`}>
                                            <strong>WF 판정:</strong> {wfMap[selectedStrategy.name].reason}
                                        </p>
                                    )}
                                </div>

                                <StrategyConfigForm strategy={selectedStrategy} />
                            </>
                        )}
                    </div>
                </div>
            </div>
        </div>
    );
}
