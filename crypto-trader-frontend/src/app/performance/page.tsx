'use client';

import Link from 'next/link';
import { PageHeader } from '@/components/ui/MinimalLayout';
import { useState, type ReactNode } from 'react';
import { useQuery } from '@tanstack/react-query';
import { EntryPauseNotice } from '@/components/trading/EntryPauseNotice';
import { useDynamicSessions } from '@/hooks';
import { tradingApi, logsApi } from '@/lib/api';
import { getListViewState } from '@/lib/listViewState';
import { formatSignedPct, pnlTextClass, signedPrefix } from '@/lib/pnlColor';
import { num } from '@/lib/sessionDetail/format';
import { parseWatchlist } from '@/lib/sessionDetail/model';
import {
    formatPerformanceValue as fmt, PERFORMANCE_DEFAULT_DATE, REGIME_HISTORY_SIZE,
    parseRegimeStrategyChanges, performanceRangeLabel, requirePerformanceData, shouldLoadPerformance, type PerformanceTab,
} from '@/lib/performanceView';
import type { PerformanceSummary, SessionPerformance, RegimeStat, RegimeChangeLog } from '@/lib/types';

function pnlClass(n: number | null | undefined): string {
    return pnlTextClass(n);
}

function ratioClass(n: number | null | undefined): string {
    if (n == null) return 'text-[#8b95a1]';
    if (n >= 1) return 'text-[#f04452] dark:text-[#ff5c69]';
    if (n > 0) return 'text-[#191f28] dark:text-white';
    if (n === 0) return 'text-[#191f28] dark:text-white';
    return 'text-[#3182f6] dark:text-[#4b94ff]';
}

function SummaryCard({ label, value, sub }: { label: string; value: ReactNode; sub?: ReactNode }) {
    return (
        <div className="bg-white dark:bg-[#181a21] rounded-2xl p-4 border border-[#e5e8eb]/80 dark:border-[#282c38]">
            <p className="text-xs text-[#8b95a1] mb-1 font-medium">{label}</p>
            <div className="text-lg font-bold text-[#191f28] dark:text-white tabular-nums">{value}</div>
            {sub && <div className="text-xs text-[#8b95a1] mt-0.5 tabular-nums">{sub}</div>}
        </div>
    );
}

const REGIME_COLOR: Record<string, string> = {
    TREND:        'bg-blue-100 text-blue-950 dark:bg-blue-950 dark:text-blue-100 border-blue-600 dark:border-blue-400',
    RANGE:        'bg-purple-100 text-purple-950 dark:bg-purple-950 dark:text-purple-100 border-purple-600 dark:border-purple-400',
    VOLATILITY:   'bg-orange-100 text-orange-950 dark:bg-orange-950 dark:text-orange-100 border-orange-600 dark:border-orange-400',
    TRANSITIONAL: 'bg-slate-100 text-slate-800 border-slate-500 dark:bg-slate-700 dark:text-slate-100 dark:border-slate-400',
    UNKNOWN:      'bg-slate-100 text-slate-800 border-slate-500 dark:bg-slate-700 dark:text-slate-100 dark:border-slate-400',
};
const REGIME_LABEL: Record<string, string> = {
    TREND: '추세', RANGE: '횡보', VOLATILITY: '변동성', TRANSITIONAL: '전환', UNKNOWN: '미감지',
};

function RegimeBreakdownSection({ data }: { data: Record<string, RegimeStat> }) {
    const entries = Object.entries(data).filter(([, v]) => v.trades > 0);
    if (entries.length === 0) return null;
    return (
        <div className="bg-white dark:bg-[#181a21] rounded-2xl border border-[#e5e8eb]/80 dark:border-[#282c38]">
            <div className="px-5 py-4 border-b border-[#f2f4f6] dark:border-[#222632]">
                <h2 className="text-sm font-semibold text-foreground">레짐별 성과</h2>
                <p className="text-xs text-[#8b95a1] mt-0.5">포지션 진입 시점 시장 상태별 승률·손익 분리</p>
            </div>
            <div className="p-4 grid grid-cols-2 md:grid-cols-4 gap-3">
                {entries.map(([regime, stat]) => (
                    <div key={regime} className={`rounded-xl p-4 border ${REGIME_COLOR[regime] ?? REGIME_COLOR['UNKNOWN']}`}>
                        <p className="text-xs font-semibold uppercase tracking-wider mb-2">
                            {REGIME_LABEL[regime] ?? regime}
                        </p>
                        <div className="text-lg font-bold tabular-nums">
                            <span className={pnlClass(stat.totalPnl)}>
                                {fmt(stat.totalPnl, { signed: true, unit: '원' })}
                            </span>
                        </div>
                        <div className="text-xs mt-1 space-y-0.5">
                            <div>거래: {stat.trades}건</div>
                            <div>승률: {fmt(stat.winRatePct, { decimals: 1, unit: '%' })}
                                <span className="opacity-80 ml-1">({stat.wins}승 {stat.trades - stat.wins}패)</span>
                            </div>
                        </div>
                    </div>
                ))}
            </div>
        </div>
    );
}

