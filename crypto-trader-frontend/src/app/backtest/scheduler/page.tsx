'use client';

import React, { useState, useEffect, useRef } from 'react';
import { PageHeader } from '@/components/ui/MinimalLayout';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { AccessibleDialog } from '@/components/AccessibleDialog';
import { InlineQueryError } from '@/components/InlineQueryError';
import { requireApiSuccess } from '@/lib/apiFeedback';
import { schedulerConfigState } from '@/lib/backtestViewState';
import { requireObservationData } from '@/lib/observationState';
import { schedulerApi } from '@/lib/api';
import type { NightlySchedulerConfig, BacktestJob } from '@/lib/types';
import { fmtKst } from '@/lib/utils';
import { Play, Save, Clock, Calendar, BarChart2, FlaskConical, Activity, RefreshCw, AlertCircle, CheckCircle2, Loader2, X } from 'lucide-react';

// ── 상수 ────────────────────────────────────────────────────────────────────────

const TIMEFRAME_OPTIONS = ['M1', 'M5', 'M15', 'M30', 'H1', 'H4', 'D1'];

const PRESET_COINS = [
    { id: 'KRW-BTC',  label: 'BTC' },
    { id: 'KRW-ETH',  label: 'ETH' },
    { id: 'KRW-SOL',  label: 'SOL' },
    { id: 'KRW-XRP',  label: 'XRP' },
    { id: 'KRW-DOGE', label: 'DOGE' },
    { id: 'KRW-ADA',  label: 'ADA' },
    { id: 'KRW-DOT',  label: 'DOT' },
    { id: 'KRW-AVAX', label: 'AVAX' },
];

const PRESET_STRATEGIES = [
    { id: 'COMPOSITE_MOMENTUM_ICHIMOKU_V2',   label: 'MOMENTUM_ICHIMOKU_V2',       group: '복합' },
    { id: 'COMPOSITE_BREAKOUT',               label: 'COMPOSITE_BREAKOUT',         group: '복합' },
    { id: 'COMPOSITE_REGIME_ROUTER',          label: 'COMPOSITE_REGIME_ROUTER',    group: '복합' },
    { id: 'COMPOSITE_MTF_BTC',                label: 'COMPOSITE_MTF_BTC',          group: '복합' },
    { id: 'COMPOSITE_MTF_MOMENTUM',           label: 'COMPOSITE_MTF_MOMENTUM',     group: '복합' },
    { id: 'COMPOSITE_MTF_CONFIRMED',          label: 'COMPOSITE_MTF_CONFIRMED',    group: '복합' },
    { id: 'COMPOSITE_MEANREV_BB',             label: 'COMPOSITE_MEANREV_BB',       group: '복합' },
    { id: 'COMPOSITE_PULLBACK_MTF',           label: 'COMPOSITE_PULLBACK_MTF',     group: '복합' },
    { id: 'HEIKIN_ASHI_STOCH',                label: 'HEIKIN_ASHI_STOCH',          group: '단일' },
    { id: 'DAILY_SMA20',                      label: 'DAILY_SMA20 (H1 전용)',      group: '단일' },
];

const JOB_TYPE_LABEL: Record<string, string> = {
    SINGLE: '백테스트',
    BULK: '배치',
    MULTI_STRATEGY: '멀티전략',
    WALK_FORWARD_BATCH: 'Walk-Forward',
};

// ── 공통 컴포넌트 ────────────────────────────────────────────────────────────────

function Section({ title, icon, children }: { title: string; icon: React.ReactNode; children: React.ReactNode }) {
    return (
        <div className="rounded-2xl bg-white dark:bg-[#181a21] border border-[#e5e8eb]/80 dark:border-[#282c38] shadow-[0_2px_12px_rgba(15,23,42,0.03)]">
            <div className="px-5 py-4 border-b border-slate-500 flex items-center gap-2">
                {icon}
                <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100">{title}</h2>
            </div>
            <div className="p-5">{children}</div>
        </div>
    );
}

function Toggle({ checked, onChange, label }: { checked: boolean; onChange: (v: boolean) => void; label: string }) {
    return (
        <button
            onClick={() => onChange(!checked)}
            className={`relative inline-flex h-6 w-11 items-center rounded-full transition-colors ${checked ? 'bg-[#3182f6]' : 'bg-[#b0b8c1] dark:bg-[#4e5968]'}`}
            aria-label={label}
            role="switch"
            aria-checked={checked}
        >
            <span className={`inline-block h-4 w-4 transform rounded-full bg-white transition-transform ${checked ? 'translate-x-6' : 'translate-x-1'}`} />
        </button>
    );
}

