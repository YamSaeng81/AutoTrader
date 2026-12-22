'use client';

import { PageHeader } from '@/components/ui/MinimalLayout';
import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { AdminFeedback } from '@/components/AdminFeedback';
import { useAdminAction } from '@/hooks/useAdminAction';
import { apiErrorMessage, requireApiSuccess } from '@/lib/apiFeedback';
import { adminDiscordApi } from '@/lib/api';
import {
    MessagesSquare, Save, RefreshCw, CheckCircle, XCircle,
    Send, Eye, EyeOff, Bell
} from 'lucide-react';

interface DiscordChannel {
    id: number;
    channelType: string;
    webhookConfigured: boolean;
    enabled: boolean;       // 백엔드 응답 필드명
    displayName: string | null; // 백엔드 응답 필드명
    description: string | null;
}

interface SendLog {
    id: number;
    channelType: string;
    messageType: string;
    status: string;
    errorMessage: string | null;
    createdAt: string;      // 백엔드 응답 필드명
}

const CHANNEL_DESCRIPTIONS: Record<string, string> = {
    TRADING_REPORT: '매매 분석 리포트 — LLM이 요약한 전략/신호/수익 분석',
    CRYPTO_NEWS: '코인 뉴스 요약 — 암호화폐 관련 최신 뉴스',
    ECONOMY_NEWS: '경제 뉴스 요약 — 거시경제/금융 관련 뉴스',
    ALERT: '알림 — 리스크 경보, 시스템 이상 등',
};

