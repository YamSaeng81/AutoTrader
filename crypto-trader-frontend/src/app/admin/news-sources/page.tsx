'use client';

import { PageHeader } from '@/components/ui/MinimalLayout';
import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { AccessibleDialog } from '@/components/AccessibleDialog';
import { AdminFeedback } from '@/components/AdminFeedback';
import { useAdminAction } from '@/hooks/useAdminAction';
import { apiErrorMessage, requireApiSuccess } from '@/lib/apiFeedback';
import { safeExternalUrl } from '@/lib/safeUrl';
import { adminNewsApi } from '@/lib/api';
import {
    Newspaper, Plus, RefreshCw, Trash2, Edit2, Save, X, Eye,
    CheckCircle, XCircle, Clock
} from 'lucide-react';

interface NewsSource {
    id: number;
    sourceId: string;
    displayName: string;
    sourceType: string;
    category: string;
    url: string;
    enabled: boolean;
    fetchIntervalMin: number;
    lastFetchedAt: string | null;
    configJson: string | null;
    apiKeyConfigured: boolean;
    supported: boolean;
}

interface NewsItem {
    id: number;
    sourceId: string;
    externalId: string;
    title: string;
    url: string;
    originalSummary: string | null;
    category: string;
    publishedAt: string;
    fetchedAt: string;
    isSummarized: boolean;
}

const SOURCE_TYPES = ['CRYPTOPANIC', 'RSS', 'COINGECKO'];
const CATEGORIES = ['crypto', 'economy', 'technology', 'general'];

const defaultForm = {
    sourceId: '',
    sourceType: 'RSS',
    category: 'crypto',
    url: '',
    apiKey: '',
    enabled: true,
    fetchIntervalMin: 15,
    configJson: '',
};

