'use client';

import { PageHeader } from '@/components/ui/MinimalLayout';
import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { AdminFeedback } from '@/components/AdminFeedback';
import { useAdminAction } from '@/hooks/useAdminAction';
import { apiErrorMessage, requireApiSuccess } from '@/lib/apiFeedback';
import { adminLlmApi } from '@/lib/api';

type TestResult = Record<string, unknown> | null;

const PROVIDER_LABELS: Record<string, string> = {
    OPENAI: 'OpenAI', OLLAMA: 'Ollama (로컬)', CLAUDE: 'Anthropic Claude', MOCK: 'Mock (테스트)',
};
const TASK_LABELS: Record<string, string> = {
    LOG_SUMMARY: '로그 요약', SIGNAL_ANALYSIS: '신호 분석',
    NEWS_SUMMARY: '뉴스 요약', REPORT_NARRATION: '보고서 서술',
};
const TASK_HINTS: Record<string, string> = {
    LOG_SUMMARY: '로컬 LLM (Ollama) 권장 — 대용량 반복 처리',
    SIGNAL_ANALYSIS: 'Cloud LLM (OpenAI/Claude) 권장 — 정밀 분석',
    NEWS_SUMMARY: '설정에 따라',
    REPORT_NARRATION: '설정에 따라',
};

function StatusBadge({ ok, label }: { ok: boolean; label?: string }) {
    return (
        <span className={`text-xs px-2 py-0.5 rounded-full font-medium ${ok ? 'bg-green-100 text-green-800 dark:bg-green-950 dark:text-green-300' : 'bg-slate-100 text-slate-700 dark:bg-slate-700 dark:text-slate-200'}`}>
            {label ?? (ok ? '활성' : '비활성')}
        </span>
    );
}

