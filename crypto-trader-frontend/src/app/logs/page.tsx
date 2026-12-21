'use client';

import { PageHeader } from '@/components/ui/MinimalLayout';
import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { logApi, tradingApi, csvExportApi } from '@/lib/api';
import type { PageResponse, SessionIndexEntry, StrategyLogEntry } from '@/lib/types';
import { Loader2, FileText, ChevronLeft, ChevronRight, ChevronDown, ChevronRight as ChevronRightIcon, Download, Brain } from 'lucide-react';
import { cn } from '@/lib/utils';
import { format } from 'date-fns';
import { observationState, requireObservationData } from '@/lib/observationState';
import { ObservationQueryError } from '@/components/ObservationQueryError';

const SESSION_FILTERS = [
    { value: 'ALL', label: '전체' },
    { value: 'PAPER', label: '모의투자' },
    { value: 'LIVE', label: '실전매매' },
    { value: 'DYNAMIC', label: '동적(실전)' },
    // 모의 동적 세션은 session_type='DYN_PAPER' 로 저장된다. 이 항목이 없어서
    // 페이퍼 함대 9개의 로그를 탭으로 걸러볼 방법이 없었다 (2026-09-01).
    { value: 'DYN_PAPER', label: '동적(모의)' },
];

const SESSION_STATUS_LABEL: Record<string, string> = {
    RUNNING: '운영중', STOPPED: '정지', EMERGENCY_STOPPED: '비상정지',
    CREATED: '대기', DELETED: '삭제됨', PAPER: '모의',
};

const SIGNAL_STYLE: Record<string, string> = {
    BUY:  'bg-emerald-50 text-emerald-800 border border-emerald-100 dark:bg-emerald-950 dark:text-emerald-200',
    SELL: 'bg-rose-50 text-rose-800 border border-rose-100 dark:bg-rose-950 dark:text-rose-200',
    HOLD: 'bg-slate-100 text-slate-700 border border-slate-200 dark:bg-slate-700 dark:text-slate-100',
};

const SESSION_TYPE_STYLE: Record<string, string> = {
    PAPER:   'bg-blue-50 text-blue-700 dark:bg-blue-500/15 dark:text-blue-300',
    LIVE:    'bg-orange-50 text-orange-700 dark:bg-orange-500/15 dark:text-orange-300',
    DYNAMIC:   'bg-purple-50 text-purple-700 dark:bg-purple-500/15 dark:text-purple-300',
    DYN_PAPER: 'bg-indigo-50 text-indigo-700 dark:bg-indigo-500/15 dark:text-indigo-300',
};

const SESSION_TYPE_LABEL: Record<string, string> = {
    PAPER: '모의', LIVE: '실전', DYNAMIC: '동적', DYN_PAPER: '동적모의',
};

