'use client';

import { useMemo, useState } from 'react';
import Link from 'next/link';
import { RefreshCw, ShieldCheck, FlaskConical, ChevronRight } from 'lucide-react';
import { usePaperSessions } from '@/hooks';
import type { PaperSession } from '@/lib/types';
import { buildForwardCohortReport, type CohortStats, type ForwardPairRow } from '@/lib/forwardCohort';
import { formatSignedKrw, formatSignedPct, pnlKpiTone, pnlTextClass } from '@/lib/pnlColor';
import { KpiMetricCard, PageHeader, SegmentTabs, SurfaceCard } from '@/components/ui/MinimalLayout';

type ForwardTab = 'ab' | 'vt' | 'alpha6';

function formatAvg(stats: CohortStats): string {
    return stats.avgReturnPct === null ? '—' : formatSignedPct(stats.avgReturnPct);
}

function PairComparisonTable({
    rows,
    leftLabel,
    rightLabel,
    diffLabel,
}: {
    rows: ForwardPairRow<PaperSession>[];
    leftLabel: string;
    rightLabel: string;
    diffLabel: string;
}) {
    if (rows.length === 0) {
        return <p className="py-10 text-center text-sm text-[#8b95a1]">해당 코호트 세션이 아직 조회되지 않았습니다.</p>;
    }
    return (
        <div className="overflow-x-auto">
            <table className="w-full text-sm">
                <thead>
                    <tr className="border-b border-[#f2f4f6] dark:border-[#222632] text-xs font-semibold text-[#8b95a1]">
                        <th className="text-left py-3 px-4">코인</th>
                        <th className="text-left py-3 px-4">전략</th>
                        <th className="text-right py-3 px-4">{leftLabel}</th>
                        <th className="text-right py-3 px-4">{rightLabel}</th>
                        <th className="text-right py-3 px-4">{diffLabel}</th>
                    </tr>
                </thead>
                <tbody className="divide-y divide-[#f2f4f6] dark:divide-[#222632]">
                    {rows.map(row => (
                        <tr key={row.key} className="hover:bg-[#f9fafb] dark:hover:bg-[#20232d]/60 transition-colors">
                            <td className="py-3.5 px-4 font-bold text-[#191f28] dark:text-white whitespace-nowrap">
                                {row.coinPair.replace('KRW-', '')}
                            </td>
                            <td className="py-3.5 px-4 text-xs font-medium text-[#4e5968] dark:text-[#d1d6db] break-all">
                                {row.strategyName}
                            </td>
                            <td className="py-3.5 px-4 text-right tabular-nums whitespace-nowrap">
                                {row.left ? (
                                    <Link href={`/paper-trading/${row.left.id}`} className="group inline-flex flex-col items-end hover:underline">
                                        <span className={`font-bold ${pnlTextClass(row.left.totalReturnPct, 2)}`}>
                                            {row.left.totalReturnPct === null ? '평가 불가' : formatSignedPct(row.left.totalReturnPct)}
                                        </span>
                                        <span className="text-[11px] text-[#8b95a1]">
                                            #{row.left.id} · {row.left.status === 'RUNNING' ? '운용 중' : '정지'}
                                        </span>
                                    </Link>
                                ) : <span className="text-[#8b95a1]">—</span>}
                            </td>
                            <td className="py-3.5 px-4 text-right tabular-nums whitespace-nowrap">
                                {row.right ? (
                                    <Link href={`/paper-trading/${row.right.id}`} className="group inline-flex flex-col items-end hover:underline">
                                        <span className={`font-bold ${pnlTextClass(row.right.totalReturnPct, 2)}`}>
                                            {row.right.totalReturnPct === null ? '평가 불가' : formatSignedPct(row.right.totalReturnPct)}
                                        </span>
                                        <span className="text-[11px] text-[#8b95a1]">
                                            #{row.right.id} · {row.right.status === 'RUNNING' ? '운용 중' : '정지'}
                                        </span>
                                    </Link>
                                ) : <span className="text-[#8b95a1]">—</span>}
                            </td>
                            <td className="py-3.5 px-4 text-right tabular-nums whitespace-nowrap">
                                <span className={`font-bold ${pnlTextClass(row.returnDiffPct, 2)}`}>
                                    {row.returnDiffPct === null ? '—' : formatSignedPct(row.returnDiffPct)}
                                </span>
                            </td>
                        </tr>
                    ))}
                </tbody>
            </table>
        </div>
    );
}

/**
 * 전향 모의투자 비교 보드 (2026-12-15 ~ 2026-12-28 평가 추적).
 * 기존 모의투자 목록 API만 읽기 전용으로 사용하며, 보호 66세션(#522..587)은 원천 배제한다.
 */