export default function LlmConfigPage() {
    const [editProvider, setEditProvider] = useState<string | null>(null);
    const [editTask, setEditTask] = useState<string | null>(null);
    const [formData, setFormData] = useState<Record<string, unknown>>({});
    const [testResult, setTestResult] = useState<TestResult>(null);
    const [saving, setSaving] = useState<string | null>(null);
    const saveAction = useAdminAction();
    const testAction = useAdminAction();
    const testLoading = testAction.pending;
    const [testPrompt, setTestPrompt] = useState('암호화폐 시장 현황을 한 문장으로 설명해주세요.');

    const providerQuery = useQuery({
        queryKey: ['admin', 'llm', 'providers'],
        queryFn: async () => {
            const res = requireApiSuccess(await adminLlmApi.getProviders(), '프로바이더 목록을 불러오지 못했습니다.');
            if (!Array.isArray(res.data)) throw new Error('프로바이더 목록을 확인할 수 없습니다.');
            return res.data;
        },
    });
    const taskQuery = useQuery({
        queryKey: ['admin', 'llm', 'tasks'],
        queryFn: async () => {
            const res = requireApiSuccess(await adminLlmApi.getTasks(), '작업 목록을 불러오지 못했습니다.');
            if (!Array.isArray(res.data)) throw new Error('작업 목록을 확인할 수 없습니다.');
            return res.data;
        },
    });
    const providers = providerQuery.data ?? [];
    const tasks = taskQuery.data ?? [];
    const canEditTask = providerQuery.isSuccess && providers.length > 0;

    const saveProvider = (providerName: string) => {
        if (!providerQuery.isSuccess || providerQuery.isFetching || editProvider !== providerName) return;
        void saveAction.run(async () => {
            setSaving(providerName);
            try {
                requireApiSuccess(await adminLlmApi.updateProvider(providerName, formData), '프로바이더 저장에 실패했습니다.');
                setEditProvider(null);
                await providerQuery.refetch();
                return '프로바이더 설정을 저장했습니다.';
            } finally {
                setSaving(null);
            }
        }, '프로바이더 저장에 실패했습니다.');
    };

    const saveTask = (taskName: string) => {
        if (!canEditTask || !taskQuery.isSuccess || taskQuery.isFetching || providerQuery.isFetching || editTask !== taskName) return;
        void saveAction.run(async () => {
            setSaving(taskName);
            try {
                requireApiSuccess(await adminLlmApi.updateTask(taskName, formData), '작업 저장에 실패했습니다.');
                setEditTask(null);
                await taskQuery.refetch();
                return '작업 라우팅을 저장했습니다.';
            } finally {
                setSaving(null);
            }
        }, '작업 저장에 실패했습니다.');
    };

    const testProvider = (providerName: string) => {
        if (!providerQuery.isSuccess) return;
        void testAction.run(async () => {
            setTestResult(null);
            const res = requireApiSuccess(await adminLlmApi.testProvider(providerName, testPrompt), '연결 테스트에 실패했습니다.');
            if (res.data?.success !== true) {
                throw new Error(String(res.data?.errorMessage || '연결 테스트에 실패했습니다.'));
            }
            setTestResult(res.data);
            return '연결 테스트에 성공했습니다.';
        }, '연결 테스트에 실패했습니다.');
    };

    return (
        <div className="min-w-0 space-y-6 max-w-4xl [overflow-wrap:anywhere]">
            <PageHeader title="LLM 설정" subtitle="AI 프로바이더 연결 및 작업별 라우팅 설정" />

            {saveAction.feedback && <AdminFeedback {...saveAction.feedback} />}

            {/* 프로바이더 설정 */}
            <section>
                <h2 className="text-xs font-semibold text-slate-600 dark:text-slate-300 uppercase tracking-wider mb-3">프로바이더 설정</h2>
                <div className="space-y-3">
                    {providerQuery.isError ? (
                        <AdminFeedback message={apiErrorMessage(providerQuery.error, '프로바이더 목록을 불러오지 못했습니다.')}
                            retry={() => void providerQuery.refetch()} retrying={providerQuery.isFetching} />
                    ) : providerQuery.isPending ? (
                        <p role="status">프로바이더 목록을 불러오는 중...</p>
                    ) : providers.length === 0 ? (
                        <p>등록된 프로바이더가 없습니다.</p>
                    ) : providers.map((p) => {
                        const name = p.providerName as string;
                        const isEditing = editProvider === name;
                        return (
                            <div key={name} className="rounded-2xl bg-white dark:bg-[#181a21] border border-[#e5e8eb]/80 dark:border-[#282c38] shadow-[0_2px_12px_rgba(15,23,42,0.03)] p-4">
                                <div className="flex flex-wrap items-center justify-between mb-2">
                                    <div className="flex flex-wrap items-center gap-3">
                                        <span className="font-semibold text-[#191f28] dark:text-[#f3f5f8]">{PROVIDER_LABELS[name] ?? name}</span>
                                        <StatusBadge ok={p.enabled as boolean} />
                                        {Boolean(p.available) && <StatusBadge ok={true} label="연결됨" />}
                                        {!p.available && (p.enabled as boolean) && <StatusBadge ok={false} label="미연결" />}
                                    </div>
                                    <div className="flex flex-wrap gap-2">
                                        {!isEditing && (
                                            <>
                                                <button
                                                    disabled={saveAction.pending}
                                                    onClick={() => { setEditTask(null); setEditProvider(name); saveAction.clear(); setFormData({ enabled: p.enabled, defaultModel: p.defaultModel, baseUrl: p.baseUrl }); }}
                                                    className="text-xs px-3 py-1.5 bg-slate-100 text-slate-800 hover:bg-slate-200 dark:bg-slate-800 dark:text-slate-100 dark:hover:bg-slate-700 rounded-lg transition-colors"
                                                >편집</button>
                                                {name !== 'MOCK' && (
                                                    <button
                                                        onClick={() => testProvider(name)}
                                                        disabled={testLoading}
                                                        className="text-xs px-3 py-1.5 rounded-xl bg-[#3182f6] hover:bg-[#1b64da] text-white font-semibold disabled:opacity-50 transition-colors"
                                                    >테스트</button>
                                                )}
                                            </>
                                        )}
                                    </div>
                                </div>

                                <div className="text-xs text-slate-600 dark:text-slate-300 space-y-0.5">
                                    <div>모델: <span className="text-slate-700 dark:text-slate-200">{p.defaultModel as string}</span></div>
                                    {Boolean(p.baseUrl) && <div>URL: <span className="text-slate-700 dark:text-slate-200">{p.baseUrl as string}</span></div>}
                                    <div>API 키: <span className={p.apiKeyConfigured ? 'text-green-800 dark:text-green-300' : 'text-slate-600 dark:text-slate-300'}>{p.apiKeyConfigured ? '설정됨' : '미설정'}</span></div>
                                </div>

                                {isEditing && (
                                    <fieldset disabled={saveAction.pending} className="mt-4 min-w-0 space-y-3 pt-4 border-t border-slate-200 dark:border-slate-700">
                                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                                            <div>
                                                <label className="text-xs text-slate-600 dark:text-slate-300 block mb-1">기본 모델</label>
                                                <input
                                                    className="w-full min-w-0 bg-slate-50 dark:bg-slate-950 placeholder:text-slate-600 dark:placeholder:text-slate-300 text-[#191f28] dark:text-[#f3f5f8] text-sm rounded-lg px-3 py-2 border border-slate-500 focus:border-indigo-500 outline-none"
                                                    value={(formData.defaultModel as string) ?? ''}
                                                    onChange={e => setFormData(f => ({ ...f, defaultModel: e.target.value }))}
                                                    placeholder="gpt-4o-mini"
                                                />
                                            </div>
                                            <div>
                                                <label className="text-xs text-slate-600 dark:text-slate-300 block mb-1">Base URL</label>
                                                <input
                                                    className="w-full min-w-0 bg-slate-50 dark:bg-slate-950 placeholder:text-slate-600 dark:placeholder:text-slate-300 text-[#191f28] dark:text-[#f3f5f8] text-sm rounded-lg px-3 py-2 border border-slate-500 focus:border-indigo-500 outline-none"
                                                    value={(formData.baseUrl as string) ?? ''}
                                                    onChange={e => setFormData(f => ({ ...f, baseUrl: e.target.value }))}
                                                    placeholder="https://api.openai.com/v1"
                                                />
                                            </div>
                                        </div>
                                        <div>
                                            <label className="text-xs text-slate-600 dark:text-slate-300 block mb-1">API 키 (변경 시만 입력)</label>
                                            <input
                                                type="password"
                                                className="w-full min-w-0 bg-slate-50 dark:bg-slate-950 placeholder:text-slate-600 dark:placeholder:text-slate-300 text-[#191f28] dark:text-[#f3f5f8] text-sm rounded-lg px-3 py-2 border border-slate-500 focus:border-indigo-500 outline-none"
                                                onChange={e => setFormData(f => ({ ...f, apiKey: e.target.value }))}
                                                placeholder="sk-... / secret_..."
                                            />
                                        </div>
                                        <div className="flex flex-wrap items-center gap-2">
                                            <input
                                                type="checkbox"
                                                id={`enabled-${name}`}
                                                checked={(formData.enabled as boolean) ?? false}
                                                onChange={e => setFormData(f => ({ ...f, enabled: e.target.checked }))}
                                                className="rounded"
                                            />
                                            <label htmlFor={`enabled-${name}`} className="text-sm text-slate-700 dark:text-slate-200">활성화</label>
                                        </div>
                                        <div className="flex flex-wrap gap-2">
                                            <button
                                                onClick={() => saveProvider(name)}
                                                disabled={saveAction.pending || providerQuery.isFetching}
                                                className="px-4 py-2 text-sm rounded-xl bg-[#3182f6] hover:bg-[#1b64da] text-white font-semibold disabled:opacity-50 transition-colors"
                                            >{saving === name ? '저장중...' : '저장'}</button>
                                            <button
                                                onClick={() => setEditProvider(null)}
                                                className="px-4 py-2 text-sm bg-slate-100 text-slate-800 hover:bg-slate-200 dark:bg-slate-800 dark:text-slate-100 dark:hover:bg-slate-700 rounded-lg transition-colors"
                                            >취소</button>
                                        </div>
                                    </fieldset>
                                )}
                            </div>
                        );
                    })}
                </div>
            </section>

            {/* 테스트 프롬프트 */}
            <section className="rounded-2xl bg-white dark:bg-[#181a21] border border-[#e5e8eb]/80 dark:border-[#282c38] shadow-[0_2px_12px_rgba(15,23,42,0.03)] p-4">
                <h2 className="text-sm font-semibold text-[#191f28] dark:text-[#f3f5f8] mb-3">연결 테스트 프롬프트</h2>
                <input
                    className="w-full min-w-0 bg-slate-50 dark:bg-slate-950 placeholder:text-slate-600 dark:placeholder:text-slate-300 text-[#191f28] dark:text-[#f3f5f8] text-sm rounded-lg px-3 py-2 border border-slate-500 focus:border-indigo-500 outline-none mb-3"
                    value={testPrompt}
                    onChange={e => setTestPrompt(e.target.value)}
                />
                {testAction.feedback && <AdminFeedback {...testAction.feedback} />}
                {testLoading && <p role="status" className="text-sm text-slate-600 dark:text-slate-300">테스트 중...</p>}
                {testResult && (
                    <div className="mt-2 p-3 bg-slate-100 dark:bg-slate-800 rounded-lg">
                        <div className="flex flex-wrap gap-4 text-xs text-slate-600 dark:text-slate-300 mb-2">
                            <span>프로바이더: <span className="text-slate-700 dark:text-slate-200">{testResult.providerName as string}</span></span>
                            <span>모델: <span className="text-slate-700 dark:text-slate-200">{testResult.modelUsed as string}</span></span>
                        </div>
                        <p className="text-sm text-slate-700 dark:text-slate-200 whitespace-pre-wrap">
                            {testResult.content as string}
                        </p>
                    </div>
                )}
            </section>

            {/* 작업별 라우팅 */}
            <section>
                <h2 className="text-xs font-semibold text-slate-600 dark:text-slate-300 uppercase tracking-wider mb-3">작업별 LLM 라우팅</h2>
                <div className="space-y-3">
                    {taskQuery.isError ? (
                        <AdminFeedback message={apiErrorMessage(taskQuery.error, '작업 목록을 불러오지 못했습니다.')}
                            retry={() => void taskQuery.refetch()} retrying={taskQuery.isFetching} />
                    ) : taskQuery.isPending ? (
                        <p role="status">작업 목록을 불러오는 중...</p>
                    ) : tasks.length === 0 ? (
                        <p>등록된 작업이 없습니다.</p>
                    ) : tasks.map((t) => {
                        const name = t.taskName as string;
                        const isEditing = canEditTask && editTask === name;
                        return (
                            <div key={name} className="rounded-2xl bg-white dark:bg-[#181a21] border border-[#e5e8eb]/80 dark:border-[#282c38] shadow-[0_2px_12px_rgba(15,23,42,0.03)] p-4">
                                <div className="flex flex-wrap items-center justify-between">
                                    <div>
                                        <span className="font-semibold text-[#191f28] dark:text-[#f3f5f8]">{TASK_LABELS[name] ?? name}</span>
                                        <p className="text-xs text-slate-600 dark:text-slate-300 mt-0.5">{TASK_HINTS[name]}</p>
                                    </div>
                                    <div className="flex flex-wrap items-center gap-3">
                                        <div className="text-right text-xs">
                                            <div className="text-slate-700 dark:text-slate-200">{t.providerName as string}{t.model ? ` / ${t.model}` : ''}</div>
                                            <div className="text-slate-600 dark:text-slate-300">temp {t.temperature as number} · {t.maxTokens as number} tokens</div>
                                        </div>
                                        <StatusBadge ok={t.enabled as boolean} />
                                        {!isEditing && (
                                            <button
                                                disabled={saveAction.pending || !canEditTask}
                                                onClick={() => { setEditProvider(null); setEditTask(name); saveAction.clear(); setFormData({ providerName: t.providerName, model: t.model, temperature: t.temperature, maxTokens: t.maxTokens, enabled: t.enabled }); }}
                                                className="text-xs px-3 py-1.5 bg-slate-100 text-slate-800 hover:bg-slate-200 dark:bg-slate-800 dark:text-slate-100 dark:hover:bg-slate-700 rounded-lg transition-colors"
                                            >편집</button>
                                        )}
                                    </div>
                                </div>
                                {isEditing && (
                                    <fieldset disabled={saveAction.pending} className="mt-4 min-w-0 space-y-3 pt-4 border-t border-slate-200 dark:border-slate-700">
                                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                                            <div>
                                                <label className="text-xs text-slate-600 dark:text-slate-300 block mb-1">프로바이더</label>
                                                <select
                                                    className="w-full min-w-0 bg-slate-50 dark:bg-slate-950 placeholder:text-slate-600 dark:placeholder:text-slate-300 text-[#191f28] dark:text-[#f3f5f8] text-sm rounded-lg px-3 py-2 border border-slate-500 focus:border-indigo-500 outline-none"
                                                    value={(formData.providerName as string) ?? ''}
                                                    onChange={e => setFormData(f => ({ ...f, providerName: e.target.value }))}
                                                >
                                                    {providers.map(p => (
                                                        <option key={p.providerName as string} value={p.providerName as string}>
                                                            {PROVIDER_LABELS[p.providerName as string] ?? p.providerName as string}
                                                        </option>
                                                    ))}
                                                </select>
                                            </div>
                                            <div>
                                                <label className="text-xs text-slate-600 dark:text-slate-300 block mb-1">모델 (빈값=기본)</label>
                                                <input
                                                    className="w-full min-w-0 bg-slate-50 dark:bg-slate-950 placeholder:text-slate-600 dark:placeholder:text-slate-300 text-[#191f28] dark:text-[#f3f5f8] text-sm rounded-lg px-3 py-2 border border-slate-500 focus:border-indigo-500 outline-none"
                                                    value={(formData.model as string) ?? ''}
                                                    onChange={e => setFormData(f => ({ ...f, model: e.target.value }))}
                                                    placeholder="기본값 사용"
                                                />
                                            </div>
                                            <div>
                                                <label className="text-xs text-slate-600 dark:text-slate-300 block mb-1">Temperature (0~1)</label>
                                                <input type="number" step="0.1" min="0" max="1"
                                                    className="w-full min-w-0 bg-slate-50 dark:bg-slate-950 placeholder:text-slate-600 dark:placeholder:text-slate-300 text-[#191f28] dark:text-[#f3f5f8] text-sm rounded-lg px-3 py-2 border border-slate-500 focus:border-indigo-500 outline-none"
                                                    value={(formData.temperature as number) ?? 0.3}
                                                    onChange={e => setFormData(f => ({ ...f, temperature: parseFloat(e.target.value) }))}
                                                />
                                            </div>
                                            <div>
                                                <label className="text-xs text-slate-600 dark:text-slate-300 block mb-1">Max Tokens</label>
                                                <input type="number" step="100"
                                                    className="w-full min-w-0 bg-slate-50 dark:bg-slate-950 placeholder:text-slate-600 dark:placeholder:text-slate-300 text-[#191f28] dark:text-[#f3f5f8] text-sm rounded-lg px-3 py-2 border border-slate-500 focus:border-indigo-500 outline-none"
                                                    value={(formData.maxTokens as number) ?? 2000}
                                                    onChange={e => setFormData(f => ({ ...f, maxTokens: parseInt(e.target.value) }))}
                                                />
                                            </div>
                                        </div>
                                        <div className="flex flex-wrap items-center gap-2">
                                            <input type="checkbox" id={`task-enabled-${name}`}
                                                checked={(formData.enabled as boolean) ?? true}
                                                onChange={e => setFormData(f => ({ ...f, enabled: e.target.checked }))}
                                                className="rounded"
                                            />
                                            <label htmlFor={`task-enabled-${name}`} className="text-sm text-slate-700 dark:text-slate-200">활성화</label>
                                        </div>
                                        <div className="flex flex-wrap gap-2">
                                            <button onClick={() => saveTask(name)} disabled={saveAction.pending || taskQuery.isFetching || providerQuery.isFetching}
                                                className="px-4 py-2 text-sm rounded-xl bg-[#3182f6] hover:bg-[#1b64da] text-white font-semibold disabled:opacity-50 transition-colors">
                                                {saving === name ? '저장중...' : '저장'}
                                            </button>
                                            <button onClick={() => setEditTask(null)}
                                                className="px-4 py-2 text-sm bg-slate-100 text-slate-800 hover:bg-slate-200 dark:bg-slate-800 dark:text-slate-100 dark:hover:bg-slate-700 rounded-lg transition-colors">취소</button>
                                        </div>
                                    </fieldset>
                                )}
                            </div>
                        );
                    })}
                </div>
            </section>
        </div>
    );
}