function CheckChip({ id, label, checked, onChange }: { id: string; label: string; checked: boolean; onChange: (id: string, v: boolean) => void }) {
    return (
        <button
            onClick={() => onChange(id, !checked)}
            aria-pressed={checked}
            className={`px-3 py-1.5 rounded-lg text-xs font-medium border transition-all ${
                checked
                    ? 'bg-indigo-100 border-indigo-600 text-indigo-900 dark:bg-indigo-950 dark:border-indigo-400 dark:text-indigo-200'
                    : 'bg-slate-50 border-slate-500 text-slate-700 hover:bg-slate-100 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700'
            }`}
        >
            {checked ? '✓ ' : ''}{label}
        </button>
    );
}

function StatusBadge({ status }: { status: string }) {
    const map: Record<string, { label: string; cls: string; icon: React.ReactNode }> = {
        PENDING:   { label: '대기',   cls: 'bg-yellow-50 text-yellow-900 border-yellow-700 dark:bg-yellow-950 dark:text-yellow-200 dark:border-yellow-400',  icon: <Clock className="w-3 h-3" /> },
        RUNNING:   { label: '실행 중', cls: 'bg-blue-50 text-blue-900 border-blue-700 dark:bg-blue-950 dark:text-blue-200 dark:border-blue-400',       icon: <Loader2 className="w-3 h-3 animate-spin" /> },
        COMPLETED: { label: '완료',   cls: 'bg-emerald-50 text-emerald-900 border-emerald-700 dark:bg-emerald-950 dark:text-emerald-200 dark:border-emerald-400', icon: <CheckCircle2 className="w-3 h-3" /> },
        FAILED:    { label: '실패',   cls: 'bg-red-50 text-red-900 border-red-700 dark:bg-red-950 dark:text-red-200 dark:border-red-400',           icon: <AlertCircle className="w-3 h-3" /> },
        CANCELLED: { label: '취소됨', cls: 'bg-slate-100 text-slate-800 border-slate-600 dark:bg-slate-900 dark:text-slate-200 dark:border-slate-400',     icon: <X className="w-3 h-3" /> },
    };
    const s = map[status] ?? { label: status, cls: 'bg-slate-100 text-slate-800 border-slate-600 dark:bg-slate-900 dark:text-slate-200 dark:border-slate-400', icon: null };
    return (
        <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs border font-medium ${s.cls}`}>
            {s.icon}{s.label}
        </span>
    );
}

const CONFIG_KEY = ['nightly-scheduler-config'] as const;
const JOBS_KEY = ['nightly-scheduler-jobs'] as const;

type Confirmation = { kind: 'trigger' } | { kind: 'cancel'; job: BacktestJob };

// ── 유틸 ─────────────────────────────────────────────────────────────────────────

const fmtDateTime = fmtKst;

function elapsed(createdAt: string, updatedAt: string) {
    const ms = new Date(updatedAt).getTime() - new Date(createdAt).getTime();
    if (ms < 1000) return '< 1초';
    if (ms < 60000) return `${Math.round(ms / 1000)}초`;
    return `${Math.round(ms / 60000)}분 ${Math.round((ms % 60000) / 1000)}초`;
}

// ── 실행 이력 테이블 ──────────────────────────────────────────────────────────────

function JobHistorySection({ jobs, loading, pending, error, busy, onRefresh, onCancel }: {
    jobs: BacktestJob[];
    loading: boolean;
    pending: boolean;
    error: boolean;
    busy: boolean;
    onRefresh: () => void;
    onCancel: (job: BacktestJob) => void;
}) {
    const hasActive = jobs.some(j => j.status === 'PENDING' || j.status === 'RUNNING');

    return (
        <Section
            title="실행 이력"
            icon={<Activity size={16} className="text-slate-600 dark:text-slate-300" />}
        >
            <div className="space-y-3">
                {/* 상단 툴바 */}
                <div className="flex items-center justify-between gap-2">
                    <p className="text-xs text-slate-600 dark:text-slate-300">최근 30개 · 스케줄러 실행 포함 전체 백테스트 Job</p>
                    <button
                        onClick={onRefresh}
                        disabled={loading}
                        className="flex shrink-0 items-center gap-1.5 px-2.5 py-1.5 text-xs bg-slate-100 hover:bg-slate-200 text-slate-800 dark:bg-slate-700 dark:hover:bg-slate-600 dark:text-slate-100 rounded-lg transition-colors disabled:opacity-40"
                    >
                        <RefreshCw size={12} className={loading ? 'animate-spin' : ''} />
                        새로고침
                    </button>
                </div>

                {!error && hasActive && (
                    <p className="text-xs text-blue-800 dark:text-blue-200 flex items-center gap-1">
                        <Loader2 size={12} className="animate-spin" />
                        실행 중인 작업이 있습니다. 5초마다 자동 갱신 중...
                    </p>
                )}

                {error ? (
                    <InlineQueryError message="실행 이력을 불러오지 못했습니다." retry={onRefresh} fetching={loading} />
                ) : pending ? (
                    <p role="status" className="text-sm text-slate-600 dark:text-slate-300">실행 이력을 불러오는 중…</p>
                ) : jobs.length === 0 ? (
                    <p className="text-sm text-slate-600 dark:text-slate-300 py-4 text-center">실행 이력이 없습니다.</p>
                ) : (
                    <div className="overflow-x-auto focus-visible:outline focus-visible:outline-2 focus-visible:-outline-offset-2" tabIndex={0} role="region" aria-label="백테스트 실행 이력 표">
                        <table className="w-full whitespace-nowrap text-xs">
                            <thead>
                                <tr className="text-slate-600 dark:text-slate-300 border-b border-slate-500">
                                    <th className="text-left py-2 pr-3 font-medium">ID</th>
                                    <th className="text-left py-2 pr-3 font-medium">유형</th>
                                    <th className="text-left py-2 pr-3 font-medium">코인</th>
                                    <th className="text-left py-2 pr-3 font-medium">전략</th>
                                    <th className="text-left py-2 pr-3 font-medium">상태</th>
                                    <th className="text-left py-2 pr-3 font-medium">진행</th>
                                    <th className="text-left py-2 pr-3 font-medium">실행 시각 (KST)</th>
                                    <th className="text-left py-2 pr-3 font-medium">소요</th>
                                    <th className="py-2 font-medium"></th>
                                </tr>
                            </thead>
                            <tbody className="divide-y divide-slate-300 dark:divide-slate-600">
                                {jobs.map(job => {
                                    const cancellable = job.status === 'PENDING' || job.status === 'RUNNING';
                                    return (
                                    <tr key={job.id} className="hover:bg-slate-50 dark:hover:bg-slate-700/30 transition-colors">
                                        <td className="py-2 pr-3 text-slate-600 dark:text-slate-300">#{job.id}</td>
                                        <td className="py-2 pr-3 text-slate-700 dark:text-slate-200">{JOB_TYPE_LABEL[job.jobType] ?? job.jobType}</td>
                                        <td className="py-2 pr-3 text-slate-700 dark:text-slate-200">
                                            {job.coinPair ? job.coinPair.replace('KRW-', '') : '—'}
                                        </td>
                                        <td className="py-2 pr-3 text-slate-600 dark:text-slate-300 max-w-[160px] truncate" title={job.strategyName ?? ''}>
                                            {job.strategyName
                                                ? job.strategyName.length > 22
                                                    ? job.strategyName.slice(0, 20) + '…'
                                                    : job.strategyName
                                                : '—'}
                                        </td>
                                        <td className="py-2 pr-3">
                                            <StatusBadge status={job.status} />
                                        </td>
                                        <td className="py-2 pr-3">
                                            {job.totalChunks != null && job.totalChunks > 0 ? (
                                                <div className="flex items-center gap-1.5">
                                                    <div className="w-16 h-1.5 bg-slate-300 dark:bg-slate-700 rounded-full overflow-hidden">
                                                        <div
                                                            className="h-full bg-indigo-500 rounded-full transition-all"
                                                            style={{ width: `${job.progressPct ?? 0}%` }}
                                                        />
                                                    </div>
                                                    <span className="text-slate-600 dark:text-slate-300">{job.progressPct ?? 0}%</span>
                                                </div>
                                            ) : (
                                                <span className="text-slate-600 dark:text-slate-300">—</span>
                                            )}
                                        </td>
                                        <td className="py-2 pr-3 text-slate-600 dark:text-slate-300">{fmtDateTime(job.createdAt)}</td>
                                        <td className="py-2 pr-3 text-slate-600 dark:text-slate-300">
                                            {job.status === 'PENDING' ? '-' : elapsed(job.createdAt, job.updatedAt)}
                                        </td>
                                        <td className="py-2">
                                            {cancellable && (
                                                <button
                                                    onClick={() => onCancel(job)}
                                                    aria-disabled={busy}
                                                    aria-label={`Job #${job.id} 취소`}
                                                    title="취소"
                                                    className="p-1 rounded text-slate-600 dark:text-slate-300 hover:bg-rose-100 hover:text-rose-800 dark:hover:bg-rose-950 dark:hover:text-rose-200 transition-colors"
                                                >
                                                    <X size={13} />
                                                </button>
                                            )}
                                        </td>
                                    </tr>
                                    );
                                })}
                            </tbody>
                        </table>
                    </div>
                )}

                {/* FAILED 항목 에러 메시지 */}
                {!error && jobs.filter(j => j.status === 'FAILED' && j.errorMessage).slice(0, 3).map(job => (
                    <div key={`err-${job.id}`} className="bg-rose-50 border border-rose-700 dark:bg-rose-950 dark:border-rose-400 rounded-lg px-3 py-2">
                        <p className="text-xs text-rose-900 dark:text-rose-200 font-medium mb-0.5">#{job.id} 오류</p>
                        <p className="text-xs text-rose-900 dark:text-rose-200 break-all">{job.errorMessage}</p>
                    </div>
                ))}
            </div>
        </Section>
    );
}

