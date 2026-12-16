'use client';
import { useEffect, useState } from 'react';
import { adminHealthCheckApi } from '@/lib/api';
import { runtimeErrorMessage } from '@/lib/healthCheckView';
import type { DataQuality } from '@/lib/types';
/** ?? ?? ??? ?? ??? ??? ????. */
export function DataQualityObservation() {
 const [data,setData]=useState<DataQuality|null>(null);
 const [error,setError]=useState('');
 const [loading,setLoading]=useState(true);
 useEffect(()=>{let active=true;void adminHealthCheckApi.dataQuality().then(r=>{if(!r.success)throw new Error(r.error?.message||'??? ?? ?? ??');if(active)setData(r.data);}).catch(e=>{if(active)setError(runtimeErrorMessage(e));}).finally(()=>{if(active)setLoading(false);});return()=>{active=false;};},[]);
 return <section aria-label="??? ??" className="space-y-3 text-sm text-slate-800 dark:text-slate-200"><h2 className="text-lg font-semibold">??? ?? ??</h2>{loading?<p role="status">?? ?</p>:error?<p role="alert" className="text-red-800 dark:text-red-200">{error}</p>:!data?<p>?? ??? ??</p>:<><p>??: {data.collectedAt}</p><article className="rounded border border-slate-300 bg-white p-3 dark:border-slate-600 dark:bg-slate-900"><h3 className="font-semibold">?? ?? ? ?? ?? ?? ??</h3><p>{data.summary.tradingInputHealthy?'??':'?? ?? ??'} ? ?? ?? {data.summary.candleIssueCount} / ?? {data.summary.missingBarsCount} / ?? {data.summary.staleBarCount} / BTC ??? {data.summary.btcGateUnknownCount} / 404 {data.summary.delistedMarketCount} / H1 ?? {data.summary.backtestStaleH1Count}</p>{data.tradingInput.candleIssues.map((r,i)=><p key={i}>{r.key} ? {r.category} ? {r.detail}</p>)}<p>404 ??: {data.tradingInput.delistedMarkets404.join(', ')||'??'}</p>{data.tradingInput.backtestStaleH1Gaps.map((r,i)=><p key={i}>{r.coinPair} {r.timeframe} ? {r.latestCandleAt||'?? ??'} ? {r.gapDays}? / {r.barCount}?</p>)}</article><article className="rounded border border-slate-300 bg-white p-3 dark:border-slate-600 dark:bg-slate-900"><h3 className="font-semibold">?? ?? ? ??? ???</h3><p>{data.summary.auxiliarySourcesHealthy?'??':'?? ?? ??'} ? ?? {data.summary.enabledNewsSourceCount} / ??? {data.summary.unhealthyNewsSourceCount}</p>{data.auxiliarySources.newsSources.length?data.auxiliarySources.newsSources.map(r=><p key={r.sourceId}>{r.displayName} ? {r.enabled?'??':'???'} ? {r.status} ? {r.failureKind||'?? ??'} ? ?? ?? {r.consecutiveFailures} ? ?? {r.lastAttemptAt||'??'} ? ?? {r.lastSuccessAt||'??'} ? ?? {r.lastFetchedCount} / ?? {r.lastSavedCount}</p>):<p>?? ?? ??</p>}</article></>}</section>;
}
