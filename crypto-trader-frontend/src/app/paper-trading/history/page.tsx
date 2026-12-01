'use client';

import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { paperTradingApi, csvExportApi } from '@/lib/api';
import { useDeletePaperSession, useBulkDeletePaperSessions } from '@/hooks';
import { PaperSession } from '@/lib/types';
import Link from 'next/link';
import { Loader2, History, TrendingUp, TrendingDown, ArrowLeft, Plus, Trash2, Download, Lock, ShieldCheck, ChevronRight } from 'lucide-react';
import { cn } from '@/lib/utils';
import { isProtectedPaper } from '@/lib/sessionDetail/model';
import { isPendingValuation, krwOrDash, pctOrNull, PENDING_VALUATION_LABEL } from '@/lib/paperValuation';
import { format } from 'date-fns';

// 가독성 정리(2026-12-01): 1024px 이상은 열을 합친 표, 그 아래는 카드. 값 정의(손익·수익률·평가 불가)는 그대로이고
// 표시만 바꾼다 — null 은 0 으로 바꾸지 않고 '-' 또는 '평가 불가'로 보인다.

type RowState = {
    isRunning: boolean;
    isProtected: boolean;
    /** 삭제할 수 없는 이유(툴팁·접근성 이름) — null 이면 삭제 가능 */
    blockReason: string | null;
    /** 화면에 바로 보이는 짧은 이유 */
    blockShort: string | null;
};

function rowState(s: PaperSession): RowState {
    const isRunning = s.status === 'RUNNING';
    const isProtected = isProtectedPaper(s.id);
    const blockReason = isRunning ? '실행 중인 세션은 삭제할 수 없습니다'
        : isProtected ? '보존 대상(522~587) — 삭제할 수 없습니다' : null;
    const blockShort = isRunning ? '실행 중' : isProtected ? '보존 대상' : null;
    return { isRunning, isProtected, blockReason, blockShort };
}

/** 날짜·시각을 두 줄로 나눠 보인다. 값이 없으면 null, 해석할 수 없으면 원문을 그대로 보인다. */
function splitDate(v: string | null | undefined): { date: string; time: string } | null {
    if (!v) return null;
    const d = new Date(v);
    if (Number.isNaN(d.getTime())) return { date: String(v), time: '' };
    return { date: format(d, 'yyyy.MM.dd'), time: format(d, 'HH:mm') };
}

/** 긴 전략 이름(대문자_밑줄)은 밑줄 뒤에서만 줄바꿈되게 한다. 글자는 바꾸지 않는다. */
function breakableName(name: string | null | undefined) {
    if (!name) return '-';
    const parts = name.split('_');
    return parts.map((p, i) => (
        <span key={i}>{p}{i < parts.length - 1 && <>_<wbr /></>}</span>
    ));
}

function DateCell({ value, emptyLabel }: { value: string | null | undefined; emptyLabel: string }) {
    const d = splitDate(value);
    if (!d) return <span className="text-slate-400 dark:text-slate-500">{emptyLabel}</span>;
    return (
        <span className="whitespace-nowrap tabular-nums">
            {d.date}{d.time && <span className="ml-1 text-slate-400 dark:text-slate-500">{d.time}</span>}
        </span>
    );
}

function StatusBadge({ running }: { running: boolean }) {
    return running ? (
        <span className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border border-emerald-300 bg-emerald-50 px-2 py-0.5 text-xs font-bold text-emerald-700 dark:border-emerald-500/40 dark:bg-emerald-500/15 dark:text-emerald-300">
            <span className="h-1.5 w-1.5 rounded-full bg-emerald-500 animate-pulse" aria-hidden />
            실행 중
        </span>
    ) : (
        <span className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border border-slate-300 bg-slate-100 px-2 py-0.5 text-xs font-semibold text-slate-600 dark:border-slate-600 dark:bg-slate-800 dark:text-slate-300">
            <span className="h-1.5 w-1.5 rounded-full border border-slate-400 dark:border-slate-500" aria-hidden />
            종료
        </span>
    );
}