const EXIT_REASON_COLOR: Record<string, string> = {
    STOP_LOSS:      'bg-red-100 text-red-950 dark:bg-red-950 dark:text-red-100 border-red-600 dark:border-red-400',
    TRAILING_STOP:  'bg-emerald-100 text-emerald-950 dark:bg-emerald-950 dark:text-emerald-100 border-emerald-600 dark:border-emerald-400',
    TAKE_PROFIT:    'bg-green-100 text-green-950 dark:bg-green-950 dark:text-green-100 border-green-600 dark:border-green-400',
    STRATEGY_SELL:  'bg-blue-100 text-blue-950 dark:bg-blue-950 dark:text-blue-100 border-blue-600 dark:border-blue-400',
    FORCED_STOP:    'bg-yellow-100 text-yellow-950 dark:bg-yellow-950 dark:text-yellow-100 border-yellow-600 dark:border-yellow-400',
    PHANTOM:        'bg-purple-100 text-purple-950 dark:bg-purple-950 dark:text-purple-100 border-purple-600 dark:border-purple-400',
    OTHER:          'bg-slate-100 text-slate-800 border-slate-500 dark:bg-slate-700 dark:text-slate-100 dark:border-slate-400',
};
const EXIT_REASON_LABEL: Record<string, string> = {
    STOP_LOSS: '손절(SL)', TRAILING_STOP: '트레일링 익절', TAKE_PROFIT: '익절(TP)', STRATEGY_SELL: '전략 매도',
    FORCED_STOP: '강제청산(정지)', PHANTOM: '자동정리(팬텀)', OTHER: '기타',
};

function ExitReasonBreakdownSection({ data }: { data: Record<string, RegimeStat> }) {
    const entries = Object.entries(data).filter(([, v]) => v.trades > 0);
    if (entries.length === 0) return null;
    const totalTrades = entries.reduce((sum, [, v]) => sum + v.trades, 0);
    return (
        <div className="bg-white dark:bg-[#181a21] rounded-2xl border border-[#e5e8eb]/80 dark:border-[#282c38]">
            <div className="px-5 py-4 border-b border-[#f2f4f6] dark:border-[#222632]">
                <h2 className="text-sm font-semibold text-foreground">청산 경로 분포</h2>
                <p className="text-xs text-[#8b95a1] mt-0.5">실제 청산이 손절/익절/전략신호/강제청산 중 무엇으로 이뤄졌는지</p>
            </div>
            <div className="p-4 grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-3">
                {entries.map(([reason, stat]) => (
                    <div key={reason} className={`rounded-xl p-4 border ${EXIT_REASON_COLOR[reason] ?? EXIT_REASON_COLOR['OTHER']}`}>
                        <p className="text-xs font-semibold uppercase tracking-wider mb-2">
                            {EXIT_REASON_LABEL[reason] ?? reason}
                        </p>
                        <div className="text-lg font-bold tabular-nums">
                            <span className={pnlClass(stat.totalPnl)}>
                                {fmt(stat.totalPnl, { signed: true, unit: '원' })}
                            </span>
                        </div>
                        <div className="text-xs mt-1 space-y-0.5">
                            <div>거래: {stat.trades}건
                                <span className="opacity-80 ml-1">
                                    ({fmt((stat.trades / totalTrades) * 100, { unit: '%' })})
                                </span>
                            </div>
                            <div>승률: {fmt(stat.winRatePct, { decimals: 1, unit: '%' })}
                                <span className="opacity-80 ml-1">({stat.wins}승 {stat.trades - stat.wins}패)</span>
                            </div>
                        </div>
                    </div>
                ))}
            </div>
        </div>
    );
}

const REGIME_ARROW: Record<string, string> = {
    TREND: '↗', RANGE: '↔', VOLATILITY: '↕', TRANSITIONAL: '~', UNKNOWN: '?',
};

