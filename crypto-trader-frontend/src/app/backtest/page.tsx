'use client';

import { useState, useMemo, useRef } from 'react';
import { useBacktests, useDeleteBacktest, useBulkDeleteBacktests, useStrategies } from '@/hooks';
import { DeleteBacktestDialog } from '@/components/backtest/DeleteBacktestDialog';
import { InlineQueryError } from '@/components/InlineQueryError';
import Link from 'next/link';
import { Plus, Trash2, ChevronUp, ChevronDown, ChevronsUpDown, Download } from 'lucide-react';
import { format } from 'date-fns';
import { BacktestExperimentBadges } from '@/components/backtest/BacktestExperimentBadges';
import { BacktestExperimentFilterSelect } from '@/components/backtest/BacktestExperimentFilterSelect';
import { ResearchStrategyBadges } from '@/components/backtest/ResearchStrategyBadges';
import { csvExportApi } from '@/lib/api';
import { matchesBacktestExperimentFilter, type BacktestExperimentFilter } from '@/lib/backtestExperimentBadges';

type SortKey = 'createdAt' | 'totalReturn' | 'winRate' | 'maxDrawdown';
type SortDir = 'asc' | 'desc';

function SortIcon({ col, sortKey, sortDir }: { col: SortKey; sortKey: SortKey; sortDir: SortDir }) {
    if (col !== sortKey) return <ChevronsUpDown className="w-3 h-3 opacity-30 inline ml-0.5" />;
    return sortDir === 'asc'
        ? <ChevronUp className="w-3 h-3 inline ml-0.5" />
        : <ChevronDown className="w-3 h-3 inline ml-0.5" />;
}

