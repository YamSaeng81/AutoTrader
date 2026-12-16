'use client';

import { useState, useEffect, useCallback, useRef } from 'react';
import { adminHealthCheckApi } from '@/lib/api';
import { DataQualityObservation } from './DataQualityObservation';
import { ObservationStrip } from './ObservationStrip';
import { RuntimeObservation } from './RuntimeObservation';
import { EntryPauseNotice } from '@/components/trading/EntryPauseNotice';
import { getHealthHistoryState, healthCheckExecution, summarizeHealthSnapshot } from '@/lib/healthCheckView';
import type { DetailRow, HealthSnapshot } from '@/lib/healthCheckView';
import { fmtKst } from '@/lib/utils';
import {
    HeartPulse, RefreshCw, PlayCircle, CheckCircle2, AlertTriangle,
    Wallet, Hash, Ghost, Clock, ChevronDown, ChevronUp,
} from 'lucide-react';

function Metric({
    icon: Icon, label, count, ok, unchecked,
}: {
    icon: React.ComponentType<{ className?: string }>;
    label: string;
    count: number;
    ok: boolean;
    unchecked?: boolean;
}) {
    const color = unchecked ? 'text-slate-700 dark:text-slate-300 bg-slate-100 dark:bg-slate-800' : ok ? 'text-emerald-800 dark:text-emerald-200 bg-emerald-50 dark:bg-emerald-950' : 'text-red-800 dark:text-red-200 bg-red-50 dark:bg-red-950';
    return (
        <div className={`flex items-center gap-2 px-3 py-2 rounded-lg ${color}`}>
            <Icon className="w-4 h-4 shrink-0" />
            <span className="text-xs">{label}</span>
            <span className="ml-auto text-sm font-semibold">
                {unchecked ? '확인 불가' : count}
            </span>
        </div>
    );
}