function RegimeHistorySection({ history }: { history: RegimeChangeLog[] }) {
    if (history.length === 0) return null;
    return (
        <div className="bg-white dark:bg-[#181a21] rounded-2xl border border-[#e5e8eb]/80 dark:border-[#282c38]">
            <div className="px-5 py-4 border-b border-[#f2f4f6] dark:border-[#222632]">
                <h2 className="text-sm font-semibold text-foreground">레짐 전환 이력</h2>
                <p className="text-xs text-[#8b95a1] mt-0.5">KRW-BTC H1 기준 시장 상태 변화 기록 (최근 {history.length}건)</p>
            </div>
            <div className="p-4 space-y-2 max-h-80 overflow-y-auto">
                {history.map((r) => {
                    const toColor = REGIME_COLOR[r.toRegime] ?? REGIME_COLOR['UNKNOWN'];
                    const fromColor = r.fromRegime
                        ? REGIME_COLOR[r.fromRegime] ?? REGIME_COLOR['UNKNOWN']
                        : 'bg-slate-100 text-slate-800 border-slate-500 dark:bg-slate-700 dark:text-slate-100 dark:border-slate-400';
                    const changes = parseRegimeStrategyChanges(r.strategyChangesJson);
                    return (
                        <div key={r.id} className="flex flex-wrap items-center gap-3 p-3 rounded-xl bg-[#f9fafb] dark:bg-[#14161c] border border-[#e5e8eb] dark:border-[#282c38]">
                            <span className="text-xs text-[#8b95a1] w-36 shrink-0 tabular-nums">
                                {r.detectedAt.substring(0, 16).replace('T', ' ')}
                            </span>
                            <div className="flex items-center gap-2 flex-1">
                                {r.fromRegime ? (
                                    <span className={`text-xs px-2 py-0.5 rounded border font-medium ${fromColor}`}>
                                        {REGIME_ARROW[r.fromRegime] ?? ''} {REGIME_LABEL[r.fromRegime] ?? r.fromRegime}
                                    </span>
                                ) : (
                                    <span className="text-xs text-[#8b95a1] italic">초기</span>
                                )}
                                <span className="text-[#8b95a1] text-xs">→</span>
                                <span className={`text-xs px-2 py-0.5 rounded border font-semibold ${toColor}`}>
                                    {REGIME_ARROW[r.toRegime] ?? ''} {REGIME_LABEL[r.toRegime] ?? r.toRegime}
                                </span>
                            </div>
                            {changes.length > 0 && (
                                <div className="flex gap-1 flex-wrap justify-end max-w-xs">
                                    {changes.slice(0, 3).map((c, i) => {
                                        const isActivated = c.startsWith('ACTIVATED:');
                                        const name = c.replace(/^(ACTIVATED|DEACTIVATED):/, '');
                                        return (
                                            <span key={i} className={`text-xs px-1.5 py-0.5 rounded ${isActivated ? 'bg-green-100 text-green-950 dark:bg-green-950 dark:text-green-100' : 'bg-red-100 text-red-950 dark:bg-red-950 dark:text-red-100'}`}>
                                                {isActivated ? '+' : '-'}{name}
                                            </span>
                                        );
                                    })}
                                    {changes.length > 3 && (
                                        <span className="text-xs text-[#8b95a1]">+{changes.length - 3}개</span>
                                    )}
                                </div>
                            )}
                        </div>
                    );
                })}
            </div>
        </div>
    );
}

function MonthlyReturnsTable({ data }: { data: Record<string, number> }) {
    const entries = Object.entries(data).sort(([a], [b]) => a.localeCompare(b));
    if (entries.length === 0) return null;

    return (
        <div className="bg-white dark:bg-[#181a21] rounded-2xl border border-[#e5e8eb]/80 dark:border-[#282c38]">
            <div className="px-5 py-4 border-b border-[#f2f4f6] dark:border-[#222632]">
                <h2 className="text-sm font-semibold text-foreground">월별 수익률</h2>
            </div>
            <div className="p-4 flex flex-wrap gap-2">
                {entries.map(([month, ret]) => (
                    <div key={month} className="flex flex-col items-center bg-[#f2f4f6] dark:bg-[#20232d] rounded-xl px-3.5 py-2 min-w-[84px]">
                        <span className="text-xs text-[#8b95a1]">{month}</span>
                        <span className={`text-sm font-bold tabular-nums ${pnlClass(ret)}`}>
                            {fmt(ret, { signed: true, decimals: 2, unit: '%' })}
                        </span>
                    </div>
                ))}
            </div>
        </div>
    );
}