// ── 메인 페이지 ──────────────────────────────────────────────────────────────────

export default function SchedulerPage() {
    const queryClient = useQueryClient();
    const [draft, setDraft] = useState<NightlySchedulerConfig | null>(null);
    const [confirmation, setConfirmation] = useState<Confirmation | null>(null);
    const [action, setAction] = useState<'save' | 'trigger' | 'cancel' | null>(null);
    const actionLock = useRef(false);
    const [toast, setToast] = useState<{ msg: string; ok: boolean } | null>(null);
    const toastTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
    const mounted = useRef(false);
    const [customCoin, setCustomCoin] = useState('');

    useEffect(() => {
        mounted.current = true;
        return () => {
            mounted.current = false;
            if (toastTimer.current !== null) clearTimeout(toastTimer.current);
        };
    }, []);

    const showToast = (msg: string, ok: boolean) => {
        if (!mounted.current) return;
        if (toastTimer.current !== null) clearTimeout(toastTimer.current);
        setToast({ msg, ok });
        toastTimer.current = setTimeout(() => {
            toastTimer.current = null;
            setToast(null);
        }, 4000);
    };

    const configQuery = useQuery({
        queryKey: CONFIG_KEY,
        queryFn: async () => requireObservationData(await schedulerApi.getConfig()),
        staleTime: Infinity,
        refetchOnMount: 'always',
    });
    const configState = schedulerConfigState(configQuery);
    const config = draft ?? configQuery.data;

    const jobsQuery = useQuery({
        queryKey: JOBS_KEY,
        queryFn: async () => requireObservationData(await schedulerApi.listJobs()).slice(0, 30),
        refetchInterval: query => query.state.data?.some(job => job.status === 'PENDING' || job.status === 'RUNNING') ? 5000 : false,
    });
    const busy = action !== null;

    if (configState === 'loading') return <p role="status" className="text-slate-600 dark:text-slate-300">설정을 불러오는 중…</p>;

    if (configState === 'error' || !config) {
        return (
            <div className="max-w-3xl space-y-4">
                <PageHeader title="자동 백테스트 스케줄" backHref="/backtest" backLabel="백테스트 목록" />
                <InlineQueryError message="스케줄 설정을 불러오지 못했습니다." retry={() => configQuery.refetch()} fetching={configQuery.isFetching} />
            </div>
        );
    }

    const set = <K extends keyof NightlySchedulerConfig>(key: K, value: NightlySchedulerConfig[K]) =>
        setDraft(prev => ({ ...(prev ?? config), [key]: value }));

    const toggleCoin = (id: string, checked: boolean) => {
        set('coinPairs', checked
            ? [...config.coinPairs, id]
            : config.coinPairs.filter(c => c !== id));
    };

    const toggleStrategy = (id: string, checked: boolean) => {
        set('strategyTypes', checked
            ? [...config.strategyTypes, id]
            : config.strategyTypes.filter(s => s !== id));
    };

    const addCustomCoin = () => {
        const coin = customCoin.trim().toUpperCase();
        if (!coin) return;
        const full = coin.startsWith('KRW-') ? coin : `KRW-${coin}`;
        if (!config.coinPairs.includes(full)) set('coinPairs', [...config.coinPairs, full]);
        setCustomCoin('');
    };

    const canTrigger = config.coinPairs.length > 0 && config.strategyTypes.length > 0;

    const runAction = async (kind: 'save' | 'trigger' | 'cancel', jobId?: number) => {
        if (actionLock.current || (kind === 'trigger' && !canTrigger)) return;
        if (kind !== 'cancel' && queryClient.isFetching({ queryKey: CONFIG_KEY })) return;
        actionLock.current = true;
        setAction(kind);
        try {
            if (kind === 'cancel') {
                if (jobId === undefined) return;
                requireApiSuccess(await schedulerApi.cancelJob(jobId), '작업 취소 실패');
                showToast(`Job #${jobId} 취소를 요청했습니다.`, true);
            } else {
                const saved = requireObservationData(await schedulerApi.updateConfig(config));
                queryClient.setQueryData(CONFIG_KEY, saved);
                setDraft(null);
                if (kind === 'trigger') {
                    requireApiSuccess(await schedulerApi.triggerNow(), '실행 실패');
                    showToast('실행이 시작되었습니다. 완료 시 텔레그램으로 알림이 전송됩니다.', true);
                } else {
                    showToast('설정이 저장되었습니다.', true);
                }
            }
        } catch {
            const message = { save: '저장 실패', trigger: '실행 실패', cancel: `Job #${jobId} 취소 실패` };
            showToast(message[kind], false);
        } finally {
            setConfirmation(null);
            setAction(null);
            actionLock.current = false;
            if (kind !== 'save') void jobsQuery.refetch();
            if (kind === 'trigger') void configQuery.refetch();
        }
    };

    const compositeStrategies = PRESET_STRATEGIES.filter(s => s.group === '복합');
    const singleStrategies    = PRESET_STRATEGIES.filter(s => s.group === '단일');
    const customCoins = config.coinPairs.filter(c => !PRESET_COINS.some(p => p.id === c));
    const legacySelectedStrategies = config.strategyTypes.filter(
        id => !PRESET_STRATEGIES.some(p => p.id === id)
    );

    return (
        <div className="space-y-6 max-w-3xl">

            {confirmation && (
                <AccessibleDialog title={confirmation.kind === 'trigger' ? '지금 실행 확인' : 'Job 취소 확인'}
                    onClose={() => { if (!actionLock.current) setConfirmation(null); }} busy={busy}>
                    <p className="whitespace-pre-line text-sm">
                        {confirmation.kind === 'trigger'
                            ? `현재 설정을 저장하고 즉시 실행합니다.\n코인 ${config.coinPairs.length}개 × 전략 ${config.strategyTypes.length}개 = ${config.coinPairs.length * config.strategyTypes.length}개 조합`
                            : `Job #${confirmation.job.id} (${confirmation.job.status === 'RUNNING' ? '실행 중' : '대기 중'})을 취소하시겠습니까?\n실행 중인 작업은 현재 조합이 끝난 뒤 중단됩니다.`}
                    </p>
                    <div className="mt-5 flex flex-wrap justify-end gap-2">
                        <button type="button" disabled={busy} onClick={() => setConfirmation(null)} className="rounded-lg border border-slate-500 px-4 py-2">닫기</button>
                        <button type="button" disabled={busy}
                            onClick={() => confirmation.kind === 'trigger' ? runAction('trigger') : runAction('cancel', confirmation.job.id)}
                            className="rounded-xl bg-[#3182f6] px-4 py-2 font-semibold text-white hover:bg-[#1b64da] disabled:opacity-60">
                            {busy ? '처리 중…' : confirmation.kind === 'trigger' ? '실행' : 'Job 취소'}
                        </button>
                    </div>
                </AccessibleDialog>
            )}

            {/* 헤더 */}
            <PageHeader
                title="자동 백테스트 스케줄"
                subtitle="매일 지정 시각에 자동으로 백테스트 + Walk-Forward를 실행합니다"
                backHref="/backtest"
                backLabel="백테스트 목록"
                actions={
                        <div className="flex gap-2">
                            <button
                                onClick={() => { if (!actionLock.current && canTrigger && !configQuery.isFetching) setConfirmation({ kind: 'trigger' }); }}
                                disabled={!canTrigger}
                                aria-disabled={!canTrigger || busy || configQuery.isFetching}
                                className="flex items-center gap-2 px-4 py-2 text-sm bg-[#f2f4f6] hover:bg-[#e5e8eb] dark:bg-[#20232d] dark:hover:bg-[#2c303c] text-[#191f28] dark:text-white font-semibold disabled:opacity-40 aria-disabled:opacity-40 rounded-xl transition-colors"
                                title="현재 설정을 저장하고 즉시 실행"
                            >
                                <Play size={14} />
                                {action === 'trigger' ? '실행 중...' : '지금 실행'}
                            </button>
                            <button
                                onClick={() => runAction('save')}
                                disabled={busy || configQuery.isFetching}
                                className="flex items-center gap-2 px-4 py-2 text-sm bg-[#3182f6] hover:bg-[#1b64da] text-white font-semibold disabled:opacity-40 aria-disabled:opacity-40 rounded-xl transition-colors"
                                title="실행 없이 설정만 저장"
                            >
                                <Save size={14} />
                                {action === 'save' ? '저장 중...' : '저장'}
                            </button>
                        </div>
                }
            />

            {/* 버튼 안내 */}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs text-slate-600 dark:text-slate-300">
                <div className="bg-[#f9fafb] dark:bg-[#20232d] rounded-xl px-3 py-2 border border-[#e5e8eb] dark:border-[#282c38]">
                    <span className="text-emerald-800 dark:text-emerald-200 font-medium">지금 실행</span> — 현재 폼 설정을 저장한 뒤 즉시 백테스트/WF 실행
                </div>
                <div className="bg-[#f9fafb] dark:bg-[#20232d] rounded-xl px-3 py-2 border border-[#e5e8eb] dark:border-[#282c38]">
                    <span className="text-[#3182f6] dark:text-[#4b94ff] font-medium">저장</span> — 실행 없이 설정만 저장 (다음 예약 시각에 자동 실행)
                </div>
            </div>

            {/* Toast */}
            {toast && (
                <div role={toast.ok ? 'status' : 'alert'} className={`px-4 py-3 rounded-lg text-sm ${toast.ok ? 'bg-emerald-50 border border-emerald-700 text-emerald-900 dark:bg-emerald-950 dark:text-emerald-200 dark:border-emerald-400' : 'bg-rose-50 border border-rose-700 text-rose-900 dark:bg-rose-950 dark:text-rose-200 dark:border-rose-400'}`}>
                    {toast.msg}
                </div>
            )}

            {/* 마지막 / 다음 실행 */}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div className="p-4 rounded-2xl bg-white dark:bg-[#181a21] border border-[#e5e8eb]/80 dark:border-[#282c38] shadow-[0_2px_12px_rgba(15,23,42,0.03)]">
                    <p className="text-xs text-slate-600 dark:text-slate-300 mb-1">마지막 실행</p>
                    <p className="text-sm font-medium text-slate-900 dark:text-slate-100">{config.lastTriggeredAt ? fmtDateTime(config.lastTriggeredAt) : '없음'}</p>
                    {(config.lastBatchJobId || config.lastWfJobId) && (
                        <p className="text-xs text-slate-600 dark:text-slate-300 mt-0.5">
                            {config.lastBatchJobId && `배치 #${config.lastBatchJobId}`}
                            {config.lastBatchJobId && config.lastWfJobId && '  '}
                            {config.lastWfJobId && `WF #${config.lastWfJobId}`}
                        </p>
                    )}
                </div>
                <div className="p-4 rounded-2xl bg-white dark:bg-[#181a21] border border-[#e5e8eb]/80 dark:border-[#282c38] shadow-[0_2px_12px_rgba(15,23,42,0.03)]">
                    <p className="text-xs text-slate-600 dark:text-slate-300 mb-1">다음 실행 예정</p>
                    <p className="text-sm font-medium text-slate-900 dark:text-slate-100">
                        {config.enabled ? (config.nextRunAt ? fmtDateTime(config.nextRunAt) : '-') : '비활성화됨'}
                    </p>
                </div>
            </div>

            {/* 실행 이력 */}
            <JobHistorySection jobs={jobsQuery.data ?? []} loading={jobsQuery.isFetching}
                pending={jobsQuery.isPending} error={jobsQuery.isError} busy={busy} onRefresh={() => jobsQuery.refetch()}
                onCancel={job => { if (!actionLock.current) setConfirmation({ kind: 'cancel', job }); }} />

            <fieldset disabled={busy || configQuery.isFetching} className="min-w-0 space-y-6">

                {/* 스케줄 설정 */}
                <Section title="스케줄 설정" icon={<Clock size={16} className="text-slate-600 dark:text-slate-300" />}>
                    <div className="space-y-4">
                        <div className="flex items-center justify-between">
                            <div>
                                <p className="text-sm text-slate-900 dark:text-slate-100 font-medium">자동 실행 활성화</p>
                                <p className="text-xs text-slate-600 dark:text-slate-300 mt-0.5">비활성화 시 수동 실행만 가능</p>
                            </div>
                            <Toggle checked={config.enabled} onChange={v => set('enabled', v)} label="활성화" />
                        </div>
                        <div className="flex flex-wrap items-center gap-3">
                            <span className="w-20 text-sm text-slate-700 dark:text-slate-200">실행 시각</span>
                            <div className="flex items-center gap-2">
                                <select
                                    aria-label="실행 시각 (시)"
                                    value={config.runHour}
                                    onChange={e => set('runHour', Number(e.target.value))}
                                    className="bg-slate-50 dark:bg-slate-900 border border-slate-500 rounded-lg px-3 py-1.5 text-sm text-slate-900 dark:text-slate-100"
                                >
                                    {Array.from({ length: 24 }, (_, i) => (
                                        <option key={i} value={i}>{String(i).padStart(2, '0')}시</option>
                                    ))}
                                </select>
                                <span className="text-slate-600 dark:text-slate-300">:</span>
                                <select
                                    aria-label="실행 시각 (분)"
                                    value={config.runMinute}
                                    onChange={e => set('runMinute', Number(e.target.value))}
                                    className="bg-slate-50 dark:bg-slate-900 border border-slate-500 rounded-lg px-3 py-1.5 text-sm text-slate-900 dark:text-slate-100"
                                >
                                    {[0, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55].map(m => (
                                        <option key={m} value={m}>{String(m).padStart(2, '0')}분</option>
                                    ))}
                                </select>
                                <span className="text-xs text-slate-600 dark:text-slate-300">KST</span>
                            </div>
                        </div>
                    </div>
                </Section>

                {/* 분석 설정 */}
                <Section title="분석 설정" icon={<Calendar size={16} className="text-slate-600 dark:text-slate-300" />}>
                    <div className="space-y-4">
                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                            <div>
                                <label htmlFor="scheduler-timeframe" className="text-xs text-slate-600 dark:text-slate-300 mb-1.5 block">타임프레임</label>
                                <select
                                    id="scheduler-timeframe"
                                    value={config.timeframe}
                                    onChange={e => set('timeframe', e.target.value)}
                                    className="w-full bg-slate-50 dark:bg-slate-900 border border-slate-500 rounded-lg px-3 py-2 text-sm text-slate-900 dark:text-slate-100"
                                >
                                    {TIMEFRAME_OPTIONS.map(tf => (
                                        <option key={tf} value={tf}>{tf}</option>
                                    ))}
                                </select>
                            </div>
                            <div />
                        </div>
                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                            <div>
                                <label htmlFor="scheduler-startDate" className="text-xs text-slate-600 dark:text-slate-300 mb-1.5 block">시작일</label>
                                <input
                                    type="date"
                                    id="scheduler-startDate"
                                    value={config.startDate}
                                    onChange={e => set('startDate', e.target.value)}
                                    className="w-full bg-slate-50 dark:bg-slate-900 border border-slate-500 rounded-lg px-3 py-2 text-sm text-slate-900 dark:text-slate-100"
                                />
                            </div>
                            <div>
                                <label htmlFor="scheduler-endDate" className="text-xs text-slate-600 dark:text-slate-300 mb-1.5 block">종료일</label>
                                <input
                                    type="date"
                                    id="scheduler-endDate"
                                    value={config.endDate}
                                    onChange={e => set('endDate', e.target.value)}
                                    className="w-full bg-slate-50 dark:bg-slate-900 border border-slate-500 rounded-lg px-3 py-2 text-sm text-slate-900 dark:text-slate-100"
                                />
                            </div>
                        </div>
                        <div className="flex flex-wrap gap-4">
                            <div className="flex items-center gap-2">
                                <Toggle checked={config.includeBacktest} onChange={v => set('includeBacktest', v)} label="백테스트" />
                                <span className="text-sm text-slate-700 dark:text-slate-200">백테스트 포함</span>
                            </div>
                            <div className="flex items-center gap-2">
                                <Toggle checked={config.includeWalkForward} onChange={v => set('includeWalkForward', v)} label="Walk-Forward" />
                                <span className="text-sm text-slate-700 dark:text-slate-200">Walk-Forward 포함</span>
                            </div>
                        </div>
                        {config.includeWalkForward && (
                            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 pl-1 border-l-2 border-indigo-600/30">
                                <div>
                                    <label htmlFor="scheduler-inSampleRatio" className="text-xs text-slate-600 dark:text-slate-300 mb-1.5 block">학습 비율 (inSampleRatio)</label>
                                    <input
                                        type="number" min={0.5} max={0.9} step={0.05}
                                        id="scheduler-inSampleRatio"
                                        value={config.inSampleRatio}
                                        onChange={e => set('inSampleRatio', Number(e.target.value))}
                                        className="w-full bg-slate-50 dark:bg-slate-900 border border-slate-500 rounded-lg px-3 py-2 text-sm text-slate-900 dark:text-slate-100"
                                    />
                                </div>
                                <div>
                                    <label htmlFor="scheduler-windowCount" className="text-xs text-slate-600 dark:text-slate-300 mb-1.5 block">윈도우 수</label>
                                    <input
                                        type="number" min={3} max={10}
                                        id="scheduler-windowCount"
                                        value={config.windowCount}
                                        onChange={e => set('windowCount', Number(e.target.value))}
                                        className="w-full bg-slate-50 dark:bg-slate-900 border border-slate-500 rounded-lg px-3 py-2 text-sm text-slate-900 dark:text-slate-100"
                                    />
                                </div>
                            </div>
                        )}
                    </div>
                </Section>

                {/* 코인 선택 */}
                <Section
                    title={`코인 선택 (${config.coinPairs.length}개 선택)`}
                    icon={<Activity size={16} className="text-slate-600 dark:text-slate-300" />}
                >
                    <div className="space-y-3">
                        <div className="flex flex-wrap gap-2">
                            {PRESET_COINS.map(coin => (
                                <CheckChip
                                    key={coin.id}
                                    id={coin.id}
                                    label={coin.label}
                                    checked={config.coinPairs.includes(coin.id)}
                                    onChange={toggleCoin}
                                />
                            ))}
                        </div>
                        {customCoins.length > 0 && (
                            <div className="flex flex-wrap gap-2">
                                {customCoins.map(coin => (
                                    <span key={coin} className="flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs bg-indigo-100 border border-indigo-600 text-indigo-900 dark:bg-indigo-950 dark:border-indigo-400 dark:text-indigo-200">
                                        {coin}
                                        <button onClick={() => toggleCoin(coin, false)} aria-label={`${coin} 제거`} className="text-indigo-800 hover:text-indigo-950 dark:text-indigo-200 dark:hover:text-white ml-1">×</button>
                                    </span>
                                ))}
                            </div>
                        )}
                        <div className="flex gap-2">
                            <input
                                type="text"
                                aria-label="추가할 코인"
                                value={customCoin}
                                onChange={e => setCustomCoin(e.target.value)}
                                onKeyDown={e => e.key === 'Enter' && addCustomCoin()}
                                placeholder="코인 추가 (예: LINK → KRW-LINK)"
                                className="min-w-0 flex-1 bg-slate-50 dark:bg-slate-900 border border-slate-500 rounded-lg px-3 py-2 text-sm text-slate-900 dark:text-slate-100 placeholder:text-slate-600 dark:placeholder:text-slate-300"
                            />
                            <button
                                onClick={addCustomCoin}
                                className="px-3 py-2 text-sm bg-slate-700 hover:bg-slate-800 text-white rounded-lg transition-colors"
                            >추가</button>
                        </div>
                    </div>
                </Section>

                {/* 전략 선택 */}
                <Section
                    title={`전략 선택 (${config.strategyTypes.length}개 선택)`}
                    icon={<BarChart2 size={16} className="text-slate-600 dark:text-slate-300" />}
                >
                    <div className="space-y-4">
                        <div>
                            <p className="text-xs text-slate-600 dark:text-slate-300 mb-2">복합 전략</p>
                            <div className="flex flex-wrap gap-2">
                                {compositeStrategies.map(s => (
                                    <CheckChip
                                        key={s.id} id={s.id} label={s.label}
                                        checked={config.strategyTypes.includes(s.id)}
                                        onChange={toggleStrategy}
                                    />
                                ))}
                            </div>
                        </div>
                        <div>
                            <p className="text-xs text-slate-600 dark:text-slate-300 mb-2">단일 전략</p>
                            <div className="flex flex-wrap gap-2">
                                {singleStrategies.map(s => (
                                    <CheckChip
                                        key={s.id} id={s.id} label={s.label}
                                        checked={config.strategyTypes.includes(s.id)}
                                        onChange={toggleStrategy}
                                    />
                                ))}
                            </div>
                        </div>
                        {legacySelectedStrategies.length > 0 && (
                            <div>
                                <p className="text-xs text-amber-800 dark:text-amber-200 mb-2">기존 저장된 보존·구버전 전략 (클릭하여 해제 가능)</p>
                                <div className="flex flex-wrap gap-2">
                                    {legacySelectedStrategies.map(id => (
                                        <CheckChip
                                            key={id} id={id} label={`${id} (숨김)`}
                                            checked={true}
                                            onChange={toggleStrategy}
                                        />
                                    ))}
                                </div>
                            </div>
                        )}
                    </div>
                </Section>

                {/* 고급 설정 */}
                <Section title="고급 설정" icon={<FlaskConical size={16} className="text-slate-600 dark:text-slate-300" />}>
                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                        <div>
                            <label htmlFor="scheduler-initialCapital" className="text-xs text-slate-600 dark:text-slate-300 mb-1.5 block">초기 자본 (원)</label>
                            <input
                                type="number"
                                id="scheduler-initialCapital"
                                value={config.initialCapital}
                                onChange={e => set('initialCapital', Number(e.target.value))}
                                className="w-full bg-slate-50 dark:bg-slate-900 border border-slate-500 rounded-lg px-3 py-2 text-sm text-slate-900 dark:text-slate-100"
                            />
                        </div>
                        <div>
                            <label htmlFor="scheduler-slippagePct" className="text-xs text-slate-600 dark:text-slate-300 mb-1.5 block">슬리피지 (%)</label>
                            <input
                                type="number" min={0} max={1} step={0.01}
                                id="scheduler-slippagePct"
                                value={config.slippagePct}
                                onChange={e => set('slippagePct', Number(e.target.value))}
                                className="w-full bg-slate-50 dark:bg-slate-900 border border-slate-500 rounded-lg px-3 py-2 text-sm text-slate-900 dark:text-slate-100"
                            />
                        </div>
                        <div>
                            <label htmlFor="scheduler-feePct" className="text-xs text-slate-600 dark:text-slate-300 mb-1.5 block">수수료 (%)</label>
                            <input
                                type="number" min={0} max={1} step={0.01}
                                id="scheduler-feePct"
                                value={config.feePct}
                                onChange={e => set('feePct', Number(e.target.value))}
                                className="w-full bg-slate-50 dark:bg-slate-900 border border-slate-500 rounded-lg px-3 py-2 text-sm text-slate-900 dark:text-slate-100"
                            />
                        </div>
                    </div>
                </Section>

                {/* 예상 작업량 */}
                <div className="bg-slate-50 dark:bg-slate-800 rounded-xl p-4 border border-slate-500">
                    <p className="text-xs text-slate-600 dark:text-slate-300">
                        예상 작업량:&nbsp;
                        <span className="text-slate-900 dark:text-slate-100 font-medium">
                            {config.coinPairs.length}개 코인 × {config.strategyTypes.length}개 전략 = {config.coinPairs.length * config.strategyTypes.length}개 조합
                        </span>
                        {config.includeBacktest && config.includeWalkForward && (
                            <span className="text-slate-600 dark:text-slate-300"> (백테스트 {config.coinPairs.length * config.strategyTypes.length}개 + Walk-Forward {config.coinPairs.length * config.strategyTypes.length}개)</span>
                        )}
                    </p>
                </div>
            </fieldset>
        </div>
    );
}
