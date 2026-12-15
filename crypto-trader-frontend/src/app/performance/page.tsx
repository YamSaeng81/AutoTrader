'use client';

import { useState, type ReactNode } from 'react';
import { useQuery } from '@tanstack/react-query';
import { EntryPauseNotice } from '@/components/trading/EntryPauseNotice';
import { tradingApi, logsApi } from '@/lib/api';
import { getListViewState } from '@/lib/listViewState';
import {
    formatPerformanceValue as fmt, PERFORMANCE_DEFAULT_DATE, REGIME_HISTORY_SIZE,
    parseRegimeStrategyChanges, performanceRangeLabel, requirePerformanceData, shouldLoadPerformance, type PerformanceTab,
} from '@/lib/performanceView';
import type { PerformanceSummary, SessionPerformance, RegimeStat, RegimeChangeLog } from '@/lib/types';

function pnlClass(n: number | null | undefined): string {
    if (n == null) return 'text-slate-600 dark:text-slate-300';
    if (n > 0) return 'text-green-800 dark:text-green-300';
    if (n < 0) return 'text-red-800 dark:text-red-300';
    return 'text-slate-600 dark:text-slate-300';
}

function ratioClass(n: number | null | undefined): string {
    if (n == null) return 'text-slate-600 dark:text-slate-300';
    if (n >= 1) return 'text-green-800 dark:text-green-300';
    if (n >= 0) return 'text-yellow-800 dark:text-yellow-300';
    return 'text-red-800 dark:text-red-300';
}