/** 동적 멀티코인(DYNAMIC REAL) 실전 세션 장부 성과 현황 — LIVE 서버 집계와 분리해 정확히 표시한다. */
function DynamicRealPerformanceSection({ showRunningOnly }: { showRunningOnly: boolean }) {
    const dynamic = useDynamicSessions();
    const realSessions = (dynamic.data ?? []).filter(
        s => s.tradingMode === 'REAL' && s.status !== 'DELETED',
    );
    const visible = showRunningOnly
        ? realSessions.filter(s => s.status === 'RUNNING')
        : realSessions;

    return (
        <div className="bg-white dark:bg-[#181a21] rounded-2xl border border-[#e5e8eb]/80 dark:border-[#282c38]">
            <div className="px-5 py-4 border-b border-[#f2f4f6] dark:border-[#222632] flex flex-wrap items-center justify-between gap-3">
                <div>
                    <h2 className="text-sm font-semibold text-foreground">
                        동적 멀티코인 실전 세션 ({visible.length}{showRunningOnly ? `/${realSessions.length}` : ''}개)
                    </h2>
                    <p className="text-xs text-[#8b95a1] mt-0.5">
                        DYNAMIC(REAL) 장부 기준 현황 · 위 LIVE 서버 집계와 별도 표시
                    </p>
                </div>
                <Link href="/trading/dynamic" className="text-xs font-bold text-[#3182f6] dark:text-[#4b94ff] hover:underline">
                    동적 매매 목록 →
                </Link>
            </div>
            {dynamic.isPending ? (
                <p className="py-8 text-center text-sm text-[#8b95a1]">동적 멀티코인 세션 불러오는 중…</p>
            ) : dynamic.isError ? (
                <p className="py-8 text-center text-sm text-rose-600 dark:text-rose-400">동적 멀티코인 세션을 불러오지 못했습니다.</p>
            ) : visible.length === 0 ? (
                <p className="py-8 text-center text-sm text-[#8b95a1]">
                    {showRunningOnly ? '운영 중인 동적 멀티코인 실전 세션이 없습니다.' : '등록된 동적 멀티코인 실전 세션이 없습니다.'}
                </p>
            ) : (
                <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="동적 멀티코인 실전 세션 성과 표">
                    <table className="w-full text-sm">
                        <thead>
                            <tr className="text-xs text-[#8b95a1] border-b border-[#f2f4f6] dark:border-[#222632]">
                                <th className="text-left py-3 px-4">세션</th>
                                <th className="text-left py-3 px-4">전략 · 주기</th>
                                <th className="text-left py-3 px-4">감시 종목</th>
                                <th className="text-left py-3 px-4">상태</th>
                                <th className="text-right py-3 px-4">투자원금</th>
                                <th className="text-right py-3 px-4">현재 장부자산</th>
                                <th className="text-right py-3 px-4">장부 손익</th>
                                <th className="text-right py-3 px-4">수익률</th>
                                <th className="text-right py-3 px-4">상세</th>
                            </tr>
                        </thead>
                        <tbody className="divide-y divide-[#f2f4f6] dark:divide-[#222632]">
                            {visible.map(s => {
                                const id = Number(s.id);
                                const init = num(s.initialCapital);
                                const total = num(s.totalAssetKrw);
                                const pnl = init.ok && total.ok ? total.v - init.v : null;
                                const retPct = init.ok && total.ok && init.v > 0 ? ((total.v - init.v) / init.v) * 100 : null;
                                const wl = parseWatchlist(s.watchlistJson);
                                return (
                                    <tr key={id} className="hover:bg-[#f9fafb] dark:hover:bg-[#20232d]/60 transition-colors">
                                        <td className="py-3 px-4 font-bold tabular-nums">
                                            <span className="mr-1.5 rounded-full bg-violet-500/12 px-2 py-0.5 text-[10px] font-bold text-violet-700 dark:text-violet-300">DYNAMIC</span>
                                            #{id}
                                        </td>
                                        <td className="py-3 px-4 font-medium">
                                            {typeof s.strategyType === 'string' ? s.strategyType : '—'}
                                            <span className="text-[#8b95a1] ml-1.5 text-xs">{typeof s.timeframe === 'string' ? s.timeframe : ''}</span>
                                        </td>
                                        <td className="py-3 px-4 text-xs text-[#4e5968] dark:text-[#b0b8c5]">
                                            {wl.state === 'ok' ? `${wl.coins.length}종목 감시` : `최대 ${num(s.targetWatchSize).ok ? String(s.targetWatchSize) : '?'}종목`}
                                        </td>
                                        <td className="py-3 px-4">
                                            <span className={`text-xs font-semibold px-2.5 py-0.5 rounded-full ${
                                                s.status === 'RUNNING'
                                                    ? 'bg-emerald-500/12 text-emerald-700 dark:text-emerald-300'
                                                    : 'bg-[#f2f4f6] text-[#4e5968] dark:bg-[#20232d] dark:text-[#b0b8c5]'
                                            }`}>
                                                {s.status === 'RUNNING' ? '실행중' : String(s.status ?? '중단')}
                                            </span>
                                        </td>
                                        <td className="py-3 px-4 text-right tabular-nums">{init.ok ? `${Math.round(init.v).toLocaleString('ko-KR')}원` : '—'}</td>
                                        <td className="py-3 px-4 text-right font-semibold tabular-nums">{total.ok ? `${Math.round(total.v).toLocaleString('ko-KR')}원` : '—'}</td>
                                        <td className={`py-3 px-4 text-right font-semibold tabular-nums ${pnlClass(pnl)}`}>
                                            {pnl === null ? '—' : `${signedPrefix(pnl)}${Math.round(pnl).toLocaleString('ko-KR')}원`}
                                        </td>
                                        <td className={`py-3 px-4 text-right font-semibold tabular-nums ${pnlClass(retPct)}`}>
                                            {retPct === null ? '—' : formatSignedPct(retPct)}
                                        </td>
                                        <td className="py-3 px-4 text-right">
                                            <Link href={`/trading/dynamic/${id}`} className="text-xs font-bold text-[#3182f6] dark:text-[#4b94ff] hover:underline">
                                                상세
                                            </Link>
                                        </td>
                                    </tr>
                                );
                            })}
                        </tbody>
                    </table>
                </div>
            )}
        </div>
    );
}