export default function NewsSourcesPage() {
    const [fetchingId, setFetchingId] = useState<string | null>(null);
    const [showAddForm, setShowAddForm] = useState(false);
    const [editingId, setEditingId] = useState<string | null>(null);
    const [form, setForm] = useState({ ...defaultForm });
    // 편집 폼은 NewsSource 의 일부 필드 + apiKey(신규 입력)로 구조가 고정돼 있다.
    interface EditForm {
        sourceType: string;
        category: string;
        url: string;
        apiKey: string;
        enabled: boolean;
        fetchIntervalMin: number;
        configJson: string;
    }
    const EMPTY_EDIT_FORM: EditForm = {
        sourceType: '', category: '', url: '', apiKey: '',
        enabled: false, fetchIntervalMin: 0, configJson: '',
    };
    const [editForm, setEditForm] = useState<EditForm>(EMPTY_EDIT_FORM);
    const [showCache, setShowCache] = useState(false);
    const [cacheCategory, setCacheCategory] = useState('');
    const [deleteTarget, setDeleteTarget] = useState<string | null>(null);
    const saveAction = useAdminAction();
    const deleteAction = useAdminAction();
    const fetchAction = useAdminAction();

    const sourcesQuery = useQuery({
        queryKey: ['admin', 'news', 'sources'],
        queryFn: async () => {
            const res = requireApiSuccess(await adminNewsApi.getSources(), '뉴스 소스를 불러오지 못했습니다.');
            if (!Array.isArray(res.data)) throw new Error('뉴스 소스 응답을 확인할 수 없습니다.');
            return res.data as unknown as NewsSource[];
        },
    });
    const cacheQuery = useQuery({
        queryKey: ['admin', 'news', 'cache', cacheCategory],
        queryFn: async () => requireApiSuccess(
            await adminNewsApi.getCache({ size: 50, category: cacheCategory || undefined }),
            '뉴스 캐시를 불러오지 못했습니다.',
        ).data as unknown as NewsItem[] | null,
        enabled: showCache,
    });
    const sources = sourcesQuery.data ?? [];
    const cacheItems = cacheQuery.data ?? [];

    const handleCreate = () => {
        if (!sourcesQuery.isSuccess || sourcesQuery.isFetching) return;
        void saveAction.run(async () => {
            requireApiSuccess(await adminNewsApi.createSource(form), '뉴스 소스를 생성하지 못했습니다.');
            setShowAddForm(false);
            setForm({ ...defaultForm });
            await sourcesQuery.refetch();
            return '뉴스 소스를 생성했습니다.';
        }, '뉴스 소스를 생성하지 못했습니다.');
    };

    const startEdit = (src: NewsSource) => {
        saveAction.clear();
        setEditingId(src.sourceId);
        setEditForm({
            sourceType: src.sourceType,
            category: src.category,
            url: src.url,
            apiKey: '',
            enabled: src.enabled,
            fetchIntervalMin: src.fetchIntervalMin,
            configJson: src.configJson || '',
        });
    };

    const handleUpdate = (sourceId: string) => {
        if (!sourcesQuery.isSuccess || sourcesQuery.isFetching || editingId !== sourceId) return;
        void saveAction.run(async () => {
            requireApiSuccess(await adminNewsApi.updateSource(sourceId, { ...editForm }), '뉴스 소스를 수정하지 못했습니다.');
            setEditingId(null);
            await sourcesQuery.refetch();
            return '뉴스 소스를 수정했습니다.';
        }, '뉴스 소스를 수정하지 못했습니다.');
    };

    const handleDelete = () => {
        if (!deleteTarget || !sourcesQuery.isSuccess) return;
        const sourceId = deleteTarget;
        void deleteAction.run(async () => {
            requireApiSuccess(await adminNewsApi.deleteSource(sourceId), '뉴스 소스를 삭제하지 못했습니다.');
            setDeleteTarget(null);
            void sourcesQuery.refetch();
            return `${sourceId} 소스를 삭제했습니다.`;
        }, '뉴스 소스를 삭제하지 못했습니다.');
    };

    const handleFetchNow = (sourceId: string) => {
        if (!sourcesQuery.isSuccess) return;
        void fetchAction.run(async () => {
            setFetchingId(sourceId);
            try {
                const res = requireApiSuccess(await adminNewsApi.fetchNow(sourceId), '뉴스를 수집하지 못했습니다.');
                await sourcesQuery.refetch();
                if (showCache) void cacheQuery.refetch();
                return String(res.data?.message ?? '뉴스 수집을 완료했습니다.');
            } finally {
                setFetchingId(null);
            }
        }, '뉴스를 수집하지 못했습니다.');
    };

    const typeColor: Record<string, string> = {
        CRYPTOPANIC: 'bg-orange-100 text-orange-800 dark:bg-orange-950 dark:text-orange-300',
        RSS: 'bg-blue-100 text-blue-800 dark:bg-blue-950 dark:text-blue-300',
        COINGECKO: 'bg-green-100 text-green-800 dark:bg-green-950 dark:text-green-300',
    };

    const catColor: Record<string, string> = {
        crypto: 'bg-yellow-100 text-yellow-800 dark:bg-yellow-950 dark:text-yellow-300',
        economy: 'bg-purple-100 text-purple-800 dark:bg-purple-950 dark:text-purple-300',
        technology: 'bg-cyan-100 text-cyan-800 dark:bg-cyan-950 dark:text-cyan-300',
        general: 'bg-slate-100 text-slate-700 dark:bg-slate-700 dark:text-slate-200',
    };

    return (
        <div className="min-w-0 space-y-6 [overflow-wrap:anywhere] text-[#191f28] dark:text-[#f3f5f8]">
            <PageHeader
                title="뉴스 소스 관리"
                badge={<Newspaper aria-hidden="true" className="w-5 h-5 text-[#3182f6] dark:text-[#4b94ff]" />}
                actions={<>
                    <a href="/admin/health-check#data-quality-observation" className="rounded-xl bg-[#f2f4f6] px-3 py-2 text-sm font-semibold text-[#4e5968] underline underline-offset-2 hover:bg-[#e5e8eb] dark:bg-[#20232d] dark:text-[#c9ced6] dark:hover:bg-[#282c38]">데이터 품질·수집 상태</a>
                    <button
                        onClick={() => setShowCache(!showCache)}
                        className="flex flex-wrap items-center gap-2 px-3 py-2 bg-[#f2f4f6] hover:bg-[#e5e8eb] dark:bg-[#20232d] dark:hover:bg-[#282c38] text-[#4e5968] dark:text-[#c9ced6] rounded-xl font-semibold text-sm transition-colors"
                    >
                        <Eye className="w-4 h-4" />
                        캐시 보기
                    </button>
                    <button
                        disabled={!sourcesQuery.isSuccess || saveAction.pending}
                        onClick={() => { saveAction.clear(); setShowAddForm(!showAddForm); }}
                        className="flex flex-wrap items-center gap-2 px-3 py-2 rounded-xl bg-[#3182f6] hover:bg-[#1b64da] text-white font-semibold text-sm transition-colors"
                    >
                        <Plus className="w-4 h-4" />
                        소스 추가
                    </button>
                </>}
            />

            {saveAction.feedback && <AdminFeedback {...saveAction.feedback} />}
            {deleteAction.feedback?.ok && <AdminFeedback {...deleteAction.feedback} />}
            {fetchAction.feedback && <AdminFeedback {...fetchAction.feedback} />}

            {/* 추가 폼 */}
            {showAddForm && sourcesQuery.isSuccess && (
                <div className="rounded-2xl bg-white dark:bg-[#181a21] border border-[#e5e8eb]/80 dark:border-[#282c38] shadow-[0_2px_12px_rgba(15,23,42,0.03)] p-5 space-y-4">
                    <h2 className="text-lg font-semibold text-indigo-800 dark:text-indigo-300">새 뉴스 소스</h2>
                    <fieldset disabled={saveAction.pending} className="grid min-w-0 grid-cols-1 sm:grid-cols-2 gap-4">
                        <div>
                            <label className="block text-xs text-slate-600 dark:text-slate-300 mb-1">소스 ID *</label>
                            <input
                                className="w-full min-w-0 bg-slate-50 dark:bg-slate-950 placeholder:text-slate-600 dark:placeholder:text-slate-300 border border-slate-500 rounded-lg px-3 py-2 text-sm focus:outline-none focus:border-indigo-500"
                                placeholder="예: my_rss_feed"
                                value={form.sourceId}
                                onChange={e => setForm(p => ({ ...p, sourceId: e.target.value }))}
                            />
                        </div>
                        <div>
                            <label className="block text-xs text-slate-600 dark:text-slate-300 mb-1">소스 타입</label>
                            <select
                                className="w-full min-w-0 bg-slate-50 dark:bg-slate-950 placeholder:text-slate-600 dark:placeholder:text-slate-300 border border-slate-500 rounded-lg px-3 py-2 text-sm focus:outline-none focus:border-indigo-500"
                                value={form.sourceType}
                                onChange={e => setForm(p => ({ ...p, sourceType: e.target.value }))}
                            >
                                {SOURCE_TYPES.map(t => <option key={t}>{t}</option>)}
                            </select>
                        </div>
                        <div>
                            <label className="block text-xs text-slate-600 dark:text-slate-300 mb-1">카테고리</label>
                            <select
                                className="w-full min-w-0 bg-slate-50 dark:bg-slate-950 placeholder:text-slate-600 dark:placeholder:text-slate-300 border border-slate-500 rounded-lg px-3 py-2 text-sm focus:outline-none focus:border-indigo-500"
                                value={form.category}
                                onChange={e => setForm(p => ({ ...p, category: e.target.value }))}
                            >
                                {CATEGORIES.map(c => <option key={c}>{c}</option>)}
                            </select>
                        </div>
                        <div>
                            <label className="block text-xs text-slate-600 dark:text-slate-300 mb-1">수집 간격 (분)</label>
                            <input
                                type="number"
                                className="w-full min-w-0 bg-slate-50 dark:bg-slate-950 placeholder:text-slate-600 dark:placeholder:text-slate-300 border border-slate-500 rounded-lg px-3 py-2 text-sm focus:outline-none focus:border-indigo-500"
                                value={form.fetchIntervalMin}
                                onChange={e => setForm(p => ({ ...p, fetchIntervalMin: Number(e.target.value) }))}
                            />
                        </div>
                        <div className="sm:col-span-2">
                            <label className="block text-xs text-slate-600 dark:text-slate-300 mb-1">URL</label>
                            <input
                                className="w-full min-w-0 bg-slate-50 dark:bg-slate-950 placeholder:text-slate-600 dark:placeholder:text-slate-300 border border-slate-500 rounded-lg px-3 py-2 text-sm focus:outline-none focus:border-indigo-500"
                                placeholder="https://..."
                                value={form.url}
                                onChange={e => setForm(p => ({ ...p, url: e.target.value }))}
                            />
                        </div>
                        <div>
                            <label className="block text-xs text-slate-600 dark:text-slate-300 mb-1">API Key (선택)</label>
                            <input
                                type="password"
                                className="w-full min-w-0 bg-slate-50 dark:bg-slate-950 placeholder:text-slate-600 dark:placeholder:text-slate-300 border border-slate-500 rounded-lg px-3 py-2 text-sm focus:outline-none focus:border-indigo-500"
                                value={form.apiKey}
                                onChange={e => setForm(p => ({ ...p, apiKey: e.target.value }))}
                            />
                        </div>
                        <div>
                            <label className="block text-xs text-slate-600 dark:text-slate-300 mb-1">추가 설정 JSON (선택)</label>
                            <input
                                className="w-full min-w-0 bg-slate-50 dark:bg-slate-950 placeholder:text-slate-600 dark:placeholder:text-slate-300 border border-slate-500 rounded-lg px-3 py-2 text-sm focus:outline-none focus:border-indigo-500"
                                placeholder='{"filter": "hot"}'
                                value={form.configJson}
                                onChange={e => setForm(p => ({ ...p, configJson: e.target.value }))}
                            />
                        </div>
                        <div className="flex flex-wrap items-center gap-2">
                            <input
                                type="checkbox"
                                id="new-enabled"
                                checked={form.enabled}
                                onChange={e => setForm(p => ({ ...p, enabled: e.target.checked }))}
                                className="w-4 h-4 accent-indigo-500"
                            />
                            <label htmlFor="new-enabled" className="text-sm">활성화</label>
                        </div>
                    </fieldset>
                    <div className="flex flex-wrap gap-2 justify-end">
                        <button
                            disabled={saveAction.pending}
                            onClick={() => { setShowAddForm(false); setForm({ ...defaultForm }); }}
                            className="flex items-center gap-1 px-4 py-2 bg-slate-100 hover:bg-slate-200 dark:bg-slate-800 dark:hover:bg-slate-700 rounded-lg text-sm"
                        >
                            <X className="w-3 h-3" /> 취소
                        </button>
                        <button
                            onClick={handleCreate}
                            disabled={saveAction.pending || sourcesQuery.isFetching}
                            className="flex items-center gap-1 px-4 py-2 rounded-xl bg-[#3182f6] hover:bg-[#1b64da] text-white font-semibold text-sm"
                        >
                            <Save className="w-3 h-3" /> 저장
                        </button>
                    </div>
                </div>
            )}

            {/* 소스 목록 */}
            {sourcesQuery.isError ? (
                <AdminFeedback message={apiErrorMessage(sourcesQuery.error, '뉴스 소스를 불러오지 못했습니다.')}
                    retry={() => void sourcesQuery.refetch()} retrying={sourcesQuery.isFetching} />
            ) : sourcesQuery.isPending ? (
                <div role="status" className="text-center py-12 text-slate-600 dark:text-slate-300">로딩 중...</div>
            ) : (
                <div className="space-y-3">
                    {sources.map(src => (
                        <div key={src.sourceId} className="rounded-2xl bg-white dark:bg-[#181a21] border border-[#e5e8eb]/80 dark:border-[#282c38] shadow-[0_2px_12px_rgba(15,23,42,0.03)] p-4">
                            {editingId === src.sourceId ? (
                                /* 편집 모드 */
                                <div className="space-y-3">
                                    <div className="flex flex-wrap items-center justify-between mb-2">
                                        <span className="font-semibold text-indigo-800 dark:text-indigo-300">{src.sourceId}</span>
                                        <div className="flex flex-wrap gap-2">
                                            <button aria-label="편집 취소" disabled={saveAction.pending} onClick={() => setEditingId(null)} className="p-1 hover:text-slate-900 dark:hover:text-slate-100 text-slate-600 dark:text-slate-300"><X className="w-4 h-4" /></button>
                                            <button aria-label="소스 저장" disabled={saveAction.pending || sourcesQuery.isFetching} onClick={() => handleUpdate(src.sourceId)} className="p-1 hover:text-green-800 dark:hover:text-green-300 text-green-800 dark:text-green-300"><Save className="w-4 h-4" /></button>
                                        </div>
                                    </div>
                                    <fieldset disabled={saveAction.pending} className="grid min-w-0 grid-cols-1 sm:grid-cols-2 gap-3">
                                        <div>
                                            <label className="block text-xs text-slate-600 dark:text-slate-300 mb-1">소스 타입</label>
                                            <select
                                                className="w-full min-w-0 bg-slate-50 dark:bg-slate-950 placeholder:text-slate-600 dark:placeholder:text-slate-300 border border-slate-500 rounded-lg px-3 py-2 text-sm"
                                                value={editForm.sourceType}
                                                onChange={e => setEditForm(p => ({ ...p, sourceType: e.target.value }))}
                                            >
                                                {SOURCE_TYPES.map(t => <option key={t}>{t}</option>)}
                                            </select>
                                        </div>
                                        <div>
                                            <label className="block text-xs text-slate-600 dark:text-slate-300 mb-1">카테고리</label>
                                            <select
                                                className="w-full min-w-0 bg-slate-50 dark:bg-slate-950 placeholder:text-slate-600 dark:placeholder:text-slate-300 border border-slate-500 rounded-lg px-3 py-2 text-sm"
                                                value={editForm.category}
                                                onChange={e => setEditForm(p => ({ ...p, category: e.target.value }))}
                                            >
                                                {CATEGORIES.map(c => <option key={c}>{c}</option>)}
                                            </select>
                                        </div>
                                        <div className="sm:col-span-2">
                                            <label className="block text-xs text-slate-600 dark:text-slate-300 mb-1">URL</label>
                                            <input
                                                className="w-full min-w-0 bg-slate-50 dark:bg-slate-950 placeholder:text-slate-600 dark:placeholder:text-slate-300 border border-slate-500 rounded-lg px-3 py-2 text-sm"
                                                value={editForm.url}
                                                onChange={e => setEditForm(p => ({ ...p, url: e.target.value }))}
                                            />
                                        </div>
                                        <div>
                                            <label className="block text-xs text-slate-600 dark:text-slate-300 mb-1">API Key (비어두면 유지)</label>
                                            <input
                                                type="password"
                                                className="w-full min-w-0 bg-slate-50 dark:bg-slate-950 placeholder:text-slate-600 dark:placeholder:text-slate-300 border border-slate-500 rounded-lg px-3 py-2 text-sm"
                                                value={editForm.apiKey}
                                                onChange={e => setEditForm(p => ({ ...p, apiKey: e.target.value }))}
                                            />
                                        </div>
                                        <div>
                                            <label className="block text-xs text-slate-600 dark:text-slate-300 mb-1">수집 간격 (분)</label>
                                            <input
                                                type="number"
                                                className="w-full min-w-0 bg-slate-50 dark:bg-slate-950 placeholder:text-slate-600 dark:placeholder:text-slate-300 border border-slate-500 rounded-lg px-3 py-2 text-sm"
                                                value={editForm.fetchIntervalMin}
                                                onChange={e => setEditForm(p => ({ ...p, fetchIntervalMin: Number(e.target.value) }))}
                                            />
                                        </div>
                                        <div className="sm:col-span-2">
                                            <label className="block text-xs text-slate-600 dark:text-slate-300 mb-1">추가 설정 JSON</label>
                                            <input
                                                className="w-full min-w-0 bg-slate-50 dark:bg-slate-950 placeholder:text-slate-600 dark:placeholder:text-slate-300 border border-slate-500 rounded-lg px-3 py-2 text-sm"
                                                value={editForm.configJson}
                                                onChange={e => setEditForm(p => ({ ...p, configJson: e.target.value }))}
                                            />
                                        </div>
                                        <div className="flex flex-wrap items-center gap-2">
                                            <input
                                                type="checkbox"
                                                checked={editForm.enabled}
                                                onChange={e => setEditForm(p => ({ ...p, enabled: e.target.checked }))}
                                                className="w-4 h-4 accent-indigo-500"
                                            />
                                            <span className="text-sm">활성화</span>
                                        </div>
                                    </fieldset>
                                </div>
                            ) : (
                                /* 보기 모드 */
                                <div className="flex flex-wrap items-start justify-between gap-4">
                                    <div className="basis-full sm:basis-auto flex-1 min-w-0">
                                        <div className="flex flex-wrap items-center gap-2 mb-1">
                                            <span className="font-semibold [overflow-wrap:anywhere]">{src.sourceId}</span>
                                            <span className={`text-xs px-2 py-0.5 rounded-full font-medium ${typeColor[src.sourceType] || 'bg-slate-100 text-slate-700 dark:bg-slate-700 dark:text-slate-200'}`}>
                                                {src.sourceType}
                                            </span>
                                            <span className={`text-xs px-2 py-0.5 rounded-full font-medium ${catColor[src.category] || 'bg-slate-100 text-slate-700 dark:bg-slate-700 dark:text-slate-200'}`}>
                                                {src.category}
                                            </span>
                                            {src.enabled
                                                ? <span className="flex items-center gap-1 text-xs text-green-800 dark:text-green-300"><CheckCircle className="w-3 h-3" />활성</span>
                                                : <span className="flex items-center gap-1 text-xs text-slate-600 dark:text-slate-300"><XCircle className="w-3 h-3" />비활성</span>
                                            }
                                            {!src.supported && <span className="text-xs bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300 px-2 py-0.5 rounded-full">구현 없음</span>}
                                            {src.apiKeyConfigured && <span className="text-xs bg-yellow-100 text-yellow-800 dark:bg-yellow-950 dark:text-yellow-300 px-2 py-0.5 rounded-full">API Key 설정됨</span>}
                                        </div>
                                        <p className="text-sm text-slate-600 dark:text-slate-300 truncate">{src.url}</p>
                                        <div className="flex flex-wrap items-center gap-4 mt-1 text-xs text-slate-600 dark:text-slate-300">
                                            <span className="flex items-center gap-1"><Clock className="w-3 h-3" />{src.fetchIntervalMin}분마다 수집</span>
                                            {src.lastFetchedAt && <span>마지막 수집: {new Date(src.lastFetchedAt).toLocaleString('ko-KR')}</span>}
                                        </div>
                                    </div>
                                    <div className="flex items-center gap-1 shrink-0">
                                        <button
                                            onClick={() => handleFetchNow(src.sourceId)}
                                            disabled={fetchAction.pending || saveAction.pending}
                                            title="지금 수집"
                                            className="p-2 rounded-lg text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 hover:text-blue-800 dark:hover:text-blue-300 transition-colors disabled:opacity-50"
                                        >
                                            <RefreshCw className={`w-4 h-4 ${fetchingId === src.sourceId ? 'animate-spin' : ''}`} />
                                        </button>
                                        <button
                                            disabled={saveAction.pending || deleteAction.pending}
                                            onClick={() => startEdit(src)}
                                            title="편집"
                                            className="p-2 rounded-lg text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 hover:text-yellow-800 dark:hover:text-yellow-300 transition-colors"
                                        >
                                            <Edit2 className="w-4 h-4" />
                                        </button>
                                        <button
                                            disabled={saveAction.pending || deleteAction.pending}
                                            onClick={() => { deleteAction.clear(); setDeleteTarget(src.sourceId); }}
                                            title="삭제"
                                            className="p-2 rounded-lg text-slate-600 dark:text-slate-300 hover:bg-red-100 dark:hover:bg-red-950 hover:text-red-800 dark:hover:text-red-300 transition-colors"
                                        >
                                            <Trash2 className="w-4 h-4" />
                                        </button>
                                    </div>
                                </div>
                            )}
                        </div>
                    ))}
                    {sources.length === 0 && (
                        <div className="text-center py-12 text-slate-600 dark:text-slate-300">
                            등록된 뉴스 소스가 없습니다.
                        </div>
                    )}
                </div>
            )}

            {/* 뉴스 캐시 뷰어 */}
            {showCache && (
                <div className="rounded-2xl bg-white dark:bg-[#181a21] border border-[#e5e8eb]/80 dark:border-[#282c38] shadow-[0_2px_12px_rgba(15,23,42,0.03)] p-5 space-y-4">
                    <div className="flex flex-wrap items-center justify-between">
                        <h2 className="text-lg font-semibold text-indigo-800 dark:text-indigo-300">뉴스 캐시</h2>
                        <div className="flex flex-wrap items-center gap-2">
                            <select
                                className="bg-slate-50 dark:bg-slate-950 placeholder:text-slate-600 dark:placeholder:text-slate-300 border border-slate-500 rounded-lg px-3 py-1.5 text-sm"
                                value={cacheCategory}
                                onChange={e => setCacheCategory(e.target.value)}
                            >
                                <option value="">전체</option>
                                {CATEGORIES.map(c => <option key={c} value={c}>{c}</option>)}
                            </select>
                            <button
                                aria-label="뉴스 캐시 새로고침" onClick={() => void cacheQuery.refetch()} disabled={cacheQuery.isFetching}
                                className="p-1.5 rounded-lg bg-slate-100 hover:bg-slate-200 dark:bg-slate-800 dark:hover:bg-slate-700 transition-colors"
                            >
                                <RefreshCw className={`w-4 h-4 ${cacheQuery.isFetching ? 'animate-spin' : ''}`} />
                            </button>
                        </div>
                    </div>
                    {cacheQuery.isError ? (
                        <AdminFeedback message={apiErrorMessage(cacheQuery.error, '뉴스 캐시를 불러오지 못했습니다.')}
                            retry={() => void cacheQuery.refetch()} retrying={cacheQuery.isFetching} />
                    ) : cacheQuery.isPending ? (
                        <div role="status" className="text-center py-8 text-slate-600 dark:text-slate-300">로딩 중...</div>
                    ) : (
                        <div className="space-y-2 max-h-96 overflow-y-auto">
                            {cacheItems.map(item => {
                                const safeUrl = safeExternalUrl(item.url);
                                return (
                                <div key={item.id} className="bg-slate-100 dark:bg-slate-800 rounded-lg p-3">
                                    <div className="flex flex-wrap items-start justify-between gap-2">
                                        <div className="flex-1 min-w-0">
                                            {safeUrl ? (
                                                <a
                                                    href={safeUrl}
                                                    target="_blank"
                                                    rel="noopener noreferrer"
                                                    className="text-sm font-medium text-slate-700 dark:text-slate-200 hover:text-indigo-800 dark:hover:text-indigo-300 line-clamp-2"
                                                >
                                                    {item.title}
                                                </a>
                                            ) : (
                                                <span className="text-sm font-medium text-slate-700 dark:text-slate-200 line-clamp-2">
                                                    {item.title}
                                                </span>
                                            )}
                                            {item.originalSummary && (
                                                <p className="text-xs text-slate-600 dark:text-slate-300 mt-1 line-clamp-2">{item.originalSummary}</p>
                                            )}
                                            <div className="flex flex-wrap items-center gap-3 mt-1 text-xs text-slate-600 dark:text-slate-300">
                                                <span>{item.sourceId}</span>
                                                <span className={`px-1.5 py-0.5 rounded ${catColor[item.category] || 'bg-slate-100 text-slate-700 dark:bg-slate-700 dark:text-slate-200'}`}>{item.category}</span>
                                                <span>{new Date(item.publishedAt).toLocaleString('ko-KR')}</span>
                                            </div>
                                        </div>
                                        {item.isSummarized && (
                                            <span className="shrink-0 text-xs bg-green-100 text-green-800 dark:bg-green-950 dark:text-green-300 px-2 py-0.5 rounded-full">요약됨</span>
                                        )}
                                    </div>
                                </div>
                                );
                            })}
                            {cacheItems.length === 0 && (
                                <div className="text-center py-8 text-slate-600 dark:text-slate-300">캐시된 뉴스가 없습니다.</div>
                            )}
                        </div>
                    )}
                </div>
            )}
            {deleteTarget && (
                <AccessibleDialog title="뉴스 소스 삭제 확인" busy={deleteAction.pending} onClose={() => setDeleteTarget(null)}>
                    <p className="text-sm break-all">{deleteTarget} 소스를 삭제하시겠습니까?</p>
                    {deleteAction.feedback && !deleteAction.feedback.ok && (
                        <div className="mt-3"><AdminFeedback {...deleteAction.feedback} /></div>
                    )}
                    <div className="mt-4 flex flex-wrap justify-end gap-2">
                        <button type="button" disabled={deleteAction.pending} onClick={() => setDeleteTarget(null)}
                            className="rounded-lg bg-slate-100 px-4 py-2 dark:bg-slate-800">취소</button>
                        <button type="button" disabled={deleteAction.pending || !sourcesQuery.isSuccess} onClick={handleDelete}
                            className="rounded-lg bg-red-700 px-4 py-2 text-white hover:bg-red-800">
                            {deleteAction.pending ? '삭제 중...' : '삭제'}
                        </button>
                    </div>
                </AccessibleDialog>
            )}
        </div>
    );
}