function ProtectedBadge() {
    return (
        <span
            className="inline-flex items-center gap-1 whitespace-nowrap rounded-full border border-amber-400/60 bg-amber-50 px-2 py-0.5 text-xs font-semibold text-amber-700 dark:border-amber-400/40 dark:bg-amber-400/10 dark:text-amber-300"
            title="보존 대상(522~587) — 삭제할 수 없습니다"
        >
            <ShieldCheck className="h-3 w-3" aria-hidden />
            <span>보존 대상</span>
        </span>
    );
}

function ReturnBadge({ value }: { value: number | string | null | undefined }) {
    const pct = pctOrNull(value);
    if (pct === null) {
        return (
            <span className="inline-flex whitespace-nowrap rounded-full border border-slate-300 bg-slate-100 px-2 py-0.5 text-xs font-semibold text-slate-600 dark:border-slate-600 dark:bg-slate-800 dark:text-slate-300">
                평가 불가
            </span>
        );
    }
    const isPositive = pct >= 0;
    return (
        <span className={cn(
            'inline-flex items-center gap-1 whitespace-nowrap rounded-full border px-2 py-0.5 text-xs font-semibold tabular-nums',
            isPositive
                ? 'border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-300'
                : 'border-rose-200 bg-rose-50 text-rose-700 dark:border-rose-500/30 dark:bg-rose-500/10 dark:text-rose-300'
        )}>
            {isPositive ? <TrendingUp className="h-3 w-3" aria-hidden /> : <TrendingDown className="h-3 w-3" aria-hidden />}
            {isPositive ? '+' : ''}{pct.toFixed(2)}%
        </span>
    );
}

/** 최종 자산 — 청산 대기면 평가 불가와 마지막 기록(현재 평가 아님)을 함께 보인다. */
function FinalAsset({ session, unit }: { session: PaperSession; unit?: boolean }) {
    const pending = isPendingValuation(session);
    if (pending || session.totalAssetKrw === null) {
        return (
            <div>
                <div className="font-medium break-keep text-amber-700 dark:text-amber-400">{PENDING_VALUATION_LABEL}</div>
                {pending && (
                    <div className="mt-0.5 text-[11px] leading-snug break-keep text-amber-700/90 dark:text-amber-400/90">
                        청산 대기 {session.pendingCloseCount}건 · 마지막 기록 <span className="tabular-nums">{krwOrDash(session.lastRecordedTotalKrw)}</span>(현재 평가 아님)
                    </div>
                )}
            </div>
        );
    }
    return (
        <span className="font-medium tabular-nums">
            {krwOrDash(session.totalAssetKrw)}{unit && <Unit />}
        </span>
    );
}

function Unit() {
    return <span className="ml-0.5 text-[11px] font-normal text-slate-400 dark:text-slate-500">KRW</span>;
}

