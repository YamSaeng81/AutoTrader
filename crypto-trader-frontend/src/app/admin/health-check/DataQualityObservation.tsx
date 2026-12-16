'use client';

import { useEffect, useState } from 'react';
import { adminHealthCheckApi } from '@/lib/api';
import { formatObservationKst, optionalQualityCount, qualityAxisState, runtimeErrorMessage } from '@/lib/healthCheckView';
import type { DataQuality } from '@/lib/types';

const card = 'rounded-lg border border-slate-200 bg-white p-3 space-y-2 dark:border-slate-700 dark:bg-slate-900';

/** 거래 직접 입력 데이터 품질과 참고용 뉴스 소스 상태를 분리해 표시한다. */
export function DataQualityObservation({ refreshTick = 0 }: { refreshTick?: number }) {
    const [data, setData] = useState<DataQuality | null>(null);
    const [error, setError] = useState('');
    const [refresh, setRefresh] = useState(0);
    const [loading, setLoading] = useState(true);

    useEffect(() => {
        let active = true;
        setLoading(true);
        setError('');
        void adminHealthCheckApi.dataQuality()
            .then(result => {
                if (!result.success) {
                    throw new Error(result.error?.message || '데이터 품질 조회에 실패했습니다.');
                }
                if (active) setData(result.data);
            })
            .catch(failure => {
                if (active) setError(runtimeErrorMessage(failure));
            })
            .finally(() => {
                if (active) setLoading(false);
            });
        return () => { active = false; };
    }, [refresh, refreshTick]);

    const axisLabel = qualityAxisState(data?.summary ?? null, error);
    const badgeClass = axisLabel === '거래 입력 이상' || axisLabel === 'API 오류'
        ? 'bg-rose-50 text-rose-900 dark:bg-rose-950 dark:text-rose-200'
        : axisLabel === '참고 소스 이상'
            ? 'bg-amber-50 text-amber-900 dark:bg-amber-950 dark:text-amber-200'
            : 'bg-emerald-50 text-emerald-900 dark:bg-emerald-950 dark:text-emerald-200';

    return (
        <section id="data-quality-observation" aria-label="데이터 품질 관측" aria-busy={loading} className="space-y-3 text-sm text-slate-800 dark:text-slate-200">
            <div className="flex items-center justify-between gap-3">
                <div className="flex items-center gap-2">
                    <h2 className="text-lg font-semibold">데이터 품질 관측</h2>
                    <span className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${badgeClass}`}>
                        {axisLabel}
                    </span>
                </div>
                <button
                    type="button"
                    disabled={loading}
                    onClick={() => setRefresh(v => v + 1)}
                    className="rounded bg-slate-100 px-3 py-2 font-medium dark:bg-slate-800 disabled:cursor-wait"
                >
                    품질 새로고침
                </button>
            </div>

            {loading ? (
                <p role="status">데이터 품질 정보를 불러오는 중입니다.</p>
            ) : error ? (
                <p role="alert" className="rounded bg-red-50 p-3 text-red-800 dark:bg-red-950 dark:text-red-200">{error}</p>
            ) : !data ? (
                <p>데이터 품질 정보가 없습니다.</p>
            ) : (
                <>
                    <p className="text-xs text-slate-600 dark:text-slate-400">
                        수집 시각: {formatObservationKst(data.collectedAt)}
                    </p>
                    <article className={card}>
                        {(data.summary.delistedUnassessedBacklogCount ?? 0) > 0 && <span className="inline-block rounded bg-amber-50 px-2 py-1 font-semibold text-amber-900 dark:bg-amber-950 dark:text-amber-200">상폐 미평가 백로그 주의</span>}
                        <h3 className="font-semibold">거래 직접 입력 · 캔들·마켓 품질</h3>
                        <p className="text-xs">
                            상태: {data.summary.tradingInputHealthy ? '정상' : '거래 입력 이상'} · 캔들 이슈 {data.summary.candleIssueCount}건 / 결측 {data.summary.missingBarsCount}건 / 지연 {data.summary.staleBarCount}건 / BTC 레짐 미확정 {data.summary.btcGateUnknownCount}건 / 404 마켓 {data.summary.delistedMarketCount}건 / H1 지연 {data.summary.backtestStaleH1Count}건 / 상폐 미평가 백로그 {optionalQualityCount(data.summary.delistedUnassessedBacklogCount)}
                        </p>
                        {data.tradingInput.candleIssues.length > 0 && (
                            <div className="space-y-1 text-xs">
                                {data.tradingInput.candleIssues.map((row, index) => (
                                    <p key={`${row.key}-${index}`} className="font-mono">
                                        {row.key} · {row.category} · {row.detail}
                                    </p>
                                ))}
                            </div>
                        )}
                        <p className="text-xs">
                            404 상폐·미지원 마켓: {data.tradingInput.delistedMarkets404.join(', ') || '없음'}
                        </p>
                        {data.tradingInput.backtestStaleH1Gaps.length > 0 && (
                            <div className="overflow-x-auto"><table className="w-full text-left text-xs"><caption>H1 gaps</caption><thead><tr>{['Market', 'Timeframe', 'Last candle KST', 'Gap days', 'Bars'].map(v=><th scope="col" key={v} className="p-2">{v}</th>)}</tr></thead><tbody>{data.tradingInput.backtestStaleH1Gaps.map((row,i)=><tr key={i}><td className="p-2">{row.coinPair}</td><td>{row.timeframe}</td><td>{formatObservationKst(row.latestCandleAt)}</td><td>{row.gapDays}</td><td>{row.barCount}</td></tr>)}</tbody></table></div>
                        )}
                    </article>

                    <article className={card}>
                        <h3 className="font-semibold">참고용 보조 소스 · 뉴스·공포탐욕</h3>
                        <p className="text-xs">
                            상태: {data.summary.auxiliarySourcesHealthy ? '정상' : '참고 소스 이상'} · 활성 소스 {data.summary.enabledNewsSourceCount}개 / 이상 소스 {data.summary.unhealthyNewsSourceCount}개
                        </p>
                        {data.auxiliarySources.newsSources.length > 0 ? (
                            <div className="overflow-x-auto"><table className="w-full text-left text-xs"><caption>News source health</caption><thead><tr>{['Source', 'Status', 'Failures', '24h count', 'Fetched / saved', 'Last success KST'].map(v=><th scope="col" key={v} className="p-2 whitespace-nowrap">{v}</th>)}</tr></thead><tbody>{data.auxiliarySources.newsSources.map(row=><tr key={row.sourceId} className="border-t border-slate-200 dark:border-slate-700"><th scope="row" className="p-2">{row.displayName}</th><td>{row.status} / {row.failureKind}</td><td>{row.consecutiveFailures}</td><td>{optionalQualityCount(row.last24hCount)}</td><td>{row.lastFetchedCount} / {row.lastSavedCount}</td><td>{formatObservationKst(row.lastSuccessAt)}</td></tr>)}</tbody></table></div>
                        ) : (
                            <p className="text-xs text-slate-600 dark:text-slate-400">등록된 뉴스 소스가 없습니다.</p>
                        )}
                    </article>
                </>
            )}
        </section>
    );
}