function DetailList({ rows }: { rows: DetailRow[] }) {
    return (
        <div className="mt-2 space-y-1">
            {rows.map((r, i) => (
                <div key={i} className="flex flex-wrap gap-x-3 gap-y-0.5 text-xs text-slate-700 dark:text-slate-300 font-mono bg-slate-100 dark:bg-slate-800 rounded px-2 py-1.5">
                    {r.sessionKind && <span>{r.sessionKind}#{r.sessionId}</span>}
                    {r.positionId != null && <span>posId={r.positionId}</span>}
                    {r.coinPair && <span>{r.coinPair}</span>}
                    {r.availableKrw != null && <span>available={r.availableKrw}</span>}
                    {r.totalAssetKrw != null && <span>total={r.totalAssetKrw}</span>}
                    {r.heldHours != null && <span>보유 {r.heldHours}시간</span>}
                </div>
            ))}
        </div>
    );
}

export default function HealthCheckPage() {
    const [refreshTick, setRefreshTick] = useState(0);
    const [snapshots, setSnapshots] = useState<HealthSnapshot[] | null>(null);
    const [loading, setLoading] = useState(true);
    const [triggering, setTriggering] = useState(false);
    const [historyError, setHistoryError] = useState('');
    const [triggerError, setTriggerError] = useState('');
    const queryEpochRef = useRef(0);
    const historyState = getHealthHistoryState(snapshots, historyError);
    const [expanded, setExpanded] = useState<Set<number>>(new Set());

    const fetchHistory = useCallback(async () => {
        const epoch = ++queryEpochRef.current;
        setLoading(true);
        setHistoryError('');
        try {
            const res = await adminHealthCheckApi.history(20);
            if (epoch !== queryEpochRef.current) return;
            if (res.success && res.data) {
                setSnapshots(res.data);
            } else {
                setHistoryError('점검 이력을 조회하지 못했습니다.');
            }
        } catch {
            if (epoch === queryEpochRef.current) setHistoryError('점검 이력을 조회하지 못했습니다.');
        } finally {
            if (epoch === queryEpochRef.current) setLoading(false);
        }
    }, []);

    useEffect(() => {
        void fetchHistory();
        return () => { queryEpochRef.current += 1; };
    }, [fetchHistory]);

    const handleTrigger = async () => {
        setTriggering(true);
        setTriggerError('');
        try {
            const res = await adminHealthCheckApi.trigger();
            const execution = healthCheckExecution(res.data);
            if (execution.failed) {
                setTriggerError(`수동 점검 실패 · ${execution.errorSummary}`);
                await fetchHistory();
                return;
            }
            if (!res.success || !res.data?.triggered) {
                setTriggerError('수동 점검을 실행하지 못했습니다.');
                return;
            }
            await fetchHistory();
        } catch {
            setTriggerError('수동 점검을 실행하지 못했습니다.');
        } finally {
            setTriggering(false);
        }
    };

    const toggle = (id: number) => {
        setExpanded(prev => {
            const next = new Set(prev);
            if (next.has(id)) next.delete(id); else next.add(id);
            return next;
        });
    };

    return (
        <div className="min-w-0 max-w-4xl space-y-4">
            {/* 헤더 */}
            <div className="flex items-center justify-between flex-wrap gap-3">
                <div className="flex items-center gap-3">
                    <div className="w-9 h-9 rounded-lg bg-rose-50 dark:bg-rose-950 flex items-center justify-center">
                        <HeartPulse className="w-5 h-5 text-rose-800 dark:text-rose-200" />
                    </div>
                    <div>
                        <h1 className="text-xl font-bold text-slate-900 dark:text-slate-100">운영 건전성 점검</h1>
                        <p className="text-xs text-slate-700 dark:text-slate-300 mt-0.5">
                            세션 잔고 정합성 · 주문 시퀀스 갭 · 유령 포지션 · 무출구 고착 포지션. 매일 08:30 KST 자동 실행.
                        </p>
                    </div>
                </div>
                <div className="flex items-center gap-2">
                    <button
                        onClick={handleTrigger}
                        disabled={triggering}
                        className="flex items-center gap-2 px-3 py-2 rounded-lg bg-rose-50 dark:bg-rose-950 text-rose-800 dark:text-rose-200 hover:bg-rose-100 dark:hover:bg-rose-900 text-sm font-medium transition-colors disabled:cursor-not-allowed"
                    >
                        <PlayCircle className={`w-4 h-4 ${triggering ? 'animate-pulse' : ''}`} />
                        {triggering ? '실행 중...' : '지금 점검 실행'}
                    </button>
                    <button
                        onClick={() => { void fetchHistory(); setRefreshTick(tick => tick + 1); }}
                        disabled={loading}
                        className="flex items-center gap-2 px-3 py-2 rounded-lg bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-slate-700 text-sm transition-colors disabled:cursor-not-allowed"
                    >
                        <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
                        새로고침
                    </button>
                </div>
            </div>

            <ObservationStrip refreshTick={refreshTick} />
            <nav aria-label="연관 관측 화면" className="flex flex-wrap gap-4 text-sm text-slate-800 dark:text-slate-200">
                <a href="/settings/upbit-status" className="underline underline-offset-2">계좌 자본 대조 · FD06</a>
                <a href="/logs/signal-quality" className="underline underline-offset-2">신호 품질 · 404 격리</a>
            </nav>
            <EntryPauseNotice />
            <RuntimeObservation refreshTick={refreshTick} />
            <DataQualityObservation refreshTick={refreshTick} />

            {(historyError || triggerError) && (
                <div role="alert" className="flex flex-wrap items-center gap-3 p-4 rounded-xl bg-red-50 dark:bg-red-950 border border-red-200 dark:border-red-800 my-4 text-sm text-red-800 dark:text-red-200">
                    <AlertTriangle className="w-4 h-4 shrink-0" />
                    <div className="flex-1">
                        {historyError && <p>{historyError}</p>}
                        {triggerError && <p>{triggerError}</p>}
                    </div>
                    {historyError && (
                        <button type="button" onClick={() => { void fetchHistory(); setRefreshTick(tick => tick + 1); }} className="font-semibold underline underline-offset-2">
                            이력 조회 재시도
                        </button>
                    )}
                </div>
            )}

            <div id="health-history" />
            {historyState === 'error' ? null : historyState === 'loading' ? (
                <div className="h-32 flex items-center justify-center">
                    <RefreshCw className="w-5 h-5 text-slate-700 dark:text-slate-300 animate-spin" />
                </div>
            ) : historyState === 'empty' ? (
                <div className="text-center py-12 text-sm text-slate-700 dark:text-slate-300">
                    점검 이력이 아직 없습니다. &ldquo;지금 점검 실행&rdquo;으로 첫 점검을 실행하세요.
                </div>
            ) : (
                <div className="space-y-3">
                    {snapshots?.map(s => {
                        const { anomalyCount, status, details, errorSummary, sourceLabel } = summarizeHealthSnapshot(s);
                        const isOpen = expanded.has(s.id);
                        const hasDetail = details.some(rows => rows.length > 0);

                        return (
                            <div key={s.id} className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl p-4">
                                <div className="flex items-center justify-between flex-wrap gap-2 mb-3">
                                    <span className="text-xs text-slate-700 dark:text-slate-300 font-mono">{fmtKst(s.checkedAt)}</span>
                                    <div className="flex flex-wrap items-center gap-2">
                                        {sourceLabel && <span className="rounded-full bg-slate-100 px-2 py-1 text-xs font-medium text-slate-800 dark:bg-slate-800 dark:text-slate-100">{sourceLabel}</span>}
                                        {status === 'failed' ? (
                                            <span className="inline-flex items-center gap-1 rounded-full bg-rose-50 px-2 py-1 text-xs font-semibold text-rose-900 dark:bg-rose-950 dark:text-rose-200">
                                                <AlertTriangle className="w-3.5 h-3.5" /> 점검 실패
                                            </span>
                                        ) : status === 'clear' ? (
                                            <span className="flex items-center gap-1 text-xs text-emerald-800 dark:text-emerald-200">
                                                <CheckCircle2 className="w-3.5 h-3.5" /> 이상 없음
                                            </span>
                                        ) : status === 'partial' ? (
                                            <span className="flex items-center gap-1 text-xs text-amber-900 dark:text-amber-200">
                                                <AlertTriangle className="w-3.5 h-3.5" /> 일부 항목 미확인
                                            </span>
                                        ) : (
                                            <span className="flex items-center gap-1 text-xs text-red-800 dark:text-red-200 font-semibold">
                                                <AlertTriangle className="w-3.5 h-3.5" /> 이상 {anomalyCount}건
                                            </span>
                                        )}
                                    </div>
                                </div>

                                {status === 'failed' ? (
                                    <p className="break-words text-sm text-rose-900 dark:text-rose-200">오류 유형 · {errorSummary}</p>
                                ) : (
                                    <>
                                        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                                            <Metric icon={Wallet} label="잔고 정합성" count={s.balanceMismatchCount} ok={s.balanceMismatchCount === 0} />
                                            <Metric icon={Hash} label="시퀀스 갭" count={s.orderSequenceGap} ok={s.orderSequenceGap === 0} unchecked={!s.sequenceGapChecked} />
                                            <Metric icon={Ghost} label="유령 포지션" count={s.ghostPositionCount} ok={s.ghostPositionCount === 0} />
                                            <Metric icon={Clock} label="무출구 고착" count={s.stuckPositionCount} ok={s.stuckPositionCount === 0} />
                                        </div>

                                        {hasDetail && (
                                            <button
                                                onClick={() => toggle(s.id)}
                                                aria-expanded={isOpen}
                                                className="flex items-center gap-1 mt-3 text-xs text-slate-700 dark:text-slate-300 hover:underline"
                                            >
                                                {isOpen ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
                                                상세 {isOpen ? '접기' : '보기'}
                                            </button>
                                        )}

                                        {isOpen && (
                                            <>
                                                {details.map((rows, index) => rows.length > 0 && <DetailList key={index} rows={rows} />)}
                                            </>
                                        )}
                                    </>
                                )}
                            </div>
                        );
                    })}
                </div>
            )}
        </div>
    );
}
