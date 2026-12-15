'use client';

import React, { useCallback, useEffect, useRef, useState } from 'react';
import axios from 'axios';
import { AlertCircle, AlertTriangle, CheckCircle2, RefreshCw, Scale, ShieldAlert } from 'lucide-react';
import { accountApi } from '@/lib/api';
import type { AccountReconciliationResponse, ApiResponse } from '@/lib/types';
import {
  classifyReconciliationError,
  countExcludedExternalCoins,
  countReconciliationWarnings,
  formatReconcileKrw,
  formatReconcileKst,
  formatReconcileQty,
  formatSignedReconcileKrw,
  formatSignedReconcileQty,
  formatUnjudgedReason,
  getCoinStatusMeta,
  getKrwStatusMeta,
  getOverallStatusMeta,
  sumNullableNumbers,
  type ReconciliationErrorView,
} from '@/lib/accountReconciliation';

/**
 * FD06 2차 — 공유 Upbit 계좌 ↔ 실자금 세션(LIVE·DYNAMIC REAL) 읽기 전용 자본 대조 카드.
 *
 * <p>{@code /account}의 계좌 요약 컴포넌트와 독립된 상태·요청으로 동작하며,
 * 30초 서버 캐시를 기본 사용하고 강제 재조회({@code ?refresh=true}) 시에만 캐시를 우회한다.
 * 거래소 조회 불가(HTTP 503) 시 0원으로 추정하지 않고 사유 안내와 재시도 버튼을 표시한다.</p>
 */
