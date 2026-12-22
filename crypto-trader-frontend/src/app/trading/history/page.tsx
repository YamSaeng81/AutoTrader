'use client';

import { useMemo, useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import Link from 'next/link';
import { History, TrendingUp, TrendingDown, Plus, Trash2, Loader2, AlertTriangle, Download } from 'lucide-react';
import { format } from 'date-fns';
import { tradingKeys, useTradingSessions, useDynamicSessions, useDeleteTradingSession } from '@/hooks';
import type { ApiResponse, DynamicSession, LiveTradingSession } from '@/lib/types';
import { getListViewState } from '@/lib/listViewState';
import { getHistoryDeleteBlock, historyErrorMessage, requireTradingSessions, sessionDeleteBlock } from '@/lib/tradingHistory';
import { csvExportApi } from '@/lib/api';
import { formatSignedPct, pnlBadgeClass, pnlKpiTone, pnlSign, signedPrefix } from '@/lib/pnlColor';
import { num } from '@/lib/sessionDetail/format';
import { parseWatchlist } from '@/lib/sessionDetail/model';
import { KpiMetricCard, PageHeader, SurfaceCard } from '@/components/ui/MinimalLayout';

const sessionStatusLabel: Record<string, string> = {
  CREATED: '대기',
  RUNNING: '운영 중',
  STOPPED: '정지',
  EMERGENCY_STOPPED: '비상 정지',
  DELETED: '삭제됨',
};

const sessionStatusStyle: Record<string, string> = {
  CREATED: 'bg-[#e8f3ff] text-[#3182f6] dark:bg-[#4b94ff]/15 dark:text-[#7db3ff]',
  RUNNING: 'bg-emerald-500/12 text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-300',
  STOPPED: 'bg-[#f2f4f6] text-[#4e5968] dark:bg-[#20232d] dark:text-[#b0b8c5]',
  EMERGENCY_STOPPED: 'bg-rose-500/12 text-rose-700 dark:bg-rose-500/15 dark:text-rose-300',
  DELETED: 'bg-[#f2f4f6] text-[#8b95a1] dark:bg-[#20232d] dark:text-[#8b95a1]',
};

type CsvKind = 'sessions' | 'positions';

interface UnifiedHistoryRow {
  rowKey: string;
  kind: 'LIVE' | 'DYNAMIC';
  id: number;
  tradingMode: string | null;
  strategyType: string;
  coinLabel: string;
  timeframe: string;
  initialCapital: number;
  totalAssetKrw: number;
  startedAt: string | null;
  stoppedAt: string | null;
  status: string;
  circuitBreakerReason: string | null;
  detailHref: string;
  liveSession: LiveTradingSession | null;
}

const ERROR_STYLE = 'rounded-2xl border border-rose-500/30 bg-rose-500/8 px-4 py-3 text-sm text-rose-800 dark:text-rose-200';

/** LIVE 세션과 DYNAMIC 세션을 통합 이력 행으로 정규화한다. */
function buildUnifiedRows(liveSessions: LiveTradingSession[], dynamicSessions: DynamicSession[]): UnifiedHistoryRow[] {
  const liveRows: UnifiedHistoryRow[] = liveSessions.map(s => ({
    rowKey: `LIVE-${s.id}`,
    kind: 'LIVE',
    id: s.id,
    tradingMode: s.sessionType ?? null,
    strategyType: s.strategyType,
    coinLabel: s.coinPair,
    timeframe: s.timeframe,
    initialCapital: s.initialCapital,
    totalAssetKrw: s.totalAssetKrw,
    startedAt: s.startedAt ?? null,
    stoppedAt: s.stoppedAt ?? null,
    status: s.status,
    circuitBreakerReason: s.circuitBreakerReason ?? null,
    detailHref: `/trading/${s.id}`,
    liveSession: s,
  }));

  const dynamicRows: UnifiedHistoryRow[] = dynamicSessions.map(s => {
    const id = Number(s.id);
    const init = num(s.initialCapital);
    const total = num(s.totalAssetKrw);
    const wl = parseWatchlist(s.watchlistJson);
    const watchLabel = wl.state === 'ok'
      ? `동적 · ${wl.coins.length}종목`
      : `동적 · 최대 ${num(s.targetWatchSize).ok ? String(s.targetWatchSize) : '?'}`;
    return {
      rowKey: `DYNAMIC-${id}`,
      kind: 'DYNAMIC',
      id,
      tradingMode: typeof s.tradingMode === 'string' ? s.tradingMode : null,
      strategyType: typeof s.strategyType === 'string' ? s.strategyType : '미확인',
      coinLabel: watchLabel,
      timeframe: typeof s.timeframe === 'string' ? s.timeframe : '?',
      initialCapital: init.ok ? init.v : 0,
      totalAssetKrw: total.ok ? total.v : 0,
      startedAt: typeof s.startedAt === 'string' ? s.startedAt : null,
      stoppedAt: typeof s.stoppedAt === 'string' ? s.stoppedAt : null,
      status: typeof s.status === 'string' ? s.status : 'UNKNOWN',
      circuitBreakerReason: typeof s.circuitBreakerReason === 'string' ? s.circuitBreakerReason : null,
      detailHref: `/trading/dynamic/${id}`,
      liveSession: null,
    };
  });

  // 운영 중 우선, 동일 상태면 최신 시작/ID 역순 정렬
  return [...dynamicRows, ...liveRows].sort((a, b) => {
    const aRun = a.status === 'RUNNING' ? 0 : 1;
    const bRun = b.status === 'RUNNING' ? 0 : 1;
    if (aRun !== bRun) return aRun - bRun;
    const aTime = a.startedAt ? new Date(a.startedAt).getTime() : 0;
    const bTime = b.startedAt ? new Date(b.startedAt).getTime() : 0;
    if (aTime !== bTime) return bTime - aTime;
    return b.id - a.id;
  });
}

export default function TradingHistoryPage() {
  const query = useTradingSessions({ strict: true });
  const dynamicQuery = useDynamicSessions();
  const liveSessions = query.data ?? [];
  const dynamicSessions = dynamicQuery.data ?? [];
  const unifiedRows = useMemo(
    () => buildUnifiedRows(liveSessions, dynamicSessions),
    [liveSessions, dynamicSessions],
  );

  const queryClient = useQueryClient();
  const deleteSession = useDeleteTradingSession();
  const [deletingId, setDeletingId] = useState<number | null>(null);
  const [csvLoading, setCsvLoading] = useState<CsvKind | null>(null);
  const [csvError, setCsvError] = useState<string | null>(null);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [confirmSession, setConfirmSession] = useState<LiveTradingSession | null>(null);
  const deleteDialog = useRef<HTMLDialogElement>(null);
  const csvPending = useRef(false);
  const deletePending = useRef(false);
  const [selectedIds, setSelectedIds] = useState<Set<number>>(new Set());
  const [showRunningOnly, setShowRunningOnly] = useState(true);
  const [kindFilter, setKindFilter] = useState<'ALL' | 'LIVE' | 'DYNAMIC'>('ALL');

  const displayedRows = useMemo(() => unifiedRows.filter(row => {
    if (showRunningOnly && row.status !== 'RUNNING') return false;
    if (kindFilter !== 'ALL' && row.kind !== kindFilter) return false;
    return true;
  }), [unifiedRows, showRunningOnly, kindFilter]);

  const selectableLiveRows = displayedRows.filter(r => r.kind === 'LIVE');

  const listState = getListViewState({
    total: query.data === undefined && dynamicQuery.data === undefined ? undefined : unifiedRows.length,
    visible: displayedRows.length,
    isError: query.isError && dynamicQuery.isError,
  });

  const queryError = query.isError && (
    <div className={ERROR_STYLE}>
      <p role="alert">실전매매(LIVE) 이력을 불러오지 못했습니다. {historyErrorMessage(query.error, '')}</p>
      {query.data && <p>마지막 성공 시각 {new Date(query.dataUpdatedAt).toLocaleString('ko-KR')} · 전체 세션</p>}
      <button type="button" disabled={query.isFetching} className="mt-2 font-semibold underline cursor-pointer" onClick={() => { void query.refetch(); }}>
        다시 시도
      </button>
    </div>
  );

  const dynamicError = dynamicQuery.isError && (
    <div className={ERROR_STYLE}>
      <p role="alert">동적 멀티코인(DYNAMIC) 이력을 불러오지 못했습니다.</p>
      <button type="button" disabled={dynamicQuery.isFetching} className="mt-2 font-semibold underline cursor-pointer" onClick={() => { void dynamicQuery.refetch(); }}>
        다시 시도
      </button>
    </div>
  );

  const toggleSelect = (id: number) => {
    setSelectedIds(prev => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };
  const allSelected = selectableLiveRows.length > 0
    && selectableLiveRows.every(s => selectedIds.has(s.id));
  const toggleSelectAll = () => {
    setSelectedIds(allSelected ? new Set() : new Set(selectableLiveRows.map(s => s.id)));
  };

  async function handleCsvDownload(type: CsvKind) {
    if (csvPending.current) return;
    csvPending.current = true;
    setCsvError(null);
    setCsvLoading(type);
    const ids = selectedIds.size > 0 ? [...selectedIds] : undefined;
    try {
      if (type === 'sessions') await csvExportApi.liveTradingSessions(ids);
      else await csvExportApi.liveTradingPositions(ids);
    } catch (error) {
      setCsvError(historyErrorMessage(error, 'CSV 다운로드 중 오류가 발생했습니다.'));
    } finally {
      csvPending.current = false;
      setCsvLoading(null);
    }
  }

  const runningSessions = unifiedRows.filter(s => s.status === 'RUNNING').length;
  const runningLiveCount = liveSessions.filter(s => s.status === 'RUNNING').length;
  const runningDynamicCount = dynamicSessions.filter(s => s.status === 'RUNNING').length;
  const stoppedSessions = unifiedRows.filter(s => s.status === 'STOPPED' || s.status === 'EMERGENCY_STOPPED').length;
  const totalPnl = unifiedRows.reduce((sum, s) => sum + (s.totalAssetKrw - s.initialCapital), 0);

  function openDeleteDialog(session: LiveTradingSession) {
    const dialog = deleteDialog.current;
    if (!dialog || dialog.open || deletePending.current || sessionDeleteBlock(session.sessionType, session.status)) return;
    setDeleteError(null);
    setConfirmSession(session);
    dialog.showModal();
  }

  /** 확인 시점의 쿼리 캐시를 검사한 뒤 기존 삭제 요청을 한 번만 보낸다. */
  async function confirmDelete() {
    if (!confirmSession || !deleteDialog.current?.open || deletePending.current) return;
    const id = confirmSession.id;
    deleteDialog.current.close();
    const latest = queryClient.getQueryState<ApiResponse<LiveTradingSession[]>>(tradingKeys.sessions());
    if (latest?.status !== 'success') {
      setDeleteError('최신 세션 상태를 확인할 수 없습니다. 이력을 새로고침해 주세요.');
      return;
    }

    deletePending.current = true;
    setDeletingId(id);
    try {
      const block = getHistoryDeleteBlock(requireTradingSessions(latest.data), id);
      if (block) {
        setDeleteError(block);
        return;
      }
      const response = await deleteSession.mutateAsync(id);
      if (!response.success) throw new Error(response.error?.message || '서버에서 삭제를 거절했습니다.');
    } catch (error) {
      setDeleteError(historyErrorMessage(error, '삭제 중 오류가 발생했습니다.'));
    } finally {
      deletePending.current = false;
      setDeletingId(null);
    }
  }

  if (listState === 'loading') {
    return (
      <div role="status" className="flex flex-col items-center justify-center py-20 text-[#8b95a1] gap-4">
        <Loader2 className="w-8 h-8 animate-spin text-[#3182f6]" />
        <p className="text-sm">이력 불러오는 중...</p>
      </div>
    );
  }

  if (listState === 'error') {
    return (
      <div className="space-y-4">
        <PageHeader title="실전매매 이력" backHref="/trading" backLabel="실전 매매" />
        {queryError}
        {dynamicError}
      </div>
    );
  }

  return (
    <div className="space-y-6 min-w-0">
      <PageHeader
        title="실전매매 이력"
        subtitle={`전체 ${unifiedRows.length}개 세션 (LIVE ${liveSessions.length} · DYNAMIC ${dynamicSessions.length}) · 운영 중 ${runningSessions}개`}
        backHref="/trading"
        backLabel="실전 매매 목록"
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {selectedIds.size > 0 && (
              <span className="flex items-center gap-2 text-xs text-[#4e5968] dark:text-[#b0b8c5]">
                <span className="rounded-full bg-[#e8f3ff] dark:bg-[#4b94ff]/15 px-2.5 py-1 font-semibold text-[#3182f6] dark:text-[#7db3ff]">
                  LIVE {selectedIds.size}개 선택
                </span>
                <button
                  type="button"
                  onClick={() => setSelectedIds(new Set())}
                  className="underline hover:text-[#191f28] dark:hover:text-white cursor-pointer"
                >
                  해제
                </button>
              </span>
            )}
            <button
              type="button"
              onClick={() => handleCsvDownload('sessions')}
              disabled={csvLoading !== null}
              className="inline-flex items-center gap-1.5 rounded-xl border border-[#e5e8eb] dark:border-[#282c38] bg-white dark:bg-[#181a21] px-3 py-2 text-xs font-semibold text-[#4e5968] dark:text-[#d1d6db] hover:bg-[#f2f4f6] dark:hover:bg-[#20232d] disabled:cursor-wait transition-colors cursor-pointer"
              title={selectedIds.size > 0 ? '선택 LIVE 세션 CSV 다운로드' : '전체 LIVE 세션 CSV 다운로드'}
            >
              <Download className="w-3.5 h-3.5" />
              {csvLoading === 'sessions' ? '다운로드 중…' : `LIVE 세션 CSV${selectedIds.size > 0 ? ` (${selectedIds.size})` : ''}`}
            </button>
            <button
              type="button"
              onClick={() => handleCsvDownload('positions')}
              disabled={csvLoading !== null}
              className="inline-flex items-center gap-1.5 rounded-xl border border-[#e5e8eb] dark:border-[#282c38] bg-white dark:bg-[#181a21] px-3 py-2 text-xs font-semibold text-[#4e5968] dark:text-[#d1d6db] hover:bg-[#f2f4f6] dark:hover:bg-[#20232d] disabled:cursor-wait transition-colors cursor-pointer"
              title={selectedIds.size > 0 ? '선택 LIVE 포지션 CSV 다운로드' : '전체 LIVE 포지션 CSV 다운로드'}
            >
              <Download className="w-3.5 h-3.5" />
              {csvLoading === 'positions' ? '다운로드 중…' : `포지션 CSV${selectedIds.size > 0 ? ` (${selectedIds.size})` : ''}`}
            </button>
            <Link
              href="/trading"
              className="inline-flex items-center gap-1.5 rounded-xl bg-[#3182f6] hover:bg-[#1b64da] px-4 py-2 text-xs font-bold text-white transition-colors"
            >
              <Plus className="w-3.5 h-3.5" />
              새 세션
            </Link>
          </div>
        }
      />

      {queryError}
      {dynamicError}
      {csvError && <p role="alert" className={ERROR_STYLE}>{csvError}</p>}
      {deleteError && <p role="alert" className={ERROR_STYLE}>{deleteError}</p>}

      {/* 요약 KPI 카드 */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        <KpiMetricCard label="전체 세션" value={`${unifiedRows.length}개`} sub={`LIVE ${liveSessions.length} · DYNAMIC ${dynamicSessions.length}`} />
        <KpiMetricCard label="운영 중" value={`${runningSessions}개`} sub={`고정 ${runningLiveCount} · 동적 ${runningDynamicCount}`} tone={runningSessions > 0 ? 'active' : 'neutral'} />
        <KpiMetricCard label="종료" value={`${stoppedSessions}개`} />
        <KpiMetricCard
          label="장부 누적 손익"
          value={`${signedPrefix(totalPnl)}${Math.round(totalPnl).toLocaleString('ko-KR')}원`}
          tone={pnlKpiTone(totalPnl)}
        />
      </div>

      {/* 필터 바 + 통합 테이블 */}
      <SurfaceCard padding="none" className="overflow-hidden">
        <div className="px-5 py-4 border-b border-[#f2f4f6] dark:border-[#222632] flex flex-wrap items-center justify-between gap-3">
          <div className="inline-flex rounded-xl bg-[#f2f4f6] dark:bg-[#20232d] p-1 gap-1" role="group" aria-label="세션 유형 필터">
            {([
              { id: 'ALL', label: `전체 (${unifiedRows.length})` },
              { id: 'LIVE', label: `LIVE (${liveSessions.length})` },
              { id: 'DYNAMIC', label: `DYNAMIC (${dynamicSessions.length})` },
            ] as const).map(f => (
              <button
                key={f.id}
                type="button"
                aria-pressed={kindFilter === f.id}
                onClick={() => setKindFilter(f.id)}
                className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors cursor-pointer ${
                  kindFilter === f.id
                    ? 'bg-white dark:bg-[#181a21] text-[#191f28] dark:text-white shadow-xs'
                    : 'text-[#8b95a1] hover:text-[#4e5968] dark:hover:text-[#d1d6db]'
                }`}
              >
                {f.label}
              </button>
            ))}
          </div>

          <label className="flex items-center gap-2 text-xs font-semibold text-[#4e5968] dark:text-[#b0b8c5] cursor-pointer select-none">
            <input
              type="checkbox"
              checked={showRunningOnly}
              onChange={e => setShowRunningOnly(e.target.checked)}
              className="size-4 cursor-pointer accent-[#3182f6]"
            />
            운영 중만 보기 <span className="text-[#8b95a1] tabular-nums">({runningSessions})</span>
          </label>
        </div>

        {listState === 'empty' ? (
          <div className="py-16 text-center">
            <History className="w-10 h-10 text-[#8b95a1] mx-auto mb-3" />
            <p className="text-sm text-[#8b95a1] font-medium">실전매매 이력이 없습니다.</p>
            <Link
              href="/trading"
              className="inline-flex items-center gap-1.5 mt-4 text-sm font-semibold text-[#3182f6] dark:text-[#4b94ff] hover:underline"
            >
              <Plus className="w-4 h-4" /> 첫 번째 세션 시작하기
            </Link>
          </div>
        ) : listState === 'filtered-empty' ? (
          <div className="py-16 text-center">
            <History className="w-10 h-10 text-[#8b95a1] mx-auto mb-3" />
            <p className="text-sm text-[#8b95a1] font-medium">조건에 맞는 세션이 없습니다.</p>
            <button
              type="button"
              onClick={() => { setShowRunningOnly(false); setKindFilter('ALL'); }}
              className="mt-3 text-sm font-semibold text-[#3182f6] dark:text-[#4b94ff] hover:underline cursor-pointer"
            >
              전체 세션 보기
            </button>
          </div>
        ) : (
          <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="실전매매 세션 표">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-[#f2f4f6] dark:border-[#222632] text-xs font-semibold text-[#8b95a1]">
                  <th className="px-4 py-3.5">
                    <input
                      type="checkbox"
                      checked={allSelected}
                      disabled={selectableLiveRows.length === 0}
                      onChange={toggleSelectAll}
                      aria-label="표시된 LIVE 세션 전체 선택 또는 해제"
                      className="size-4 cursor-pointer accent-[#3182f6] disabled:opacity-30"
                    />
                  </th>
                  <th className="text-left px-4 py-3.5">세션</th>
                  <th className="text-left px-4 py-3.5">전략</th>
                  <th className="text-left px-4 py-3.5">코인 / 감시</th>
                  <th className="text-left px-4 py-3.5">주기</th>
                  <th className="text-right px-4 py-3.5">초기 자금</th>
                  <th className="text-right px-4 py-3.5">현재 자산</th>
                  <th className="text-right px-4 py-3.5">수익률</th>
                  <th className="text-left px-4 py-3.5">시작일</th>
                  <th className="text-left px-4 py-3.5">종료일</th>
                  <th className="text-left px-4 py-3.5">상태</th>
                  <th className="text-left px-4 py-3.5">정지 사유</th>
                  <th className="px-4 py-3.5" />
                  <th className="px-3 py-3.5" />
                </tr>
              </thead>
              <tbody className="divide-y divide-[#f2f4f6] dark:divide-[#222632]">
                {displayedRows.map(row => {
                  const returnPct = row.initialCapital > 0
                    ? ((row.totalAssetKrw - row.initialCapital) / row.initialCapital) * 100
                    : 0;
                  const sign = pnlSign(returnPct);
                  const isRunning = row.status === 'RUNNING';
                  const isLive = row.kind === 'LIVE' && row.liveSession !== null;
                  const isDeleting = isLive && deletingId === row.id;
                  const deleteBlock = isLive ? sessionDeleteBlock(row.liveSession!.sessionType, row.status) : '동적 세션은 상세 화면에서 관리합니다';

                  return (
                    <tr
                      key={row.rowKey}
                      className={`hover:bg-[#f9fafb] dark:hover:bg-[#20232d]/60 transition-colors text-[#191f28] dark:text-[#e5e8eb] ${
                        isLive && selectedIds.has(row.id) ? 'bg-[#e8f3ff]/40 dark:bg-[#4b94ff]/10' : ''
                      }`}
                    >
                      <td className="px-4 py-3.5">
                        {isLive ? (
                          <input
                            type="checkbox"
                            aria-label={`세션 #${row.id} 선택`}
                            checked={selectedIds.has(row.id)}
                            onChange={() => toggleSelect(row.id)}
                            className="size-4 cursor-pointer accent-[#3182f6]"
                          />
                        ) : (
                          <span className="text-[11px] text-[#8b95a1]" title="CSV 선택은 LIVE 전용">—</span>
                        )}
                      </td>
                      <td className="px-4 py-3.5 whitespace-nowrap">
                        <div className="flex items-center gap-1.5">
                          <span className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
                            row.kind === 'DYNAMIC'
                              ? 'bg-violet-500/12 text-violet-700 dark:text-violet-300'
                              : 'bg-[#e8f3ff] text-[#3182f6] dark:bg-[#4b94ff]/15 dark:text-[#7db3ff]'
                          }`}>
                            {row.kind}
                          </span>
                          <span className="font-bold tabular-nums">#{row.id}</span>
                          {row.kind === 'DYNAMIC' && row.tradingMode && (
                            <span className="text-[10px] text-[#8b95a1]">({row.tradingMode})</span>
                          )}
                        </div>
                      </td>
                      <td className="px-4 py-3.5 font-semibold">{row.strategyType}</td>
                      <td className="px-4 py-3.5 text-xs font-medium text-[#4e5968] dark:text-[#d1d6db]">{row.coinLabel}</td>
                      <td className="px-4 py-3.5">
                        <span className="rounded-full bg-[#f2f4f6] dark:bg-[#20232d] px-2 py-0.5 text-xs font-medium text-[#4e5968] dark:text-[#b0b8c5]">
                          {row.timeframe}
                        </span>
                      </td>
                      <td className="px-4 py-3.5 text-right font-medium tabular-nums">
                        {Math.round(row.initialCapital).toLocaleString('ko-KR')}
                      </td>
                      <td className="px-4 py-3.5 text-right font-medium tabular-nums">
                        {Math.round(row.totalAssetKrw).toLocaleString('ko-KR')}
                      </td>
                      <td className="px-4 py-3.5 text-right">
                        <span className={`inline-flex items-center gap-1 font-semibold px-2.5 py-0.5 rounded-full text-xs border tabular-nums ${pnlBadgeClass(returnPct)}`}>
                          {sign === 'pos' && <TrendingUp className="w-3 h-3" />}
                          {sign === 'neg' && <TrendingDown className="w-3 h-3" />}
                          {formatSignedPct(returnPct)}
                        </span>
                      </td>
                      <td className="px-4 py-3.5 text-[#8b95a1] text-xs tabular-nums whitespace-nowrap">
                        {row.startedAt ? format(new Date(row.startedAt), 'yyyy.MM.dd HH:mm') : '-'}
                      </td>
                      <td className="px-4 py-3.5 text-[#8b95a1] text-xs tabular-nums whitespace-nowrap">
                        {row.stoppedAt ? format(new Date(row.stoppedAt), 'yyyy.MM.dd HH:mm') : '-'}
                      </td>
                      <td className="px-4 py-3.5 whitespace-nowrap">
                        <span className={`px-2.5 py-0.5 text-xs font-semibold rounded-full ${sessionStatusStyle[row.status] ?? sessionStatusStyle.STOPPED}`}>
                          {isRunning && <span className="mr-1">●</span>}
                          {sessionStatusLabel[row.status] ?? '미확인'}
                        </span>
                      </td>
                      <td className="px-4 py-3.5 max-w-xs">
                        {row.circuitBreakerReason ? (
                          <span className="flex items-center gap-1 text-xs text-rose-700 dark:text-rose-300">
                            <AlertTriangle className="w-3 h-3 shrink-0" />
                            <span className="truncate" title={row.circuitBreakerReason}>
                              {row.circuitBreakerReason}
                            </span>
                          </span>
                        ) : (
                          <span className="text-[#8b95a1] text-xs">—</span>
                        )}
                      </td>
                      <td className="px-4 py-3.5 whitespace-nowrap">
                        <Link
                          href={row.detailHref}
                          className="text-xs font-bold text-[#3182f6] dark:text-[#4b94ff] hover:underline"
                        >
                          상세
                        </Link>
                      </td>
                      <td className="px-3 py-3.5">
                        {!isLive || deleteBlock ? (
                          <button
                            type="button"
                            disabled
                            aria-label={`${row.kind} #${row.id} 삭제 불가`}
                            title={row.status === 'DELETED' ? '이미 삭제된 세션입니다(기록 보존)' : isRunning ? '운영 중인 세션은 삭제할 수 없습니다' : (deleteBlock ?? undefined)}
                            className="p-1.5 rounded-lg text-[#8b95a1] opacity-40 cursor-not-allowed"
                          >
                            <Trash2 className="w-4 h-4" />
                          </button>
                        ) : (
                          <button
                            type="button"
                            onClick={() => openDeleteDialog(row.liveSession!)}
                            disabled={isDeleting || deleteSession.isPending}
                            aria-label={`세션 #${row.id} 삭제`}
                            title="삭제"
                            className="p-1.5 rounded-lg text-[#8b95a1] hover:text-rose-600 dark:hover:text-rose-300 hover:bg-rose-500/10 disabled:cursor-not-allowed transition-colors cursor-pointer"
                          >
                            {isDeleting ? (
                              <Loader2 className="w-4 h-4 animate-spin" />
                            ) : (
                              <Trash2 className="w-4 h-4" />
                            )}
                          </button>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </SurfaceCard>

      <dialog
        ref={deleteDialog}
        aria-labelledby="delete-session-title"
        aria-describedby="delete-session-description"
        onClose={event => { if (!event.currentTarget.open) setConfirmSession(null); }}
        className="m-auto w-[calc(100%_-_2rem)] max-w-md rounded-2xl border border-[#e5e8eb] dark:border-[#282c38] bg-white dark:bg-[#181a21] p-6 text-[#191f28] dark:text-[#f3f5f8] shadow-2xl backdrop:bg-black/55"
      >
        <h2 id="delete-session-title" className="text-base font-bold">세션 삭제 확인</h2>
        <p id="delete-session-description" className="mt-2 text-sm text-[#4e5968] dark:text-[#b0b8c5]">
          세션 #{confirmSession?.id} ({confirmSession?.strategyType} · {confirmSession?.coinPair})을 삭제하시겠습니까?
          기록은 보존되며 남은 포지션·주문·정산이 있으면 서버가 거절합니다.
        </p>
        <div className="mt-5 flex justify-end gap-2.5">
          <button type="button" autoFocus onClick={() => deleteDialog.current?.close()} className="rounded-xl border border-[#e5e8eb] dark:border-[#282c38] bg-[#f2f4f6] dark:bg-[#20232d] px-4 py-2 text-sm font-semibold cursor-pointer">
            취소
          </button>
          <button type="button" onClick={() => { void confirmDelete(); }} className="rounded-xl bg-rose-600 px-4 py-2 text-sm font-bold text-white hover:bg-rose-700 cursor-pointer">
            삭제
          </button>
        </div>
      </dialog>
    </div>
  );
}