export default function BacktestListPage() {
    const { data: backtests = [], isLoading, isError, isFetching, refetch } = useBacktests();
    const { data: strategyCatalog = [] } = useStrategies();
    const deleteBacktest = useDeleteBacktest();
    const bulkDeleteBacktests = useBulkDeleteBacktests();

    const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());
    const [filterStrategy, setFilterStrategy] = useState('');
    const [filterCoin, setFilterCoin] = useState('');
    const [filterRunId, setFilterRunId] = useState('');
    const [experimentFilter, setExperimentFilter] = useState<BacktestExperimentFilter>('ALL');
    const [sortKey, setSortKey] = useState<SortKey>('createdAt');
    const [sortDir, setSortDir] = useState<SortDir>('desc');

    const strategies = useMemo(() => [...new Set(backtests.map(b => b.strategyType))].sort(), [backtests]);
    const coins = useMemo(() => [...new Set(backtests.map(b => b.coinPair))].sort(), [backtests]);

    const filtered = useMemo(() => {
        let list = backtests;
        if (filterStrategy) list = list.filter(b => b.strategyType === filterStrategy);
        if (filterCoin) list = list.filter(b => b.coinPair === filterCoin);
        if (filterRunId) list = list.filter(b => String(b.id).includes(filterRunId.trim()));
        if (experimentFilter !== 'ALL') {
            list = list.filter(b => matchesBacktestExperimentFilter(b, experimentFilter));
        }
        return [...list].sort((a, b) => {
            let av: number, bv: number;
            if (sortKey === 'createdAt') {
                av = new Date(a.createdAt).getTime();
                bv = new Date(b.createdAt).getTime();
            } else {
                av = Number(a.metrics?.[sortKey] ?? 0);
                bv = Number(b.metrics?.[sortKey] ?? 0);
            }
            return sortDir === 'asc' ? av - bv : bv - av;
        });
    }, [backtests, filterStrategy, filterCoin, filterRunId, experimentFilter, sortKey, sortDir]);

    function toggleSort(key: SortKey) {
        if (sortKey === key) setSortDir(d => d === 'asc' ? 'desc' : 'asc');
        else { setSortKey(key); setSortDir('desc'); }
    }

    const allIds = filtered.map((bt) => bt.id);
    const isAllSelected = allIds.length > 0 && allIds.every((id) => selectedIds.has(id));
    const isSomeSelected = selectedIds.size > 0;

    function toggleSelectAll() {
        if (isAllSelected) {
            setSelectedIds(new Set());
        } else {
            setSelectedIds(new Set(allIds));
        }
    }

    function toggleSelect(id: string) {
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

    const [deletion, setDeletion] = useState<{ ids: string[]; bulk: boolean } | null>(null);
    const headingRef = useRef<HTMLHeadingElement>(null);
    const deleteLock = useRef(false);
    const [deleting, setDeleting] = useState(false);
    const [deleteError, setDeleteError] = useState('');
    const [csvError, setCsvError] = useState('');
    const csvLock = useRef(false);

    async function confirmDelete() {
        if (!deletion || deleteLock.current) return;
        deleteLock.current = true;
        setDeleting(true);
        setDeleteError('');
        try {
            if (deletion.bulk) await bulkDeleteBacktests.mutateAsync(deletion.ids);
            else await deleteBacktest.mutateAsync(deletion.ids[0]);
            setSelectedIds(prev => new Set([...prev].filter(id => !deletion.ids.includes(id))));
        } catch {
            setDeleteError('삭제 중 오류가 발생했습니다. 다시 시도해 주세요.');
        } finally {
            deleteLock.current = false;
            setDeleting(false);
            setDeletion(null);
        }
    }

    const [csvLoading, setCsvLoading] = useState<string | null>(null);

    async function handleCsvDownload(type: 'history' | 'trades') {
        if (csvLock.current) return;
        csvLock.current = true;
        setCsvError('');
        setCsvLoading(type);
        try {
            if (type === 'history') await csvExportApi.backtestHistory();
            else await csvExportApi.backtestTrades();
        } catch {
            setCsvError('CSV 다운로드 중 오류가 발생했습니다.');
        } finally {
            csvLock.current = false;
            setCsvLoading(null);
        }
    }


    return (
        <div className="space-y-6 animate-in fade-in duration-500">
            <div className="flex items-center justify-between flex-wrap gap-3">
                <div>
                    <h1 ref={headingRef} tabIndex={-1} className="text-xl sm:text-2xl font-extrabold tracking-tight text-[#191f28] dark:text-[#f3f5f8] focus:outline-none">백테스트 이력</h1>
                    <p className="mt-1 text-xs sm:text-[13px] text-[#8b95a1]">과거 시뮬레이션 결과 목록입니다.</p>
                </div>
                <div className="flex flex-wrap items-center gap-3">
                    {isSomeSelected && (
                        <button
                            onClick={() => setDeletion({ ids: [...selectedIds], bulk: true })}
                            disabled={deleting || isError}
                            className="flex items-center gap-2 bg-red-700 hover:bg-red-800 disabled:opacity-50 disabled:cursor-not-allowed text-white font-semibold py-2.5 px-4 rounded-xl shadow-sm hover:shadow-md transition-all active:scale-[0.98] text-sm"
                        >
                            <Trash2 className="w-4 h-4" />
                            선택 삭제 ({selectedIds.size})
                        </button>
                    )}
                    <button
                        onClick={() => handleCsvDownload('history')}
                        disabled={csvLoading !== null}
                        className="flex items-center gap-2 bg-emerald-700 hover:bg-emerald-800 disabled:opacity-50 disabled:cursor-not-allowed text-white font-semibold py-2.5 px-4 rounded-xl shadow-sm hover:shadow-md transition-all active:scale-[0.98] text-sm"
                        title="백테스트 이력 CSV 다운로드"
                    >
                        <Download className="w-4 h-4" />
                        {csvLoading === 'history' ? '다운로드 중...' : '이력 CSV'}
                    </button>
                    <button
                        onClick={() => handleCsvDownload('trades')}
                        disabled={csvLoading !== null}
                        className="flex items-center gap-2 bg-teal-700 hover:bg-teal-800 disabled:opacity-50 disabled:cursor-not-allowed text-white font-semibold py-2.5 px-4 rounded-xl shadow-sm hover:shadow-md transition-all active:scale-[0.98] text-sm"
                        title="전체 거래 내역 CSV 다운로드"
                    >
                        <Download className="w-4 h-4" />
                        {csvLoading === 'trades' ? '다운로드 중...' : '거래 CSV'}
                    </button>
                    <Link
                        href="/backtest/new"
                        className="flex items-center gap-2 bg-indigo-700 hover:bg-indigo-800 text-white font-semibold py-2.5 px-5 rounded-xl shadow-sm hover:shadow-md transition-all active:scale-[0.98]"
                    >
                        <Plus className="w-4 h-4" />
                        새 백테스트
                    </Link>
                </div>
            </div>

            {deletion && <DeleteBacktestDialog focusFallback={headingRef} busy={deleting}
                message={deletion.bulk ? `선택한 ${deletion.ids.length}개의 백테스트를 삭제하시겠습니까?` : '이 백테스트를 삭제하시겠습니까?'}
                onClose={() => { if (!deleteLock.current) setDeletion(null); }} onDelete={confirmDelete} />}
            {deleteError && <p role="alert" className="rounded-lg bg-rose-50 p-3 text-sm text-rose-900 dark:bg-rose-950 dark:text-rose-200">{deleteError}</p>}
            {csvError && <p role="alert" className="rounded-lg bg-rose-50 p-3 text-sm text-rose-900 dark:bg-rose-950 dark:text-rose-200">{csvError}</p>}

            {/* 필터 바 */}
            {!isLoading && !isError && backtests.length > 0 && (
                <div className="flex flex-wrap items-center gap-3 rounded-2xl border border-[#e5e8eb]/80 bg-white p-3 dark:border-[#282c38] dark:bg-[#181a21]">
                    <select
                        aria-label="전략 필터"
                        value={filterStrategy}
                        onChange={e => setFilterStrategy(e.target.value)}
                        className="max-w-full px-3 py-2 text-sm bg-[#f9fafb] dark:bg-[#101115] border border-[#e5e8eb] dark:border-[#282c38] rounded-xl text-[#191f28] dark:text-[#f3f5f8] focus:outline-none focus:ring-2 focus:ring-[#3182f6]/40"
                    >
                        <option value="">전체 전략</option>
                        {strategies.map(s => <option key={s} value={s}>{s}</option>)}
                    </select>
                    {filterStrategy && <ResearchStrategyBadges strategy={strategyCatalog.find(s => s.name === filterStrategy)} />}
                    <select
                        aria-label="코인 필터"
                        value={filterCoin}
                        onChange={e => setFilterCoin(e.target.value)}
                        className="max-w-full px-3 py-2 text-sm bg-[#f9fafb] dark:bg-[#101115] border border-[#e5e8eb] dark:border-[#282c38] rounded-xl text-[#191f28] dark:text-[#f3f5f8] focus:outline-none focus:ring-2 focus:ring-[#3182f6]/40"
                    >
                        <option value="">전체 코인</option>
                        {coins.map(c => <option key={c} value={c}>{c}</option>)}
                    </select>
                    <BacktestExperimentFilterSelect
                        value={experimentFilter}
                        onChange={setExperimentFilter}
                        className="py-2 text-sm"
                    />
                    <input
                        type="text"
                        value={filterRunId}
                        onChange={e => setFilterRunId(e.target.value)}
                        placeholder="ID 검색"
                        aria-label="백테스트 ID 검색"
                        className="w-24 placeholder:text-slate-600 dark:placeholder:text-slate-300 px-3 py-2 text-sm bg-[#f9fafb] dark:bg-[#101115] border border-[#e5e8eb] dark:border-[#282c38] rounded-xl text-[#191f28] dark:text-[#f3f5f8] focus:outline-none focus:ring-2 focus:ring-[#3182f6]/40"
                    />
                    {(filterStrategy || filterCoin || filterRunId || experimentFilter !== 'ALL') && (
                        <button
                            onClick={() => {
                                setFilterStrategy('');
                                setFilterCoin('');
                                setFilterRunId('');
                                setExperimentFilter('ALL');
                            }}
                            className="text-xs text-slate-600 dark:text-slate-300 hover:text-slate-600 dark:hover:text-slate-300"
                        >
                            필터 초기화
                        </button>
                    )}
                    <span className="ml-auto text-xs text-slate-600 dark:text-slate-300">
                        {filtered.length} / {backtests.length}건
                    </span>
                </div>
            )}

            <div className="bg-white dark:bg-[#181a21] rounded-2xl shadow-[0_2px_12px_rgba(15,23,42,0.03)] border border-[#e5e8eb]/80 dark:border-[#282c38] overflow-hidden">
                {isError ? (
                    <InlineQueryError message="백테스트 이력을 불러오지 못했습니다." retry={() => refetch()} fetching={isFetching} />
                ) : isLoading ? (
                    <div className="p-12 text-center text-slate-600 dark:text-slate-300 flex flex-col items-center gap-3">
                        <div className="w-6 h-6 border-2 border-indigo-500 border-t-transparent rounded-full animate-spin"></div>
                        <span>목록을 불러오는 중...</span>
                    </div>
                ) : backtests.length === 0 ? (
                    <div className="p-12 text-center text-slate-600 dark:text-slate-300 bg-slate-50/30 dark:bg-slate-800/30">
                        기록이 없습니다. 첫 백테스트를 실행해보세요.
                    </div>
                ) : filtered.length === 0 ? (
                    <div className="p-12 text-center text-slate-600 dark:text-slate-300 bg-slate-50/30 dark:bg-slate-800/30">
                        필터 조건에 맞는 이력이 없습니다.
                    </div>
                ) : (
                    <div className="overflow-x-auto focus-visible:outline focus-visible:-outline-offset-2" role="region" tabIndex={0} aria-label="백테스트 이력 표">
                        <table className="w-full whitespace-nowrap text-sm text-left">
                            <thead className="bg-slate-50/80 dark:bg-slate-800/80 text-slate-600 dark:text-slate-300 font-semibold border-b border-slate-200 dark:border-slate-700 uppercase text-xs tracking-wider">
                                <tr>
                                    <th className="px-4 py-4">
                                        <input
                                            type="checkbox"
                                            checked={isAllSelected}
                                            onChange={toggleSelectAll}
                                            className="w-4 h-4 rounded border-slate-300 dark:border-slate-600 text-indigo-800 dark:text-indigo-200 cursor-pointer"
                                            aria-label="전체 선택"
                                        />
                                    </th>
                                    <th className="px-4 py-4 text-right">#</th>
                                    <th className="px-6 py-4">상태</th>
                                    <th className="px-6 py-4">전략 유형</th>
                                    <th className="px-6 py-4">페어 / 타임프레임</th>
                                    <th className="px-6 py-4 text-right cursor-pointer select-none hover:text-slate-700 dark:hover:text-slate-200" aria-sort={sortKey === 'totalReturn' ? (sortDir === 'asc' ? 'ascending' : 'descending') : 'none'}>
                                        <button type="button" onClick={() => toggleSort('totalReturn')}>수익률 <SortIcon col="totalReturn" sortKey={sortKey} sortDir={sortDir} /></button>
                                    </th>
                                    <th className="px-6 py-4 text-right cursor-pointer select-none hover:text-slate-700 dark:hover:text-slate-200" aria-sort={sortKey === 'winRate' ? (sortDir === 'asc' ? 'ascending' : 'descending') : 'none'}>
                                        <button type="button" onClick={() => toggleSort('winRate')}>승률 <SortIcon col="winRate" sortKey={sortKey} sortDir={sortDir} /></button>
                                    </th>
                                    <th className="px-6 py-4 text-right cursor-pointer select-none hover:text-slate-700 dark:hover:text-slate-200" aria-sort={sortKey === 'maxDrawdown' ? (sortDir === 'asc' ? 'ascending' : 'descending') : 'none'}>
                                        <button type="button" onClick={() => toggleSort('maxDrawdown')}>MDD <SortIcon col="maxDrawdown" sortKey={sortKey} sortDir={sortDir} /></button>
                                    </th>
                                    <th className="px-6 py-4 cursor-pointer select-none hover:text-slate-700 dark:hover:text-slate-200" aria-sort={sortKey === 'createdAt' ? (sortDir === 'asc' ? 'ascending' : 'descending') : 'none'}>
                                        <button type="button" onClick={() => toggleSort('createdAt')}>실행 일시 <SortIcon col="createdAt" sortKey={sortKey} sortDir={sortDir} /></button>
                                    </th>
                                    <th className="px-4 py-4"></th>
                                </tr>
                            </thead>
                            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                                {filtered.map((bt) => (
                                    <tr
                                        key={bt.id}
                                        className="hover:bg-slate-50 dark:hover:bg-slate-800 transition-colors group"
                                    >
                                        <td className="px-4 py-4">
                                            <input
                                                type="checkbox"
                                                checked={selectedIds.has(bt.id)}
                                                onChange={() => toggleSelect(bt.id)}
                                                className="w-4 h-4 rounded border-slate-300 dark:border-slate-600 text-indigo-800 dark:text-indigo-200 cursor-pointer"
                                                aria-label={`${bt.strategyType} 선택`}
                                            />
                                        </td>
                                        <td className="px-4 py-4 text-right font-mono text-xs text-slate-600 dark:text-slate-300">
                                            {bt.id}
                                        </td>
                                        <td className="px-6 py-4">
                                            <span className={`px-2.5 py-1 text-[10px] font-bold tracking-widest uppercase rounded-full border ${bt.status === 'COMPLETED'
                                                ? 'border-emerald-600 bg-emerald-50 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200'
                                                : bt.status === 'RUNNING'
                                                    ? 'border-blue-600 bg-blue-50 text-blue-800 dark:bg-blue-950 dark:text-blue-200'
                                                    : 'border-rose-600 bg-rose-50 text-rose-800 dark:bg-rose-950 dark:text-rose-200'}`}>
                                                {bt.status}
                                            </span>
                                        </td>
                                        <td className="px-6 py-4 font-bold text-slate-800 dark:text-slate-100">
                                            <Link href={`/backtest/${bt.id}`} className="hover:text-indigo-800 dark:hover:text-indigo-200 transition-colors flex items-center gap-1.5">
                                                {bt.strategyType}
                                            </Link>
                                            <BacktestExperimentBadges result={bt} />
                                        </td>
                                        <td className="px-6 py-4">
                                            <div className="font-semibold text-slate-700 dark:text-slate-200">{bt.coinPair}</div>
                                            <div className="text-[11px] font-medium text-slate-600 dark:text-slate-300 mt-1 px-1.5 py-0.5 bg-slate-100 dark:bg-slate-800 rounded inline-block">
                                                {bt.timeframe}
                                            </div>
                                        </td>
                                        <td className="px-6 py-4 text-right">
                                            {bt.metrics ? (
                                                <span className={`font-bold text-base tracking-tight ${bt.metrics.totalReturn > 0 ? "text-rose-800 dark:text-rose-200" : "text-blue-800 dark:text-blue-200"}`}>
                                                    {bt.metrics.totalReturn > 0 ? '+' : ''}{Number(bt.metrics.totalReturn).toFixed(2)}%
                                                </span>
                                            ) : <span className="text-slate-600 dark:text-slate-300 text-sm">-</span>}
                                        </td>
                                        <td className="px-6 py-4 text-right text-slate-600 dark:text-slate-300 font-semibold">
                                            {bt.metrics ? `${Number(bt.metrics.winRate).toFixed(1)}%` : '-'}
                                        </td>
                                        <td className="px-6 py-4 text-right text-slate-600 dark:text-slate-300 font-semibold">
                                            {bt.metrics ? `${Number(bt.metrics.maxDrawdown).toFixed(2)}%` : '-'}
                                        </td>
                                        <td className="px-6 py-4 font-medium text-slate-600 dark:text-slate-300 text-[13px]">
                                            {format(new Date(bt.createdAt), 'yyyy.MM.dd HH:mm')}
                                        </td>
                                        <td className="px-4 py-4">
                                            <button
                                                onClick={() => setDeletion({ ids: [bt.id], bulk: false })}
                                                aria-label={`백테스트 #${bt.id} 삭제`}
                                                disabled={deleting || isError}
                                                title="삭제"
                                                className="p-1.5 rounded-lg text-slate-600 dark:text-slate-300 hover:text-red-800 dark:hover:text-red-200 hover:bg-red-50 dark:hover:bg-red-900/20 disabled:opacity-40 disabled:cursor-not-allowed transition-colors sm:opacity-0 group-hover:opacity-100 group-focus-within:opacity-100 [@media(pointer:coarse)]:opacity-100"
                                            >
                                                <Trash2 className="w-4 h-4" />
                                            </button>
                                        </td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </div>
                )}
            </div>
        </div>
    );
}