export default function PaperTradingHistoryPage() {
    const { data: sessionsRes, isLoading } = useQuery({
        queryKey: ['paper-trading', 'sessions'],
        queryFn: () => paperTradingApi.sessions(),
    });

    const deletePaperSession = useDeletePaperSession();
    const bulkDeletePaperSessions = useBulkDeletePaperSessions();

    const [selectedIds, setSelectedIds] = useState<Set<number>>(new Set());

    const sessions = (sessionsRes?.data as unknown as PaperSession[]) || [];
    const runningSessions = sessions.filter(s => s.status === 'RUNNING').length;
    const protectedSessions = sessions.filter(s => isProtectedPaper(s.id)).length;

    // RUNNING 이 아니고 보존 대상(522~587)이 아닌 세션만 선택 가능 — 삭제 보호(2026-12-01). 서버도 같은 규칙으로 거절한다.
    const selectableIds = sessions
        .filter(s => s.status !== 'RUNNING' && !isProtectedPaper(s.id))
        .map(s => s.id);

    const isAllSelected =
        selectableIds.length > 0 && selectableIds.every(id => selectedIds.has(id));
    const isSomeSelected = selectedIds.size > 0;

    function toggleSelectAll() {
        if (isAllSelected) {
            setSelectedIds(new Set());
        } else {
            setSelectedIds(new Set(selectableIds));
        }
    }

    function toggleSelect(id: number) {
        setSelectedIds((prev) => {
            const next = new Set(prev);
            if (next.has(id)) {
                next.delete(id);
            } else {
                next.add(id);
            }
            return next;
        });
    }

    function handleDelete(id: number) {
        if (isProtectedPaper(id)) return;
        if (!confirm('이 모의투자 세션을 삭제하시겠습니까?')) return;
        deletePaperSession.mutate(id, {
            onError: (err: unknown) => {
                const msg = err instanceof Error ? err.message : '삭제 중 오류가 발생했습니다.';
                alert(msg);
            },
        });
    }

    function handleBulkDelete() {
        if (selectedIds.size === 0) return;
        if (!confirm(`선택한 ${selectedIds.size}개의 세션을 삭제하시겠습니까?\n(삭제할 수 없는 세션이 하나라도 섞이면 서버가 요청 전체를 거절합니다)`)) return;
        bulkDeletePaperSessions.mutate([...selectedIds], {
            onSuccess: () => setSelectedIds(new Set()),
            onError: () => alert('일괄 삭제 중 오류가 발생했습니다. 다시 시도해주세요.'),
        });
    }

    const isMutating = deletePaperSession.isPending || bulkDeletePaperSessions.isPending;
    const [csvLoading, setCsvLoading] = useState<string | null>(null);

    async function handleCsvDownload(type: 'sessions' | 'positions') {
        setCsvLoading(type);
        try {
            if (type === 'sessions') await csvExportApi.paperTradingSessions();
            else await csvExportApi.paperTradingPositions();
        } catch {
            alert('CSV 다운로드 중 오류가 발생했습니다.');
        } finally {
            setCsvLoading(null);
        }
    }

    function selectBox(session: PaperSession, st: RowState) {
        return (
            <input
                type="checkbox"
                checked={selectedIds.has(session.id)}
                onChange={() => toggleSelect(session.id)}
                disabled={st.blockReason !== null}
                title={st.blockReason ?? undefined}
                className="h-4 w-4 cursor-pointer rounded border-slate-300 text-indigo-600 disabled:cursor-not-allowed disabled:opacity-30 dark:border-slate-600"
                aria-label={`세션 #${session.id} 선택`}
            />
        );
    }

    function deleteControl(session: PaperSession, st: RowState, withText = false) {
        if (st.blockReason) {
            return (
                <button
                    disabled
                    aria-label={`세션 #${session.id} 삭제 불가`}
                    title={st.blockReason}
                    className="inline-flex cursor-not-allowed items-center gap-1 rounded-lg px-1.5 py-1 text-xs text-slate-400 dark:text-slate-500"
                >
                    <Lock className="h-3.5 w-3.5" aria-hidden />
                    {withText && <span className="whitespace-nowrap">삭제 불가</span>}
                </button>
            );
        }
        return (
            <button
                onClick={() => handleDelete(session.id)}
                disabled={isMutating}
                title="삭제"
                aria-label={`세션 #${session.id} 삭제`}
                className="inline-flex items-center gap-1 rounded-lg px-1.5 py-1 text-xs text-slate-500 transition-colors hover:bg-red-50 hover:text-red-600 disabled:cursor-not-allowed disabled:opacity-40 dark:text-slate-400 dark:hover:bg-red-900/20 dark:hover:text-red-400"
            >
                <Trash2 className="h-3.5 w-3.5" aria-hidden />
                {withText && <span>삭제</span>}
            </button>
        );
    }

    if (isLoading) {
        return (
            <div className="flex flex-col items-center justify-center p-20 text-slate-500 gap-4">
                <Loader2 className="w-8 h-8 animate-spin text-indigo-500" />
                <p>이력 불러오는 중...</p>
            </div>
        );
    }

    return (
        <div className="space-y-6 animate-in fade-in duration-500">
            {/* Header */}
            <div className="flex items-center justify-between flex-wrap gap-3">
                <div className="flex items-center gap-3">
                    <Link
                        href="/paper-trading"
                        aria-label="모의투자로 돌아가기"
                        className="p-2 rounded-lg text-slate-400 hover:text-slate-600 dark:hover:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors"
                    >
                        <ArrowLeft className="w-5 h-5" />
                    </Link>
                    <div>
                        <div className="flex items-center gap-2">
                            <History className="w-5 h-5 text-indigo-500" />
                            <h1 className="text-2xl font-bold text-slate-800 dark:text-slate-100 tracking-tight">모의투자 이력</h1>
                        </div>
                        <p className="text-sm text-slate-500 dark:text-slate-400 mt-0.5 ml-7 tabular-nums">
                            전체 {sessions.length}개 세션 · 실행 중 {runningSessions}개 · 보존 대상 {protectedSessions}개
                        </p>
                    </div>
                </div>
                <div className="flex flex-wrap items-center gap-2 sm:gap-3">
                    {isSomeSelected && (
                        <button
                            onClick={handleBulkDelete}
                            disabled={isMutating}
                            className="flex items-center gap-2 px-4 py-2 bg-red-600 hover:bg-red-700 disabled:opacity-50 disabled:cursor-not-allowed text-white text-sm font-semibold rounded-xl shadow-sm transition-colors"
                        >
                            <Trash2 className="w-4 h-4" />
                            선택 삭제 ({selectedIds.size})
                        </button>
                    )}
                    <button
                        onClick={() => handleCsvDownload('sessions')}
                        disabled={csvLoading !== null}
                        className="flex items-center gap-2 px-3 py-2 bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white text-sm font-semibold rounded-xl shadow-sm transition-colors"
                        title="세션 이력 CSV 다운로드"
                    >
                        <Download className="w-4 h-4" />
                        {csvLoading === 'sessions' ? '...' : '세션 CSV'}
                    </button>
                    <button
                        onClick={() => handleCsvDownload('positions')}
                        disabled={csvLoading !== null}
                        className="flex items-center gap-2 px-3 py-2 bg-teal-600 hover:bg-teal-700 disabled:opacity-50 text-white text-sm font-semibold rounded-xl shadow-sm transition-colors"
                        title="포지션 이력 CSV 다운로드"
                    >
                        <Download className="w-4 h-4" />
                        {csvLoading === 'positions' ? '...' : '포지션 CSV'}
                    </button>
                    <Link
                        href="/paper-trading"
                        className="flex items-center gap-2 px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white text-sm font-semibold rounded-xl shadow-sm transition-colors"
                    >
                        <Plus className="w-4 h-4" />
                        새 세션
                    </Link>
                </div>
            </div>

            {sessions.length === 0 ? (
                <div className="bg-white dark:bg-slate-900 rounded-2xl shadow-sm border border-slate-200 dark:border-slate-700 p-16 text-center">
                    <History className="w-12 h-12 text-slate-300 mx-auto mb-4" />
                    <p className="text-slate-500 font-medium">모의투자 이력이 없습니다.</p>
                    <Link
                        href="/paper-trading"
                        className="inline-flex items-center gap-1.5 mt-4 text-sm text-indigo-600 hover:underline"
                    >
                        <Plus className="w-4 h-4" /> 첫 번째 세션 시작하기
                    </Link>
                </div>
            ) : (
                <>
                    {/* 1024px 이상 — 표 */}
                    <div data-testid="paper-history-table" className="hidden lg:block bg-white dark:bg-slate-900 rounded-2xl shadow-sm border border-slate-200 dark:border-slate-700 overflow-hidden">
                        <div className="overflow-x-auto">
                            <table className="w-full min-w-[840px] text-left text-sm">
                                <thead className="bg-slate-50 dark:bg-slate-800 border-b border-slate-200 dark:border-slate-700 text-xs font-semibold text-slate-500 dark:text-slate-400">
                                    <tr>
                                        <th className="w-10 pl-4 pr-2 py-3">
                                            <input
                                                type="checkbox"
                                                checked={isAllSelected}
                                                onChange={toggleSelectAll}
                                                disabled={selectableIds.length === 0}
                                                className="w-4 h-4 rounded border-slate-300 dark:border-slate-600 text-indigo-600 cursor-pointer disabled:cursor-not-allowed disabled:opacity-40"
                                                aria-label="삭제 가능한 세션 전체 선택"
                                            />
                                        </th>
                                        <th className="px-2.5 py-3 min-w-[10rem]">세션</th>
                                        <th className="px-2.5 py-3 text-right whitespace-nowrap">초기 자금 <span className="font-normal">(KRW)</span></th>
                                        <th className="px-2.5 py-3 text-right whitespace-nowrap">최종 자산 <span className="font-normal">(KRW)</span></th>
                                        <th className="px-2.5 py-3 text-right">수익률</th>
                                        <th className="px-2.5 py-3 whitespace-nowrap">시작 · 종료</th>
                                        <th className="px-2.5 py-3">상태</th>
                                        <th className="px-2.5 py-3 text-right">제어</th>
                                    </tr>
                                </thead>
                                <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                                    {sessions.map(session => {
                                        const st = rowState(session);
                                        return (
                                            <tr key={session.id} className={cn(
                                                'align-top transition-colors text-slate-700 dark:text-slate-300 hover:bg-slate-50/70 dark:hover:bg-slate-800/50',
                                                st.isRunning && 'bg-emerald-50/40 dark:bg-emerald-500/[0.04]'
                                            )}>
                                                <td className="pl-4 pr-2 py-3.5">{selectBox(session, st)}</td>
                                                <td className="px-2.5 py-3.5">
                                                    <div className="flex items-baseline gap-2">
                                                        <span className="font-medium tabular-nums text-slate-400 dark:text-slate-500">#{session.id}</span>
                                                        <span className="font-semibold text-slate-800 dark:text-slate-100 [overflow-wrap:anywhere]">{breakableName(session.strategyName)}</span>
                                                    </div>
                                                    <div className="mt-1 flex items-center gap-1.5 text-xs text-slate-500 dark:text-slate-400">
                                                        <span>{session.coinPair}</span>
                                                        <span className="rounded bg-slate-100 px-1.5 py-px font-medium text-slate-600 dark:bg-slate-700 dark:text-slate-300">{session.timeframe}</span>
                                                    </div>
                                                </td>
                                                <td className="px-2.5 py-3.5 text-right font-medium tabular-nums whitespace-nowrap">{krwOrDash(session.initialCapital)}</td>
                                                <td className="px-2.5 py-3.5 text-right min-w-[8.5rem] max-w-[12rem]"><FinalAsset session={session} /></td>
                                                <td className="px-2.5 py-3.5 text-right"><ReturnBadge value={session.totalReturnPct} /></td>
                                                <td className="px-2.5 py-3.5 text-xs text-slate-500 dark:text-slate-400">
                                                    <div><DateCell value={session.startedAt} emptyLabel="-" /></div>
                                                    <div className="mt-0.5">
                                                        <DateCell value={session.stoppedAt} emptyLabel={st.isRunning ? '진행 중' : '-'} />
                                                    </div>
                                                </td>
                                                <td className="px-2.5 py-3.5">
                                                    <div className="flex flex-col items-start gap-1">
                                                        <StatusBadge running={st.isRunning} />
                                                        {st.isProtected && <ProtectedBadge />}
                                                    </div>
                                                </td>
                                                <td className="px-2.5 py-3.5">
                                                    <div className="flex items-center justify-end gap-1">
                                                        <Link
                                                            href={`/paper-trading/${session.id}`}
                                                            className="inline-flex items-center gap-0.5 whitespace-nowrap rounded-lg px-2 py-1 text-xs font-semibold text-indigo-600 hover:bg-indigo-50 hover:text-indigo-800 dark:text-indigo-400 dark:hover:bg-indigo-500/10 dark:hover:text-indigo-300"
                                                        >
                                                            상세<ChevronRight className="h-3 w-3" aria-hidden />
                                                        </Link>
                                                        {deleteControl(session, st)}
                                                    </div>
                                                    {st.blockShort && (
                                                        <div className="mt-1 text-right text-[11px] leading-tight text-slate-400 dark:text-slate-500">
                                                            <div className="whitespace-nowrap">삭제 불가</div>
                                                            <div className="whitespace-nowrap">({st.blockShort})</div>
                                                        </div>
                                                    )}
                                                </td>
                                            </tr>
                                        );
                                    })}
                                </tbody>
                            </table>
                        </div>
                    </div>

                    {/* 1024px 미만 — 카드 */}
                    <div data-testid="paper-history-cards" className="lg:hidden space-y-3">
                        <label className="flex items-center gap-2 px-1 text-sm text-slate-600 dark:text-slate-400">
                            <input
                                type="checkbox"
                                checked={isAllSelected}
                                onChange={toggleSelectAll}
                                disabled={selectableIds.length === 0}
                                className="w-4 h-4 rounded border-slate-300 dark:border-slate-600 text-indigo-600 cursor-pointer disabled:cursor-not-allowed disabled:opacity-40"
                                aria-label="삭제 가능한 세션 전체 선택"
                            />
                            삭제 가능한 세션 전체 선택 <span className="tabular-nums text-slate-400">({selectableIds.length})</span>
                        </label>
                        {sessions.map(session => {
                            const st = rowState(session);
                            return (
                                <article
                                    key={session.id}
                                    aria-label={`세션 #${session.id}`}
                                    className={cn(
                                        'rounded-2xl border bg-white p-4 shadow-sm dark:bg-slate-900 text-slate-700 dark:text-slate-300',
                                        st.isRunning ? 'border-emerald-300 dark:border-emerald-500/40'
                                            : st.isProtected ? 'border-amber-300/70 dark:border-amber-400/30'
                                                : 'border-slate-200 dark:border-slate-700'
                                    )}
                                >
                                    <div className="flex items-start gap-3">
                                        <div className="pt-0.5">{selectBox(session, st)}</div>
                                        <div className="min-w-0 flex-1">
                                            <div className="flex flex-wrap items-center gap-1.5">
                                                <span className="font-medium tabular-nums text-slate-400 dark:text-slate-500">#{session.id}</span>
                                                <StatusBadge running={st.isRunning} />
                                                {st.isProtected && <ProtectedBadge />}
                                            </div>
                                            <div className="mt-1 font-semibold text-slate-800 dark:text-slate-100 [overflow-wrap:anywhere]">{breakableName(session.strategyName)}</div>
                                            <div className="mt-0.5 flex items-center gap-1.5 text-xs text-slate-500 dark:text-slate-400">
                                                <span>{session.coinPair}</span>
                                                <span className="rounded bg-slate-100 px-1.5 py-px font-medium text-slate-600 dark:bg-slate-700 dark:text-slate-300">{session.timeframe}</span>
                                            </div>
                                        </div>
                                    </div>

                                    <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2.5 border-t border-slate-100 pt-3 text-sm dark:border-slate-800">
                                        <div>
                                            <dt className="text-[11px] text-slate-400 dark:text-slate-500">초기 자금</dt>
                                            <dd className="font-medium tabular-nums">{krwOrDash(session.initialCapital)}<Unit /></dd>
                                        </div>
                                        <div>
                                            <dt className="text-[11px] text-slate-400 dark:text-slate-500">수익률</dt>
                                            <dd><ReturnBadge value={session.totalReturnPct} /></dd>
                                        </div>
                                        <div className="col-span-2">
                                            <dt className="text-[11px] text-slate-400 dark:text-slate-500">최종 자산</dt>
                                            <dd><FinalAsset session={session} unit /></dd>
                                        </div>
                                        <div>
                                            <dt className="text-[11px] text-slate-400 dark:text-slate-500">시작일</dt>
                                            <dd className="text-xs"><DateCell value={session.startedAt} emptyLabel="-" /></dd>
                                        </div>
                                        <div>
                                            <dt className="text-[11px] text-slate-400 dark:text-slate-500">종료일</dt>
                                            <dd className="text-xs"><DateCell value={session.stoppedAt} emptyLabel={st.isRunning ? '진행 중' : '-'} /></dd>
                                        </div>
                                    </dl>

                                    <div className="mt-3 flex items-center justify-between gap-2 border-t border-slate-100 pt-3 dark:border-slate-800">
                                        <div className="min-w-0">
                                            {st.blockReason ? (
                                                <div className="flex items-center gap-1">
                                                    {deleteControl(session, st, true)}
                                                    <span className="text-[11px] text-slate-400 dark:text-slate-500">· {st.blockShort}</span>
                                                </div>
                                            ) : deleteControl(session, st, true)}
                                        </div>
                                        <Link
                                            href={`/paper-trading/${session.id}`}
                                            className="inline-flex items-center gap-0.5 whitespace-nowrap rounded-lg border border-indigo-200 px-3 py-1.5 text-xs font-semibold text-indigo-600 hover:bg-indigo-50 dark:border-indigo-500/30 dark:text-indigo-400 dark:hover:bg-indigo-500/10"
                                        >
                                            상세 보기<ChevronRight className="h-3 w-3" aria-hidden />
                                        </Link>
                                    </div>
                                </article>
                            );
                        })}
                    </div>
                </>
            )}
        </div>
    );
}
