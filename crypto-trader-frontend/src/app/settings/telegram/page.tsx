'use client';

import { useState, useEffect, useCallback, useRef } from 'react';
import { apiErrorMessage, requireApiSuccess } from '@/lib/apiFeedback';
import { settingsApi } from '@/lib/api';
import {
    filterTelegramNotificationLogs,
    getTelegramNotificationTypeInfo,
    maskProtectedTelegramLog,
    TELEGRAM_NOTIFICATION_FILTERS,
    type TelegramNotificationFilter,
} from '@/lib/telegramNotificationTypes';
import { TelegramNotificationLog } from '@/lib/types';
import { MessageSquare, CheckCircle, XCircle, ChevronLeft, ChevronRight, Send, RefreshCw } from 'lucide-react';

const PAGE_SIZE = 50;

export default function TelegramHistoryPage() {
    const [logs, setLogs] = useState<TelegramNotificationLog[]>([]);
    const [totalCount, setTotalCount] = useState(0);
    const [totalPages, setTotalPages] = useState(0);
    const [page, setPage] = useState(0);
    const [loading, setLoading] = useState(true);
    const [testSending, setTestSending] = useState(false);
    const [logsError, setLogsError] = useState('');
    const [testResult, setTestResult] = useState<'success' | null>(null);
    const [testError, setTestError] = useState('');
    const [refreshVersion, setRefreshVersion] = useState(0);
    const refreshTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
    const mounted = useRef(false);
    const requestId = useRef(0);
    const [expandedId, setExpandedId] = useState<number | null>(null);
    const [typeFilter, setTypeFilter] = useState<TelegramNotificationFilter>('ALL');

    const fetchLogs = useCallback(async (p: number) => {
        const id = ++requestId.current;
        setLoading(true);
        setLogsError('');
        try {
            const res = requireApiSuccess(await settingsApi.telegramLogs(p, PAGE_SIZE), '전송 이력을 불러오지 못했습니다.');
            if (!res.data || !Array.isArray(res.data.items)) throw new Error('전송 이력 응답을 확인할 수 없습니다.');
            if (id !== requestId.current) return;
            setLogs(res.data.items.map(maskProtectedTelegramLog));
            setTotalCount(res.data.totalCount);
            setTotalPages(res.data.totalPages);
        } catch (error) {
            if (id === requestId.current) setLogsError(apiErrorMessage(error, '전송 이력을 불러오지 못했습니다.'));
        } finally {
            if (id === requestId.current) setLoading(false);
        }
    }, []);

    useEffect(() => {
        mounted.current = true;
        return () => {
            mounted.current = false;
            requestId.current++;
            if (refreshTimer.current !== null) clearTimeout(refreshTimer.current);
        };
    }, []);

    useEffect(() => { void fetchLogs(page); }, [page, fetchLogs, refreshVersion]);

    const handleTest = async () => {
        if (testSending) return;
        if (refreshTimer.current !== null) clearTimeout(refreshTimer.current);
        setTestSending(true);
        setTestResult(null);
        setTestError('');
        try {
            const res = await settingsApi.telegramTest();
            if (!mounted.current) return;
            requireApiSuccess(res, '텔레그램 테스트 전송에 실패했습니다.');
            if (!res.data?.success) throw new Error(res.error?.message || '서버가 텔레그램 테스트 전송 실패를 반환했습니다.');
            setTestResult('success');
        } catch (error) {
            if (mounted.current) setTestError(apiErrorMessage(error, '텔레그램 테스트 전송에 실패했습니다.'));
        } finally {
            if (mounted.current) {
                setTestSending(false);
                refreshTimer.current = setTimeout(() => {
                    setPage(0);
                    setRefreshVersion(version => version + 1);
                }, 1000);
            }
        }
    };

    const filteredLogs = filterTelegramNotificationLogs(logs, typeFilter);

    return (
        <div className="space-y-6">
            {/* 헤더 */}
            <div className="flex items-center justify-between flex-wrap gap-3">
                <div className="flex items-center gap-3">
                    <MessageSquare className="w-6 h-6 text-indigo-700 dark:text-indigo-300" />
                    <div>
                        <h1 className="text-2xl font-bold text-slate-900 dark:text-slate-100">텔레그램 전송 이력</h1>
                        {!loading && !logsError && <p className="text-sm text-slate-700 dark:text-slate-200 mt-0.5">총 {totalCount.toLocaleString()}건</p>}
                    </div>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                    <button
                        onClick={() => fetchLogs(page)}
                        disabled={loading}
                        className="flex items-center gap-2 px-3 py-2 rounded-lg bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 text-slate-800 dark:text-slate-200 text-sm transition-colors"
                    >
                        <RefreshCw className={loading ? "w-4 h-4 animate-spin" : "w-4 h-4"} />
                        새로고침
                    </button>
                    <button
                        onClick={handleTest}
                        disabled={testSending}
                        className="flex items-center gap-2 px-4 py-2 rounded-lg bg-indigo-700 hover:bg-indigo-800 disabled:cursor-not-allowed text-white text-sm font-medium transition-colors"
                    >
                        <Send className="w-4 h-4" />
                        {testSending ? '전송 중...' : '테스트 전송'}
                    </button>
                    {testResult && <span role="status" className="text-sm font-medium text-green-800 dark:text-green-200">전송 성공</span>}
                </div>
            </div>
            {testError && <p role="alert" className="text-sm font-medium text-red-800 dark:text-red-200">{testError}</p>}

            {/* 타입 필터 */}
            <div className="flex items-center gap-2 flex-wrap">
                {TELEGRAM_NOTIFICATION_FILTERS.map(t => (
                    <button
                        key={t}
                        onClick={() => setTypeFilter(t)}
                        className={`px-3 py-1.5 rounded-full text-xs font-medium transition-colors border ${
                            typeFilter === t
                                ? 'bg-indigo-700 text-white border-indigo-500'
                                : 'bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-200 border-slate-300 dark:border-slate-700 hover:border-slate-500'
                        }`}
                    >
                        {t === 'ALL' ? '전체' : getTelegramNotificationTypeInfo(t).label}
                    </button>
                ))}
            </div>

            {/* 테이블 */}
            <div className="bg-white dark:bg-slate-900 rounded-xl border border-slate-300 dark:border-slate-700 overflow-hidden">
                {loading ? (
                    <div className="flex items-center justify-center h-48 text-slate-700 dark:text-slate-200">
                        <RefreshCw className="w-5 h-5 animate-spin mr-2" />
                        불러오는 중...
                    </div>
                ) : logsError ? (
                    <div className="space-y-2 p-6">
                        <p role="alert" className="text-red-800 dark:text-red-200">{logsError}</p>
                        <button type="button" onClick={() => void fetchLogs(page)} className="font-semibold text-indigo-700 underline dark:text-indigo-300">재시도</button>
                    </div>
                ) : filteredLogs.length === 0 ? (
                    <div className="flex flex-col items-center justify-center h-48 text-slate-700 dark:text-slate-300">
                        <MessageSquare className="w-10 h-10 mb-2 opacity-30" />
                        전송 이력이 없습니다
                    </div>
                ) : (
                    // 고정폭 컬럼 합이 모바일 폭을 넘으므로 표 자체를 가로 스크롤시킨다
                    <div className="overflow-x-auto">
                    <table className="w-full text-sm min-w-[720px]">
                        <thead>
                            <tr className="border-b border-slate-300 dark:border-slate-700 bg-slate-100 dark:bg-slate-800">
                                <th className="text-left px-4 py-3 text-slate-700 dark:text-slate-200 font-medium w-40">전송 시각</th>
                                <th className="text-left px-4 py-3 text-slate-700 dark:text-slate-200 font-medium w-28">유형</th>
                                <th className="text-left px-4 py-3 text-slate-700 dark:text-slate-200 font-medium w-32">세션</th>
                                <th className="text-left px-4 py-3 text-slate-700 dark:text-slate-200 font-medium">내용</th>
                                <th className="text-center px-4 py-3 text-slate-700 dark:text-slate-200 font-medium w-16">결과</th>
                            </tr>
                        </thead>
                        <tbody>
                            {filteredLogs.map(log => {
                                const typeInfo = getTelegramNotificationTypeInfo(log.type);
                                const isExpanded = expandedId === log.id;
                                // 첫 줄만 미리보기
                                const preview = log.messageText.split('\n').find(l => l.trim())?.replace(/[*`\\]/g, '').trim() ?? '';

                                return (
                                    <tr
                                        key={log.id}
                                        className="border-b border-slate-200 dark:border-slate-700 hover:bg-slate-50 dark:hover:bg-slate-800 cursor-pointer transition-colors"
                                        onClick={() => setExpandedId(isExpanded ? null : log.id)}
                                    >
                                        <td className="px-4 py-3 text-slate-800 dark:text-slate-200 font-mono text-xs whitespace-nowrap">
                                            {log.sentAt}
                                        </td>
                                        <td className="px-4 py-3">
                                            <span className={`inline-block px-2 py-0.5 rounded-full text-xs font-medium ${typeInfo.color}`}>
                                                {typeInfo.label}
                                            </span>
                                        </td>
                                        <td className="px-4 py-3 text-slate-700 dark:text-slate-200 text-xs truncate max-w-[120px]">
                                            {log.sessionLabel || '—'}
                                        </td>
                                        <td className="px-4 py-3 text-slate-800 dark:text-slate-200">
                                            {isExpanded ? (
                                                <pre className="whitespace-pre-wrap text-xs font-mono bg-white dark:bg-slate-900 rounded p-2 mt-1 text-slate-800 dark:text-slate-200">
                                                    {log.messageText.replace(/\\/g, '')}
                                                </pre>
                                            ) : (
                                                <span className="text-slate-700 dark:text-slate-200 text-xs truncate block max-w-md">{preview}</span>
                                            )}
                                        </td>
                                        <td className="px-4 py-3 text-center">
                                            {log.success
                                                ? <CheckCircle className="w-4 h-4 text-green-800 dark:text-green-200 mx-auto" />
                                                : <XCircle    className="w-4 h-4 text-red-800 dark:text-red-200 mx-auto" />
                                            }
                                        </td>
                                    </tr>
                                );
                            })}
                        </tbody>
                    </table>
                    </div>
                )}
            </div>

            {/* 페이지네이션 */}
            {!logsError && totalPages > 1 && (
                <div className="flex items-center justify-center gap-2">
                    <button
                        onClick={() => setPage(p => Math.max(0, p - 1))}
                        disabled={loading || page === 0}
                        className="p-2 rounded-lg bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 disabled:cursor-not-allowed text-slate-800 dark:text-slate-200 transition-colors"
                    >
                        <ChevronLeft className="w-4 h-4" />
                    </button>
                    <span className="text-sm text-slate-700 dark:text-slate-200">
                        {page + 1} / {totalPages}
                    </span>
                    <button
                        onClick={() => setPage(p => Math.min(totalPages - 1, p + 1))}
                        disabled={loading || page >= totalPages - 1}
                        className="p-2 rounded-lg bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 disabled:cursor-not-allowed text-slate-800 dark:text-slate-200 transition-colors"
                    >
                        <ChevronRight className="w-4 h-4" />
                    </button>
                </div>
            )}
        </div>
    );
}