function SessionTable({ sessions }: { sessions: SessionPerformance[] }) {
    return (
        <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="세션별 성과 표">
            <table className="w-full text-sm">
                <thead>
                    <tr className="text-xs text-[#8b95a1] border-b border-[#f2f4f6] dark:border-[#222632]">
                        <th className="text-left py-3 px-3">전략</th>
                        <th className="text-left py-3 px-3">코인</th>
                        <th className="text-left py-3 px-3">상태</th>
                        <th className="text-right py-3 px-3">투자원금</th>
                        <th className="text-right py-3 px-3">실현손익</th>
                        <th className="text-right py-3 px-3">수익률</th>
                        <th className="text-right py-3 px-3">거래/승률</th>
                        <th className="text-right py-3 px-3 text-orange-700 dark:text-orange-300">MDD</th>
                        <th className="text-right py-3 px-3 text-sky-700 dark:text-sky-300">Sharpe</th>
                        <th className="text-right py-3 px-3 text-sky-700 dark:text-sky-300">Sortino</th>
                        <th className="text-right py-3 px-3 text-purple-700 dark:text-purple-300">승패비</th>
                        <th className="text-right py-3 px-3 text-[#8b95a1]">연속손실</th>
                        <th className="text-left py-3 px-3">시작일</th>
                    </tr>
                </thead>
                <tbody className="divide-y divide-[#f2f4f6] dark:divide-[#222632]">
                    {sessions.map((s) => (
                        <tr key={s.sessionId} className="hover:bg-[#f9fafb] dark:hover:bg-[#20232d]/60 transition-colors">
                            <td className="py-3 px-3 font-medium text-foreground">
                                <Link href={`/trading/${s.sessionId}`} className="hover:text-[#3182f6] dark:hover:text-[#4b94ff] hover:underline">
                                    {s.strategyType}
                                </Link>
                            </td>
                            <td className="py-3 px-3 text-foreground">{s.coinPair}<span className="text-[#8b95a1] ml-1 text-xs">{s.timeframe}</span></td>
                            <td className="py-3 px-3">
                                <span className={`text-xs font-semibold px-2.5 py-0.5 rounded-full ${
                                    s.status === 'RUNNING' ? 'bg-emerald-500/12 text-emerald-700 dark:text-emerald-300' : 'bg-[#f2f4f6] text-[#4e5968] dark:bg-[#20232d] dark:text-[#b0b8c5]'
                                }`}>
                                    {s.status === 'RUNNING' ? '실행중' : '중단'}
                                </span>
                            </td>
                            <td className="py-3 px-3 text-right text-foreground tabular-nums">{fmt(s.initialCapital, { unit: '원' })}</td>
                            <td className={`py-3 px-3 text-right font-semibold tabular-nums ${pnlClass(s.realizedPnl)}`}>
                                {fmt(s.realizedPnl, { signed: true, unit: '원' })}
                            </td>
                            <td className={`py-3 px-3 text-right font-semibold tabular-nums ${pnlClass(s.returnRatePct)}`}>
                                {fmt(s.returnRatePct, { signed: true, decimals: 2, unit: '%' })}
                            </td>
                            <td className="py-3 px-3 text-right text-foreground tabular-nums">
                                {s.totalTrades}건
                                <span className="text-[#8b95a1] ml-1">
                                    {fmt(s.totalTrades > 0 ? s.winRatePct : null, { decimals: 1, unit: '%' })}
                                </span>
                            </td>
                            <td className={`py-3 px-3 text-right font-medium tabular-nums ${s.mddPct != null && s.mddPct < -10 ? 'text-[#3182f6] dark:text-[#4b94ff]' : s.mddPct != null && s.mddPct < -5 ? 'text-amber-700 dark:text-amber-300' : 'text-foreground'}`}>
                                {fmt(s.mddPct, { decimals: 2, unit: '%' })}
                            </td>
                            <td className={`py-3 px-3 text-right tabular-nums ${ratioClass(s.sharpeRatio)}`}>
                                {fmt(s.sharpeRatio, { decimals: 2 })}
                            </td>
                            <td className={`py-3 px-3 text-right tabular-nums ${ratioClass(s.sortinoRatio)}`}>
                                {fmt(s.sortinoRatio, { decimals: 2 })}
                            </td>
                            <td className={`py-3 px-3 text-right tabular-nums ${ratioClass(s.winLossRatio)}`}>
                                {fmt(s.winLossRatio, { decimals: 2 })}
                            </td>
                            <td className={`py-3 px-3 text-right tabular-nums ${s.maxConsecutiveLoss != null && s.maxConsecutiveLoss >= 5 ? 'text-rose-700 dark:text-rose-300' : s.maxConsecutiveLoss != null && s.maxConsecutiveLoss >= 3 ? 'text-amber-700 dark:text-amber-300' : 'text-foreground'}`}>
                                {s.maxConsecutiveLoss != null ? `${s.maxConsecutiveLoss}연` : '-'}
                            </td>
                            <td className="py-3 px-3 text-[#8b95a1] text-xs tabular-nums">
                                {s.startedAt ? s.startedAt.substring(0, 10) : '-'}
                            </td>
                        </tr>
                    ))}
                </tbody>
            </table>
        </div>
    );
}

