'use client';

import { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react';
import { isAxiosError } from 'axios';
import { capitalLedgerApi } from '@/lib/api';
import {
  CAPITAL_LEDGER_EVENT_TYPES,
  classifyCapitalLedgerError,
  formatKrwOrDash,
  formatLedgerCoverageLabel,
  formatLedgerKst,
  formatSignedKrw,
  getCapitalLedgerEventMeta,
  getCapitalLedgerTarget,
  mergeLedgerPages,
  type CapitalLedgerErrorState,
  type LedgerDetailKind,
} from '@/lib/sessionCapitalLedger';
import type {
  CapitalLedgerEventItem,
  CapitalLedgerEventType,
  CapitalLedgerSummary,
} from '@/lib/types';

interface Props {
  detailKind: LedgerDetailKind;
  sessionId: number;
  fundMode?: string | null;
}

const PAGE_LIMIT = 50;
const muted = 'text-[#475569] dark:text-[#cbd5e1]';

function deltaClass(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value) || value === 0) {
    return 'text-[#334155] dark:text-[#cbd5e1]';
  }
  return value > 0
    ? 'text-[#047857] dark:text-[#6ee7b7]'
    : 'text-[#b91c1c] dark:text-[#fca5a5]';
}

function ConsistencyBadge({ label, ok, falseHint }: { label: string; ok: boolean | null; falseHint: string }) {
  if (ok === null) {
    return (
      <span className="inline-flex items-center rounded-md border border-slate-300 bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-700 dark:border-slate-600 dark:bg-slate-800 dark:text-slate-200">
        {label}: 미판정
      </span>
    );
  }
  if (ok) {
    return (
      <span className="inline-flex items-center rounded-md border border-emerald-300 bg-emerald-50 px-2 py-0.5 text-xs font-semibold text-emerald-900 dark:border-emerald-700 dark:bg-emerald-950/70 dark:text-emerald-200">
        {label}: 일치
      </span>
    );
  }
  return (
    <span
      title={falseHint}
      className="inline-flex items-center rounded-md border border-amber-400 bg-amber-50 px-2 py-0.5 text-xs font-semibold text-amber-950 dark:border-amber-600 dark:bg-amber-950/70 dark:text-amber-200"
    >
      {label}: 차이 확인 필요
    </span>
  );
}

/**
 * FD02 — 실자금(LIVE · DYNAMIC REAL) 단건 세션 불변 자금 변동 원장 패널.
 *
 * - 실자금 세션의 '자금 원장' 탭을 열었을 때만 단건 API를 호출한다(미선택 탭 선조회 0건).
 * - 요약의 기록 변동 합계는 세션 전체 기준이며, 원장 도입 이전 미기록 구간은 소급 추정하지 않는다.
 */