export default function ForwardPaperBoardPage() {
    const [tab, setTab] = useState<ForwardTab>('ab');
    const query = usePaperSessions();
    const report = useMemo(
        () => buildForwardCohortReport(query.data ?? []),
        [query.data],
    );

    const abSpread = report.stats.abOn.avgReturnPct !== null && report.stats.abOff.avgReturnPct !== null
        ? report.stats.abOn.avgReturnPct - report.stats.abOff.avgReturnPct
        : null;
    const vtSpread = report.stats.armC.avgReturnPct !== null && report.stats.abOn.avgReturnPct !== null
        ? report.stats.armC.avgReturnPct - report.stats.abOn.avgReturnPct
        : null;

    return (
        <div className="space-y-6">
            <PageHeader
                backHref="/paper-trading"
                backLabel="모의투자 목록"
                title="전향 모의투자 비교 보드"
                subtitle="12/15 시작 전향 검증 31세션(A/B · VolTarget · Alpha #6) 실시간 비교 · 12/28 1차 평가"
                badge={
                    <span className="inline-flex items-center gap-1 rounded-full bg-[#e8f3ff] dark:bg-[#4b94ff]/15 px-2.5 py-0.5 text-xs font-bold text-[#3182f6] dark:text-[#7db3ff]">
                        <FlaskConical className="w-3.5 h-3.5" />
                        <span>31세션 추적</span>
                    </span>
                }
                actions={
                    <button
                        type="button"
                        onClick={() => { void query.refetch(); }}
                        disabled={query.isFetching}
                        className="inline-flex items-center gap-1.5 rounded-xl border border-[#e5e8eb] dark:border-[#282c38] bg-white dark:bg-[#181a21] px-3.5 py-2 text-xs font-semibold text-[#4e5968] dark:text-[#d1d6db] hover:bg-[#f2f4f6] dark:hover:bg-[#20232d] disabled:opacity-50 cursor-pointer"
                    >
                        <RefreshCw className={`w-3.5 h-3.5 ${query.isFetching ? 'animate-spin' : ''}`} />
                        <span>새로고침</span>
                    </button>
                }
            />

            <div className="flex items-start gap-2 rounded-2xl border border-[#3182f6]/25 bg-[#e8f3ff]/60 dark:border-[#4b94ff]/30 dark:bg-[#4b94ff]/10 px-4 py-3 text-xs text-[#1b64da] dark:text-[#a8ccff]">
                <ShieldCheck className="w-4 h-4 shrink-0 mt-0.5" />
                <span>보호 66세션(PAPER #522~587)은 비열람 정책에 따라 제외되며, 전향 검증 코호트(#607~637)만 읽기 전용으로 표시합니다.</span>
            </div>

            {query.isError && (
                <div role="alert" className="rounded-2xl border border-rose-500/30 bg-rose-500/8 px-4 py-3 text-sm text-rose-800 dark:text-rose-200">
                    모의투자 세션 목록을 불러오지 못했습니다. 새로고침을 눌러 다시 시도하세요.
                </div>
            )}

            {/* 상단 3 코호트 비교 KPI */}
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                <KpiMetricCard
                    label="A/B 필터 효과 (ON − OFF 평균)"
                    value={abSpread === null ? '—' : formatSignedPct(abSpread)}
                    sub={`ON ${formatAvg(report.stats.abOn)} (${report.stats.abOn.running}/${report.stats.abOn.total}) · OFF ${formatAvg(report.stats.abOff)} (${report.stats.abOff.running}/${report.stats.abOff.total})`}
                    tone={pnlKpiTone(abSpread, 2)}
                />
                <KpiMetricCard
                    label="VolTarget 효과 (Arm C − Arm B)"
                    value={vtSpread === null ? '—' : formatSignedPct(vtSpread)}
                    sub={`Arm C ${formatAvg(report.stats.armC)} (${report.stats.armC.running}/${report.stats.armC.total}) · Arm B ${formatAvg(report.stats.abOn)}`}
                    tone={pnlKpiTone(vtSpread, 2)}
                />
                <KpiMetricCard
                    label="Alpha #6 H4 추세 확장 (4종목)"
                    value={formatAvg(report.stats.alpha6)}
                    sub={`운용 중 ${report.stats.alpha6.running}/${report.stats.alpha6.total} · 장부합 ${report.stats.alpha6.totalBookPnlKrw === null ? '—' : formatSignedKrw(report.stats.alpha6.totalBookPnlKrw)}`}
                    tone={pnlKpiTone(report.stats.alpha6.avgReturnPct, 2)}
                />
            </div>

            <SegmentTabs
                active={tab}
                onChange={setTab}
                tabs={[
                    { id: 'ab', label: 'A/B 필터 비교 (9쌍)', count: report.abPairs.length },
                    { id: 'vt', label: 'VolTarget 비교 (9쌍)', count: report.vtPairs.length },
                    { id: 'alpha6', label: 'Alpha #6 H4 (4종목)', count: report.alpha6.length },
                ]}
            />

            {tab === 'ab' && (
                <SurfaceCard padding="none" className="overflow-hidden">
                    <div className="px-5 py-4 border-b border-[#f2f4f6] dark:border-[#222632]">
                        <h2 className="text-sm font-bold text-[#191f28] dark:text-white">F1+F2 진입 필터 ON (#607~615) vs OFF 대조군 (#616~624)</h2>
                        <p className="text-xs text-[#8b95a1] mt-0.5">동일 코인·전략 9쌍 나란히 비교 · 셀 클릭 시 세션 상세로 이동</p>
                    </div>
                    <PairComparisonTable
                        rows={report.abPairs}
                        leftLabel="ON (F1+F2)"
                        rightLabel="OFF (대조군)"
                        diffLabel="차이 (ON−OFF)"
                    />
                </SurfaceCard>
            )}

            {tab === 'vt' && (
                <SurfaceCard padding="none" className="overflow-hidden">
                    <div className="px-5 py-4 border-b border-[#f2f4f6] dark:border-[#222632]">
                        <h2 className="text-sm font-bold text-[#191f28] dark:text-white">Arm C VolTarget 2.5% (#625~633) vs Arm B 기준 (#607~615)</h2>
                        <p className="text-xs text-[#8b95a1] mt-0.5">역변동성 포지션 사이징 적용군과 기본 사이징군 9쌍 비교</p>
                    </div>
                    <PairComparisonTable
                        rows={report.vtPairs}
                        leftLabel="Arm C (VT 2.5%)"
                        rightLabel="Arm B (기준)"
                        diffLabel="차이 (C−B)"
                    />
                </SurfaceCard>
            )}

            {tab === 'alpha6' && (
                <SurfaceCard padding="none" className="overflow-hidden">
                    <div className="px-5 py-4 border-b border-[#f2f4f6] dark:border-[#222632]">
                        <h2 className="text-sm font-bold text-[#191f28] dark:text-white">Alpha #6 H4_TREND_EXPANSION (#634~637)</h2>
                        <p className="text-xs text-[#8b95a1] mt-0.5">4시간봉 추세 확장 전략 4종목 전향 검증 현황</p>
                    </div>
                    {report.alpha6.length === 0 ? (
                        <p className="py-10 text-center text-sm text-[#8b95a1]">Alpha #6 세션이 조회되지 않았습니다.</p>
                    ) : (
                        <div className="divide-y divide-[#f2f4f6] dark:divide-[#222632]">
                            {report.alpha6.map(s => {
                                const bookPnl = s.totalAssetKrw !== null ? s.totalAssetKrw - s.initialCapital : null;
                                return (
                                    <Link
                                        key={s.id}
                                        href={`/paper-trading/${s.id}`}
                                        className="px-5 py-4 flex items-center justify-between gap-4 hover:bg-[#f9fafb] dark:hover:bg-[#20232d]/60 transition-colors"
                                    >
                                        <div className="min-w-0">
                                            <div className="flex items-center gap-2 flex-wrap">
                                                <span className="font-bold text-[#191f28] dark:text-white">{s.coinPair}</span>
                                                <span className="text-xs text-[#8b95a1] tabular-nums">PAPER #{s.id}</span>
                                                <span className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${
                                                    s.status === 'RUNNING'
                                                        ? 'bg-emerald-500/12 text-emerald-700 dark:text-emerald-300'
                                                        : 'bg-[#f2f4f6] text-[#4e5968] dark:bg-[#20232d] dark:text-[#b0b8c5]'
                                                }`}>
                                                    {s.status === 'RUNNING' ? '운용 중' : '정지'}
                                                </span>
                                            </div>
                                            <p className="text-xs text-[#8b95a1] mt-1">{s.strategyName} · {s.timeframe}</p>
                                        </div>
                                        <div className="flex items-center gap-3 shrink-0 tabular-nums">
                                            <div className="text-right">
                                                <p className={`text-sm font-bold ${pnlTextClass(s.totalReturnPct, 2)}`}>
                                                    {s.totalReturnPct === null ? '평가 불가' : formatSignedPct(s.totalReturnPct)}
                                                </p>
                                                <p className={`text-xs ${pnlTextClass(bookPnl, 0)}`}>
                                                    {bookPnl === null ? '—' : formatSignedKrw(bookPnl)}
                                                </p>
                                            </div>
                                            <ChevronRight className="w-4 h-4 text-[#8b95a1]" />
                                        </div>
                                    </Link>
                                );
                            })}
                        </div>
                    )}
                </SurfaceCard>
            )}
        </div>
    );
}