function LivePerformanceSummary({ data }: { data: PerformanceSummary }) {
    return (
        <>
            <div>
                <h2 className="text-xs font-semibold text-[#8b95a1] uppercase tracking-wider mb-3">LIVE 손익 요약 (서버 집계)</h2>
                <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-7 gap-3">
                    <SummaryCard label="총 투자원금" value={fmt(data.totalInitialCapital, { unit: '원' })} />
                    <SummaryCard
                        label="실현손익"
                        value={<span className={pnlClass(data.totalRealizedPnl)}>{fmt(data.totalRealizedPnl, { signed: true, unit: '원' })}</span>}
                    />
                    <SummaryCard
                        label="미실현손익"
                        value={<span className={pnlClass(data.totalUnrealizedPnl)}>{fmt(data.totalUnrealizedPnl, { signed: true, unit: '원' })}</span>}
                    />
                    <SummaryCard
                        label="총 손익"
                        value={<span className={pnlClass(data.totalPnl)}>{fmt(data.totalPnl, { signed: true, unit: '원' })}</span>}
                    />
                    <SummaryCard
                        label="수익률"
                        value={<span className={pnlClass(data.returnRatePct)}>{fmt(data.returnRatePct, { signed: true, decimals: 2, unit: '%' })}</span>}
                    />
                    <SummaryCard
                        label="승률"
                        value={fmt(data.winRatePct, { decimals: 1, unit: '%' })}
                        sub={`${data.winCount}승 ${data.lossCount}패`}
                    />
                    <SummaryCard
                        label="총 거래수 / 수수료"
                        value={`${data.totalTrades}건`}
                        sub={`수수료 ${fmt(data.totalFee, { unit: '원' })}`}
                    />
                </div>
            </div>

            {data.totalTrades > 0 && (
                <div>
                    <h2 className="text-xs font-semibold text-[#8b95a1] uppercase tracking-wider mb-3">리스크 조정 지표</h2>
                    <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-6 gap-3">
                        <SummaryCard
                            label="MDD (최대 낙폭)"
                            value={
                                <span className={data.mddPct != null && data.mddPct < -10 ? 'text-[#3182f6] dark:text-[#4b94ff]' : data.mddPct != null && data.mddPct < -5 ? 'text-amber-700 dark:text-amber-300' : 'text-foreground'}>
                                    {fmt(data.mddPct, { decimals: 2, unit: '%' })}
                                </span>
                            }
                            sub="낮을수록 안전"
                        />
                        <SummaryCard
                            label="Sharpe Ratio"
                            value={<span className={ratioClass(data.sharpeRatio)}>{fmt(data.sharpeRatio, { decimals: 2 })}</span>}
                            sub="1 이상 양호"
                        />
                        <SummaryCard
                            label="Sortino Ratio"
                            value={<span className={ratioClass(data.sortinoRatio)}>{fmt(data.sortinoRatio, { decimals: 2 })}</span>}
                            sub="하방 리스크 기준"
                        />
                        <SummaryCard
                            label="Calmar Ratio"
                            value={<span className={ratioClass(data.calmarRatio)}>{fmt(data.calmarRatio, { decimals: 2 })}</span>}
                            sub="수익/MDD 비율"
                        />
                        <SummaryCard
                            label="승패비"
                            value={<span className={ratioClass(data.winLossRatio)}>{fmt(data.winLossRatio, { decimals: 2 })}</span>}
                            sub={`평균 수익 ${fmt(data.avgProfitPct, { decimals: 2, unit: '%' })} / 손실 ${fmt(data.avgLossPct, { decimals: 2, unit: '%' })}`}
                        />
                        <SummaryCard
                            label="최대 연속 손실"
                            value={
                                <span className={data.maxConsecutiveLoss != null && data.maxConsecutiveLoss >= 5 ? 'text-rose-700 dark:text-rose-300' : data.maxConsecutiveLoss != null && data.maxConsecutiveLoss >= 3 ? 'text-amber-700 dark:text-amber-300' : 'text-foreground'}>
                                    {data.maxConsecutiveLoss != null ? `${data.maxConsecutiveLoss}연패` : '-'}
                                </span>
                            }
                            sub="연속 손실 횟수"
                        />
                    </div>
                </div>
            )}

            {data.exitReasonBreakdown && Object.keys(data.exitReasonBreakdown).length > 0 && (
                <ExitReasonBreakdownSection data={data.exitReasonBreakdown} />
            )}

            {data.regimeBreakdown && Object.keys(data.regimeBreakdown).length > 0 && (
                <RegimeBreakdownSection data={data.regimeBreakdown} />
            )}

            {data.monthlyReturns && Object.keys(data.monthlyReturns).length > 0 && (
                <MonthlyReturnsTable data={data.monthlyReturns} />
            )}
        </>
    );
}

