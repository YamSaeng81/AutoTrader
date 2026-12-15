'use client';

import { useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import Link from 'next/link';
import { ArrowLeft, History, TrendingUp, TrendingDown, Plus, Trash2, Loader2, AlertTriangle, Download } from 'lucide-react';
import { format } from 'date-fns';
import { tradingKeys, useTradingSessions, useDeleteTradingSession } from '@/hooks';
import type { ApiResponse, LiveTradingSession } from '@/lib/types';
import { getListViewState } from '@/lib/listViewState';
import { getHistoryDeleteBlock, historyErrorMessage, requireTradingSessions, sessionDeleteBlock } from '@/lib/tradingHistory';
import { csvExportApi } from '@/lib/api';

const sessionStatusLabel: Record<string, string> = {
  CREATED: '대기',
  RUNNING: '운영 중',
  STOPPED: '정지',
  EMERGENCY_STOPPED: '비상 정지',
  DELETED: '삭제됨',
};

const sessionStatusStyle: Record<string, string> = {
  CREATED: 'bg-blue-100 text-blue-950 dark:bg-blue-950 dark:text-blue-100 border-blue-600 dark:border-blue-400',
  RUNNING: 'bg-green-100 text-green-950 dark:bg-green-950 dark:text-green-100 border-green-600 dark:border-green-400',
  STOPPED: 'bg-slate-100 text-slate-800 border-slate-500 dark:bg-slate-700 dark:text-slate-100 dark:border-slate-400',
  EMERGENCY_STOPPED: 'bg-red-100 text-red-950 dark:bg-red-950 dark:text-red-100 border-red-600 dark:border-red-400',
  DELETED: 'bg-slate-100 text-slate-800 border-slate-500 dark:bg-slate-700 dark:text-slate-100 dark:border-slate-400',
};

type CsvKind = 'sessions' | 'positions';

const ERROR_STYLE = 'rounded-lg border border-red-700 bg-red-50 px-4 py-3 text-sm text-red-950 dark:border-red-400 dark:bg-red-950 dark:text-red-100';

export default function TradingHistoryPage() {
  const query = useTradingSessions({ strict: true });
  const sessions = query.data ?? [];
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

  const displayedSessions = showRunningOnly
    ? sessions.filter((s) => s.status === 'RUNNING')
    : sessions;
  const listState = getListViewState({
    total: query.data?.length,
    visible: displayedSessions.length,
    isError: query.isError,
  });
  const queryError = query.isError && (
    <div className={ERROR_STYLE}>
      <p role="alert">실전매매 이력을 불러오지 못했습니다. {historyErrorMessage(query.error, '')}</p>
      {query.data && <p>마지막 성공 시각 {new Date(query.dataUpdatedAt).toLocaleString('ko-KR')} · 전체 세션</p>}
      <button type="button" disabled={query.isFetching} className="mt-2 font-semibold underline" onClick={() => { void query.refetch(); }}>
        다시 시도
      </button>
    </div>
  );

  const toggleSelect = (id: number) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };
  const allSelected = displayedSessions.length > 0
    && displayedSessions.every((s) => selectedIds.has(s.id));
  const toggleSelectAll = () => {
    setSelectedIds(allSelected ? new Set() : new Set(displayedSessions.map((s) => s.id)));
  };

  async function handleCsvDownload(type: CsvKind) {
    if (csvPending.current) return;
    csvPending.current = true;
    setCsvError(null);
    setCsvLoading(type);
    // 선택된 세션이 있으면 해당 세션만(운영 여부 무관), 없으면 전체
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

  const runningSessions = sessions.filter(s => s.status === 'RUNNING').length;
  const stoppedSessions = sessions.filter(s => s.status === 'STOPPED' || s.status === 'EMERGENCY_STOPPED').length;
  const totalPnl = sessions.reduce((sum, s) => sum + (s.totalAssetKrw - s.initialCapital), 0);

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
      <div role="status" className="flex flex-col items-center justify-center py-20 text-slate-600 dark:text-slate-300 gap-4">
        <Loader2 className="w-8 h-8 animate-spin text-indigo-800 dark:text-indigo-300" />
        <p>이력 불러오는 중...</p>
      </div>
    );
  }

  if (listState === 'error') {
    return (
      <div className="space-y-4">
        <h1 className="text-2xl font-bold">실전매매 이력</h1>
        {queryError}
      </div>
    );
  }

  return (
    <div className="space-y-6 min-w-0 scheme-light dark:scheme-dark [&_:is(button,a,input,[tabindex]):focus-visible]:outline-2 [&_:is(button,a,input,[tabindex]):focus-visible]:outline-indigo-700 dark:[&_:is(button,a,input,[tabindex]):focus-visible]:outline-indigo-300">
      {/* 헤더 */}
      <div className="flex items-center justify-between flex-wrap gap-3">
        <div className="flex items-center gap-3">
          <Link
            href="/trading"
            aria-label="실전매매 화면으로 돌아가기"
            className="p-2 rounded-lg text-slate-600 dark:text-slate-300 hover:text-slate-950 dark:hover:text-white hover:bg-slate-200 dark:hover:bg-slate-700 transition-colors"
          >
            <ArrowLeft className="w-5 h-5" />
          </Link>
          <div>
            <div className="flex items-center gap-2">
              <History className="w-5 h-5 text-indigo-800 dark:text-indigo-300" />
              <h1 className="text-2xl font-bold text-foreground">실전매매 이력</h1>
            </div>
            <p className="text-sm text-slate-600 dark:text-slate-300 mt-0.5 ml-7">
              전체 {sessions.length}개 세션 · 운영 중 {runningSessions}개 · 종료 {stoppedSessions}개
            </p>
            <label className="flex items-center gap-1.5 text-xs text-slate-600 dark:text-slate-300 mt-1.5 ml-7 cursor-pointer select-none w-fit">
              <input
                type="checkbox"
                checked={showRunningOnly}
                onChange={(e) => setShowRunningOnly(e.target.checked)}
                className="size-4 cursor-pointer accent-indigo-700 dark:accent-indigo-300"
              />
              운영 중만 보기
              <span className="text-slate-600 dark:text-slate-300">({runningSessions})</span>
            </label>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {selectedIds.size > 0 ? (
            <span className="flex items-center gap-2 text-xs text-slate-600 dark:text-slate-300 mr-1">
              <span className="px-2 py-1 bg-indigo-100 text-indigo-950 dark:bg-indigo-950 dark:text-indigo-100 border border-indigo-500/30 rounded-md font-medium">
                {selectedIds.size}개 선택됨
              </span>
              <button
                onClick={() => setSelectedIds(new Set())}
                className="text-slate-600 dark:text-slate-300 hover:text-slate-950 dark:hover:text-white underline"
              >
                선택 해제
              </button>
            </span>
          ) : (
            <span className="text-xs text-slate-600 dark:text-slate-300 mr-1 hidden md:inline">
              체크박스로 세션 선택 시 해당 세션만 받습니다
            </span>
          )}
          <button
            onClick={() => handleCsvDownload('sessions')}
            disabled={csvLoading !== null}
            className="flex items-center gap-1.5 px-3 py-2 bg-emerald-700 hover:bg-emerald-800 disabled:cursor-wait text-white text-sm font-medium rounded-lg transition-colors"
            title={selectedIds.size > 0 ? '선택 세션 CSV 다운로드' : '전체 세션 CSV 다운로드'}
          >
            <Download className="w-4 h-4" />
            {csvLoading === 'sessions'
              ? '...'
              : `세션 CSV${selectedIds.size > 0 ? ` (${selectedIds.size})` : ' (전체)'}`}
          </button>
          <button
            onClick={() => handleCsvDownload('positions')}
            disabled={csvLoading !== null}
            className="flex items-center gap-1.5 px-3 py-2 bg-teal-700 hover:bg-teal-800 disabled:cursor-wait text-white text-sm font-medium rounded-lg transition-colors"
            title={selectedIds.size > 0 ? '선택 세션 포지션 CSV 다운로드' : '전체 포지션 CSV 다운로드'}
          >
            <Download className="w-4 h-4" />
            {csvLoading === 'positions'
              ? '...'
              : `포지션 CSV${selectedIds.size > 0 ? ` (${selectedIds.size})` : ' (전체)'}`}
          </button>
          <Link
            href="/trading"
            className="flex items-center gap-2 px-4 py-2 bg-blue-700 hover:bg-blue-800 text-white text-sm font-medium rounded-lg transition-colors"
          >
            <Plus className="w-4 h-4" />
            새 세션
          </Link>
        </div>
      </div>

      {queryError}
      {csvError && <p role="alert" className={ERROR_STYLE}>{csvError}</p>}
      {deleteError && <p role="alert" className={ERROR_STYLE}>{deleteError}</p>}

      {/* 요약 카드 */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        <div className="bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-600 rounded-xl p-4">
          <div className="text-xs text-slate-600 dark:text-slate-300 mb-1">전체 세션</div>
          <div className="text-2xl font-bold text-foreground">{sessions.length}</div>
        </div>
        <div className="bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-600 rounded-xl p-4">
          <div className="text-xs text-slate-600 dark:text-slate-300 mb-1">운영 중</div>
          <div className="text-2xl font-bold text-green-800 dark:text-green-300">{runningSessions}</div>
        </div>
        <div className="bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-600 rounded-xl p-4">
          <div className="text-xs text-slate-600 dark:text-slate-300 mb-1">종료</div>
          <div className="text-2xl font-bold text-foreground">{stoppedSessions}</div>
        </div>
        <div className="bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-600 rounded-xl p-4">
          <div className="text-xs text-slate-600 dark:text-slate-300 mb-1">전체 누적 손익</div>
          <div className={`text-2xl font-bold ${totalPnl >= 0 ? 'text-green-800 dark:text-green-300' : 'text-red-800 dark:text-red-300'}`}>
            {totalPnl > 0 ? '+' : ''}{totalPnl.toLocaleString('ko-KR')}원
          </div>
        </div>
      </div>

      {/* 세션 테이블 */}
      <div className="bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-600 rounded-xl overflow-hidden">
        {listState === 'empty' ? (
          <div className="py-16 text-center">
            <History className="w-12 h-12 text-slate-600 dark:text-slate-300 mx-auto mb-4" />
            <p className="text-slate-600 dark:text-slate-300 font-medium">실전매매 이력이 없습니다.</p>
            <Link
              href="/trading"
              className="inline-flex items-center gap-1.5 mt-4 text-sm text-blue-800 dark:text-blue-300 hover:underline"
            >
              <Plus className="w-4 h-4" /> 첫 번째 세션 시작하기
            </Link>
          </div>
        ) : listState === 'filtered-empty' ? (
          <div className="py-16 text-center">
            <History className="w-12 h-12 text-slate-600 dark:text-slate-300 mx-auto mb-4" />
            <p className="text-slate-600 dark:text-slate-300 font-medium">운영 중인 세션이 없습니다.</p>
            <button
              onClick={() => setShowRunningOnly(false)}
              className="mt-3 text-sm text-blue-800 dark:text-blue-300 hover:underline"
            >
              전체 세션 보기
            </button>
          </div>
        ) : (
          <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="실전매매 세션 표">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-slate-300 dark:border-slate-600 bg-slate-100 dark:bg-slate-900/50 text-xs uppercase tracking-wider text-slate-600 dark:text-slate-300">
                  <th className="px-4 py-4">
                    <input
                      type="checkbox"
                      checked={allSelected}
                      onChange={toggleSelectAll}
                      aria-label="표시된 세션 전체 선택 또는 해제"
                      className="size-4 cursor-pointer accent-indigo-700 dark:accent-indigo-300"
                    />
                  </th>
                  <th className="text-left px-5 py-4">#</th>
                  <th className="text-left px-5 py-4">전략</th>
                  <th className="text-left px-5 py-4">코인</th>
                  <th className="text-left px-5 py-4">타임프레임</th>
                  <th className="text-right px-5 py-4">초기 자금</th>
                  <th className="text-right px-5 py-4">현재 자산</th>
                  <th className="text-right px-5 py-4">수익률</th>
                  <th className="text-left px-5 py-4">시작일</th>
                  <th className="text-left px-5 py-4">종료일</th>
                  <th className="text-left px-5 py-4">상태</th>
                  <th className="text-left px-5 py-4">정지 사유</th>
                  <th className="px-5 py-4" />
                  <th className="px-4 py-4" />
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-300 dark:divide-slate-600">
                {displayedSessions.map((session) => {
                  const returnPct = session.initialCapital > 0
                    ? ((session.totalAssetKrw - session.initialCapital) / session.initialCapital * 100)
                    : 0;
                  const isPositive = returnPct >= 0;
                  const isRunning = session.status === 'RUNNING';
                  const isDeleting = deletingId === session.id;
                  const deleteBlock = sessionDeleteBlock(session.sessionType, session.status);

                  return (
                    <tr
                      key={session.id}
                      className={`hover:bg-slate-100 dark:hover:bg-slate-700/50 transition-colors text-foreground ${
                        selectedIds.has(session.id) ? 'bg-indigo-50 dark:bg-indigo-950' : ''
                      }`}
                    >
                      <td className="px-4 py-4">
                        <input
                          type="checkbox"
                          aria-label={`세션 #${session.id} 선택`}
                          checked={selectedIds.has(session.id)}
                          onChange={() => toggleSelect(session.id)}
                          className="size-4 cursor-pointer accent-indigo-700 dark:accent-indigo-300"
                        />
                      </td>
                      <td className="px-5 py-4 text-slate-600 dark:text-slate-300 font-medium">#{session.id}</td>
                      <td className="px-5 py-4 font-semibold text-foreground">{session.strategyType}</td>
                      <td className="px-5 py-4">{session.coinPair}</td>
                      <td className="px-5 py-4">
                        <span className="px-2 py-0.5 bg-slate-100 text-slate-800 dark:bg-slate-700 dark:text-slate-100 rounded text-xs font-medium">
                          {session.timeframe}
                        </span>
                      </td>
                      <td className="px-5 py-4 text-right font-medium">
                        {session.initialCapital.toLocaleString()}
                      </td>
                      <td className="px-5 py-4 text-right font-medium">
                        {session.totalAssetKrw.toLocaleString()}
                      </td>
                      <td className="px-5 py-4 text-right">
                        <span className={`inline-flex items-center gap-1 font-semibold px-2 py-0.5 rounded-full text-xs border ${
                          isPositive
                            ? 'bg-green-100 text-green-950 dark:bg-green-950 dark:text-green-100 border-green-600 dark:border-green-400'
                            : 'bg-red-100 text-red-950 dark:bg-red-950 dark:text-red-100 border-red-600 dark:border-red-400'
                        }`}>
                          {isPositive ? <TrendingUp className="w-3 h-3" /> : <TrendingDown className="w-3 h-3" />}
                          {isPositive ? '+' : ''}{returnPct.toFixed(2)}%
                        </span>
                      </td>
                      <td className="px-5 py-4 text-slate-600 dark:text-slate-300 text-xs">
                        {session.startedAt
                          ? format(new Date(session.startedAt), 'yyyy.MM.dd HH:mm')
                          : '-'}
                      </td>
                      <td className="px-5 py-4 text-slate-600 dark:text-slate-300 text-xs">
                        {session.stoppedAt
                          ? format(new Date(session.stoppedAt), 'yyyy.MM.dd HH:mm')
                          : '-'}
                      </td>
                      <td className="px-5 py-4">
                        <span className={`px-2 py-0.5 text-xs font-bold rounded-full border ${sessionStatusStyle[session.status] ?? sessionStatusStyle.STOPPED}`}>
                          {isRunning && <span className="mr-1">●</span>}
                          {sessionStatusLabel[session.status] ?? "미확인"}
                        </span>
                      </td>
                      <td className="px-5 py-4 max-w-xs">
                        {session.circuitBreakerReason ? (
                          <span className="flex items-center gap-1 text-xs text-red-800 dark:text-red-300">
                            <AlertTriangle className="w-3 h-3 shrink-0" />
                            <span className="truncate" title={session.circuitBreakerReason}>
                              {session.circuitBreakerReason}
                            </span>
                          </span>
                        ) : (
                          <span className="text-slate-600 dark:text-slate-300 text-xs">—</span>
                        )}
                      </td>
                      <td className="px-5 py-4">
                        <Link
                          href={`/trading/${session.id}`}
                          className="text-xs font-semibold text-blue-800 dark:text-blue-300 hover:text-blue-900 dark:hover:text-blue-100 hover:underline"
                        >
                          상세
                        </Link>
                      </td>
                      <td className="px-4 py-4">
                        {deleteBlock ? (
                          <button
                            disabled
                            aria-label={`세션 #${session.id} 삭제 불가`}
                            title={session.status === 'DELETED' ? '이미 삭제된 세션입니다(기록 보존)' : isRunning ? '운영 중인 세션은 삭제할 수 없습니다'
                              : deleteBlock}
                            className="p-1.5 rounded-lg text-slate-600 dark:text-slate-300 cursor-not-allowed"
                          >
                            <Trash2 className="w-4 h-4" />
                          </button>
                        ) : (
                          <button
                            onClick={() => openDeleteDialog(session)}
                            disabled={isDeleting || deleteSession.isPending}
                            aria-label={`세션 #${session.id} 삭제`}
                            title="삭제"
                            className="p-1.5 rounded-lg text-slate-600 dark:text-slate-300 hover:text-red-900 dark:hover:text-red-100 hover:bg-red-100 dark:hover:bg-red-950 disabled:cursor-not-allowed transition-colors"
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
      </div>
      <dialog
        ref={deleteDialog}
        aria-labelledby="delete-session-title"
        aria-describedby="delete-session-description"
        onClose={(event) => { if (!event.currentTarget.open) setConfirmSession(null); }}
        className="m-auto w-[calc(100%_-_2rem)] max-w-md rounded-xl border border-slate-400 bg-white p-5 text-foreground shadow-xl backdrop:bg-black/55 dark:border-slate-600 dark:bg-slate-800"
      >
        <h2 id="delete-session-title" className="text-lg font-bold">세션 삭제 확인</h2>
        <p id="delete-session-description" className="mt-2 text-sm">
          세션 #{confirmSession?.id} ({confirmSession?.strategyType} · {confirmSession?.coinPair})을 삭제하시겠습니까?
          기록은 보존되며 남은 포지션·주문·정산이 있으면 서버가 거절합니다.
        </p>
        <div className="mt-5 flex justify-end gap-3">
          <button type="button" autoFocus onClick={() => deleteDialog.current?.close()} className="rounded-md border border-slate-500 px-3 py-2 text-sm">
            취소
          </button>
          <button type="button" onClick={() => { void confirmDelete(); }} className="rounded-md bg-red-700 px-3 py-2 text-sm font-semibold text-white hover:bg-red-800">
            삭제
          </button>
        </div>
      </dialog>
    </div>
  );
}