export function AccountReconciliationCard() {
  const [data, setData] = useState<AccountReconciliationResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [errorView, setErrorView] = useState<ReconciliationErrorView | null>(null);
  const queryEpochRef = useRef(0);

  const load = useCallback(async (forceRefresh = false) => {
    const epoch = ++queryEpochRef.current;
    if (forceRefresh) {
      setRefreshing(true);
    } else {
      setLoading(true);
    }
    setErrorView(null);

    try {
      const res = await accountApi.reconciliation(forceRefresh);
      if (epoch !== queryEpochRef.current) return;

      const payload = res.data;
      if (res.success && payload) {
        setData(payload);
      } else {
        setData(null);
        setErrorView(
          classifyReconciliationError(null, res.error?.code ?? null, res.error?.message ?? null),
        );
      }
    } catch (err: unknown) {
      if (epoch !== queryEpochRef.current) return;
      setData(null);
      if (axios.isAxiosError<ApiResponse<unknown>>(err)) {
        const httpStatus = err.response?.status ?? null;
        const bodyErr = err.response?.data?.error;
        setErrorView(
          classifyReconciliationError(
            httpStatus,
            bodyErr?.code ?? null,
            bodyErr?.message ?? (httpStatus ? null : err.message),
          ),
        );
      } else {
        setErrorView(
          classifyReconciliationError(null, null, err instanceof Error ? err.message : null),
        );
      }
    } finally {
      if (epoch === queryEpochRef.current) {
        setLoading(false);
        setRefreshing(false);
      }
    }
  }, []);

  useEffect(() => {
    void load(false);
  }, [load]);

  const busy = loading || refreshing;
  const warningCount = data?.status === 'UNJUDGED' ? countReconciliationWarnings(data) : 0;
  const excludedExternalCount = data ? countExcludedExternalCoins(data) : 0;

  return (
    <section
      aria-labelledby="account-reconciliation-heading"
      className="bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-600 rounded-xl p-5 space-y-5"
    >
      {/* 헤더 */}
      <div className="flex items-start justify-between flex-wrap gap-3">
        <div className="flex items-start gap-3">
          <div className="w-9 h-9 rounded-lg bg-indigo-100 dark:bg-indigo-950 flex items-center justify-center shrink-0">
            <Scale className="w-5 h-5 text-indigo-800 dark:text-indigo-200" />
          </div>
          <div>
            <div className="flex items-center flex-wrap gap-2">
              <h2
                id="account-reconciliation-heading"
                className="text-base font-bold text-slate-950 dark:text-slate-100"
              >
                공유 계좌 ↔ 실자금 세션 자본 대조
              </h2>
              {data && (
                <span
                  className={`inline-flex items-center gap-1 text-xs font-semibold px-2.5 py-0.5 rounded-full border ${getOverallStatusMeta(data.status).badgeClass}`}
                >
                  {data.status === 'MATCH' && <CheckCircle2 className="w-3.5 h-3.5" />}
                  {data.status === 'MISMATCH' && <ShieldAlert className="w-3.5 h-3.5" />}
                  {data.status === 'UNJUDGED' && <AlertTriangle className="w-3.5 h-3.5" />}
                  {getOverallStatusMeta(data.status).label}
                </span>
              )}
              {warningCount > 0 && (
                <span
                  className={`inline-flex items-center gap-1 text-xs font-semibold px-2.5 py-0.5 rounded-full border ${getOverallStatusMeta('MISMATCH').badgeClass}`}
                >
                  <ShieldAlert aria-hidden="true" className="w-3.5 h-3.5" />
                  불일치 {warningCount}건 함께 감지
                </span>
              )}
            </div>
            <p className="text-xs text-slate-700 dark:text-slate-300 mt-0.5">
              읽기 전용 · LIVE·DYNAMIC REAL 활성 세션만 대조 (PAPER·DYN_PAPER·보호 #522~#587 제외)
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          {data && (
            <span className="text-xs text-slate-700 dark:text-slate-300">
              기준 {formatReconcileKst(data.asOf)} KST ·{' '}
              {data.fromCache
                ? `캐시(${data.cacheAgeSeconds}초/${data.cacheTtlSeconds}초)`
                : '실시간 조회'}
            </span>
          )}
          <button
            type="button"
            onClick={() => void load(true)}
            disabled={busy}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-white hover:bg-slate-100 border border-slate-300 text-slate-900 dark:bg-slate-700 dark:hover:bg-slate-600 dark:border-slate-500 dark:text-slate-100 text-xs font-medium transition-colors disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${busy ? 'animate-spin' : ''}`} />
            강제 재조회
          </button>
        </div>
      </div>

      {/* 로딩 */}
      {loading && !data && (
        <div
          role="status"
          className="flex items-center justify-center py-8 text-sm text-slate-700 dark:text-slate-200"
        >
          <RefreshCw className="w-4 h-4 animate-spin mr-2" /> 거래소 잔고와 실자금 세션을 대조하는 중...
        </div>
      )}

      {/* 오류 / 미지원 / 거래소 불가 (0원 대체 금지) */}
      {!loading && errorView && (
        <div
          role="alert"
          className={`rounded-lg border p-4 text-sm flex items-start justify-between flex-wrap gap-3 ${
            errorView.kind === 'unsupported'
              ? 'bg-slate-50 border-slate-400 text-slate-800 dark:bg-slate-900 dark:border-slate-500 dark:text-slate-200'
              : errorView.kind === 'unavailable'
                ? 'bg-amber-50 border-amber-700 text-amber-950 dark:bg-amber-950 dark:border-amber-400 dark:text-amber-100'
                : 'bg-red-50 border-red-700 text-red-900 dark:bg-red-950 dark:border-red-400 dark:text-red-100'
          }`}
        >
          <div className="flex items-start gap-2.5">
            {errorView.kind === 'unavailable' ? (
              <AlertTriangle className="w-5 h-5 shrink-0 mt-0.5 text-amber-800 dark:text-amber-200" />
            ) : (
              <AlertCircle className="w-5 h-5 shrink-0 mt-0.5 text-red-800 dark:text-red-200" />
            )}
            <div className="space-y-1">
              <p className="font-semibold">
                {errorView.kind === 'unsupported'
                  ? '대조 API 미지원'
                  : errorView.kind === 'unavailable'
                    ? '거래소 잔고 조회 불가 (대조 중단)'
                    : '대조 조회 실패'}
              </p>
              <p>{errorView.message}</p>
              {errorView.code && (
                <p className="text-xs opacity-80 font-mono">코드: {errorView.code}</p>
              )}
            </div>
          </div>
          {errorView.kind !== 'unsupported' && (
            <button
              type="button"
              onClick={() => void load(true)}
              disabled={busy}
              className="px-3 py-1.5 rounded-lg bg-white hover:bg-slate-100 border border-slate-400 text-slate-900 dark:bg-slate-800 dark:hover:bg-slate-700 dark:border-slate-500 dark:text-slate-100 text-xs font-medium shrink-0 disabled:opacity-50"
            >
              다시 시도
            </button>
          )}
        </div>
      )}

      {/* 정상 응답 본문 */}
      {data && (
        <div className="space-y-5">
          {/* 미판정 경고 배너 */}
          {!data.judged && (
            <div
              role="status"
              className="rounded-lg border border-amber-700 bg-amber-50 dark:bg-amber-950 dark:border-amber-400 p-3.5 text-xs text-amber-950 dark:text-amber-100 space-y-1"
            >
              <p className="font-semibold flex items-center gap-1.5">
                <AlertTriangle className="w-4 h-4 text-amber-800 dark:text-amber-200 shrink-0" />
                진행 중 주문·회계 반영 시차로 불일치 여부를 단정하지 않습니다(판정 보류).
              </p>
              <p>
                사유:{' '}
                {data.unjudgedReasons.map(formatUnjudgedReason).join(' · ') || '일시적 시차'} (진행·불명{' '}
                {data.diagnostics.inFlightOrderCount}건 / 회계 미반영{' '}
                {data.diagnostics.pendingFillAccountingCount}건 / 스냅숏 후 체결{' '}
                {data.diagnostics.postAsOfFillCount}건)
              </p>
            </div>
          )}

          {/* 1. KRW 자본 대조 */}
          <div className="space-y-2.5">
            <div className="flex items-center justify-between flex-wrap gap-2">
              <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                원화(KRW) 배정 대조
              </h3>
              <span
                className={`text-xs font-semibold px-2 py-0.5 rounded-full border ${getKrwStatusMeta(data.krw.status).badgeClass}`}
              >
                {getKrwStatusMeta(data.krw.status).label}
              </span>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
              <div className="rounded-lg border border-slate-300 dark:border-slate-600 bg-slate-50 dark:bg-slate-900/60 p-3.5">
                <p className="text-xs text-slate-700 dark:text-slate-300">거래소 KRW 총액</p>
                <p className="text-base font-bold text-slate-950 dark:text-slate-100 mt-1 tabular-nums">
                  {formatReconcileKrw(data.krw.exchangeTotalKrw)}
                </p>
                <p className="text-xs text-slate-700 dark:text-slate-300 mt-1 tabular-nums">
                  가용 {formatReconcileKrw(data.krw.exchangeAvailableKrw)} · 묶임{' '}
                  {formatReconcileKrw(data.krw.exchangeLockedKrw)}
                </p>
              </div>

              <div className="rounded-lg border border-slate-300 dark:border-slate-600 bg-slate-50 dark:bg-slate-900/60 p-3.5">
                <p className="text-xs text-slate-700 dark:text-slate-300">활성 REAL 세션 배정 합</p>
                <p className="text-base font-bold text-slate-950 dark:text-slate-100 mt-1 tabular-nums">
                  {formatReconcileKrw(data.krw.allocatedSessionKrw)}
                </p>
                <p className="text-xs text-slate-700 dark:text-slate-300 mt-1 tabular-nums">
                  LIVE {data.krw.liveActiveSessionCount}건(
                  {formatReconcileKrw(data.krw.liveActiveAvailableKrw)}) · DYN{' '}
                  {data.krw.dynamicActiveSessionCount}건(
                  {formatReconcileKrw(data.krw.dynamicActiveAvailableKrw)})
                </p>
              </div>

              <div className="rounded-lg border border-slate-300 dark:border-slate-600 bg-slate-50 dark:bg-slate-900/60 p-3.5">
                <p className="text-xs text-slate-700 dark:text-slate-300">열린 매수 · 스냅숏 후 종결</p>
                <p className="text-base font-bold text-slate-950 dark:text-slate-100 mt-1 tabular-nums">
                  {formatReconcileKrw(
                    sumNullableNumbers(
                      data.krw.openBuyCommitmentKrw,
                      data.krw.filledSinceAsOfBuyKrw,
                    ),
                  )}
                </p>
                <p className="text-xs text-slate-700 dark:text-slate-300 mt-1 tabular-nums">
                  열린 매수 {formatReconcileKrw(data.krw.openBuyCommitmentKrw)} · 후종결{' '}
                  {formatReconcileKrw(data.krw.filledSinceAsOfBuyKrw)}
                </p>
              </div>

              <div
                className={`rounded-lg border p-3.5 ${
                  data.krw.status === 'OVER_ALLOCATED'
                    ? 'border-red-700 bg-red-50 dark:bg-red-950/60 dark:border-red-400'
                    : 'border-slate-300 dark:border-slate-600 bg-slate-50 dark:bg-slate-900/60'
                }`}
              >
                <p className="text-xs text-slate-700 dark:text-slate-300">
                  미배정 여유 원화 (거래소 − 추적합)
                </p>
                <p
                  className={`text-base font-bold mt-1 tabular-nums ${
                    data.krw.status === 'OVER_ALLOCATED'
                      ? 'text-red-800 dark:text-red-200'
                      : 'text-slate-950 dark:text-slate-100'
                  }`}
                >
                  {formatSignedReconcileKrw(data.krw.unassignedKrw)}
                </p>
                <p className="text-xs text-slate-700 dark:text-slate-300 mt-1 tabular-nums">
                  허용 오차 ±{formatReconcileKrw(data.krw.toleranceKrw)}
                </p>
              </div>
            </div>

            <p className="text-xs text-slate-700 dark:text-slate-300">
              정지·비상정지 REAL 세션 참고(이중 계산 방지로 합산 제외): LIVE{' '}
              {data.krw.stoppedReference.liveStoppedCount}건(
              {formatReconcileKrw(data.krw.stoppedReference.liveStoppedAvailableKrw)}) · DYNAMIC{' '}
              {data.krw.stoppedReference.dynamicStoppedCount}건(
              {formatReconcileKrw(data.krw.stoppedReference.dynamicStoppedAvailableKrw)})
            </p>
          </div>

          {/* 2. 코인별 수량 대조 */}
          <div className="space-y-2.5">
            <div className="flex items-center justify-between flex-wrap gap-2">
              <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                코인 수량 대조 ({data.coinSummary.totalCoins}종목)
              </h3>
              <div className="flex items-center flex-wrap gap-2 text-xs text-slate-700 dark:text-slate-300 tabular-nums">
                <span>일치 {data.coinSummary.matchCount}</span>
                <span>· 먼지 {data.coinSummary.dustCount}</span>
                <span
                  className={
                    data.coinSummary.untrackedExcessCount > 0
                      ? 'font-semibold text-amber-900 dark:text-amber-200'
                      : ''
                  }
                >
                  · 거래소 초과 {data.coinSummary.untrackedExcessCount}
                </span>
                <span
                  className={
                    data.coinSummary.dbExcessCount > 0
                      ? 'font-semibold text-red-800 dark:text-red-200'
                      : ''
                  }
                >
                  · DB 초과 {data.coinSummary.dbExcessCount}
                </span>
                {excludedExternalCount > 0 && <span>· 제외 {excludedExternalCount}</span>}
              </div>
            </div>

            {data.coins.length === 0 ? (
              <div className="rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900/40 px-4 py-6 text-center text-xs text-slate-700 dark:text-slate-300">
                거래소 보유 코인 및 DB 실자금 추적 포지션이 없습니다.
              </div>
            ) : (
              <div className="overflow-x-auto rounded-lg border border-slate-300 dark:border-slate-600">
                <table className="w-full min-w-[680px] text-xs text-left border-collapse">
                  <thead>
                    <tr className="bg-slate-100 dark:bg-slate-900 text-slate-800 dark:text-slate-200 border-b border-slate-300 dark:border-slate-600">
                      <th className="py-2.5 px-3 font-semibold">코인</th>
                      <th className="py-2.5 px-3 font-semibold">상태</th>
                      <th className="py-2.5 px-3 font-semibold text-right">거래소 총수량</th>
                      <th className="py-2.5 px-3 font-semibold text-right">DB 실자금 추적</th>
                      <th className="py-2.5 px-3 font-semibold text-right">차이 (거래소−DB)</th>
                      <th className="py-2.5 px-3 font-semibold text-right">추정 차이 금액</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-200 dark:divide-slate-700">
                    {data.coins.map((c) => {
                      const badge = getCoinStatusMeta(c.status);
                      return (
                        <tr
                          key={c.currency}
                          className="bg-white dark:bg-slate-800 hover:bg-slate-50 dark:hover:bg-slate-700/40"
                        >
                          <td className="py-2.5 px-3 font-semibold text-slate-950 dark:text-slate-100">
                            <div>{c.currency}</div>
                            <div className="text-[11px] font-normal text-slate-600 dark:text-slate-400">
                              {c.coinPair}
                            </div>
                          </td>
                          <td className="py-2.5 px-3">
                            <span
                              className={`inline-block text-[11px] font-semibold px-2 py-0.5 rounded-full border ${badge.badgeClass}`}
                            >
                              {badge.label}
                            </span>
                          </td>
                          <td className="py-2.5 px-3 text-right tabular-nums text-slate-900 dark:text-slate-100">
                            <div>{formatReconcileQty(c.exchangeTotal)}</div>
                            {c.exchangeLocked > 0 && (
                              <div className="text-[11px] text-slate-600 dark:text-slate-400">
                                묶임 {formatReconcileQty(c.exchangeLocked)}
                              </div>
                            )}
                          </td>
                          <td className="py-2.5 px-3 text-right tabular-nums text-slate-900 dark:text-slate-100">
                            <div>{formatReconcileQty(c.dbTrackedSize)}</div>
                            <div className="text-[11px] text-slate-600 dark:text-slate-400">
                              포지션 {c.dbPositionCount}건
                              {c.dbLiveSize > 0 ? ` · L ${formatReconcileQty(c.dbLiveSize)}` : ''}
                              {c.dbDynamicSize > 0
                                ? ` · D ${formatReconcileQty(c.dbDynamicSize)}`
                                : ''}
                            </div>
                          </td>
                          <td
                            className={`py-2.5 px-3 text-right tabular-nums font-medium ${
                              c.status === 'DB_EXCESS'
                                ? 'text-red-800 dark:text-red-200'
                                : c.status === 'UNTRACKED_EXCESS'
                                  ? 'text-amber-900 dark:text-amber-200'
                                  : 'text-slate-900 dark:text-slate-100'
                            }`}
                          >
                            {formatSignedReconcileQty(c.diffQty)}
                          </td>
                          <td className="py-2.5 px-3 text-right tabular-nums text-slate-900 dark:text-slate-100">
                            <div>{formatReconcileKrw(c.estimatedDiffKrw)}</div>
                            {c.estimatedDiffKrw === null && c.estimatedValueSource === 'UNKNOWN' && (
                              <div className="text-[11px] text-slate-600 dark:text-slate-300">
                                매수평균가 미확인
                              </div>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}

            <p className="text-[11px] text-slate-700 dark:text-slate-300">
              추정 차이 금액은 거래소 매수평균가(미존재 시 DB 평균단가) 기준이며 별도 시세 API를 호출하지
              않습니다. 거래소 초과분 중 추정가 {formatReconcileKrw(data.dustThresholdKrw)} 미만은 먼지
              잔고(DUST)로 분류되며, DB 초과분은 금액과 무관하게 항상 경고로 표시합니다.
            </p>
          </div>
        </div>
      )}
    </section>
  );
}
