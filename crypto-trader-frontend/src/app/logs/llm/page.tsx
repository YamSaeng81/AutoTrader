'use client';

import { PageHeader } from '@/components/ui/MinimalLayout';
import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { AccessibleDialog } from '@/components/AccessibleDialog';
import { InlineQueryError } from '@/components/InlineQueryError';
import { requireObservationData } from '@/lib/observationState';
import { adminLlmApi } from '@/lib/api';
import { Loader2, ChevronLeft, ChevronRight, Bot, BarChart2, Clock, Coins } from 'lucide-react';
import { cn } from '@/lib/utils';
import { format } from 'date-fns';
import type {
    LlmCallLogDetail, LlmCallLogItem, LlmCallLogPage,
    LlmTokenBreakdownRow, LlmUsageStats,
} from '@/lib/types';

const TASK_OPTIONS = ['전체', 'LOG_SUMMARY', 'SIGNAL_ANALYSIS', 'NEWS_SUMMARY', 'REPORT_NARRATION'];
const PROVIDER_OPTIONS = ['전체', 'CLAUDE', 'OPENAI', 'OLLAMA', 'MOCK'];

const TASK_STYLE: Record<string, string> = {
    LOG_SUMMARY:      'bg-blue-50 text-blue-800 border border-blue-600 dark:bg-blue-950 dark:text-blue-200 dark:border-blue-400',
    SIGNAL_ANALYSIS:  'bg-purple-50 text-purple-800 border border-purple-600 dark:bg-purple-950 dark:text-purple-200 dark:border-purple-400',
    NEWS_SUMMARY:     'bg-amber-50 text-amber-800 border border-amber-600 dark:bg-amber-950 dark:text-amber-200 dark:border-amber-400',
    REPORT_NARRATION: 'bg-emerald-50 text-emerald-800 border border-emerald-600 dark:bg-emerald-950 dark:text-emerald-200 dark:border-emerald-400',
};

const PROVIDER_STYLE: Record<string, string> = {
    CLAUDE: 'bg-orange-50 text-orange-800 border border-orange-600 dark:bg-orange-950 dark:text-orange-200 dark:border-orange-400',
    OPENAI: 'bg-green-50 text-green-800 border border-green-600 dark:bg-green-950 dark:text-green-200 dark:border-green-400',
    OLLAMA: 'bg-slate-50 text-slate-800 border border-slate-600 dark:bg-slate-950 dark:text-slate-200 dark:border-slate-400',
    MOCK:   'bg-gray-50 text-gray-800 border border-gray-600 dark:bg-gray-950 dark:text-gray-200 dark:border-gray-400',
};

function StatCard({ label, value, sub }: { label: string; value: string | number; sub?: string }) {
    return (
        <div className="rounded-2xl bg-white dark:bg-[#181a21] border border-[#e5e8eb]/80 dark:border-[#282c38] shadow-[0_2px_12px_rgba(15,23,42,0.03)] p-4">
            <div className="text-xs text-slate-600 dark:text-slate-300 mb-1">{label}</div>
            <div className="text-xl font-bold text-[#191f28] dark:text-[#f3f5f8]">{value}</div>
            {sub && <div className="text-xs text-slate-600 dark:text-slate-300 mt-0.5">{sub}</div>}
        </div>
    );
}

function TokenBreakdown({ rows, keyLabel }: { rows: LlmTokenBreakdownRow[] | undefined; keyLabel: 'task' | 'provider' }) {
    if (!rows?.length) return <span className="text-slate-600 dark:text-slate-300 text-xs">데이터 없음</span>;
    return (
        <div className="space-y-1">
            {rows.map((r, i: number) => (
                <div key={i} className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
                    <span className="basis-full font-mono break-all sm:basis-auto text-slate-600 dark:text-slate-300">{r[keyLabel]}</span>
                    <span className="text-slate-600 dark:text-slate-300">입력 {(r.promptTokens ?? 0).toLocaleString()}</span>
                    <span className="text-slate-600 dark:text-slate-300">출력 {(r.completionTokens ?? 0).toLocaleString()}</span>
                    <span className="font-medium text-slate-700 dark:text-slate-200">
                        합계 {((r.promptTokens ?? 0) + (r.completionTokens ?? 0)).toLocaleString()}
                    </span>
                </div>
            ))}
        </div>
    );
}