export default function DiscordPage() {
    type ChannelForm = { webhookUrl: string; enabled: boolean; displayName: string };
    const [editForms, setEditForms] = useState<Partial<Record<string, ChannelForm>>>({});
    const [showWebhook, setShowWebhook] = useState<Record<string, boolean>>({});
    const [testingChannel, setTestingChannel] = useState<string | null>(null);
    const saveAction = useAdminAction();
    const testAction = useAdminAction();
    const briefingAction = useAdminAction();
    const [selectedChannels, setSelectedChannels] = useState<Set<string>>(
        new Set(['TRADING_REPORT', 'CRYPTO_NEWS', 'ECONOMY_NEWS', 'ALERT'])
    );

    const channelsQuery = useQuery({
        queryKey: ['admin', 'discord', 'channels'],
        queryFn: async () => {
            const res = requireApiSuccess(await adminDiscordApi.getChannels(), '채널 설정을 불러오지 못했습니다.');
            if (!Array.isArray(res.data)) throw new Error('채널 설정 응답을 확인할 수 없습니다.');
            return res.data as unknown as DiscordChannel[];
        },
    });
    const logsQuery = useQuery({
        queryKey: ['admin', 'discord', 'logs'],
        queryFn: async () => requireApiSuccess(await adminDiscordApi.getLogs(30), '전송 로그를 불러오지 못했습니다.')
            .data as unknown as SendLog[] | null,
    });
    const channels = channelsQuery.data ?? [];
    const logs = logsQuery.data ?? [];

    const handleFormChange = (channel: DiscordChannel, changes: Partial<ChannelForm>) => {
        const type = channel.channelType;
        setEditForms(prev => ({
            ...prev,
            [type]: {
                ...(prev[type] ?? { webhookUrl: '', enabled: channel.enabled, displayName: channel.displayName ?? '' }),
                ...changes,
            },
        }));
    };

    const handleSave = (channelType: string) => {
        const form = editForms[channelType];
        if (!form || !channelsQuery.isSuccess || channelsQuery.isFetching) return;
        void saveAction.run(async () => {
            requireApiSuccess(await adminDiscordApi.updateChannel(channelType, {
                webhookUrl: form.webhookUrl || undefined,
                enabled: form.enabled,
                displayName: form.displayName,
            }), '채널 설정을 저장하지 못했습니다.');
            setEditForms(prev => {
                const next = { ...prev };
                delete next[channelType];
                return next;
            });
            await channelsQuery.refetch();
            return `${channelType} 채널 설정을 저장했습니다.`;
        }, `${channelType} 채널 설정을 저장하지 못했습니다.`);
    };

    const handleTest = (channelType: string) => {
        if (!channelsQuery.isSuccess) return;
        void testAction.run(async () => {
            setTestingChannel(channelType);
            try {
                const res = requireApiSuccess(await adminDiscordApi.testChannel(channelType), '테스트 메시지 전송에 실패했습니다.');
                if (res.data?.success !== true) throw new Error(String(res.data?.message || '테스트 메시지 전송에 실패했습니다.'));
                return `${channelType} 테스트 메시지를 전송했습니다.`;
            } finally {
                setTestingChannel(null);
                void logsQuery.refetch();
            }
        }, `${channelType} 테스트 메시지 전송에 실패했습니다.`);
    };

    const toggleChannel = (type: string) => {
        setSelectedChannels(prev => {
            const next = new Set(prev);
            if (next.has(type)) next.delete(type);
            else next.add(type);
            return next;
        });
    };

    const handleSendBriefing = () => {
        const targets = [...selectedChannels];
        if (targets.length === 0) return;
        void briefingAction.run(async () => {
            try {
                requireApiSuccess(await adminDiscordApi.sendBriefing(targets), '브리핑 전송에 실패했습니다.');
                return `브리핑 전송 완료 · ${targets.join(', ')}`;
            } finally {
                void logsQuery.refetch();
            }
        }, '브리핑 전송에 실패했습니다.');
    };

    const statusBadge = (status: string) => {
        if (status === 'SUCCESS') return <span className="flex items-center gap-1 text-xs text-green-800 dark:text-green-300"><CheckCircle className="w-3 h-3" />성공</span>;
        return <span className="flex items-center gap-1 text-xs text-red-800 dark:text-red-300"><XCircle className="w-3 h-3" />실패</span>;
    };

    const channelTypeColor: Record<string, string> = {
        TRADING_REPORT: 'bg-blue-100 text-blue-800 dark:bg-blue-950 dark:text-blue-300',
        CRYPTO_NEWS: 'bg-yellow-100 text-yellow-800 dark:bg-yellow-950 dark:text-yellow-300',
        ECONOMY_NEWS: 'bg-green-100 text-green-800 dark:bg-green-950 dark:text-green-300',
        ALERT: 'bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300',
    };

    const CHANNEL_LABELS: Record<string, string> = {
        TRADING_REPORT: '📊 매매 분석',
        CRYPTO_NEWS:    '🪙 코인 뉴스',
        ECONOMY_NEWS:   '📰 경제 뉴스',
        ALERT:          '🔔 시스템 알림',
    };

    return (
        <div className="min-w-0 space-y-6 [overflow-wrap:anywhere] text-[#191f28] dark:text-[#f3f5f8]">
            <PageHeader title="Discord 설정" badge={<MessagesSquare aria-hidden="true" className="w-5 h-5 text-[#3182f6] dark:text-[#4b94ff]" />} />

            {/* 즉시 전송 패널 */}
            <div className="rounded-2xl bg-white dark:bg-[#181a21] border border-[#e5e8eb]/80 dark:border-[#282c38] shadow-[0_2px_12px_rgba(15,23,42,0.03)] p-4">
                <p className="text-sm font-semibold text-indigo-800 dark:text-indigo-300 mb-3 flex flex-wrap items-center gap-2">
                    <Bell className="w-4 h-4" />모닝 브리핑 즉시 전송
                </p>
                <div className="flex flex-wrap gap-3 mb-3">
                    {Object.entries(CHANNEL_LABELS).map(([type, label]) => (
                        <label key={type} className="flex flex-wrap items-center gap-2 cursor-pointer select-none">
                            <input
                                type="checkbox"
                                checked={selectedChannels.has(type)}
                                onChange={() => toggleChannel(type)}
                                className="w-4 h-4 accent-indigo-500"
                            />
                            <span className="text-sm">{label}</span>
                        </label>
                    ))}
                </div>
                <button
                    onClick={handleSendBriefing}
                    disabled={briefingAction.pending || selectedChannels.size === 0}
                    className="flex flex-wrap items-center gap-2 px-4 py-2 rounded-xl bg-[#3182f6] hover:bg-[#1b64da] text-white font-semibold disabled:opacity-50 text-sm transition-colors"
                >
                    <Send className="w-4 h-4" />
                    {briefingAction.pending ? '전송 중...' : `선택 채널 전송 (${selectedChannels.size}개)`}
                </button>
            </div>

            {briefingAction.feedback && <AdminFeedback {...briefingAction.feedback} />}

            <p className="text-sm text-slate-600 dark:text-slate-300">
                모닝 브리핑은 매일 오전 7시(KST)에 자동 전송됩니다. Webhook URL은 Discord 채널 설정 → 연동 → 웹후크에서 생성할 수 있습니다.
            </p>

            {/* 채널 설정 */}
            {saveAction.feedback && <AdminFeedback {...saveAction.feedback} />}
            {testAction.feedback && <AdminFeedback {...testAction.feedback} />}
            {channelsQuery.isError ? (
                <AdminFeedback message={apiErrorMessage(channelsQuery.error, '채널 설정을 불러오지 못했습니다.')}
                    retry={() => void channelsQuery.refetch()} retrying={channelsQuery.isFetching} />
            ) : channelsQuery.isPending ? (
                <p role="status">채널 설정을 불러오는 중...</p>
            ) : channels.length === 0 ? (
                <p>등록된 채널이 없습니다.</p>
            ) : (
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                    {channels.map(ch => {
                        const form = editForms[ch.channelType] || { webhookUrl: '', enabled: ch.enabled, displayName: ch.displayName ?? '' };
                        const isDirty = Boolean(editForms[ch.channelType]);
                        const isShowingWebhook = showWebhook[ch.channelType];

                        return (
                            <div key={ch.channelType} className="rounded-2xl bg-white dark:bg-[#181a21] border border-[#e5e8eb]/80 dark:border-[#282c38] shadow-[0_2px_12px_rgba(15,23,42,0.03)] p-4 space-y-3">
                                <div className="flex flex-wrap items-start justify-between">
                                    <div>
                                        <div className="flex flex-wrap items-center gap-2">
                                            <span className={`text-xs px-2 py-0.5 rounded-full font-medium ${channelTypeColor[ch.channelType] || 'bg-slate-100 text-slate-700 dark:bg-slate-700 dark:text-slate-200'}`}>
                                                {ch.channelType}
                                            </span>
                                            {ch.enabled
                                                ? <span className="flex items-center gap-1 text-xs text-green-800 dark:text-green-300"><CheckCircle className="w-3 h-3" />활성</span>
                                                : <span className="flex items-center gap-1 text-xs text-slate-600 dark:text-slate-300"><XCircle className="w-3 h-3" />비활성</span>
                                            }
                                            {ch.webhookConfigured
                                                ? <span className="text-xs bg-blue-100 text-blue-800 dark:bg-blue-950 dark:text-blue-300 px-2 py-0.5 rounded-full">Webhook 설정됨</span>
                                                : <span className="text-xs text-slate-600 dark:text-slate-300 bg-slate-100 dark:bg-slate-800 px-2 py-0.5 rounded-full">미설정</span>
                                            }
                                        </div>
                                        <p className="text-xs text-slate-600 dark:text-slate-300 mt-1">{CHANNEL_DESCRIPTIONS[ch.channelType] || ch.description || ''}</p>
                                    </div>
                                </div>

                                <fieldset disabled={saveAction.pending} className="min-w-0 space-y-2">
                                    <div>
                                        <label className="block text-xs text-slate-600 dark:text-slate-300 mb-1">채널 이름 (선택)</label>
                                        <input
                                            className="w-full min-w-0 bg-slate-50 dark:bg-slate-950 placeholder:text-slate-600 dark:placeholder:text-slate-300 border border-slate-500 rounded-lg px-3 py-2 text-sm focus:outline-none focus:border-indigo-500"
                                            placeholder="예: #trading-report"
                                            value={form.displayName}
                                            onChange={e => handleFormChange(ch, { displayName: e.target.value })}
                                        />
                                    </div>

                                    <div>
                                        <label className="block text-xs text-slate-600 dark:text-slate-300 mb-1">
                                            Webhook URL {ch.webhookConfigured && <span className="text-slate-600 dark:text-slate-300">(변경 시에만 입력)</span>}
                                        </label>
                                        <div className="relative">
                                            <input
                                                type={isShowingWebhook ? 'text' : 'password'}
                                                className="w-full min-w-0 bg-slate-50 dark:bg-slate-950 placeholder:text-slate-600 dark:placeholder:text-slate-300 border border-slate-500 rounded-lg px-3 py-2 pr-10 text-sm focus:outline-none focus:border-indigo-500"
                                                placeholder="https://discord.com/api/webhooks/..."
                                                value={form.webhookUrl}
                                                onChange={e => handleFormChange(ch, { webhookUrl: e.target.value })}
                                            />
                                            <button
                                                aria-label={isShowingWebhook ? "Webhook URL 숨기기" : "Webhook URL 표시"}
                                                onClick={() => setShowWebhook(prev => ({ ...prev, [ch.channelType]: !isShowingWebhook }))}
                                                className="absolute right-2 top-1/2 -translate-y-1/2 text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-slate-100"
                                            >
                                                {isShowingWebhook ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                                            </button>
                                        </div>
                                    </div>

                                    <div className="flex flex-wrap items-center gap-2">
                                        <input
                                            type="checkbox"
                                            id={`enabled-${ch.channelType}`}
                                            checked={form.enabled}
                                            onChange={e => handleFormChange(ch, { enabled: e.target.checked })}
                                            className="w-4 h-4 accent-indigo-500"
                                        />
                                        <label htmlFor={`enabled-${ch.channelType}`} className="text-sm">채널 활성화</label>
                                    </div>
                                </fieldset>

                                <div className="flex flex-wrap gap-2 pt-1">
                                    <button
                                        onClick={() => handleTest(ch.channelType)}
                                        disabled={testAction.pending || !ch.webhookConfigured}
                                        title={!ch.webhookConfigured ? 'Webhook URL을 먼저 설정하세요' : undefined}
                                        className="flex-1 flex items-center justify-center gap-1 px-3 py-2 bg-slate-100 hover:bg-slate-200 dark:bg-slate-800 dark:hover:bg-slate-700 disabled:opacity-40 rounded-lg text-sm transition-colors"
                                    >
                                        <Send className={`w-3 h-3 ${testingChannel === ch.channelType ? 'animate-pulse' : ''}`} />
                                        테스트 전송
                                    </button>
                                    {isDirty && (
                                        <button
                                            onClick={() => handleSave(ch.channelType)}
                                            disabled={saveAction.pending || channelsQuery.isFetching}
                                            className="flex-1 flex items-center justify-center gap-1 px-3 py-2 rounded-xl bg-[#3182f6] hover:bg-[#1b64da] text-white font-semibold disabled:opacity-50 text-sm transition-colors"
                                        >
                                            <Save className="w-3 h-3" />
                                            {saveAction.pending ? '저장 중...' : '저장'}
                                        </button>
                                    )}
                                </div>
                            </div>
                        );
                    })}
                </div>

            )}

            {/* 전송 로그 */}
            <div className="rounded-2xl bg-white dark:bg-[#181a21] border border-[#e5e8eb]/80 dark:border-[#282c38] shadow-[0_2px_12px_rgba(15,23,42,0.03)] p-5">
                <div className="flex flex-wrap items-center justify-between mb-4">
                    <h2 className="text-lg font-semibold text-indigo-800 dark:text-indigo-300">전송 로그</h2>
                    <button aria-label="전송 로그 새로고침" onClick={() => void logsQuery.refetch()} disabled={logsQuery.isFetching} className="p-1.5 rounded-lg bg-slate-100 hover:bg-slate-200 dark:bg-slate-800 dark:hover:bg-slate-700 transition-colors">
                        <RefreshCw className={`w-4 h-4 ${logsQuery.isFetching ? 'animate-spin' : ''}`} />
                    </button>
                </div>

                {logsQuery.isError ? (
                    <AdminFeedback message={apiErrorMessage(logsQuery.error, '전송 로그를 불러오지 못했습니다.')}
                        retry={() => void logsQuery.refetch()} retrying={logsQuery.isFetching} />
                ) : logsQuery.isPending ? (
                    <div role="status" className="text-center py-8 text-slate-600 dark:text-slate-300">로딩 중...</div>
                ) : (
                    <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Discord 전송 로그 표">
                        <table className="w-full min-w-[36rem] text-sm">
                            <thead>
                                <tr className="text-left text-xs text-slate-600 dark:text-slate-300 border-b border-slate-200 dark:border-slate-700">
                                    <th className="pb-2 pr-4">상태</th>
                                    <th className="pb-2 pr-4">채널</th>
                                    <th className="pb-2 pr-4">메시지 타입</th>
                                    <th className="pb-2 pr-4">오류</th>
                                    <th className="pb-2">전송 시각</th>
                                </tr>
                            </thead>
                            <tbody className="divide-y divide-slate-200 dark:divide-slate-700">
                                {logs.map(log => (
                                    <tr key={log.id} className="py-2">
                                        <td className="py-2.5 pr-4">{statusBadge(log.status)}</td>
                                        <td className="py-2.5 pr-4">
                                            <span className={`text-xs px-2 py-0.5 rounded-full ${channelTypeColor[log.channelType] || 'bg-slate-100 text-slate-700 dark:bg-slate-700 dark:text-slate-200'}`}>
                                                {log.channelType}
                                            </span>
                                        </td>
                                        <td className="py-2.5 pr-4 text-slate-700 dark:text-slate-200">{log.messageType}</td>
                                        <td className="py-2.5 pr-4 text-xs text-red-800 dark:text-red-300 max-w-48 break-words">{log.errorMessage || '-'}</td>
                                        <td className="py-2.5 text-xs text-slate-600 dark:text-slate-300">{new Date(log.createdAt).toLocaleString('ko-KR')}</td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                        {logs.length === 0 && (
                            <div className="text-center py-8 text-slate-600 dark:text-slate-300">전송 로그가 없습니다.</div>
                        )}
                    </div>
                )}
            </div>
        </div>
    );
}