function SummaryCard({ label, value, sub }: { label: string; value: ReactNode; sub?: ReactNode }) {
    return (
        <div className="bg-white dark:bg-slate-800 rounded-xl p-4 border border-slate-300 dark:border-slate-600">
            <p className="text-xs text-slate-600 dark:text-slate-300 mb-1">{label}</p>
            <div className="text-lg font-bold text-foreground">{value}</div>
            {sub && <div className="text-xs text-slate-600 dark:text-slate-300 mt-0.5">{sub}</div>}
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
        <div className="bg-white dark:bg-slate-800 rounded-xl border border-slate-300 dark:border-slate-600">
            <div className="px-5 py-4 border-b border-slate-300 dark:border-slate-600">
                <h2 className="text-sm font-semibold text-foreground">레짐별 성과</h2>
                <p className="text-xs text-slate-600 dark:text-slate-300 mt-0.5">포지션 진입 시점 시장 상태별 승률·손익 분리</p>
            </div>
            <div className="p-4 grid grid-cols-2 md:grid-cols-4 gap-3">
                {entries.map(([regime, stat]) => (
                    <div key={regime} className={`rounded-xl p-4 border ${REGIME_COLOR[regime] ?? REGIME_COLOR['UNKNOWN']}`}>
                        <p className="text-xs font-semibold uppercase tracking-wider mb-2">
                            {REGIME_LABEL[regime] ?? regime}
                        </p>
                        <div className="text-lg font-bold">
                            <span className={pnlClass(stat.totalPnl)}>
                                {fmt(stat.totalPnl, { signed: true, unit: '원' })}
                            </span>
                        </div>
                        <div className="text-xs mt-1 space-y-0.5">
                            <div>거래: {stat.trades}건</div>
                            <div>승률: {fmt(stat.winRatePct, { decimals: 1, unit: '%' })}
                                <span className="text-slate-600 dark:text-slate-300 ml-1">({stat.wins}승 {stat.trades - stat.wins}패)</span>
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

/**
 * 청산 경로 분포 — 실제 청산이 SL/TP/전략신호/강제청산 중 무엇으로 이뤄졌는지 (2026-07-02 S-2).
 * 전략 SELL은 EMA/Ichimoku 필터 + 최소보유시간·본전가드로 대부분 억제되는 구조라, 실제 청산이
 * SL/TP에 얼마나 편중돼 있는지 이 섹션으로 확인할 수 있다.
 */
function ExitReasonBreakdownSection({ data }: { data: Record<string, RegimeStat> }) {
    const entries = Object.entries(data).filter(([, v]) => v.trades > 0);
    if (entries.length === 0) return null;
    const totalTrades = entries.reduce((sum, [, v]) => sum + v.trades, 0);
    return (
        <div className="bg-white dark:bg-slate-800 rounded-xl border border-slate-300 dark:border-slate-600">
            <div className="px-5 py-4 border-b border-slate-300 dark:border-slate-600">
                <h2 className="text-sm font-semibold text-foreground">청산 경로 분포</h2>
                <p className="text-xs text-slate-600 dark:text-slate-300 mt-0.5">실제 청산이 손절/익절/전략신호/강제청산 중 무엇으로 이뤄졌는지</p>
            </div>
            <div className="p-4 grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-3">
                {entries.map(([reason, stat]) => (
                    <div key={reason} className={`rounded-xl p-4 border ${EXIT_REASON_COLOR[reason] ?? EXIT_REASON_COLOR['OTHER']}`}>
                        <p className="text-xs font-semibold uppercase tracking-wider mb-2">
                            {EXIT_REASON_LABEL[reason] ?? reason}
                        </p>
                        <div className="text-lg font-bold">
                            <span className={pnlClass(stat.totalPnl)}>
                                {fmt(stat.totalPnl, { signed: true, unit: '원' })}
                            </span>
                        </div>
                        <div className="text-xs mt-1 space-y-0.5">
                            <div>거래: {stat.trades}건
                                <span className="text-slate-600 dark:text-slate-300 ml-1">
                                    ({fmt((stat.trades / totalTrades) * 100, { unit: '%' })})
                                </span>
                            </div>
                            <div>승률: {fmt(stat.winRatePct, { decimals: 1, unit: '%' })}
                                <span className="text-slate-600 dark:text-slate-300 ml-1">({stat.wins}승 {stat.trades - stat.wins}패)</span>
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
        <div className="bg-white dark:bg-slate-800 rounded-xl border border-slate-300 dark:border-slate-600">
            <div className="px-5 py-4 border-b border-slate-300 dark:border-slate-600">
                <h2 className="text-sm font-semibold text-foreground">레짐 전환 이력</h2>
                <p className="text-xs text-slate-600 dark:text-slate-300 mt-0.5">KRW-BTC H1 기준 시장 상태 변화 기록 (최근 {history.length}건)</p>
            </div>
            <div className="p-4 space-y-2 max-h-80 overflow-y-auto">
                {history.map((r) => {
                    const toColor = REGIME_COLOR[r.toRegime] ?? REGIME_COLOR['UNKNOWN'];
                    const fromColor = r.fromRegime
                        ? REGIME_COLOR[r.fromRegime] ?? REGIME_COLOR['UNKNOWN']
                        : 'bg-slate-100 text-slate-800 border-slate-500 dark:bg-slate-700 dark:text-slate-100 dark:border-slate-400';
                    const changes = parseRegimeStrategyChanges(r.strategyChangesJson);
                    return (
                        <div key={r.id} className="flex flex-wrap items-center gap-3 p-3 rounded-lg bg-slate-100 dark:bg-slate-700/50 border border-slate-300 dark:border-slate-600">
                            {/* 타임스탬프 */}
                            <span className="text-xs text-slate-600 dark:text-slate-300 w-36 shrink-0">
                                {r.detectedAt.substring(0, 16).replace('T', ' ')}
                            </span>
                            {/* from → to */}
                            <div className="flex items-center gap-2 flex-1">
                                {r.fromRegime ? (
                                    <span className={`text-xs px-2 py-0.5 rounded border font-medium ${fromColor}`}>
                                        {REGIME_ARROW[r.fromRegime] ?? ''} {REGIME_LABEL[r.fromRegime] ?? r.fromRegime}
                                    </span>
                                ) : (
                                    <span className="text-xs text-slate-600 dark:text-slate-300 italic">초기</span>
                                )}
                                <span className="text-slate-600 dark:text-slate-300 text-xs">→</span>
                                <span className={`text-xs px-2 py-0.5 rounded border font-semibold ${toColor}`}>
                                    {REGIME_ARROW[r.toRegime] ?? ''} {REGIME_LABEL[r.toRegime] ?? r.toRegime}
                                </span>
                            </div>
                            {/* 전략 변경 요약 */}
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
                                        <span className="text-xs text-slate-600 dark:text-slate-300">+{changes.length - 3}개</span>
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
        <div className="bg-white dark:bg-slate-800 rounded-xl border border-slate-300 dark:border-slate-600">
            <div className="px-5 py-4 border-b border-slate-300 dark:border-slate-600">
                <h2 className="text-sm font-semibold text-foreground">월별 수익률</h2>
            </div>
            <div className="p-4 flex flex-wrap gap-2">
                {entries.map(([month, ret]) => (
                    <div key={month} className="flex flex-col items-center bg-slate-700/50 rounded-lg px-3 py-2 min-w-[80px]">
                        <span className="text-xs text-slate-600 dark:text-slate-300">{month}</span>
                        <span className={`text-sm font-bold ${pnlClass(ret)}`}>
                            {fmt(ret, { signed: true, decimals: 2, unit: '%' })}
                        </span>
                    </div>
                ))}
            </div>
        </div>
    );
}

function SessionTable({ sessions }: { sessions: SessionPerformance[] }) {
    return (
        <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="세션별 성과 표">
            <table className="w-full text-sm">
                <thead>
                    <tr className="text-xs text-slate-600 dark:text-slate-300 border-b border-slate-300 dark:border-slate-600">
                        <th className="text-left py-3 px-3">전략</th>
                        <th className="text-left py-3 px-3">코인</th>
                        <th className="text-left py-3 px-3">상태</th>
                        <th className="text-right py-3 px-3">투자원금</th>
                        <th className="text-right py-3 px-3">실현손익</th>
                        <th className="text-right py-3 px-3">수익률</th>
                        <th className="text-right py-3 px-3">거래/승률</th>
                        <th className="text-right py-3 px-3 text-orange-800 dark:text-orange-300">MDD</th>
                        <th className="text-right py-3 px-3 text-sky-800 dark:text-sky-300">Sharpe</th>
                        <th className="text-right py-3 px-3 text-sky-800 dark:text-sky-300">Sortino</th>
                        <th className="text-right py-3 px-3 text-purple-800 dark:text-purple-300">승패비</th>
                        <th className="text-right py-3 px-3 text-slate-600 dark:text-slate-300">연속손실</th>
                        <th className="text-left py-3 px-3">시작일</th>
                    </tr>
                </thead>
                <tbody>
                    {sessions.map((s) => (
                        <tr key={s.sessionId} className="border-b border-slate-300 dark:border-slate-600 hover:bg-slate-100 dark:hover:bg-slate-700/50 transition-colors">
                            <td className="py-3 px-3 font-medium text-foreground">{s.strategyType}</td>
                            <td className="py-3 px-3 text-foreground">{s.coinPair}<span className="text-slate-600 dark:text-slate-300 ml-1 text-xs">{s.timeframe}</span></td>
                            <td className="py-3 px-3">
                                <span className={`text-xs px-2 py-0.5 rounded-full ${
                                    s.status === 'RUNNING' ? 'bg-green-100 text-green-950 dark:bg-green-950 dark:text-green-100' : 'bg-slate-100 text-slate-800 dark:bg-slate-700 dark:text-slate-100'
                                }`}>
                                    {s.status === 'RUNNING' ? '실행중' : '중단'}
                                </span>
                            </td>
                            <td className="py-3 px-3 text-right text-foreground">{fmt(s.initialCapital, { unit: '원' })}</td>
                            <td className={`py-3 px-3 text-right font-medium ${pnlClass(s.realizedPnl)}`}>
                                {fmt(s.realizedPnl, { signed: true, unit: '원' })}
                            </td>
                            <td className={`py-3 px-3 text-right font-medium ${pnlClass(s.returnRatePct)}`}>
                                {fmt(s.returnRatePct, { signed: true, decimals: 2, unit: '%' })}
                            </td>
                            <td className="py-3 px-3 text-right text-foreground">
                                {s.totalTrades}건
                                <span className="text-slate-600 dark:text-slate-300 ml-1">
                                    {fmt(s.totalTrades > 0 ? s.winRatePct : null, { decimals: 1, unit: '%' })}
                                </span>
                            </td>
                            {/* 리스크 지표 */}
                            <td className={`py-3 px-3 text-right font-medium ${s.mddPct != null && s.mddPct < -10 ? 'text-red-800 dark:text-red-300' : s.mddPct != null && s.mddPct < -5 ? 'text-yellow-800 dark:text-yellow-300' : 'text-foreground'}`}>
                                {fmt(s.mddPct, { decimals: 2, unit: '%' })}
                            </td>
                            <td className={`py-3 px-3 text-right ${ratioClass(s.sharpeRatio)}`}>
                                {fmt(s.sharpeRatio, { decimals: 2 })}
                            </td>
                            <td className={`py-3 px-3 text-right ${ratioClass(s.sortinoRatio)}`}>
                                {fmt(s.sortinoRatio, { decimals: 2 })}
                            </td>
                            <td className={`py-3 px-3 text-right ${ratioClass(s.winLossRatio)}`}>
                                {fmt(s.winLossRatio, { decimals: 2 })}
                            </td>
                            <td className={`py-3 px-3 text-right ${s.maxConsecutiveLoss != null && s.maxConsecutiveLoss >= 5 ? 'text-red-800 dark:text-red-300' : s.maxConsecutiveLoss != null && s.maxConsecutiveLoss >= 3 ? 'text-yellow-800 dark:text-yellow-300' : 'text-foreground'}`}>
                                {s.maxConsecutiveLoss != null ? `${s.maxConsecutiveLoss}연` : '-'}
                            </td>
                            <td className="py-3 px-3 text-slate-600 dark:text-slate-300 text-xs">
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
            {/* 기본 손익 요약 */}
            <div>
                <h2 className="text-xs font-semibold text-slate-600 dark:text-slate-300 uppercase tracking-wider mb-3">손익 요약</h2>
                <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-7 gap-3">
                    <SummaryCard
                        label="총 투자원금"
                        value={fmt(data.totalInitialCapital, { unit: '원' })}
                    />
                    <SummaryCard
                        label="실현손익"
                        value={
                            <span className={pnlClass(data.totalRealizedPnl)}>
                                {fmt(data.totalRealizedPnl, { signed: true, unit: '원' })}
                            </span>
                        }
                    />
                    <SummaryCard
                        label="미실현손익"
                        value={
                            <span className={pnlClass(data.totalUnrealizedPnl)}>
                                {fmt(data.totalUnrealizedPnl, { signed: true, unit: '원' })}
                            </span>
                        }
                    />
                    <SummaryCard
                        label="총 손익"
                        value={
                            <span className={pnlClass(data.totalPnl)}>
                                {fmt(data.totalPnl, { signed: true, unit: '원' })}
                            </span>
                        }
                    />
                    <SummaryCard
                        label="수익률"
                        value={
                            <span className={pnlClass(data.returnRatePct)}>
                                {fmt(data.returnRatePct, { signed: true, decimals: 2, unit: '%' })}
                            </span>
                        }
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

            {/* 리스크 조정 지표 */}
            {data.totalTrades > 0 && (
                <div>
                    <h2 className="text-xs font-semibold text-slate-600 dark:text-slate-300 uppercase tracking-wider mb-3">리스크 조정 지표</h2>
                    <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-6 gap-3">
                        <SummaryCard
                            label="MDD (최대 낙폭)"
                            value={
                                <span className={data.mddPct != null && data.mddPct < -10 ? 'text-red-800 dark:text-red-300' : data.mddPct != null && data.mddPct < -5 ? 'text-yellow-800 dark:text-yellow-300' : 'text-foreground'}>
                                    {fmt(data.mddPct, { decimals: 2, unit: '%' })}
                                </span>
                            }
                            sub="낮을수록 안전"
                        />
                        <SummaryCard
                            label="Sharpe Ratio"
                            value={
                                <span className={ratioClass(data.sharpeRatio)}>
                                    {fmt(data.sharpeRatio, { decimals: 2 })}
                                </span>
                            }
                            sub="1 이상 양호"
                        />
                        <SummaryCard
                            label="Sortino Ratio"
                            value={
                                <span className={ratioClass(data.sortinoRatio)}>
                                    {fmt(data.sortinoRatio, { decimals: 2 })}
                                </span>
                            }
                            sub="하방 리스크 기준"
                        />
                        <SummaryCard
                            label="Calmar Ratio"
                            value={
                                <span className={ratioClass(data.calmarRatio)}>
                                    {fmt(data.calmarRatio, { decimals: 2 })}
                                </span>
                            }
                            sub="수익/MDD 비율"
                        />
                        <SummaryCard
                            label="승패비"
                            value={
                                <span className={ratioClass(data.winLossRatio)}>
                                    {fmt(data.winLossRatio, { decimals: 2 })}
                                </span>
                            }
                            sub={`평균 수익 ${fmt(data.avgProfitPct, { decimals: 2, unit: '%' })} / 손실 ${fmt(data.avgLossPct, { decimals: 2, unit: '%' })}`}
                        />
                        <SummaryCard
                            label="최대 연속 손실"
                            value={
                                <span className={data.maxConsecutiveLoss != null && data.maxConsecutiveLoss >= 5 ? 'text-red-800 dark:text-red-300' : data.maxConsecutiveLoss != null && data.maxConsecutiveLoss >= 3 ? 'text-yellow-800 dark:text-yellow-300' : 'text-foreground'}>
                                    {data.maxConsecutiveLoss != null ? `${data.maxConsecutiveLoss}연패` : '-'}
                                </span>
                            }
                            sub="연속 손실 횟수"
                        />
                    </div>
                </div>
            )}

            {/* 청산 경로 분포 */}
            {data.exitReasonBreakdown && Object.keys(data.exitReasonBreakdown).length > 0 && (
                <ExitReasonBreakdownSection data={data.exitReasonBreakdown} />
            )}

            {/* 레짐별 성과 */}
            {data.regimeBreakdown && Object.keys(data.regimeBreakdown).length > 0 && (
                <RegimeBreakdownSection data={data.regimeBreakdown} />
            )}

            {/* 월별 수익률 */}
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
        <div className="rounded-lg border border-red-700 bg-red-50 px-4 py-3 text-sm text-red-950 dark:border-red-400 dark:bg-red-950 dark:text-red-100">
            <div role="alert">
                <p>{message}</p>
                {previous && (
                    <p>마지막 성공 시각 {new Date(previous.time).toLocaleString('ko-KR')} · 적용 범위 {previous.range}</p>
                )}
            </div>
            <button type="button" onClick={retry} disabled={fetching} className="mt-2 font-semibold underline disabled:cursor-wait">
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
        <div className="space-y-6 max-w-screen-xl min-w-0 scheme-light dark:scheme-dark [&_:is(button,a,input,[tabindex]):focus-visible]:outline-2 [&_:is(button,a,input,[tabindex]):focus-visible]:outline-indigo-700 dark:[&_:is(button,a,input,[tabindex]):focus-visible]:outline-indigo-300">
            <div className="flex items-center justify-between flex-wrap gap-3">
                <div>
                    <h1 className="text-2xl font-bold text-foreground">손익 대시보드</h1>
                    <p className="text-sm text-slate-600 dark:text-slate-300 mt-1">실전매매 집계 및 세션별 성과</p>
                </div>
                {liveEnabled && (
                    <button
                        type="button"
                        onClick={() => {
                            void live.refetch();
                            void regime.refetch();
                        }}
                        disabled={fetching}
                        className="px-4 py-2 text-sm bg-indigo-700 hover:bg-indigo-800 disabled:cursor-wait text-white rounded-lg transition-colors"
                    >
                        {fetching ? '조회 중…' : '새로고침'}
                    </button>
                )}
            </div>

            {liveEnabled && <EntryPauseNotice />}
            {liveEnabled && (
                <div className="flex flex-wrap items-center gap-2 text-xs text-slate-600 dark:text-slate-300 bg-slate-100 dark:bg-slate-800 border border-slate-300 dark:border-slate-600 rounded-lg px-3 py-2 w-fit max-w-full">
                    <span className="whitespace-nowrap">청산일 기준</span>
                    <input
                        aria-label="청산일 기준 시작 날짜"
                        type="date"
                        value={closedSince}
                        onChange={e => setClosedSince(e.target.value)}
                        className="bg-slate-100 dark:bg-slate-700 text-foreground rounded px-2 py-1 text-xs border border-slate-500 dark:border-slate-400"
                    />
                    <span className="whitespace-nowrap">이후만 집계</span>
                    {closedSince && (
                        <button
                            onClick={() => setClosedSince('')}
                            className="text-indigo-800 dark:text-indigo-300 hover:text-indigo-900 dark:hover:text-indigo-100 underline underline-offset-2"
                        >
                            전체 기간 보기
                        </button>
                    )}
                    {closedSince === PERFORMANCE_DEFAULT_DATE && (
                        <span className="text-slate-600 dark:text-slate-300">(P0 체결가 수정 이전 오염 데이터 제외 — 기본값)</span>
                    )}
                </div>
            )}

            {/* 탭 */}
            <div className="flex gap-1 bg-white dark:bg-slate-800 rounded-lg p-1 w-fit">
                {(['live', 'paper'] as const).map(t => (
                    <button
                        key={t}
                        type="button"
                        aria-pressed={tab === t}
                        onClick={() => setTab(t)}
                        className={`px-5 py-2 rounded-md text-sm font-medium transition-colors ${
                            tab === t
                                ? 'bg-indigo-700 text-white'
                                : 'text-slate-600 dark:text-slate-300 hover:text-slate-950 dark:hover:text-white'
                        }`}
                    >
                        {t === 'live' ? '실전매매' : '모의투자'}
                    </button>
                ))}
            </div>

            {!liveEnabled ? (
                <p className="rounded-lg border border-slate-300 bg-white p-4 text-sm text-foreground dark:border-slate-600 dark:bg-slate-800">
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
                    {listState === 'loading' && <p role="status" className="py-12 text-center">실전 성과를 불러오는 중…</p>}
                    {data && (
                        <>
                            <LivePerformanceSummary data={data} />

                            {/* 세션별 테이블 */}
                            <div className="bg-white dark:bg-slate-800 rounded-xl border border-slate-300 dark:border-slate-600">
                                <div className="px-5 py-4 border-b border-slate-300 dark:border-slate-600 flex flex-wrap items-center justify-between gap-3">
                                    <div>
                                        <h2 className="text-sm font-semibold text-foreground">
                                            세션별 성과 ({visibleSessions.length}{showRunningOnly ? `/${data.sessions.length}` : ''}개)
                                        </h2>
                                        <p className="text-xs text-slate-600 dark:text-slate-300 mt-0.5">MDD·Sharpe·Sortino는 실현된 거래 기준 계산</p>
                                    </div>
                                    <label className="flex items-center gap-1.5 text-xs text-slate-600 dark:text-slate-300 cursor-pointer select-none">
                                        <input
                                            type="checkbox"
                                            checked={showRunningOnly}
                                            onChange={e => setShowRunningOnly(e.target.checked)}
                                            className="size-4 accent-indigo-700 dark:accent-indigo-300"
                                        />
                                        운영 중만 보기
                                        <span className="text-slate-600 dark:text-slate-300">({runningSessions.length})</span>
                                    </label>
                                </div>
                                {listState === 'empty' && (
                                    <p className="py-12 text-center">조회된 세션이 없습니다.</p>
                                )}
                                {listState === 'filtered-empty' && (
                                    <div className="space-y-2 py-12 text-center text-sm">
                                        <p>운영 중인 세션이 없습니다.</p>
                                        <button type="button" className="font-semibold underline" onClick={() => setShowRunningOnly(false)}>
                                            전체 세션 보기
                                        </button>
                                    </div>
                                )}
                                {listState === 'ready' && <SessionTable sessions={visibleSessions} />}
                            </div>
                        </>
                    )}
                    {regime.isError && (
                        <ReadError
                            message="레짐 전환 이력을 불러오지 못했습니다."
                            retry={() => { void regime.refetch(); }}
                            fetching={regime.isFetching}
                            previous={regime.data && { time: regime.dataUpdatedAt, range: 'KRW-BTC H1 최근 50건' }}
                        />
                    )}
                    {regime.isPending && <p role="status" className="text-sm">레짐 전환 이력을 불러오는 중…</p>}
                    {regime.data?.length === 0 && <p className="text-sm">레짐 전환 이력이 없습니다.</p>}
                    {regime.data && <RegimeHistorySection history={regime.data} />}
                </>
            )}
        </div>
    );
}
