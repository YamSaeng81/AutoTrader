'use client';

import { PageHeader } from '@/components/ui/MinimalLayout';
import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { AdminFeedback } from '@/components/AdminFeedback';
import { useAdminAction } from '@/hooks/useAdminAction';
import { apiErrorMessage, requireApiSuccess } from '@/lib/apiFeedback';
import { safeExternalUrl } from '@/lib/safeUrl';
import { readReportConfig, reportConfigUpdates } from '@/lib/reportConfigForm.mjs';
import { adminReportApi } from '@/lib/api';
import {
    BookOpen, Save, RefreshCw, ExternalLink, CheckCircle, XCircle,
    Clock, FileText, ChevronDown, ChevronUp, Play
} from 'lucide-react';

interface ReportLog {
    id: number;
    reportType: string;
    periodStart: string;
    periodEnd: string;
    status: string;
    notionPageId: string | null;
    notionPageUrl: string | null;
    llmSummary: string | null;
    llmAnalysis: string | null;
    errorMessage: string | null;
    createdAt: string;
}

export default function ReportsPage() {
    const [edits, setEdits] = useState<Record<string, string>>({});
    const [triggerHours, setTriggerHours] = useState(12);
    const [expandedLog, setExpandedLog] = useState<number | null>(null);
    const saveAction = useAdminAction();
    const triggerAction = useAdminAction();

    const configQuery = useQuery({
        queryKey: ['admin', 'reports', 'config'],
        queryFn: async () => readReportConfig(
            requireApiSuccess(await adminReportApi.getConfig(), 'Notion 설정을 불러오지 못했습니다.').data,
        ),
    });
    const logsQuery = useQuery({
        queryKey: ['admin', 'reports', 'history'],
        queryFn: async () => requireApiSuccess(await adminReportApi.getHistory(20), '보고서 이력을 불러오지 못했습니다.')
            .data as unknown as ReportLog[] | null,
    });

    const editConfig = {
        notion_token: '',
        database_id: '',
        report_enabled: 'false',
        report_schedule: '0 0 0,12 * * *',
        report_title_prefix: '📊 일일 리포트',
        ...configQuery.data?.values,
        ...edits,
    };
    const logs = logsQuery.data ?? [];
    const updates = reportConfigUpdates(configQuery.data, configQuery.isError, edits);
    const configDirty = Object.keys(updates).length > 0;

    const handleConfigChange = (key: string, value: string) => {
        setEdits(prev => ({ ...prev, [key]: value }));
    };

    const handleSaveConfig = () => {
        if (!configQuery.isSuccess || configQuery.isFetching || !configDirty) return;
        void saveAction.run(async () => {
            requireApiSuccess(await adminReportApi.updateConfig(updates), 'Notion 설정을 저장하지 못했습니다.');
            setEdits({});
            await configQuery.refetch();
            return 'Notion 설정을 저장했습니다.';
        }, 'Notion 설정을 저장하지 못했습니다.');
    };

    const handleTrigger = () => {
        void triggerAction.run(async () => {
            try {
                const res = requireApiSuccess(await adminReportApi.trigger(triggerHours), '보고서 생성에 실패했습니다.');
                if (res.data?.status !== 'SUCCESS') {
                    throw new Error(String(res.data?.errorMessage || '보고서 생성에 실패했습니다.'));
                }
                return typeof res.data.notionPageUrl === 'string' && res.data.notionPageUrl
                    ? `보고서를 생성했습니다. ${res.data.notionPageUrl}`
                    : '보고서를 생성했습니다.';
            } finally {
                void logsQuery.refetch();
            }
        }, '보고서 생성에 실패했습니다.');
    };

    const statusBadge = (status: string) => {
        if (status === 'SUCCESS') return <span className="flex items-center gap-1 text-xs bg-green-100 text-green-800 dark:bg-green-950 dark:text-green-300 px-2 py-0.5 rounded-full"><CheckCircle className="w-3 h-3" />성공</span>;
        if (status === 'FAILED') return <span className="flex items-center gap-1 text-xs bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300 px-2 py-0.5 rounded-full"><XCircle className="w-3 h-3" />실패</span>;
        return <span className="flex items-center gap-1 text-xs bg-yellow-100 text-yellow-800 dark:bg-yellow-950 dark:text-yellow-300 px-2 py-0.5 rounded-full"><Clock className="w-3 h-3" />진행중</span>;
    };

    return (
        <div className="min-w-0 space-y-6 [overflow-wrap:anywhere] text-[#191f28] dark:text-[#f3f5f8]">
            <PageHeader
                title="Notion 보고서"
                badge={<BookOpen aria-hidden="true" className="w-5 h-5 text-[#3182f6] dark:text-[#4b94ff]" />}
                actions={<a href="/admin/health-check" className="rounded-xl bg-[#f2f4f6] px-3 py-2 text-sm font-semibold text-[#4e5968] underline underline-offset-2 hover:bg-[#e5e8eb] dark:bg-[#20232d] dark:text-[#c9ced6] dark:hover:bg-[#282c38]">운영 건전성·데이터 품질</a>}
            />

            {/* Notion 설정 */}
            <div className="rounded-2xl bg-white dark:bg-[#181a21] border border-[#e5e8eb]/80 dark:border-[#282c38] shadow-[0_2px_12px_rgba(15,23,42,0.03)] p-5 space-y-4">
                <div className="flex flex-wrap items-center justify-between">
                    <h2 className="text-lg font-semibold text-indigo-800 dark:text-indigo-300">Notion 연동 설정</h2>
                    {configDirty && (
                        <button
                            onClick={handleSaveConfig}
                            disabled={saveAction.pending || configQuery.isFetching}
                            className="flex flex-wrap items-center gap-2 px-4 py-2 rounded-xl bg-[#3182f6] hover:bg-[#1b64da] text-white font-semibold text-sm disabled:opacity-50 transition-colors"
                        >
                            <Save className="w-4 h-4" />
                            {saveAction.pending ? '저장 중...' : '저장'}
                        </button>
                    )}
                </div>

                {saveAction.feedback && <AdminFeedback {...saveAction.feedback} />}
                {configQuery.isError ? (
                    <AdminFeedback message={apiErrorMessage(configQuery.error, 'Notion 설정을 불러오지 못했습니다.')}
                        retry={() => void configQuery.refetch()} retrying={configQuery.isFetching} />
                ) : configQuery.isPending ? (
                    <p role="status">Notion 설정을 불러오는 중...</p>
                ) : (
                    <fieldset disabled={saveAction.pending} className="grid min-w-0 grid-cols-1 sm:grid-cols-2 gap-4">
                        <div className="sm:col-span-2">
                            <label className="block text-xs text-slate-600 dark:text-slate-300 mb-1">Notion Integration Token</label>
                            <input
                                type="password"
                                className="w-full min-w-0 bg-slate-50 dark:bg-slate-950 placeholder:text-slate-600 dark:placeholder:text-slate-300 border border-slate-500 rounded-lg px-3 py-2 text-sm focus:outline-none focus:border-indigo-500"
                                placeholder={configQuery.data?.tokenConfigured ? "설정됨 (변경 시에만 입력)" : "secret_..."}
                                value={editConfig.notion_token}
                                onChange={e => handleConfigChange('notion_token', e.target.value)}
                            />
                            <p className="text-xs text-slate-600 dark:text-slate-300 mt-1">Notion Integrations 페이지에서 발급한 토큰</p>
                            <p className="mt-1 text-xs text-slate-700 dark:text-slate-300">민감 설정은 마스킹(***) 보호되며, 비워 두거나 마스킹 값이 전송되어도 기존 값이 유지됩니다.</p>
                        </div>

                        <div>
                            <label className="block text-xs text-slate-600 dark:text-slate-300 mb-1">Database ID</label>
                            <input
                                className="w-full min-w-0 bg-slate-50 dark:bg-slate-950 placeholder:text-slate-600 dark:placeholder:text-slate-300 border border-slate-500 rounded-lg px-3 py-2 text-sm focus:outline-none focus:border-indigo-500"
                                placeholder="32자리 hex ID"
                                value={editConfig.database_id}
                                onChange={e => handleConfigChange('database_id', e.target.value)}
                            />
                        </div>

                        <div>
                            <label className="block text-xs text-slate-600 dark:text-slate-300 mb-1">보고서 제목 접두사</label>
                            <input
                                className="w-full min-w-0 bg-slate-50 dark:bg-slate-950 placeholder:text-slate-600 dark:placeholder:text-slate-300 border border-slate-500 rounded-lg px-3 py-2 text-sm focus:outline-none focus:border-indigo-500"
                                value={editConfig.report_title_prefix}
                                onChange={e => handleConfigChange('report_title_prefix', e.target.value)}
                            />
                        </div>

                        <div>
                            <label className="block text-xs text-slate-600 dark:text-slate-300 mb-1">스케줄 (Cron 표현식)</label>
                            <input
                                className="w-full min-w-0 bg-slate-50 dark:bg-slate-950 placeholder:text-slate-600 dark:placeholder:text-slate-300 border border-slate-500 rounded-lg px-3 py-2 text-sm focus:outline-none focus:border-indigo-500"
                                value={editConfig.report_schedule}
                                onChange={e => handleConfigChange('report_schedule', e.target.value)}
                            />
                            <p className="text-xs text-slate-600 dark:text-slate-300 mt-1">기본: 매일 0시, 12시 (KST)</p>
                        </div>

                        <div className="flex flex-wrap items-center gap-3">
                            <input
                                type="checkbox"
                                id="report-enabled"
                                checked={editConfig.report_enabled === 'true'}
                                onChange={e => handleConfigChange('report_enabled', e.target.checked ? 'true' : 'false')}
                                className="w-4 h-4 accent-indigo-500"
                            />
                            <label htmlFor="report-enabled" className="text-sm">자동 보고서 생성 활성화</label>
                        </div>
                    </fieldset>
                )}
            </div>

            {/* 수동 트리거 */}
            <div className="rounded-2xl bg-white dark:bg-[#181a21] border border-[#e5e8eb]/80 dark:border-[#282c38] shadow-[0_2px_12px_rgba(15,23,42,0.03)] p-5">
                <h2 className="text-lg font-semibold text-indigo-800 dark:text-indigo-300 mb-4">보고서 즉시 생성</h2>
                <div className="flex flex-wrap items-center gap-3">
                    <div>
                        <label className="block text-xs text-slate-600 dark:text-slate-300 mb-1">분석 기간 (시간)</label>
                        <input
                            type="number"
                            className="w-28 bg-slate-50 dark:bg-slate-950 placeholder:text-slate-600 dark:placeholder:text-slate-300 border border-slate-500 rounded-lg px-3 py-2 text-sm focus:outline-none focus:border-indigo-500"
                            value={triggerHours}
                            onChange={e => setTriggerHours(Number(e.target.value))}
                            min={1}
                            max={168}
                        />
                    </div>
                    <div className="mt-5">
                        <button
                            onClick={handleTrigger}
                            disabled={triggerAction.pending}
                            className="flex flex-wrap items-center gap-2 px-4 py-2 bg-green-800 text-white hover:bg-green-900 disabled:opacity-50 rounded-lg text-sm transition-colors"
                        >
                            <Play className="w-4 h-4" />
                            {triggerAction.pending ? '생성 중...' : '보고서 생성'}
                        </button>
                    </div>
                </div>
                {triggerAction.feedback && <div className="mt-3"><AdminFeedback {...triggerAction.feedback} /></div>}
            </div>

            {/* 보고서 이력 */}
            <div className="rounded-2xl bg-white dark:bg-[#181a21] border border-[#e5e8eb]/80 dark:border-[#282c38] shadow-[0_2px_12px_rgba(15,23,42,0.03)] p-5">
                <div className="flex flex-wrap items-center justify-between mb-4">
                    <h2 className="text-lg font-semibold text-indigo-800 dark:text-indigo-300">보고서 이력</h2>
                    <button aria-label="보고서 이력 새로고침" onClick={() => void logsQuery.refetch()} disabled={logsQuery.isFetching} className="p-1.5 rounded-lg bg-slate-100 hover:bg-slate-200 dark:bg-slate-800 dark:hover:bg-slate-700 transition-colors">
                        <RefreshCw className={`w-4 h-4 ${logsQuery.isFetching ? 'animate-spin' : ''}`} />
                    </button>
                </div>

                {logsQuery.isError ? (
                    <AdminFeedback message={apiErrorMessage(logsQuery.error, '보고서 이력을 불러오지 못했습니다.')}
                        retry={() => void logsQuery.refetch()} retrying={logsQuery.isFetching} />
                ) : logsQuery.isPending ? (
                    <div role="status" className="text-center py-8 text-slate-600 dark:text-slate-300">로딩 중...</div>
                ) : (
                    <div className="space-y-2">
                        {logs.map(log => {
                            const safeUrl = safeExternalUrl(log.notionPageUrl);
                            return (
                            <div key={log.id} className="bg-slate-100 dark:bg-slate-800 rounded-lg overflow-hidden">
                                <div className="flex flex-wrap items-center gap-2 p-3">
                                    <button type="button" aria-expanded={expandedLog === log.id}
                                        onClick={() => setExpandedLog(expandedLog === log.id ? null : log.id)}
                                        className="flex flex-1 flex-wrap items-center gap-2 text-left min-w-0">
                                        {statusBadge(log.status)}
                                        <span className="text-sm font-medium break-all">{log.reportType}</span>
                                        <span className="text-xs text-slate-600 dark:text-slate-300">
                                            {new Date(log.periodStart).toLocaleString('ko-KR')} ~ {new Date(log.periodEnd).toLocaleString('ko-KR')}
                                        </span>
                                        {expandedLog === log.id ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
                                    </button>
                                    {safeUrl && (
                                        <a href={safeUrl} target="_blank" rel="noopener noreferrer"
                                            className="flex items-center gap-1 text-xs text-indigo-800 dark:text-indigo-300 hover:underline">
                                            <ExternalLink className="w-3 h-3" />
                                            Notion
                                        </a>
                                    )}
                                    <span className="text-xs text-slate-600 dark:text-slate-300">{new Date(log.createdAt).toLocaleString('ko-KR')}</span>
                                </div>

                                {expandedLog === log.id && (
                                    <div className="px-4 pb-4 space-y-3 border-t border-slate-200 dark:border-slate-700 pt-3">
                                        {log.errorMessage && (
                                            <div className="bg-red-50 dark:bg-red-950 border border-red-200 dark:border-red-800 rounded-lg p-3">
                                                <p className="text-xs text-red-800 dark:text-red-300 font-medium mb-1">오류 메시지</p>
                                                <p className="text-sm text-red-800 dark:text-red-300">{log.errorMessage}</p>
                                            </div>
                                        )}
                                        {log.llmSummary && (
                                            <div>
                                                <p className="text-xs text-slate-600 dark:text-slate-300 font-medium mb-1 flex items-center gap-1">
                                                    <FileText className="w-3 h-3" />LLM 요약
                                                </p>
                                                <p className="text-sm text-slate-700 dark:text-slate-200 bg-white dark:bg-slate-900 rounded-lg p-3 whitespace-pre-wrap">{log.llmSummary}</p>
                                            </div>
                                        )}
                                        {log.llmAnalysis && (
                                            <div>
                                                <p className="text-xs text-slate-600 dark:text-slate-300 font-medium mb-1 flex items-center gap-1">
                                                    <FileText className="w-3 h-3" />LLM 분석
                                                </p>
                                                <p className="text-sm text-slate-700 dark:text-slate-200 bg-white dark:bg-slate-900 rounded-lg p-3 whitespace-pre-wrap">{log.llmAnalysis}</p>
                                            </div>
                                        )}
                                    </div>
                                )}
                            </div>
                            );
                        })}
                        {logs.length === 0 && (
                            <div className="text-center py-8 text-slate-600 dark:text-slate-300">보고서 이력이 없습니다.</div>
                        )}
                    </div>
                )}
            </div>
        </div>
    );
}
