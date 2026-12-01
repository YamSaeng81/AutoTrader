'use client';

import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { paperTradingApi, csvExportApi } from '@/lib/api';
import { useDeletePaperSession, useBulkDeletePaperSessions } from '@/hooks';
import { PaperSession } from '@/lib/types';
import Link from 'next/link';
import { Loader2, History, TrendingUp, TrendingDown, ArrowLeft, Plus, Trash2, Download, Lock, ShieldCheck, ChevronRight, RefreshCw, AlertTriangle, HelpCircle, Hourglass } from 'lucide-react';
import { cn } from '@/lib/utils';
import { isPendingValuation, krwOrDash, pctOrNull, PENDING_VALUATION_LABEL } from '@/lib/paperValuation';
import { classifyRow, parseSessionList, recheckIds, type RowClass } from '@/lib/paperHistoryRow';
import { format } from 'date-fns';

// 가독성 정리(2026-12-01): 1024px 이상은 열을 합친 표, 그 아래는 카드. 값 정의(손익·수익률·평가 불가)는 그대로이고
// 표시만 바꾼다 — null 은 0 으로 바꾸지 않고 '-' 또는 '평가 불가'로 보인다.
// 상태·삭제 요청 판정(2026-12-01 검토 F1~F3)은 lib/paperHistoryRow.classifyRow 하나만 쓴다.

/**
 * 검사한 목록 전용 키. ['paper-trading','sessions'] 는 다른 화면이 원 응답(ApiResponse) 그대로 캐시하므로 모양이 다른 값을 넣지 않는다.
 * 앞부분이 같아 삭제 뒤 paperKeys.all 무효화로 함께 다시 조회된다.
 */
const HISTORY_KEY = ['paper-trading', 'sessions', 'history-checked'] as const;

/** HTTP 실패·success=false·목록 형식 오류는 모두 예외로 바꿔 조회 실패로 둔다(이전 성공 자료는 react-query 가 보존). 원문은 버린다. */
async function fetchCheckedSessions(): Promise<PaperSession[]> {
    let res: unknown;
    try {
        res = await paperTradingApi.sessions();
    } catch {
        throw new Error('http');
    }
    const parsed = parseSessionList(res);
    if (!parsed.ok) throw new Error(parsed.reason);
    return parsed.rows as unknown as PaperSession[];
}

const rowClass = (s: PaperSession): RowClass => classifyRow(s as unknown as Record<string, unknown>);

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

/** RUNNING=실행 중, STOPPED=정지(정산 완료를 뜻하지 않음), 그 밖=상태 미확인: 원값 */
function StatusBadge({ st }: { st: RowClass }) {
    if (st.lifecycle === 'RUNNING') {
        return (
            <span className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border border-emerald-300 bg-emerald-50 px-2 py-0.5 text-xs font-bold text-emerald-700 dark:border-emerald-500/40 dark:bg-emerald-500/15 dark:text-emerald-300">
                <span className="h-1.5 w-1.5 rounded-full bg-emerald-500 animate-pulse" aria-hidden />
                실행 중
            </span>
        );
    }
    if (st.lifecycle === 'STOPPED') {
        return (
            <span className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border border-slate-300 bg-slate-100 px-2 py-0.5 text-xs font-semibold text-slate-600 dark:border-slate-600 dark:bg-slate-800 dark:text-slate-300">
                <span className="h-1.5 w-1.5 rounded-full border border-slate-400 dark:border-slate-500" aria-hidden />
                정지
            </span>
        );
    }
    return (
        <span className="inline-flex max-w-[11rem] items-start gap-1 rounded-full border border-dashed border-rose-300 bg-rose-50 px-2 py-0.5 text-xs font-semibold text-rose-700 [overflow-wrap:anywhere] dark:border-rose-500/40 dark:bg-rose-500/10 dark:text-rose-300">
            <HelpCircle className="mt-px h-3 w-3 shrink-0" aria-hidden />
            <span>상태 미확인: {st.rawStatus}</span>
        </span>
    );
}