function DetailModal({ log, onClose }: { log: LlmCallLogItem; onClose: () => void }) {
    const query = useQuery({
        queryKey: ['llm-log-detail', log.id],
        queryFn: async () => requireObservationData(await adminLlmApi.getLogDetail(log.id)) as unknown as LlmCallLogDetail,
    });
    const detail = query.data;

    return (
        <AccessibleDialog title={`LLM 호출 상세 #${log.id}`} onClose={onClose} wide>
            {query.isError ? (
                <InlineQueryError message="호출 상세를 불러오지 못했습니다." retry={() => query.refetch()} fetching={query.isFetching} />
            ) : query.isPending ? (
                <div className="flex justify-center py-10"><Loader2 className="w-6 h-6 animate-spin text-slate-600 dark:text-slate-300" /></div>
            ) : (
                <div className="space-y-4 text-sm">
                    {/* 메타 정보 */}
                    <div className="grid grid-cols-1 min-[400px]:grid-cols-2 md:grid-cols-4 gap-3 [overflow-wrap:anywhere]">
                        <div className="bg-slate-50 dark:bg-slate-800 rounded-lg p-3">
                            <div className="text-xs text-slate-600 dark:text-slate-300 mb-0.5">Task</div>
                            <div className="font-medium text-slate-700 dark:text-slate-200">{detail?.taskName}</div>
                        </div>
                        <div className="bg-slate-50 dark:bg-slate-800 rounded-lg p-3">
                            <div className="text-xs text-slate-600 dark:text-slate-300 mb-0.5">Provider / Model</div>
                            <div className="font-medium text-slate-700 dark:text-slate-200">{detail?.providerName} / {detail?.modelUsed ?? '-'}</div>
                        </div>
                        <div className="bg-slate-50 dark:bg-slate-800 rounded-lg p-3">
                            <div className="text-xs text-slate-600 dark:text-slate-300 mb-0.5">토큰 (입력+출력)</div>
                            <div className="font-medium text-slate-700 dark:text-slate-200">
                                {(detail?.promptTokens ?? 0).toLocaleString()} + {(detail?.completionTokens ?? 0).toLocaleString()}
                            </div>
                        </div>
                        <div className="bg-slate-50 dark:bg-slate-800 rounded-lg p-3">
                            <div className="text-xs text-slate-600 dark:text-slate-300 mb-0.5">소요 시간</div>
                            <div className="font-medium text-slate-700 dark:text-slate-200">{detail?.durationMs?.toLocaleString() ?? '-'} ms</div>
                        </div>
                    </div>

                    {/* 시스템 프롬프트 */}
                    {detail?.systemPrompt && (
                        <div>
                            <div className="text-xs font-semibold text-slate-600 dark:text-slate-300 uppercase tracking-wide mb-1">System Prompt</div>
                            <pre className="bg-blue-50 dark:bg-blue-950/30 text-blue-800 dark:text-blue-300 rounded-lg p-3 text-xs whitespace-pre-wrap break-all max-h-40 overflow-y-auto font-mono">
                                {detail.systemPrompt}
                            </pre>
                        </div>
                    )}

                    {/* 유저 프롬프트 */}
                    <div>
                        <div className="text-xs font-semibold text-slate-600 dark:text-slate-300 uppercase tracking-wide mb-1">User Prompt</div>
                        <pre className="bg-slate-50 dark:bg-slate-800 text-slate-700 dark:text-slate-300 rounded-lg p-3 text-xs whitespace-pre-wrap break-all max-h-60 overflow-y-auto font-mono">
                            {detail?.userPrompt ?? '-'}
                        </pre>
                    </div>

                    {/* 응답 */}
                    <div>
                        <div className="text-xs font-semibold text-slate-600 dark:text-slate-300 uppercase tracking-wide mb-1">
                            Response {!detail?.success && <span className="text-rose-800 dark:text-rose-200 ml-1">(실패)</span>}
                        </div>
                        {detail?.success ? (
                            <pre className="bg-emerald-50 dark:bg-emerald-950/30 text-emerald-800 dark:text-emerald-300 rounded-lg p-3 text-xs whitespace-pre-wrap break-all max-h-60 overflow-y-auto font-mono">
                                {detail?.responseContent ?? '-'}
                            </pre>
                        ) : (
                            <pre className="bg-rose-50 dark:bg-rose-950/30 text-rose-700 dark:text-rose-200 rounded-lg p-3 text-xs whitespace-pre-wrap break-all max-h-60 overflow-y-auto font-mono">
                                {detail?.errorMessage ?? '-'}
                            </pre>
                        )}
                    </div>
                </div>
            )}
            <div className="mt-4 flex justify-end">
                <button type="button" onClick={onClose} className="rounded-lg border border-slate-500 px-4 py-2 hover:bg-slate-100 dark:hover:bg-slate-800">닫기</button>
            </div>
        </AccessibleDialog>
    );
}