function ReadError({ message, retry, fetching, previous }: {
    message: string;
    retry: () => void;
    fetching: boolean;
    previous?: { time: number; range: string };
}) {
    return (
        <div className="rounded-2xl border border-rose-500/30 bg-rose-500/8 px-4 py-3 text-sm text-rose-800 dark:text-rose-200">
            <div role="alert">
                <p>{message}</p>
                {previous && (
                    <p>마지막 성공 시각 {new Date(previous.time).toLocaleString('ko-KR')} · 적용 범위 {previous.range}</p>
                )}
            </div>
            <button type="button" onClick={retry} disabled={fetching} className="mt-2 font-semibold underline disabled:cursor-wait cursor-pointer">
                다시 시도
            </button>
        </div>
    );
}

export default function PerformancePage() {
    const [tab, setTab] = useState<PerformanceTab>('live');
    const [showRunningOnly, setShowRunningOnly] = useState(true);
    const [closedSince, setClosedSince] = useState(PERFORMANCE_DEFAULT_DATE);
    const liveEnabled = shouldLoadPerformance(tab);

    // 청산일별 캐시와 취소 신호로 이전 범위의 응답이 현재 성과에 반영되지 않도록 한다.
    const live = useQuery({
        queryKey: ['live-performance', closedSince],
        queryFn: async ({ signal }) => {
            const data = requirePerformanceData(await tradingApi.getPerformance(closedSince || undefined, signal));
            if (!Array.isArray(data.sessions)) throw new Error('성과 응답에서 세션 목록을 확인할 수 없습니다.');
            return data;
        },
        enabled: liveEnabled,
    });
    const regime = useQuery({
        queryKey: ['performance-regime-history', REGIME_HISTORY_SIZE],
        queryFn: async ({ signal }) => {
            const history = requirePerformanceData(await logsApi.regimeHistory(REGIME_HISTORY_SIZE, signal));
            if (!Array.isArray(history)) throw new Error('레짐 이력 목록을 확인할 수 없습니다.');
            return history;
        },
        enabled: liveEnabled,
    });

    const data = live.data;
    const runningSessions = data?.sessions.filter(session => session.status === 'RUNNING') ?? [];
    const visibleSessions = showRunningOnly ? runningSessions : data?.sessions ?? [];
    const listState = getListViewState({
        total: data?.sessions.length,
        visible: visibleSessions.length,
        isError: live.isError,
    });
    const fetching = live.isFetching || regime.isFetching;

    return (
        <div className="space-y-6 max-w-screen-xl min-w-0">
            <PageHeader
                title="손익 대시보드"
                subtitle="실전매매(LIVE · DYNAMIC) 성과 및 레짐 이력"
                actions={
                    liveEnabled ? (
                        <button
                            type="button"
                            onClick={() => {
                                void live.refetch();
                                void regime.refetch();
                            }}
                            disabled={fetching}
                            className="px-4 py-2 text-sm bg-[#3182f6] hover:bg-[#1b64da] disabled:cursor-wait text-white font-semibold rounded-xl transition-colors cursor-pointer"
                        >
                            {fetching ? '조회 중…' : '새로고침'}
                        </button>
                    ) : undefined
                }
            />

            {liveEnabled && <EntryPauseNotice />}
            {liveEnabled && (
                <div className="flex flex-wrap items-center gap-2 text-xs text-[#4e5968] dark:text-[#b0b8c5] bg-white dark:bg-[#181a21] border border-[#e5e8eb] dark:border-[#282c38] rounded-xl px-3.5 py-2.5 w-fit max-w-full">
                    <span className="whitespace-nowrap font-semibold">청산일 기준</span>
                    <input
                        aria-label="청산일 기준 시작 날짜"
                        type="date"
                        value={closedSince}
                        onChange={e => setClosedSince(e.target.value)}
                        className="bg-[#f9fafb] dark:bg-[#14161c] text-foreground rounded-lg px-2 py-1 text-xs border border-[#e5e8eb] dark:border-[#282c38]"
                    />
                    <span className="whitespace-nowrap">이후만 집계</span>
                    {closedSince && (
                        <button
                            type="button"
                            onClick={() => setClosedSince('')}
                            className="text-[#3182f6] dark:text-[#4b94ff] font-semibold underline underline-offset-2 cursor-pointer"
                        >
                            전체 기간 보기
                        </button>
                    )}
                    {closedSince === PERFORMANCE_DEFAULT_DATE && (
                        <span className="text-[#8b95a1]">(P0 체결가 수정 이전 오염 데이터 제외 — 기본값)</span>
                    )}
                </div>
            )}

            {/* 탭 */}
            <div className="inline-flex gap-1 bg-[#f2f4f6] dark:bg-[#20232d] rounded-xl p-1">
                {(['live', 'paper'] as const).map(t => (
                    <button
                        key={t}
                        type="button"
                        aria-pressed={tab === t}
                        onClick={() => setTab(t)}
                        className={`px-5 py-2 rounded-lg text-sm font-semibold transition-colors cursor-pointer ${
                            tab === t
                                ? 'bg-white dark:bg-[#181a21] text-[#191f28] dark:text-white shadow-xs'
                                : 'text-[#8b95a1] hover:text-[#4e5968] dark:hover:text-[#d1d6db]'
                        }`}
                    >
                        {t === 'live' ? '실전매매' : '모의투자'}
                    </button>
                ))}
            </div>

            {!liveEnabled ? (
                <p className="rounded-2xl border border-[#e5e8eb] bg-white p-5 text-sm text-[#4e5968] dark:border-[#282c38] dark:bg-[#181a21] dark:text-[#b0b8c5]">
                    보호 세션이 포함된 모의투자 성과는 평가 시점까지 제공하지 않습니다.
                </p>
            ) : (
                <>
                    {live.isError && (
                        <ReadError
                            message="실전 성과를 불러오지 못했습니다."
                            retry={() => { void live.refetch(); }}
                            fetching={live.isFetching}
                            previous={data && { time: live.dataUpdatedAt, range: performanceRangeLabel(closedSince) }}
                        />
                    )}
                    {listState === 'loading' && <p role="status" className="py-12 text-center text-sm text-[#8b95a1]">실전 성과를 불러오는 중…</p>}
                    {data && (
                        <>
                            <LivePerformanceSummary data={data} />

                            {/* LIVE 세션별 테이블 */}
                            <div className="bg-white dark:bg-[#181a21] rounded-2xl border border-[#e5e8eb]/80 dark:border-[#282c38]">
                                <div className="px-5 py-4 border-b border-[#f2f4f6] dark:border-[#222632] flex flex-wrap items-center justify-between gap-3">
                                    <div>
                                        <h2 className="text-sm font-semibold text-foreground">
                                            LIVE 세션별 성과 ({visibleSessions.length}{showRunningOnly ? `/${data.sessions.length}` : ''}개)
                                        </h2>
                                        <p className="text-xs text-[#8b95a1] mt-0.5">MDD·Sharpe·Sortino는 실현된 거래 기준 계산</p>
                                    </div>
                                    <label className="flex items-center gap-1.5 text-xs font-semibold text-[#4e5968] dark:text-[#b0b8c5] cursor-pointer select-none">
                                        <input
                                            type="checkbox"
                                            checked={showRunningOnly}
                                            onChange={e => setShowRunningOnly(e.target.checked)}
                                            className="size-4 accent-[#3182f6]"
                                        />
                                        운영 중만 보기
                                        <span className="text-[#8b95a1]">({runningSessions.length})</span>
                                    </label>
                                </div>
                                {listState === 'empty' && (
                                    <p className="py-12 text-center text-sm text-[#8b95a1]">조회된 LIVE 세션이 없습니다.</p>
                                )}
                                {listState === 'filtered-empty' && (
                                    <div className="space-y-2 py-12 text-center text-sm text-[#8b95a1]">
                                        <p>운영 중인 LIVE 세션이 없습니다.</p>
                                        <button type="button" className="font-semibold text-[#3182f6] dark:text-[#4b94ff] underline cursor-pointer" onClick={() => setShowRunningOnly(false)}>
                                            전체 세션 보기
                                        </button>
                                    </div>
                                )}
                                {listState === 'ready' && <SessionTable sessions={visibleSessions} />}
                            </div>
                        </>
                    )}

                    {/* 동적 멀티코인(DYNAMIC REAL) 실전 세션 현황 */}
                    <DynamicRealPerformanceSection showRunningOnly={showRunningOnly} />

                    {regime.isError && (
                        <ReadError
                            message="레짐 전환 이력을 불러오지 못했습니다."
                            retry={() => { void regime.refetch(); }}
                            fetching={regime.isFetching}
                            previous={regime.data && { time: regime.dataUpdatedAt, range: 'KRW-BTC H1 최근 50건' }}
                        />
                    )}
                    {regime.isPending && <p role="status" className="text-sm text-[#8b95a1]">레짐 전환 이력을 불러오는 중…</p>}
                    {regime.data?.length === 0 && <p className="text-sm text-[#8b95a1]">레짐 전환 이력이 없습니다.</p>}
                    {regime.data && <RegimeHistorySection history={regime.data} />}
                </>
            )}
        </div>
    );
}