/** 청산 대기는 정지와 별도 배지. 대기 0 이 확인돼도 '정산 완료'라고 쓰지 않는다(배지 없음). */
function SettlementBadge({ st }: { st: RowClass }) {
    if (st.settlement === 'PENDING') {
        return (
            <span className="inline-flex items-start gap-1 break-keep rounded-full border border-amber-400/70 bg-amber-50 px-2 py-0.5 text-xs font-semibold text-amber-800 dark:border-amber-400/40 dark:bg-amber-400/10 dark:text-amber-300">
                <Hourglass className="mt-px h-3 w-3 shrink-0" aria-hidden />
                <span>청산 대기 {st.pendingCount}건</span>
            </span>
        );
    }
    if (st.settlement === 'UNKNOWN') {
        return (
            <span className="inline-flex items-start gap-1 break-keep rounded-full border border-dashed border-amber-400/70 px-2 py-0.5 text-xs font-semibold text-amber-800 dark:border-amber-400/40 dark:text-amber-300">
                <HelpCircle className="mt-px h-3 w-3 shrink-0" aria-hidden />
                <span>청산 상태 미확인</span>
            </span>
        );
    }
    return null;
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

/** 표 행과 카드가 같은 판정을 쓰는지 시험이 대조할 수 있게 판정 결과를 속성으로 남긴다(표시 영향 없음). */
function rowData(s: PaperSession, st: RowClass) {
    return {
        'data-session-id': String(s.id),
        'data-lifecycle': st.lifecycle,
        'data-settlement': st.settlement,
        'data-requestable': String(st.requestable),
        'data-block': st.blockShort ?? '',
    };
}

function Unit() {
    return <span className="ml-0.5 text-[11px] font-normal text-slate-400 dark:text-slate-500">KRW</span>;
}

export default function PaperTradingHistoryPage() {
    const queryClient = useQueryClient();
    const q = useQuery({ queryKey: HISTORY_KEY, queryFn: fetchCheckedSessions });

    const deletePaperSession = useDeletePaperSession();
    const bulkDeletePaperSessions = useBulkDeletePaperSessions();

    const [selectedIds, setSelectedIds] = useState<Set<number>>(new Set());

    const hasData = q.data !== undefined;
    /** 성공 자료가 한 번도 없음 — 빈 이력과 구분해 조회 실패로 보인다 */
    const loadFailed = q.isError && !hasData;
    /** 이전 성공 자료는 있으나 마지막 갱신이 실패 — 오래된 자료 경고, 선택·삭제 잠금 */
    const stale = q.isError && hasData;
    const lockReason = stale ? '최신 목록 갱신에 실패해 삭제를 잠갔습니다' : null;

    const sessions: PaperSession[] = q.data ?? [];
    const classes = new Map<number, RowClass>(sessions.map(s => [s.id, rowClass(s)]));
    const clsOf = (s: PaperSession): RowClass => classes.get(s.id) ?? rowClass(s);
    const runningSessions = sessions.filter(s => clsOf(s).lifecycle === 'RUNNING').length;
    const protectedSessions = sessions.filter(s => clsOf(s).isProtected).length;
    const unknownSessions = sessions.filter(s => clsOf(s).lifecycle === 'UNKNOWN').length;

    // 삭제 요청 대상 = classifyRow().requestable 이고 잠금이 아님. 서버는 요청을 받은 뒤 다시 검사해 거절할 수 있다.
    const selectableIds = lockReason ? [] : sessions.filter(s => clsOf(s).requestable).map(s => s.id);
    /** 선택해 두었는데 갱신 뒤 요청 대상이 아니게 된(또는 사라진) 세션 — 말없이 빼지 않고 보이며 요청을 막는다 */
    const staleSelected = hasData ? recheckIds([...selectedIds], sessions as unknown as Record<string, unknown>[]) : [];

    const isAllSelected =
        selectableIds.length > 0 && selectableIds.every(id => selectedIds.has(id));
    const isSomeSelected = selectedIds.size > 0;

    /** 클릭 직전 검사용 최신 자료 — 캐시의 마지막 조회가 성공일 때만. 갱신 실패(status=error) 중이면 null. */
    function latestRows(): Record<string, unknown>[] | null {
        const state = queryClient.getQueryState<PaperSession[]>(HISTORY_KEY);
        if (!state || state.status !== 'success' || !Array.isArray(state.data)) return null;
        return state.data as unknown as Record<string, unknown>[];
    }

    /** 요청을 보내면 안 되면 사용자에게 보일 이유, 보내도 되면 null. 금지 id 목록도 함께 돌려준다. */
    function gate(ids: number[]): { msg: string; bad: number[] } | null {
        const rows = latestRows();
        if (!rows) return { msg: '최신 목록을 확인하지 못해 삭제를 요청하지 않았습니다. 목록을 다시 조회하세요.', bad: [] };
        const bad = recheckIds(ids, rows);
        if (bad.length === 0) return null;
        return {
            msg: `삭제를 요청하지 않았습니다 — 요청 대상이 아닌 세션: ${bad.map(b => `#${b.id}(${b.why})`).join(', ')}`,
            bad: bad.map(b => b.id),
        };
    }

    function toggleSelectAll() {
        if (lockReason) return;
        if (isAllSelected) {
            setSelectedIds(new Set());
        } else {
            setSelectedIds(new Set(selectableIds));
        }
    }

    function toggleSelect(id: number) {
        if (lockReason) return;
        setSelectedIds((prev) => {
            const next = new Set(prev);
            if (next.has(id)) {
                next.delete(id);
            } else if (selectableIds.includes(id)) {
                next.add(id);
            }
            return next;
        });
    }

    function pruneSelection(bad: number[]) {
        if (bad.length === 0) return;
        setSelectedIds(prev => new Set([...prev].filter(id => !bad.includes(id))));
    }

    function handleDelete(id: number) {
        const g = gate([id]);
        if (g) { alert(g.msg); return; }
        if (!confirm('이 모의투자 세션을 삭제하시겠습니까?\n(서버가 삭제 직전에 다시 검사하며 거절할 수 있습니다)')) return;
        const g2 = gate([id]);
        if (g2) { alert(g2.msg); return; }
        deletePaperSession.mutate(id, {
            onError: (err: unknown) => {
                const msg = err instanceof Error ? err.message : '삭제 중 오류가 발생했습니다.';
                alert(msg);
            },
        });
    }

    function handleBulkDelete() {
        const ids = [...selectedIds];
        if (ids.length === 0) return;
        // 금지 행이 섞이면 나머지만 보내지 않는다 — 요청 전체를 거절하고, 금지 행은 알린 뒤 선택에서 뺀다(다시 눌러야 요청).
        const g = gate(ids);
        if (g) { pruneSelection(g.bad); alert(g.bad.length ? `${g.msg}\n해당 세션을 선택에서 뺐습니다. 남은 선택을 확인한 뒤 다시 누르세요.` : g.msg); return; }
        if (!confirm(`선택한 ${ids.length}개의 세션 삭제를 요청하시겠습니까?\n(서버가 삭제 직전에 다시 검사하며, 하나라도 삭제할 수 없으면 요청 전체를 거절합니다)`)) return;
        const g2 = gate(ids);
        if (g2) { pruneSelection(g2.bad); alert(g2.msg); return; }
        bulkDeletePaperSessions.mutate(ids, {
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

    /** 행의 막힘 이유 — 행 자체 이유가 우선, 없으면 화면 잠금(갱신 실패) */
    function blockOf(st: RowClass): { reason: string; short: string } | null {
        if (st.blockReason) return { reason: st.blockReason, short: st.blockShort ?? '' };
        if (lockReason) return { reason: lockReason, short: '갱신 실패' };
        return null;
    }

    function selectBox(session: PaperSession, st: RowClass) {
        const b = blockOf(st);
        return (
            <input
                type="checkbox"
                checked={selectedIds.has(session.id)}
                onChange={() => toggleSelect(session.id)}
                disabled={b !== null}
                title={b?.reason}
                className="h-4 w-4 cursor-pointer rounded border-slate-300 text-indigo-600 disabled:cursor-not-allowed disabled:opacity-30 dark:border-slate-600"
                aria-label={`세션 #${session.id} 선택`}
            />
        );
    }

    function deleteControl(session: PaperSession, st: RowClass, withText = false) {
        const b = blockOf(st);
        if (b) {
            return (
                <button
                    disabled
                    aria-label={`세션 #${session.id} 삭제 불가`}
                    title={b.reason}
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

    const refreshButton = (
        <button
            onClick={() => { void q.refetch(); }}
            disabled={q.isFetching}
            aria-label="목록 다시 조회"
            title="목록 다시 조회"
            className="flex items-center gap-2 px-3 py-2 border border-slate-300 dark:border-slate-600 text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 disabled:opacity-50 text-sm font-semibold rounded-xl transition-colors"
        >
            <RefreshCw className={cn('w-4 h-4', q.isFetching && 'animate-spin')} aria-hidden />
            다시 조회
        </button>
    );

    if (q.isPending && !q.isError) {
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
                        <p data-testid="paper-history-summary" className="text-sm text-slate-500 dark:text-slate-400 mt-0.5 ml-7 tabular-nums">
                            {loadFailed ? '목록 조회 실패 — 세션 수를 알 수 없습니다' : (
                                <>
                                    전체 {sessions.length}개 세션 · 실행 중 {runningSessions}개 · 보존 대상 {protectedSessions}개
                                    {unknownSessions > 0 && <> · 상태 미확인 {unknownSessions}개</>}
                                    {stale && <> (이전 자료)</>}
                                </>
                            )}
                        </p>
                    </div>
                </div>
                <div className="flex flex-wrap items-center gap-2 sm:gap-3">
                    {isSomeSelected && hasData && (
                        <button
                            onClick={handleBulkDelete}
                            disabled={isMutating || lockReason !== null}
                            title={lockReason ?? undefined}
                            className="flex items-center gap-2 px-4 py-2 bg-red-600 hover:bg-red-700 disabled:opacity-50 disabled:cursor-not-allowed text-white text-sm font-semibold rounded-xl shadow-sm transition-colors"
                        >
                            <Trash2 className="w-4 h-4" />
                            선택 삭제 ({selectedIds.size})
                        </button>
                    )}
                    {refreshButton}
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

            {stale && (
                <div role="alert" data-testid="paper-history-stale" className="flex items-start gap-2 rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-900 dark:border-amber-400/40 dark:bg-amber-400/10 dark:text-amber-200">
                    <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
                    <div>
                        <div className="font-semibold">최신 목록 갱신에 실패했습니다 — 아래는 이전 자료입니다.</div>
                        <div className="mt-0.5 text-xs">
                            <span className="tabular-nums">{q.dataUpdatedAt ? format(new Date(q.dataUpdatedAt), 'HH:mm:ss') : '-'}</span>에 받은 목록이며 현재 상태와 다를 수 있습니다. 갱신에 성공할 때까지 선택·삭제를 잠급니다.
                        </div>
                    </div>
                </div>
            )}

            {hasData && staleSelected.length > 0 && (
                <div role="status" data-testid="paper-history-stale-selection" className="flex flex-wrap items-center gap-2 rounded-xl border border-rose-300 bg-rose-50 px-4 py-2.5 text-sm text-rose-800 dark:border-rose-500/40 dark:bg-rose-500/10 dark:text-rose-200">
                    <span>
                        선택한 세션 중 {staleSelected.map(b => `#${b.id}(${b.why})`).join(', ')}은(는) 이제 삭제 요청 대상이 아닙니다. 이 상태로는 요청하지 않습니다.
                    </span>
                    <button
                        onClick={() => pruneSelection(staleSelected.map(b => b.id))}
                        className="rounded-lg border border-rose-300 px-2 py-0.5 text-xs font-semibold hover:bg-rose-100 dark:border-rose-500/40 dark:hover:bg-rose-500/20"
                    >
                        선택 정리
                    </button>
                </div>
            )}

            {loadFailed ? (
                <div role="alert" data-testid="paper-history-load-failed" className="bg-white dark:bg-slate-900 rounded-2xl shadow-sm border border-rose-200 dark:border-rose-500/30 p-12 text-center">
                    <AlertTriangle className="w-10 h-10 text-rose-400 mx-auto mb-3" aria-hidden />
                    <p className="font-semibold text-slate-700 dark:text-slate-200">모의투자 이력을 불러오지 못했습니다.</p>
                    <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">이력이 없다는 뜻이 아닙니다. 조회에 성공할 때까지 선택·삭제를 할 수 없습니다.</p>
                    <div className="mt-4 inline-flex">{refreshButton}</div>
                </div>
            ) : sessions.length === 0 ? (
                <div data-testid="paper-history-empty" className="bg-white dark:bg-slate-900 rounded-2xl shadow-sm border border-slate-200 dark:border-slate-700 p-16 text-center">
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
                    <p className="-mt-2 px-1 text-xs text-slate-500 dark:text-slate-400">
                        삭제 요청 대상: 정지 확인 · 청산 대기 0건 확인 · 보존 대상(522~587) 아님. 요청해도 서버가 삭제 직전에 다시 검사하며 거절할 수 있습니다.
                    </p>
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
                                                title={lockReason ?? '삭제 요청 대상 전체 선택(서버 최종 검사 있음)'}
                                                className="w-4 h-4 rounded border-slate-300 dark:border-slate-600 text-indigo-600 cursor-pointer disabled:cursor-not-allowed disabled:opacity-40"
                                                aria-label="삭제 요청 대상 전체 선택"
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
                                        const st = clsOf(session);
                                        const blk = blockOf(st);
                                        return (
                                            <tr key={session.id} {...rowData(session, st)} className={cn(
                                                'align-top transition-colors text-slate-700 dark:text-slate-300 hover:bg-slate-50/70 dark:hover:bg-slate-800/50',
                                                st.lifecycle === 'RUNNING' && 'bg-emerald-50/40 dark:bg-emerald-500/[0.04]'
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
                                                        <DateCell value={session.stoppedAt} emptyLabel={st.lifecycle === 'RUNNING' ? '진행 중' : '-'} />
                                                    </div>
                                                </td>
                                                <td className="px-2.5 py-3.5">
                                                    <div className="flex flex-col items-start gap-1">
                                                        <StatusBadge st={st} />
                                                        <SettlementBadge st={st} />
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
                                                    {blk && (
                                                        <div className="mt-1 text-right text-[11px] leading-tight text-slate-400 dark:text-slate-500">
                                                            <div className="whitespace-nowrap">삭제 불가</div>
                                                            <div className="whitespace-nowrap">({blk.short})</div>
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
                                title={lockReason ?? undefined}
                                className="w-4 h-4 rounded border-slate-300 dark:border-slate-600 text-indigo-600 cursor-pointer disabled:cursor-not-allowed disabled:opacity-40"
                                aria-label="삭제 요청 대상 전체 선택"
                            />
                            삭제 요청 대상 전체 선택 <span className="tabular-nums text-slate-400">({selectableIds.length})</span>
                        </label>
                        {sessions.map(session => {
                            const st = clsOf(session);
                            const blk = blockOf(st);
                            return (
                                <article
                                    key={session.id}
                                    {...rowData(session, st)}
                                    aria-label={`세션 #${session.id}`}
                                    className={cn(
                                        'rounded-2xl border bg-white p-4 shadow-sm dark:bg-slate-900 text-slate-700 dark:text-slate-300',
                                        st.lifecycle === 'RUNNING' ?'border-emerald-300 dark:border-emerald-500/40'
                                            : st.isProtected ? 'border-amber-300/70 dark:border-amber-400/30'
                                                : 'border-slate-200 dark:border-slate-700'
                                    )}
                                >
                                    <div className="flex items-start gap-3">
                                        <div className="pt-0.5">{selectBox(session, st)}</div>
                                        <div className="min-w-0 flex-1">
                                            <div className="flex flex-wrap items-center gap-1.5">
                                                <span className="font-medium tabular-nums text-slate-400 dark:text-slate-500">#{session.id}</span>
                                                <StatusBadge st={st} />
                                                <SettlementBadge st={st} />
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
                                            <dd className="text-xs"><DateCell value={session.stoppedAt} emptyLabel={st.lifecycle === 'RUNNING' ? '진행 중' : '-'} /></dd>
                                        </div>
                                    </dl>

                                    <div className="mt-3 flex items-center justify-between gap-2 border-t border-slate-100 pt-3 dark:border-slate-800">
                                        <div className="min-w-0">
                                            {blk ? (
                                                <div className="flex items-center gap-1">
                                                    {deleteControl(session, st, true)}
                                                    <span className="text-[11px] text-slate-400 dark:text-slate-500">· {blk.short}</span>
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