export default function LlmLogPage() {
    const [page, setPage] = useState(0);
    const [taskFilter, setTaskFilter] = useState('전체');
    const [providerFilter, setProviderFilter] = useState('전체');
    const [selectedLog, setSelectedLog] = useState<LlmCallLogItem | null>(null);

    const taskParam = taskFilter === '전체' ? undefined : taskFilter;
    const providerParam = providerFilter === '전체' ? undefined : providerFilter;

    const logsQuery = useQuery({
        queryKey: ['llm-logs', page, taskFilter, providerFilter],
        queryFn: async () => requireObservationData(await adminLlmApi.getLogs({ page, size: 20, task: taskParam, provider: providerParam })) as unknown as LlmCallLogPage,
    });

    const statsQuery = useQuery({
        queryKey: ['llm-log-stats'],
        queryFn: async () => requireObservationData(await adminLlmApi.getTokenStats()) as unknown as LlmUsageStats,
        refetchInterval: 60000,
    });

    const logsData = logsQuery.data;
    const items: LlmCallLogItem[] = logsData?.items ?? [];
    const totalPages: number = logsData?.totalPages ?? 0;
    const stats = statsQuery.data;

    const handleFilterChange = (type: 'task' | 'provider', value: string) => {
        if (type === 'task') setTaskFilter(value);
        else setProviderFilter(value);
        setPage(0);
    };

    // 배경·최소높이·여백은 body와 MainContent가 담당한다
    return (
        <>
            <div className="max-w-6xl mx-auto space-y-6">

                {/* 헤더 */}
                <PageHeader title="LLM 호출 로그" badge={<Bot aria-hidden="true" className="w-5 h-5 text-[#8b95a1]" />} />

                {/* 통계 카드 */}
                {statsQuery.isError ? (
                    <InlineQueryError message="토큰 통계를 불러오지 못했습니다." retry={() => statsQuery.refetch()} fetching={statsQuery.isFetching} />
                ) : statsQuery.isPending ? (
                    <p role="status" className="text-sm text-slate-600 dark:text-slate-300">토큰 통계를 불러오는 중…</p>
                ) : stats && (
                    <div className="space-y-4">
                        <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
                            <StatCard label="오늘 호출" value={stats.todayCallCount?.toLocaleString() ?? 0} />
                            <StatCard label="오늘 토큰" value={(stats.todayTotalTokens ?? 0).toLocaleString()} />
                            <StatCard label="7일 호출" value={stats.weekCallCount?.toLocaleString() ?? 0} />
                            <StatCard label="7일 토큰" value={(stats.weekTotalTokens ?? 0).toLocaleString()} />
                            <StatCard label="전체 호출" value={(stats.totalCallCount ?? 0).toLocaleString()} />
                        </div>
                        <div className="grid sm:grid-cols-2 gap-4">
                            <div className="rounded-2xl bg-white dark:bg-[#181a21] border border-[#e5e8eb]/80 dark:border-[#282c38] shadow-[0_2px_12px_rgba(15,23,42,0.03)] p-4">
                                <div className="flex items-center gap-2 mb-3">
                                    <BarChart2 className="w-4 h-4 text-slate-600 dark:text-slate-300" />
                                    <span className="text-xs font-semibold text-slate-600 dark:text-slate-300 uppercase tracking-wide">Task별 토큰</span>
                                </div>
                                <TokenBreakdown rows={stats.byTask} keyLabel="task" />
                            </div>
                            <div className="rounded-2xl bg-white dark:bg-[#181a21] border border-[#e5e8eb]/80 dark:border-[#282c38] shadow-[0_2px_12px_rgba(15,23,42,0.03)] p-4">
                                <div className="flex items-center gap-2 mb-3">
                                    <Coins className="w-4 h-4 text-slate-600 dark:text-slate-300" />
                                    <span className="text-xs font-semibold text-slate-600 dark:text-slate-300 uppercase tracking-wide">Provider별 토큰</span>
                                </div>
                                <TokenBreakdown rows={stats.byProvider} keyLabel="provider" />
                            </div>
                        </div>
                    </div>
                )}

                {/* 필터 */}
                <div className="flex flex-wrap gap-3">
                    <div className="flex flex-wrap items-center gap-1 rounded-2xl bg-white dark:bg-[#181a21] border border-[#e5e8eb]/80 dark:border-[#282c38] shadow-[0_2px_12px_rgba(15,23,42,0.03)] p-1">
                        {TASK_OPTIONS.map(t => (
                            <button
                                key={t}
                                onClick={() => handleFilterChange('task', t)}
                                aria-pressed={taskFilter === t}
                                className={cn(
                                    'px-3 py-1.5 rounded-lg text-xs font-medium transition-colors',
                                    taskFilter === t
                                        ? 'bg-slate-800 text-white dark:bg-slate-200 dark:text-slate-900'
                                        : 'text-slate-600 dark:text-slate-300 hover:text-slate-700 dark:hover:text-slate-100'
                                )}
                            >{t}</button>
                        ))}
                    </div>
                    <div className="flex flex-wrap items-center gap-1 rounded-2xl bg-white dark:bg-[#181a21] border border-[#e5e8eb]/80 dark:border-[#282c38] shadow-[0_2px_12px_rgba(15,23,42,0.03)] p-1">
                        {PROVIDER_OPTIONS.map(p => (
                            <button
                                key={p}
                                onClick={() => handleFilterChange('provider', p)}
                                aria-pressed={providerFilter === p}
                                className={cn(
                                    'px-3 py-1.5 rounded-lg text-xs font-medium transition-colors',
                                    providerFilter === p
                                        ? 'bg-slate-800 text-white dark:bg-slate-200 dark:text-slate-900'
                                        : 'text-slate-600 dark:text-slate-300 hover:text-slate-700 dark:hover:text-slate-100'
                                )}
                            >{p}</button>
                        ))}
                    </div>
                </div>

                {/* 로그 테이블 */}
                <div className="rounded-2xl bg-white dark:bg-[#181a21] border border-[#e5e8eb]/80 dark:border-[#282c38] shadow-[0_2px_12px_rgba(15,23,42,0.03)] overflow-hidden">
                    {logsQuery.isError ? (
                        <InlineQueryError message="호출 로그를 불러오지 못했습니다." retry={() => logsQuery.refetch()} fetching={logsQuery.isFetching} />
                    ) : logsQuery.isPending ? (
                        <div className="flex justify-center items-center py-20">
                            <Loader2 className="w-6 h-6 animate-spin text-slate-600 dark:text-slate-300" />
                        </div>
                    ) : items.length === 0 ? (
                        <div className="text-center py-16 text-slate-600 dark:text-slate-300 text-sm">호출 로그가 없습니다</div>
                    ) : (
                        <div className="overflow-x-auto focus-visible:outline focus-visible:outline-2 focus-visible:-outline-offset-2" tabIndex={0} role="region" aria-label="LLM 호출 로그 표">
                            <table className="w-full text-sm">
                                <thead className="border-b border-slate-500">
                                    <tr className="text-xs text-slate-600 dark:text-slate-300 uppercase tracking-wide">
                                        <th className="px-4 py-3 text-left w-14">ID</th>
                                        <th className="px-4 py-3 text-left">Task</th>
                                        <th className="px-4 py-3 text-left">Provider</th>
                                        <th className="px-4 py-3 text-left">Model</th>
                                        <th className="px-4 py-3 text-right">입력 토큰</th>
                                        <th className="px-4 py-3 text-right">출력 토큰</th>
                                        <th className="px-4 py-3 text-right">합계</th>
                                        <th className="px-4 py-3 text-right">소요(ms)</th>
                                        <th className="px-4 py-3 text-center">상태</th>
                                        <th className="px-4 py-3 text-left">호출 시각</th>
                                        <th className="px-4 py-3 text-left">응답 미리보기</th>
                                    </tr>
                                </thead>
                                <tbody className="divide-y divide-slate-300 dark:divide-slate-600">
                                    {items.map((item: LlmCallLogItem) => (
                                        <tr
                                            key={item.id}
                                            onClick={event => {
                                                event.currentTarget.querySelector('button')?.focus();
                                                setSelectedLog(item);
                                            }}
                                            className="cursor-pointer hover:bg-slate-50 dark:hover:bg-slate-700/30 transition-colors"
                                        >
                                            <td className="px-4 py-3 text-slate-600 dark:text-slate-300 font-mono text-xs">
                                                <button type="button" aria-label={`LLM 호출 #${item.id} 상세`} className="rounded underline underline-offset-2">
                                                    {item.id}
                                                </button>
                                            </td>
                                            <td className="px-4 py-3">
                                                <span className={cn('whitespace-nowrap px-2 py-0.5 rounded-md text-xs font-medium', TASK_STYLE[item.taskName ?? ''] ?? 'bg-slate-100 text-slate-800 dark:bg-slate-900 dark:text-slate-200')}>
                                                    {item.taskName}
                                                </span>
                                            </td>
                                            <td className="px-4 py-3">
                                                <span className={cn('whitespace-nowrap px-2 py-0.5 rounded-md text-xs font-medium', PROVIDER_STYLE[item.providerName ?? ''] ?? 'bg-slate-100 text-slate-800 dark:bg-slate-900 dark:text-slate-200')}>
                                                    {item.providerName}
                                                </span>
                                            </td>
                                            <td className="px-4 py-3 text-xs text-slate-600 dark:text-slate-300 font-mono max-w-28 truncate">{item.modelUsed ?? '-'}</td>
                                            <td className="px-4 py-3 text-right text-xs text-slate-600 dark:text-slate-300 font-mono">{(item.promptTokens ?? 0).toLocaleString()}</td>
                                            <td className="px-4 py-3 text-right text-xs text-slate-600 dark:text-slate-300 font-mono">{(item.completionTokens ?? 0).toLocaleString()}</td>
                                            <td className="px-4 py-3 text-right text-xs font-semibold text-slate-700 dark:text-slate-200 font-mono">{(item.totalTokens ?? 0).toLocaleString()}</td>
                                            <td className="px-4 py-3 text-right text-xs text-slate-600 dark:text-slate-300 font-mono">
                                                <span className="flex items-center justify-end gap-1">
                                                    <Clock className="w-3 h-3" />
                                                    {item.durationMs?.toLocaleString() ?? '-'}
                                                </span>
                                            </td>
                                            <td className="px-4 py-3 text-center">
                                                <span className={cn('px-2 py-0.5 rounded-full text-xs font-medium',
                                                    item.success
                                                        ? 'bg-emerald-50 text-emerald-800 border border-emerald-600 dark:bg-emerald-950 dark:text-emerald-200 dark:border-emerald-400'
                                                        : 'bg-rose-50 text-rose-800 border border-rose-600 dark:bg-rose-950 dark:text-rose-200 dark:border-rose-400'
                                                )}>
                                                    {item.success ? '성공' : '실패'}
                                                </span>
                                            </td>
                                            <td className="px-4 py-3 text-xs text-slate-600 dark:text-slate-300 whitespace-nowrap">
                                                {item.calledAt ? format(new Date(item.calledAt), 'MM-dd HH:mm:ss') : '-'}
                                            </td>
                                            <td className="px-4 py-3 text-xs text-slate-600 dark:text-slate-300 max-w-xs truncate">
                                                {item.responsePreview ?? item.errorMessage ?? '-'}
                                            </td>
                                        </tr>
                                    ))}
                                </tbody>
                            </table>
                        </div>
                    )}
                </div>

                {/* 페이지네이션 */}
                {!logsQuery.isError && totalPages > 1 && (
                    <div className="flex items-center justify-center gap-3">
                        <button
                            disabled={page === 0}
                            aria-label="이전 페이지"
                            onClick={() => setPage(p => p - 1)}
                            className="p-2 rounded-lg hover:bg-slate-200 dark:hover:bg-slate-700 disabled:opacity-30 transition-colors"
                        >
                            <ChevronLeft className="w-4 h-4" />
                        </button>
                        <span className="text-sm text-slate-600 dark:text-slate-300">
                            {page + 1} / {totalPages}
                        </span>
                        <button
                            disabled={page >= totalPages - 1}
                            aria-label="다음 페이지"
                            onClick={() => setPage(p => p + 1)}
                            className="p-2 rounded-lg hover:bg-slate-200 dark:hover:bg-slate-700 disabled:opacity-30 transition-colors"
                        >
                            <ChevronRight className="w-4 h-4" />
                        </button>
                    </div>
                )}
            </div>

            {/* 상세 모달 */}
            {selectedLog && <DetailModal log={selectedLog} onClose={() => setSelectedLog(null)} />}
        </>
    );
}