export function SessionCapitalLedgerCard({ detailKind, sessionId, fundMode }: Props) {
  const headingId = useId();
  const filterId = useId();
  const target = useMemo(
    () => getCapitalLedgerTarget(detailKind, sessionId, fundMode),
    [detailKind, sessionId, fundMode],
  );
  const targetKind = target?.kind ?? null;
  const targetSessionId = target?.sessionId ?? null;

  const [eventType, setEventType] = useState<'' | CapitalLedgerEventType>('');
  const [summary, setSummary] = useState<CapitalLedgerSummary | null>(null);
  const [items, setItems] = useState<CapitalLedgerEventItem[]>([]);
  const [hasMore, setHasMore] = useState(false);
  const [nextBeforeId, setNextBeforeId] = useState<number | null>(null);
  const [loading, setLoading] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [errorState, setErrorState] = useState<CapitalLedgerErrorState | null>(null);
  const [loadMoreError, setLoadMoreError] = useState<string | null>(null);
  const queryEpochRef = useRef(0);

  const fetchFirstPage = useCallback(
    async (selectedType: '' | CapitalLedgerEventType, signal?: AbortSignal) => {
      if (!targetKind || targetSessionId === null) return;
      const epoch = ++queryEpochRef.current;
      setLoading(true);
      setLoadingMore(false);
      setErrorState(null);
      setLoadMoreError(null);
      try {
        const res = await capitalLedgerApi.get(targetKind, targetSessionId, {
          eventType: selectedType || undefined,
          limit: PAGE_LIMIT,
          signal,
        });
        if (epoch !== queryEpochRef.current) return;
        const data = res.data;
        if (!res.success || !data || data.sessionKind !== targetKind || data.sessionId !== targetSessionId) {
          setErrorState('error');
          return;
        }
        setSummary(data.summary);
        setItems(data.items);
        setHasMore(data.hasMore);
        setNextBeforeId(data.nextBeforeId);
      } catch (err) {
        if (isAxiosError(err) && err.code === 'ERR_CANCELED') return;
        if (epoch !== queryEpochRef.current) return;
        const status = isAxiosError(err) ? err.response?.status : undefined;
        const body = isAxiosError(err) ? (err.response?.data as { error?: { code?: string } } | undefined) : undefined;
        setErrorState(classifyCapitalLedgerError(status, body?.error?.code ?? null));
      } finally {
        if (!signal?.aborted && epoch === queryEpochRef.current) setLoading(false);
      }
    },
    [targetKind, targetSessionId],
  );

  useEffect(() => {
    if (!targetKind || targetSessionId === null) return;
    const controller = new AbortController();
    void fetchFirstPage(eventType, controller.signal);
    return () => controller.abort();
  }, [targetKind, targetSessionId, eventType, fetchFirstPage]);

  const handleLoadMore = async () => {
    if (!targetKind || targetSessionId === null || !hasMore || nextBeforeId === null || loading || loadingMore) return;
    const epoch = queryEpochRef.current;
    setLoadingMore(true);
    setLoadMoreError(null);
    try {
      const res = await capitalLedgerApi.get(targetKind, targetSessionId, {
        eventType: eventType || undefined,
        beforeId: nextBeforeId,
        limit: PAGE_LIMIT,
      });
      if (epoch !== queryEpochRef.current) return;
      const data = res.data;
      if (!res.success || !data || data.sessionKind !== targetKind || data.sessionId !== targetSessionId) {
        setLoadMoreError('이전 원장 페이지를 불러오지 못했습니다.');
        return;
      }
      setSummary(data.summary);
      setItems(prev => mergeLedgerPages(prev, data.items));
      setHasMore(data.hasMore);
      setNextBeforeId(data.nextBeforeId);
    } catch {
      if (epoch !== queryEpochRef.current) return;
      setLoadMoreError('이전 원장 페이지를 불러오지 못했습니다. 다시 시도하세요.');
    } finally {
      if (epoch === queryEpochRef.current) setLoadingMore(false);
    }
  };

  if (!target) {
    return (
      <section aria-labelledby={headingId} className="rounded-2xl border border-slate-200 bg-white p-4 text-[#0f172a] dark:border-slate-700 dark:bg-[#0f172a] dark:text-[#f1f5f9] sm:p-6">
        <h2 id={headingId} className="text-base font-semibold">실자금 변동 원장</h2>
        <p className={`mt-2 text-sm ${muted}`}>실자금(REAL) 세션에서만 자금 변동 원장을 조회합니다.</p>
      </section>
    );
  }

  return (
    <section
      aria-labelledby={headingId}
      className="min-w-0 rounded-2xl border border-slate-200 bg-white p-4 text-[#0f172a] dark:border-slate-700 dark:bg-[#0f172a] dark:text-[#f1f5f9] sm:p-6"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 id={headingId} className="text-base font-semibold">실자금 변동 원장 (불변 기록)</h2>
          <p className={`mt-0.5 text-xs ${muted}`}>
            실자금 예약·해제·정산·복원 시 동일 트랜잭션에 기록된 가용 KRW 변동 이력입니다. 원장 도입 이전 구간은 소급 추정하지 않습니다.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <label htmlFor={filterId} className="sr-only">이벤트 유형 필터</label>
          <select
            id={filterId}
            value={eventType}
            onChange={e => setEventType(e.target.value as '' | CapitalLedgerEventType)}
            disabled={loading || loadingMore}
            className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-[#0f172a] focus-visible:outline-2 focus-visible:outline-offset-2 disabled:opacity-50 dark:border-slate-600 dark:bg-slate-900 dark:text-[#f1f5f9]"
          >
            <option value="">전체 유형</option>
            {CAPITAL_LEDGER_EVENT_TYPES.map(type => (
              <option key={type} value={type}>{getCapitalLedgerEventMeta(type).label}</option>
            ))}
          </select>
          <button
            type="button"
            disabled={loading}
            onClick={() => void fetchFirstPage(eventType)}
            className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-semibold text-[#1d4ed8] hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-offset-2 disabled:opacity-50 dark:border-slate-600 dark:text-[#93c5fd] dark:hover:bg-slate-800"
          >
            {loading ? '조회 중…' : '새로고침'}
          </button>
        </div>
      </div>

      {errorState && (
        <div role="status" className="mt-4 flex flex-wrap items-center gap-3 rounded-xl border border-slate-200 bg-slate-50 p-3 dark:border-slate-700 dark:bg-slate-900">
          <p className={`text-sm ${muted}`}>
            {errorState === 'unavailable' && '서버 업데이트(V101) 후 실자금 변동 원장이 표시됩니다.'}
            {errorState === 'not_found' && '대상 실자금 세션을 찾을 수 없습니다.'}
            {errorState === 'protected' && '보호 모의 세션은 자금 변동 원장을 조회할 수 없습니다.'}
            {errorState === 'unsupported' && '실자금(REAL) 세션만 자금 변동 원장을 지원합니다.'}
            {errorState === 'error' && '자금 변동 원장을 불러오지 못했습니다.'}
          </p>
          {errorState === 'error' && (
            <button
              type="button"
              onClick={() => void fetchFirstPage(eventType)}
              className="rounded-md border border-current px-3 py-1 text-xs font-semibold text-[#1d4ed8] dark:text-[#93c5fd]"
            >
              재시도
            </button>
          )}
        </div>
      )}

      {!errorState && loading && !summary && (
        <p role="status" className={`mt-4 text-sm ${muted}`}>자금 변동 원장을 불러오는 중입니다…</p>
      )}

      {!errorState && summary && (
        <div className="mt-4 space-y-4">
          {/* 세션 전체 요약 스트립 (필터·페이지와 독립) */}
          <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-3 dark:border-slate-700 dark:bg-slate-900/60">
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center rounded-md border border-slate-300 bg-white px-2 py-0.5 text-xs font-semibold text-[#0f172a] dark:border-slate-600 dark:bg-slate-800 dark:text-[#f1f5f9]">
                {formatLedgerCoverageLabel(summary.coverage)} · 총 {summary.totalEventCount}건
              </span>
              <ConsistencyBadge
                label="원장 체인"
                ok={summary.chainConsistent}
                falseHint="원장 시작 잔액 + 기록 변동 합계와 최신 원장 잔액이 다릅니다."
              />
              <ConsistencyBadge
                label="현재 잔액 대조"
                ok={summary.currentMatchesLatest}
                falseHint="최신 원장 잔액과 세션 현재 가용 KRW가 다릅니다(소수 반올림·미기록 경로 점검 필요)."
              />
            </div>

            <dl className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-4">
              <div className="min-w-0">
                <dt className={`text-xs ${muted}`}>원장 기준 시작 잔액</dt>
                <dd className="break-words text-sm font-semibold tabular-nums">
                  {formatKrwOrDash(summary.openingAvailableKrw)}
                </dd>
              </div>
              <div className="min-w-0">
                <dt className={`text-xs ${muted}`}>원장 기록 변동 합(잔액 아님)</dt>
                <dd className={`break-words text-sm font-semibold tabular-nums ${deltaClass(summary.recordedDeltaSumKrw)}`}>
                  {formatSignedKrw(summary.recordedDeltaSumKrw)}
                </dd>
              </div>
              <div className="min-w-0">
                <dt className={`text-xs ${muted}`}>최신 원장 직후 잔액</dt>
                <dd className="break-words text-sm font-semibold tabular-nums">
                  {formatKrwOrDash(summary.latestAvailableAfterKrw)}
                </dd>
              </div>
              <div className="min-w-0">
                <dt className={`text-xs ${muted}`}>현재 세션 가용 KRW</dt>
                <dd className="break-words text-sm font-semibold tabular-nums">
                  {formatKrwOrDash(summary.currentAvailableKrw)}
                </dd>
              </div>
            </dl>
            <p className={`mt-2 text-xs ${muted}`}>
              조회 시각 {formatLedgerKst(summary.currentReadAt)} KST
              {summary.firstEventAt ? ` · 최초 기록 ${formatLedgerKst(summary.firstEventAt)} KST` : ''}
            </p>
          </div>

          {/* 이벤트 표 */}
          {items.length === 0 ? (
            <p role="status" className={`py-4 text-sm ${muted}`}>
              {eventType
                ? '선택한 이벤트 유형의 기록이 없습니다.'
                : '원장 도입 이후 아직 기록된 가용 KRW 변동 이벤트가 없습니다.'}
            </p>
          ) : (
            <div className="overflow-x-auto rounded-xl border border-slate-200 dark:border-slate-700">
              <table className="w-full min-w-[740px] border-collapse text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-200 bg-slate-50 text-[#334155] dark:border-slate-700 dark:bg-slate-900 dark:text-[#cbd5e1]">
                    <th className="px-3 py-2 font-semibold">#ID</th>
                    <th className="px-3 py-2 font-semibold">시각 (KST)</th>
                    <th className="px-3 py-2 font-semibold">유형</th>
                    <th className="px-3 py-2 text-right font-semibold">가용 변동</th>
                    <th className="px-3 py-2 text-right font-semibold">변동 전 → 후</th>
                    <th className="px-3 py-2 text-right font-semibold">총자산 변동</th>
                    <th className="px-3 py-2 font-semibold">참조 키</th>
                    <th className="px-3 py-2 font-semibold">경로 · TX</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
                  {items.map(item => {
                    const meta = getCapitalLedgerEventMeta(item.eventType);
                    const refs: string[] = [];
                    if (item.orderId !== null) refs.push(`주문#${item.orderId}`);
                    if (item.positionId !== null) refs.push(`포지션#${item.positionId}`);
                    if (item.settlementOrderRef) {
                      const refTail = item.settlementOrderRef.length > 16
                        ? `…${item.settlementOrderRef.slice(-12)}`
                        : item.settlementOrderRef;
                      refs.push(`정산:${refTail}`);
                    }
                    return (
                      <tr key={item.id} className="hover:bg-slate-50/80 dark:hover:bg-slate-800/40">
                        <td className="whitespace-nowrap px-3 py-2 font-mono tabular-nums">#{item.id}</td>
                        <td className="whitespace-nowrap px-3 py-2 tabular-nums">{formatLedgerKst(item.createdAt)}</td>
                        <td className="whitespace-nowrap px-3 py-2">
                          <span className={`inline-flex rounded border px-1.5 py-0.5 text-[11px] font-semibold ${meta.badgeClass}`}>
                            {meta.label}
                          </span>
                        </td>
                        <td className={`whitespace-nowrap px-3 py-2 text-right font-semibold tabular-nums ${deltaClass(item.deltaAvailableKrw)}`}>
                          {formatSignedKrw(item.deltaAvailableKrw)}
                        </td>
                        <td className="whitespace-nowrap px-3 py-2 text-right tabular-nums">
                          {formatKrwOrDash(item.availableBeforeKrw)} → {formatKrwOrDash(item.availableAfterKrw)}
                        </td>
                        <td className={`whitespace-nowrap px-3 py-2 text-right tabular-nums ${deltaClass(item.deltaTotalAssetKrw)}`}>
                          {formatSignedKrw(item.deltaTotalAssetKrw)}
                        </td>
                        <td className="whitespace-nowrap px-3 py-2 font-mono text-[11px]">
                          {refs.length > 0 ? refs.join(' · ') : '—'}
                        </td>
                        <td className="whitespace-nowrap px-3 py-2 text-[11px]">
                          <span className={muted}>{item.source}</span>
                          <span className="ml-1.5 rounded bg-slate-100 px-1 py-0.5 font-mono text-[10px] text-slate-700 dark:bg-slate-800 dark:text-slate-300">
                            {item.txMode}
                          </span>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}

          {loadMoreError && (
            <p role="alert" className="text-xs font-medium text-[#b91c1c] dark:text-[#fca5a5]">
              {loadMoreError}
            </p>
          )}

          {hasMore && (
            <div className="flex justify-center">
              <button
                type="button"
                disabled={loadingMore}
                onClick={() => void handleLoadMore()}
                className="rounded-lg border border-slate-300 px-4 py-1.5 text-xs font-semibold text-[#1d4ed8] hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-offset-2 disabled:opacity-50 dark:border-slate-600 dark:text-[#93c5fd] dark:hover:bg-slate-800"
              >
                {loadingMore ? '불러오는 중…' : '이전 원장 더 불러오기'}
              </button>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