export default function LogsPage() {
    const [page, setPage] = useState(0);
    const [sessionType, setSessionType] = useState('ALL');
    // 'TYPE:ID' 형태의 합성 키 — live_trading_session 과 dynamic_session 은 별도 BIGSERIAL 이라
    // sessionId 만으로 선택하면 서로 다른 구분의 동일 ID 세션이 섞일 수 있다.
    const [sessionSel, setSessionSel] = useState('');   // '' = 전체
    const [openGroups, setOpenGroups] = useState<Set<string>>(new Set());
    const [search, setSearch] = useState('');
    const [exporting, setExporting] = useState(false);
    const [exportError, setExportError] = useState('');
    const [analyzing, setAnalyzing] = useState(false);
    // 분석은 비동기라 결과가 텔레그램으로 간다. 화면에는 접수 결과만 남긴다.
    const [analyzeMsg, setAnalyzeMsg] = useState<{ ok: boolean; text: string } | null>(null);
    const [analyzeHours, setAnalyzeHours] = useState(24);

    // 세션 인덱스 (삭제·모의·동적 세션 포함)
    const sessionIndexQuery = useQuery({
        queryKey: ['session-index', 'logs-checked'],
        queryFn: async () => {
            const entries = requireObservationData(await tradingApi.sessionIndex());
            if (!Array.isArray(entries)) throw new Error('세션 목록을 확인할 수 없습니다.');
            return entries;
        },
        staleTime: 60_000,
    });
    const sessionIndex: SessionIndexEntry[] = sessionIndexQuery.data ?? [];
    const sessionOptions = sessionType === 'ALL'
        ? sessionIndex
        : sessionIndex.filter(s => s.sessionType === sessionType);

    const selectedSession = sessionSel !== ''
        ? sessionIndex.find(s => `${s.sessionType}:${s.sessionId}` === sessionSel)
        : undefined;
    const sessionId = selectedSession?.sessionId;
    // 특정 세션이 선택되면 그 세션의 실제 구분을 우선 사용 — 탭이 '전체'여도 sessionId 단독
    // 조회로 인한 구분 간 ID 충돌(예: LIVE #3 vs DYNAMIC #3)을 막는다.
    const effectiveSessionType = selectedSession?.sessionType ?? sessionType;

    const logsQuery = useQuery({
        queryKey: ['logs', 'strategy', page, effectiveSessionType, sessionId],
        queryFn: async () => {
            const result = requireObservationData(await logApi.strategyLogs(page, 50, effectiveSessionType, sessionId));
            if (!Array.isArray(result.content) || !Number.isSafeInteger(result.totalElements) || result.totalElements < 0
                || !Number.isSafeInteger(result.totalPages) || result.totalPages < 0) {
                throw new Error('전략 로그 목록을 확인할 수 없습니다.');
            }
            return result;
        },
        placeholderData: (previous, query) => (
            query?.queryKey[3] === effectiveSessionType && query.queryKey[4] === sessionId ? previous : undefined
        ),
    });

    const logs = logsQuery.data as PageResponse<StrategyLogEntry> | undefined;
    const rawContent = logs?.content ?? [];
    const term = search.trim().toLocaleLowerCase();
    const content = term ? rawContent.filter(log => [
        log.sessionId, log.strategyName, log.coinPair, log.signal, log.reason, log.blockedReason,
    ].some(value => value != null && String(value).toLocaleLowerCase().includes(term))) : rawContent;
    const totalPages = logs?.totalPages ?? 0;
    const state = observationState({
        isError: logsQuery.isError,
        isPending: logsQuery.isPending || logsQuery.isPlaceholderData,
        total: logs?.totalElements ?? 0,
        visible: content.length,
        filtered: Boolean(term) || (page === 0 && (effectiveSessionType !== 'ALL' || sessionId !== undefined)),
    });

    const handleFilterChange = (value: string) => {
        setSessionType(value);
        setSessionSel('');   // 구분 변경 시 세션 선택 초기화
        setPage(0);
        setOpenGroups(new Set());
    };

    const handleExport = async () => {
        setExporting(true);
        setExportError('');
        try {
            await csvExportApi.strategyLogs(effectiveSessionType, sessionId);
        } catch {
            setExportError('CSV 내보내기에 실패했습니다.');
        } finally {
            setExporting(false);
        }
    };

    /**
     * 선택한 세션 하나를 LLM 에 보내 전략 분석을 요청한다.
     *
     * 세션을 고르지 않으면 동작하지 않는다 — 여러 세션을 섞어 분석하면 서로 다른 전략·규칙의
     * 표본이 합쳐져 결론이 무의미해진다. sessionType 은 반드시 선택된 세션의 실제 구분을 보낸다.
     */
    const handleAnalyze = async () => {
        if (!selectedSession) return;
        setAnalyzing(true);
        setAnalyzeMsg(null);
        try {
            const res = await logApi.llmAnalysis(
                selectedSession.sessionType, selectedSession.sessionId, analyzeHours);
            const d = res?.data as { accepted: boolean; message: string } | undefined;
            setAnalyzeMsg({ ok: !!d?.accepted, text: d?.message ?? '응답을 해석하지 못했습니다.' });
        } catch {
            setAnalyzeMsg({ ok: false, text: 'LLM 분석 요청에 실패했습니다.' });
        } finally {
            setAnalyzing(false);
        }
    };

    // 구분 + 세션ID 기준 그룹화
    const groups: { key: string; sessionType: string; sessionId: number | null; logs: StrategyLogEntry[] }[] = [];
    const groupMap: Record<string, number> = {};
    for (const log of content) {
        const key = `${log.sessionType ?? 'UNKNOWN'}-${log.sessionId ?? 'none'}`;
        if (groupMap[key] === undefined) {
            groupMap[key] = groups.length;
            groups.push({ key, sessionType: log.sessionType ?? 'UNKNOWN', sessionId: log.sessionId, logs: [] });
        }
        groups[groupMap[key]].logs.push(log);
    }

    const toggle = (key: string) => {
        setOpenGroups(prev => {
            const next = new Set(prev);
            if (next.has(key)) next.delete(key);
            else next.add(key);
            return next;
        });
    };

    return (
        <div className="min-w-0 space-y-6 [overflow-wrap:anywhere] animate-in fade-in duration-500">
            {/* 헤더 */}
            <div className="flex items-center justify-between flex-wrap gap-3">
                <PageHeader title="전략 로그" subtitle="전략 분석 신호 및 판단 이유를 확인합니다." />
                <div className="flex items-center gap-3 flex-wrap">
                    <details className="group w-full sm:w-auto">
                    <summary className="inline-flex cursor-pointer list-none items-center gap-1.5 rounded-xl border border-[#e5e8eb] bg-white px-3 py-1.5 text-xs font-semibold text-[#4e5968] hover:bg-[#f2f4f6] dark:border-[#282c38] dark:bg-[#181a21] dark:text-[#b0b8c1] dark:hover:bg-[#20232d]">
                        <ChevronDown className="w-3.5 h-3.5 transition-transform group-open:rotate-180" />
                        세션 필터·LLM 분석
                    </summary>
                    <div className="mt-2 flex flex-wrap items-center gap-2 rounded-2xl border border-[#e5e8eb]/80 bg-white p-3 dark:border-[#282c38] dark:bg-[#181a21]">
                    {/* 세션 콤보박스 (삭제·모의 세션 포함) */}
                    <select
                        aria-label="세션 선택"
                        value={sessionSel}
                        onChange={e => { setSessionSel(e.target.value); setPage(0); setOpenGroups(new Set()); }}
                        className="w-full min-w-0 sm:w-auto sm:max-w-[320px] px-3 py-1.5 rounded-xl border border-[#e5e8eb] dark:border-[#282c38] bg-white dark:bg-[#181a21] text-xs text-slate-700 dark:text-slate-300 focus:outline-none focus:ring-2 focus:ring-indigo-300"
                    >
                        <option value="">세션 전체</option>
                        {sessionOptions.map(s => (
                            <option key={`${s.sessionType}:${s.sessionId}`} value={`${s.sessionType}:${s.sessionId}`}>
                                [{SESSION_TYPE_LABEL[s.sessionType] ?? s.sessionType}] #{s.sessionId} {s.strategyType ?? '-'}({s.coinPair ?? '-'}) {SESSION_STATUS_LABEL[s.status] ?? s.status}
                            </option>
                        ))}
                    </select>
                    {/* LLM 분석 — 세션을 하나 골랐을 때만 활성화된다 */}
                    <div className="flex items-center gap-1.5">
                        <select
                            aria-label="로그 집계 기간"
                            value={analyzeHours}
                            onChange={e => setAnalyzeHours(Number(e.target.value))}
                            disabled={!selectedSession}
                            title="로그 집계 구간 (포지션은 세션 전체 기간을 봅니다)"
                            className="px-2 py-1.5 rounded-xl border border-[#e5e8eb] dark:border-[#282c38] bg-white dark:bg-[#181a21] text-xs text-slate-700 dark:text-slate-300 disabled:opacity-40"
                        >
                            <option value={6}>6시간</option>
                            <option value={24}>24시간</option>
                            <option value={72}>3일</option>
                            <option value={168}>7일</option>
                        </select>
                        <button
                            onClick={handleAnalyze}
                            disabled={!selectedSession || analyzing}
                            title={selectedSession
                                ? '이 세션의 누적 로그를 LLM 에 보내 전략 분석을 받습니다. 결과는 텔레그램으로 전송됩니다.'
                                : '먼저 분석할 세션을 하나 선택하세요'}
                            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-violet-200 dark:border-violet-700/50 bg-violet-50 dark:bg-violet-500/10 text-violet-700 dark:text-violet-300 hover:bg-violet-100 dark:hover:bg-violet-500/20 text-xs transition-colors disabled:opacity-40 disabled:cursor-not-allowed"
                        >
                            {analyzing ? <Loader2 className="w-4 h-4 animate-spin" /> : <Brain className="w-4 h-4" />}
                            LLM 분석
                        </button>
                    </div>
                    </div>
                    </details>
                    <button
                        onClick={handleExport}
                        disabled={exporting}
                        title="현재 구분·세션 필터 기준으로 전략 로그를 CSV(Excel)로 내려받습니다"
                        className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-emerald-200 dark:border-emerald-700/50 bg-emerald-50 dark:bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 hover:bg-emerald-100 dark:hover:bg-emerald-500/20 text-xs transition-colors disabled:opacity-50"
                    >
                        {exporting ? <Loader2 className="w-4 h-4 animate-spin" /> : <Download className="w-4 h-4" />}
                        CSV
                    </button>
                    <div className="flex flex-wrap items-center gap-1.5 bg-slate-100 dark:bg-slate-800 p-1 rounded-lg">
                        {SESSION_FILTERS.map(f => (
                            <button
                                key={f.value}
                                onClick={() => handleFilterChange(f.value)}
                                aria-pressed={sessionType === f.value}
                                className={cn(
                                    'px-3 py-1.5 rounded-md text-xs font-medium transition-colors',
                                    sessionType === f.value
                                        ? 'bg-white dark:bg-slate-700 text-slate-800 dark:text-slate-100 shadow-sm'
                                        : 'text-slate-700 dark:text-slate-300 hover:text-slate-700 dark:hover:text-slate-300'
                                )}
                            >
                                {f.label}
                            </button>
                        ))}
                    </div>
                </div>
            </div>

            {sessionIndexQuery.isError && <ObservationQueryError message="세션 선택 목록을 불러오지 못했습니다." retry={() => void sessionIndexQuery.refetch()} fetching={sessionIndexQuery.isFetching} />}
            {exportError && <p role="alert" className="text-sm text-rose-800 dark:text-rose-200">{exportError}</p>}
            <label className="block max-w-md text-sm font-medium text-slate-700 dark:text-slate-200">
                현재 페이지 로그 검색
                <input
                    type="search"
                    value={search}
                    onChange={event => { setSearch(event.target.value); setOpenGroups(new Set()); }}
                    placeholder="세션 번호, 전략, 코인, 신호, 판단 이유"
                    className="mt-1 block w-full rounded-lg border border-slate-400 bg-white px-3 py-2 font-normal placeholder:text-slate-700 dark:border-slate-500 dark:bg-slate-900 dark:placeholder:text-slate-300"
                />
            </label>

            {/* LLM 분석 접수 결과 — 분석 내용 자체는 텔레그램과 /logs/llm 에서 볼 수 있다 */}
            {analyzeMsg && (
                <div role={analyzeMsg.ok ? "status" : "alert"} className={cn(
                    'flex items-start gap-2 px-4 py-3 rounded-xl border text-sm',
                    analyzeMsg.ok
                        ? 'border-violet-200 dark:border-violet-700/50 bg-violet-50 dark:bg-violet-500/10 text-violet-700 dark:text-violet-300'
                        : 'border-amber-200 dark:border-amber-700/50 bg-amber-50 dark:bg-amber-500/10 text-amber-700 dark:text-amber-300'
                )}>
                    <Brain className="w-4 h-4 mt-0.5 shrink-0" />
                    <span className="flex-1">{analyzeMsg.text}</span>
                    <button onClick={() => setAnalyzeMsg(null)} aria-label="분석 접수 메시지 닫기" className="text-xs">✕</button>
                </div>
            )}

            {/* 본문 */}
            <div className="bg-white dark:bg-[#181a21] rounded-2xl shadow-[0_2px_12px_rgba(15,23,42,0.03)] border border-[#e5e8eb]/80 dark:border-[#282c38] overflow-hidden">
                {state === 'error' ? (
                    <ObservationQueryError message="전략 로그를 불러오지 못했습니다." retry={() => void logsQuery.refetch()} fetching={logsQuery.isFetching} />
                ) : state === 'loading' ? (
                    <div role="status" className="flex items-center justify-center gap-2 p-8 text-sm text-slate-700 dark:text-slate-200">
                        <Loader2 className="h-5 w-5 animate-spin" aria-hidden /> 전략 로그 불러오는 중…
                    </div>
                ) : state !== 'ready' ? (
                    <div role="status" className="flex flex-col items-center justify-center p-6 text-center text-slate-700 dark:text-slate-200 sm:p-12">
                        <FileText className="mb-3 h-8 w-8" aria-hidden />
                        <p className="font-medium">{state === 'empty' ? '기록된 전략 로그가 없습니다.' : state === 'filtered-empty' ? (term ? '현재 페이지에 검색어와 일치하는 로그가 없습니다.' : '선택한 필터에 해당하는 로그가 없습니다.') : '이 페이지에 표시할 로그가 없습니다.'}</p>
                    </div>
                ) : (
                    <>
                        <div className="divide-y divide-slate-100 dark:divide-slate-800">
                            {groups.map(group => {
                                const isOpen = openGroups.has(group.key);
                                const latest = group.logs[0];
                                const strategies = [...new Set(group.logs.map(l => l.strategyName).filter(Boolean))];
                                const signalCounts = group.logs.reduce((acc: Record<string, number>, l: StrategyLogEntry) => {
                                    if (l.signal) acc[l.signal] = (acc[l.signal] ?? 0) + 1;
                                    return acc;
                                }, {});
                                const coinPairs = [...new Set(group.logs.map(l => l.coinPair).filter(Boolean))];

                                return (
                                    <div key={group.key}>
                                        {/* 그룹 헤더 */}
                                        <button
                                            onClick={() => toggle(group.key)}
                                            aria-expanded={isOpen}
                                            className="flex w-full flex-wrap items-center gap-x-3 gap-y-1 px-3 py-3 text-left sm:px-6 hover:bg-slate-50 dark:hover:bg-slate-800/50 transition-colors"
                                        >
                                            <span className="shrink-0 text-slate-700 dark:text-slate-300">
                                                {isOpen
                                                    ? <ChevronDown className="w-4 h-4" />
                                                    : <ChevronRightIcon className="w-4 h-4" />
                                                }
                                            </span>

                                            {/* 구분 뱃지 */}
                                            <span className={cn(
                                                'shrink-0 px-2 py-0.5 rounded-full text-xs font-medium',
                                                SESSION_TYPE_STYLE[group.sessionType] ?? 'bg-slate-100 text-slate-700 dark:bg-slate-700 dark:text-slate-100'
                                            )}>
                                                {SESSION_TYPE_LABEL[group.sessionType] ?? group.sessionType ?? '-'}
                                            </span>

                                            {/* 세션 ID */}
                                            <span className="shrink-0 text-xs font-mono text-slate-700 dark:text-slate-300">
                                                #{group.sessionId ?? '-'}
                                            </span>

                                            {/* 전략명 목록 */}
                                            <span className="w-full min-w-0 text-sm font-semibold text-slate-700 dark:text-slate-200 sm:w-auto sm:flex-1">
                                                {strategies.join(' · ') || '-'}
                                            </span>

                                            {/* 코인 */}
                                            {coinPairs.length > 0 && (
                                                <span className="shrink-0 text-xs text-slate-700 dark:text-slate-300">
                                                    {coinPairs.join(', ')}
                                                </span>
                                            )}

                                            {/* 신호 카운트 뱃지 */}
                                            <span className="flex min-w-0 flex-wrap items-center gap-1.5">
                                                {Object.entries(signalCounts).map(([sig, cnt]) => (
                                                    <span key={sig} className={cn('px-2 py-0.5 rounded-full text-xs font-bold', SIGNAL_STYLE[sig] ?? 'bg-slate-100 text-slate-700 dark:bg-slate-700 dark:text-slate-100')}>
                                                        {sig} {cnt}
                                                    </span>
                                                ))}
                                            </span>

                                            {/* 최근 시간 */}
                                            <span className="shrink-0 text-xs text-slate-700 dark:text-slate-300 ml-1">
                                                {latest?.createdAt ? format(new Date(latest.createdAt), 'MM/dd HH:mm') : ''}
                                            </span>

                                            {/* 총 건수 */}
                                            <span className="shrink-0 text-xs text-slate-700 dark:text-slate-300 ml-2 tabular-nums">
                                                {group.logs.length}건
                                            </span>
                                        </button>

                                        {/* 펼쳐진 로그 목록 */}
                                        {isOpen && (
                                            <div className="border-t border-slate-100 dark:border-slate-800 bg-slate-50/50 dark:bg-slate-800/30 xl:overflow-x-auto">
                                                <table role="table" aria-label="세션 전략 로그" className="block w-full text-left text-xs text-slate-700 dark:text-slate-300 xl:table">
                                                    <thead className="sr-only xl:not-sr-only text-slate-700 dark:text-slate-300 border-b border-slate-100 dark:border-slate-700 uppercase tracking-wide">
                                                        <tr>
                                                            <th className="px-4 py-2">시간</th>
                                                            <th className="px-4 py-2">전략</th>
                                                            <th className="px-4 py-2">신호</th>
                                                            <th className="px-4 py-2">실행</th>
                                                            <th className="px-4 py-2 text-right">신호가</th>
                                                            <th className="px-4 py-2 text-right">4h 성과</th>
                                                            <th className="px-4 py-2 text-right">24h 성과</th>
                                                            <th className="px-4 py-2">판단 이유 / 차단 사유</th>
                                                        </tr>
                                                    </thead>
                                                    <tbody role="rowgroup" className="block xl:table-row-group divide-y divide-slate-100 dark:divide-slate-700/50">
                                                        {group.logs.map((log: StrategyLogEntry) => {
                                                            const isBuySell = log.signal === 'BUY' || log.signal === 'SELL';
                                                            const ret4h: number | null = log.return4hPct ?? null;
                                                            const ret24h: number | null = log.return24hPct ?? null;
                                                            const retClass = (v: number | null) =>
                                                                v == null || v === 0 ? 'text-slate-600 dark:text-slate-300' : v > 0 ? 'text-emerald-700 dark:text-emerald-300' : 'text-rose-700 dark:text-rose-300';
                                                            return (
                                                            <tr key={log.id} role="row" className="grid grid-cols-2 gap-x-3 gap-y-2 p-3 hover:bg-slate-100/50 dark:hover:bg-slate-700/30 xl:table-row xl:p-0">
                                                                <td role="cell" className="min-w-0 xl:px-4 xl:py-2.5 xl:whitespace-nowrap text-slate-600 dark:text-slate-300 text-xs">
                                                                    <span className="block font-semibold xl:hidden" aria-hidden>시간</span>
                                                                    {log.createdAt ? new Date(log.createdAt).toLocaleString('ko-KR') : '-'}
                                                                </td>
                                                                <td role="cell" className="min-w-0 xl:px-4 xl:py-2.5 font-medium text-slate-700 dark:text-slate-300 text-xs">
                                                                    <span className="block font-semibold xl:hidden" aria-hidden>전략</span>
                                                                    {log.strategyName ?? '-'}
                                                                </td>
                                                                <td role="cell" className="min-w-0 xl:px-4 xl:py-2.5">
                                                                    <span className="block font-semibold xl:hidden" aria-hidden>신호</span>
                                                                    <span className={cn('px-2 py-0.5 rounded-full font-bold text-xs', SIGNAL_STYLE[log.signal ?? ''] ?? 'bg-slate-100 text-slate-700 dark:bg-slate-700 dark:text-slate-100')}>
                                                                        {log.signal || '-'}
                                                                    </span>
                                                                </td>
                                                                <td role="cell" className="min-w-0 xl:px-4 xl:py-2.5 text-xs">
                                                                    <span className="block font-semibold xl:hidden" aria-hidden>실행</span>
                                                                    {!isBuySell ? (
                                                                        <span className="text-slate-600 dark:text-slate-300">-</span>
                                                                    ) : log.wasExecuted ? (
                                                                        <span className="text-emerald-700 font-medium dark:text-emerald-300">실행</span>
                                                                    ) : (
                                                                        <span className="text-rose-700 dark:text-rose-300" title={log.blockedReason ?? ''}>
                                                                            차단{log.blockedReason ? ' ⓘ' : ''}
                                                                        </span>
                                                                    )}
                                                                </td>
                                                                <td role="cell" className="min-w-0 xl:px-4 xl:py-2.5 xl:text-right text-xs text-slate-600 dark:text-slate-300 xl:whitespace-nowrap">
                                                                    <span className="block font-semibold xl:hidden" aria-hidden>신호가</span>
                                                                    {log.signalPrice != null
                                                                        ? Number(log.signalPrice).toLocaleString('ko-KR', { maximumFractionDigits: 0 })
                                                                        : '-'}
                                                                </td>
                                                                <td role="cell" className={cn('min-w-0 xl:px-4 xl:py-2.5 xl:text-right text-xs font-medium xl:whitespace-nowrap', retClass(ret4h))}>
                                                                    <span className="block font-semibold xl:hidden" aria-hidden>4h 성과</span>
                                                                    {ret4h != null ? `${ret4h > 0 ? '+' : ''}${ret4h.toFixed(2)}%` : '-'}
                                                                </td>
                                                                <td role="cell" className={cn('min-w-0 xl:px-4 xl:py-2.5 xl:text-right text-xs font-medium xl:whitespace-nowrap', retClass(ret24h))}>
                                                                    <span className="block font-semibold xl:hidden" aria-hidden>24h 성과</span>
                                                                    {ret24h != null ? `${ret24h > 0 ? '+' : ''}${ret24h.toFixed(2)}%` : '-'}
                                                                </td>
                                                                <td role="cell" className="min-w-0 xl:px-4 xl:py-2.5 text-slate-700 dark:text-slate-300 col-span-2 whitespace-pre-wrap font-mono text-xs xl:max-w-xs"
                                                                    title={log.blockedReason || log.reason || undefined}>
                                                                    <span className="block font-semibold xl:hidden" aria-hidden>판단 이유 / 차단 사유</span>
                                                                    {log.blockedReason
                                                                        ? <span className="text-rose-700 dark:text-rose-300">{log.blockedReason}</span>
                                                                        : log.reason ?? '-'}
                                                                </td>
                                                            </tr>
                                                            );
                                                        })}
                                                    </tbody>
                                                </table>
                                            </div>
                                        )}
                                    </div>
                                );
                            })}
                        </div>

                    </>
                )}
                {/* 페이지네이션 */}
                {state !== 'error' && logs && (totalPages > 1 || page > 0) && (
                    <nav aria-label="전략 로그 페이지" className="flex flex-wrap items-center justify-between gap-2 px-3 py-3 border-t border-slate-100 dark:border-slate-800 bg-slate-50/50 dark:bg-slate-800/50">
                        <span className="text-xs text-slate-700 dark:text-slate-300">
                            페이지 {page + 1} / {Math.max(1, totalPages)} (조회 범위 {logs?.totalElements ?? 0}건)
                        </span>
                        <div className="flex gap-2">
                            <button
                                onClick={() => { if (page > 0) { setPage(page - 1); setOpenGroups(new Set()); } }}
                                aria-label="이전 페이지"
                                aria-disabled={page === 0}
                                className="p-1.5 rounded-lg border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 hover:bg-white dark:hover:bg-slate-700 aria-disabled:opacity-40"
                            >
                                <ChevronLeft className="w-4 h-4" />
                            </button>
                            <button
                                onClick={() => { if (page < totalPages - 1) { setPage(page + 1); setOpenGroups(new Set()); } }}
                                aria-label="다음 페이지"
                                aria-disabled={page >= totalPages - 1}
                                className="p-1.5 rounded-lg border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 hover:bg-white dark:hover:bg-slate-700 aria-disabled:opacity-40"
                            >
                                <ChevronRight className="w-4 h-4" />
                            </button>
                        </div>
                    </nav>
                )}
            </div>
        </div>
    );
}
