'use client';

import Link from 'next/link';
import { useQuery } from '@tanstack/react-query';
import {
    AlertTriangle, CheckCircle2, ChevronRight, RefreshCw, ShieldAlert, XCircle, Bell,
} from 'lucide-react';
import { useExchangeHealth } from '@/hooks';
import { adminHealthCheckApi, entryPauseApi, settingsApi, tradingApi } from '@/lib/api';
import type {
    EntryPauseStatus, RuntimeMetrics, SupervisionLeaseView, TelegramLogsResponse, TrialCostCapView,
} from '@/lib/types';
import { maskProtectedTelegramLog } from '@/lib/telegramNotificationTypes';
import { num, fmtKstShort } from '@/lib/sessionDetail/format';
import { formatKrwAmount as fmt } from '@/lib/dashboardSummary';
import { ExpandableRow, PageHeader, SurfaceCard } from '@/components/ui/MinimalLayout';

type LightLevel = 'ok' | 'warn' | 'danger' | 'loading';

interface SafetyCheckCardItem {
    id: string;
    title: string;
    level: LightLevel;
    summary: string;
    detail: string;
    href: string;
    linkLabel: string;
}

const LEVEL_BADGE: Record<LightLevel, { label: string; cls: string; icon: React.ReactNode }> = {
    ok: {
        label: '정상',
        cls: 'bg-emerald-500/12 text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-300',
        icon: <CheckCircle2 className="w-4 h-4 text-emerald-600 dark:text-emerald-400" />,
    },
    warn: {
        label: '주의',
        cls: 'bg-amber-500/12 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300',
        icon: <AlertTriangle className="w-4 h-4 text-amber-600 dark:text-amber-400" />,
    },
    danger: {
        label: '경고',
        cls: 'bg-rose-500/12 text-rose-700 dark:bg-rose-500/15 dark:text-rose-300',
        icon: <XCircle className="w-4 h-4 text-rose-600 dark:text-rose-400" />,
    },
    loading: {
        label: '확인 중',
        cls: 'bg-[#f2f4f6] text-[#8b95a1] dark:bg-[#20232d] dark:text-[#8b95a1]',
        icon: <ShieldAlert className="w-4 h-4 text-[#8b95a1]" />,
    },
};

/**
 * 아침 10초 운영 안전관제 ("모닝 체크") — 100% 읽기 전용 GET.
 * 6대 운영 안전 지표를 신호등 체크리스트로 한눈에 요약하고, 최근 텔레그램 알림(보호 세션 자동 마스킹)을 펼침으로 제공한다.
 */
export default function AdminBriefingPage() {
    const health = useExchangeHealth();

    const lease = useQuery<SupervisionLeaseView | null>({
        queryKey: ['briefing-supervision-lease'],
        queryFn: async () => {
            const res = await tradingApi.getSupervisionLease();
            return res.success ? res.data : null;
        },
        refetchInterval: 30000,
    });

    const trialCap = useQuery<TrialCostCapView | null>({
        queryKey: ['briefing-trial-cap'],
        queryFn: async () => {
            const res = await tradingApi.getTrialCostCap();
            return res.success ? res.data : null;
        },
        refetchInterval: 30000,
    });

    const entryPause = useQuery<EntryPauseStatus | null>({
        queryKey: ['briefing-entry-pause'],
        queryFn: async () => {
            const res = await entryPauseApi.get();
            return res.success ? res.data : null;
        },
        refetchInterval: 30000,
    });

    const runtime = useQuery<RuntimeMetrics | null>({
        queryKey: ['briefing-runtime-metrics'],
        queryFn: async () => {
            const res = await adminHealthCheckApi.runtimeMetrics();
            return res.success ? res.data : null;
        },
        refetchInterval: 30000,
    });

    const telegram = useQuery<TelegramLogsResponse | null>({
        queryKey: ['briefing-telegram-logs'],
        queryFn: async () => {
            const res = await settingsApi.telegramLogs(0, 15);
            return res.success ? res.data : null;
        },
        refetchInterval: 60000,
    });

    const isRefreshing =
        health.isFetching || lease.isFetching || trialCap.isFetching ||
        entryPause.isFetching || runtime.isFetching || telegram.isFetching;

    const refetchAll = () => {
        void health.refetch();
        void lease.refetch();
        void trialCap.refetch();
        void entryPause.refetch();
        void runtime.refetch();
        void telegram.refetch();
    };

    const maskedTelegramItems = (telegram.data?.items ?? []).map(maskProtectedTelegramLog);
    const failedAlerts = maskedTelegramItems.filter(i => !i.success).length;
    const emergencyAlerts = maskedTelegramItems.filter(i =>
        ['DYN_EMERGENCY', 'EXCHANGE_DOWN', 'HEALTH_CHECK_ALERT'].includes(i.type),
    ).length;

    // 6대 안전 지표 카드 구성
    const cards: SafetyCheckCardItem[] = [
        // 1. 거래소 · WS
        (() => {
            if (health.isPending) return { id: 'ex', title: '거래소 · 웹소켓', level: 'loading', summary: '조회 중', detail: '업비트 연결 상태 확인 중', href: '/settings/upbit-status', linkLabel: '연동 상태' };
            if (health.isError || !health.data) return { id: 'ex', title: '거래소 · 웹소켓', level: 'danger', summary: '조회 실패', detail: '거래소 상태 응답 없음', href: '/settings/upbit-status', linkLabel: '연동 상태' };
            const ok = health.data.status === 'UP' && health.data.webSocketConnected;
            const level: LightLevel = health.data.status === 'DOWN' ? 'danger' : ok ? 'ok' : 'warn';
            return {
                id: 'ex',
                title: '거래소 · 웹소켓',
                level,
                summary: `${health.data.status} · ${health.data.latencyMs}ms`,
                detail: `전역 WS ${health.data.webSocketConnected ? '연결됨' : '끊김'}`,
                href: '/settings/upbit-status',
                linkLabel: '연동 상태',
            };
        })(),
        // 2. 감시 임대 (SupervisionLease)
        (() => {
            if (lease.isPending) return { id: 'lease', title: '감시 임대 (Supervision)', level: 'loading', summary: '조회 중', detail: '임대 상태 확인 중', href: '/trading', linkLabel: '실전 매매' };
            if (lease.isError || !lease.data) return { id: 'lease', title: '감시 임대 (Supervision)', level: 'danger', summary: '조회 실패', detail: '감시 임대 응답 없음', href: '/trading', linkLabel: '실전 매매' };
            if (!lease.data.enabled) return { id: 'lease', title: '감시 임대 (Supervision)', level: 'ok', summary: '비활성 (상시 허용)', detail: '감시 임대 잠금 미사용', href: '/trading', linkLabel: '실전 매매' };
            const targets = lease.data.targets ?? [];
            const invalid = targets.filter(t => !t.valid).length;
            const level: LightLevel = !lease.data.configValid || invalid > 0 ? 'warn' : 'ok';
            return {
                id: 'lease',
                title: '감시 임대 (Supervision)',
                level,
                summary: invalid === 0 ? `유효 ${targets.length}건` : `만료/무효 ${invalid}건`,
                detail: lease.data.configValid ? `대상 ${targets.length}개 정상 점검` : '설정 검증 필요',
                href: '/trading',
                linkLabel: '실전 매매',
            };
        })(),
        // 3. 시험 매수 한도 (TrialCostCap)
        (() => {
            if (trialCap.isPending) return { id: 'cap', title: '실거래 시험 매수 한도', level: 'loading', summary: '조회 중', detail: '한도 사용률 확인 중', href: '/trading', linkLabel: '세션 확인' };
            if (trialCap.isError || !trialCap.data) return { id: 'cap', title: '실거래 시험 매수 한도', level: 'danger', summary: '조회 실패', detail: '한도 조회 실패', href: '/trading', linkLabel: '세션 확인' };
            if (!trialCap.data.enabled || !trialCap.data.usage) return { id: 'cap', title: '실거래 시험 매수 한도', level: 'ok', summary: '비활성', detail: '시험 비용 한도 미설정', href: '/trading', linkLabel: '세션 확인' };
            const capN = num(trialCap.data.capKrw);
            const usedN = num(trialCap.data.usage.boundKrw);
            const remN = num(trialCap.data.usage.remainingBoundKrw);
            const pct = capN.ok && usedN.ok && capN.v > 0 ? (usedN.v / capN.v) * 100 : 0;
            const level: LightLevel = trialCap.data.usage.exceeded || pct >= 100 ? 'danger' : pct >= 85 ? 'warn' : 'ok';
            return {
                id: 'cap',
                title: '실거래 시험 매수 한도',
                level,
                summary: usedN.ok && capN.ok ? `${fmt(usedN.v)} / ${fmt(capN.v)}원` : '확인 불가',
                detail: remN.ok ? `잔여 ${fmt(Math.max(0, remN.v))}원 (${pct.toFixed(1)}% 사용)` : '잔여 미확인',
                href: '/trading',
                linkLabel: '세션 확인',
            };
        })(),
        // 4. 신규 진입 보류 (EntryPause)
        (() => {
            if (entryPause.isPending) return { id: 'pause', title: '신규 진입 제어', level: 'loading', summary: '조회 중', detail: '진입 허용 여부 확인 중', href: '/trading/risk', linkLabel: '리스크 설정' };
            if (entryPause.isError || !entryPause.data) return { id: 'pause', title: '신규 진입 제어', level: 'danger', summary: '조회 실패', detail: '진입 보류 상태 미확인', href: '/trading/risk', linkLabel: '리스크 설정' };
            return {
                id: 'pause',
                title: '신규 진입 제어',
                level: entryPause.data.paused ? 'warn' : 'ok',
                summary: entryPause.data.paused ? '신규 진입 일시 중지' : '정상 진입 허용',
                detail: entryPause.data.paused ? (entryPause.data.reason ?? '사유 미기록') : '전역 진입 차단 없음',
                href: '/trading/risk',
                linkLabel: '리스크 설정',
            };
        })(),
        // 5. 런타임 · 스케줄러 · DB 풀
        (() => {
            if (runtime.isPending) return { id: 'rt', title: '스케줄러 · DB 풀', level: 'loading', summary: '조회 중', detail: '런타임 메트릭 확인 중', href: '/admin/health-check', linkLabel: '헬스체크' };
            if (runtime.isError || !runtime.data) return { id: 'rt', title: '스케줄러 · DB 풀', level: 'danger', summary: '조회 실패', detail: '런타임 메트릭 응답 없음', href: '/admin/health-check', linkLabel: '헬스체크' };
            const awaiting = runtime.data.dbPool?.threadsAwaitingConnection ?? 0;
            const errTasks = (runtime.data.schedulers ?? []).filter(s => (s.errorCount ?? 0) > 0).length;
            const level: LightLevel = awaiting > 0 || errTasks > 0 ? 'warn' : 'ok';
            return {
                id: 'rt',
                title: '스케줄러 · DB 풀',
                level,
                summary: errTasks === 0 && awaiting === 0 ? '정상 가동' : `오류 태스크 ${errTasks} · DB대기 ${awaiting}`,
                detail: `DB 활성 ${runtime.data.dbPool?.activeConnections ?? '—'} / 전체 ${runtime.data.dbPool?.totalConnections ?? '—'}`,
                href: '/admin/health-check',
                linkLabel: '헬스체크',
            };
        })(),
        // 6. 최근 텔레그램 알림 · 비상 이벤트
        (() => {
            if (telegram.isPending) return { id: 'tg', title: '최근 텔레그램 알림', level: 'loading', summary: '조회 중', detail: '전송 로그 확인 중', href: '/settings/telegram', linkLabel: '알림 이력' };
            if (telegram.isError || !telegram.data) return { id: 'tg', title: '최근 텔레그램 알림', level: 'danger', summary: '조회 실패', detail: '알림 이력 응답 없음', href: '/settings/telegram', linkLabel: '알림 이력' };
            const level: LightLevel = failedAlerts > 0 ? 'warn' : emergencyAlerts > 0 ? 'warn' : 'ok';
            return {
                id: 'tg',
                title: '최근 텔레그램 알림',
                level,
                summary: `최근 ${maskedTelegramItems.length}건 · 실패 ${failedAlerts}건`,
                detail: emergencyAlerts > 0 ? `비상/장애 알림 ${emergencyAlerts}건 포함` : '비상/장애 알림 없음',
                href: '/settings/telegram',
                linkLabel: '알림 이력',
            };
        })(),
    ];

    const dangerCnt = cards.filter(c => c.level === 'danger').length;
    const warnCnt = cards.filter(c => c.level === 'warn').length;
    const okCnt = cards.filter(c => c.level === 'ok').length;
    const overallLevel: LightLevel = dangerCnt > 0 ? 'danger' : warnCnt > 0 ? 'warn' : okCnt === cards.length ? 'ok' : 'loading';

    return (
        <div className="space-y-6">
            <PageHeader
                backHref="/"
                backLabel="홈으로"
                title="아침 운영 안전관제"
                subtitle="6대 핵심 운영 안전 지표를 10초 안에 점검합니다 (100% 읽기 전용)"
                badge={
                    <span className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-bold ${LEVEL_BADGE[overallLevel].cls}`}>
                        {LEVEL_BADGE[overallLevel].label} · 정상 {okCnt} / 주의 {warnCnt} / 경고 {dangerCnt}
                    </span>
                }
                actions={
                    <button
                        type="button"
                        onClick={refetchAll}
                        disabled={isRefreshing}
                        className="inline-flex items-center gap-1.5 rounded-xl bg-[#3182f6] hover:bg-[#1b64da] px-4 py-2 text-xs font-bold text-white disabled:opacity-50 cursor-pointer"
                    >
                        <RefreshCw className={`w-3.5 h-3.5 ${isRefreshing ? 'animate-spin' : ''}`} />
                        <span>전체 다시 점검</span>
                    </button>
                }
            />

            {/* 6칸 신호등 그리드 */}
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
                {cards.map(card => {
                    const meta = LEVEL_BADGE[card.level];
                    return (
                        <SurfaceCard key={card.id} padding="md" className="flex flex-col justify-between gap-3">
                            <div className="flex items-start justify-between gap-2">
                                <div className="flex items-center gap-2">
                                    {meta.icon}
                                    <h2 className="text-sm font-bold text-[#191f28] dark:text-white">{card.title}</h2>
                                </div>
                                <span className={`rounded-full px-2.5 py-0.5 text-[11px] font-bold shrink-0 ${meta.cls}`}>
                                    {meta.label}
                                </span>
                            </div>
                            <div>
                                <p className="text-lg font-bold tracking-tight text-[#191f28] dark:text-white tabular-nums">
                                    {card.summary}
                                </p>
                                <p className="text-xs text-[#8b95a1] mt-1">{card.detail}</p>
                            </div>
                            <Link
                                href={card.href}
                                className="inline-flex items-center justify-between pt-2.5 border-t border-[#f2f4f6] dark:border-[#222632] text-xs font-semibold text-[#3182f6] dark:text-[#4b94ff] hover:underline"
                            >
                                <span>{card.linkLabel} 보기</span>
                                <ChevronRight className="w-3.5 h-3.5" />
                            </Link>
                        </SurfaceCard>
                    );
                })}
            </div>

            {/* 최근 알림 타임라인 (기본 접힘 — 보호 세션 자동 마스킹) */}
            <ExpandableRow
                summary={
                    <div className="flex items-center gap-2.5">
                        <Bell className="w-4 h-4 text-[#3182f6] dark:text-[#4b94ff]" />
                        <div>
                            <p className="text-sm font-bold text-[#191f28] dark:text-white">최근 텔레그램 알림 타임라인 (보호 세션 자동 마스킹)</p>
                            <p className="text-xs text-[#8b95a1]">최근 발송 15건의 유형·전송 결과를 확인합니다</p>
                        </div>
                    </div>
                }
                right={
                    <span className="text-xs font-semibold text-[#8b95a1] tabular-nums">
                        {maskedTelegramItems.length}건
                    </span>
                }
            >
                {maskedTelegramItems.length === 0 ? (
                    <p className="py-4 text-center text-xs text-[#8b95a1]">표시할 알림 이력이 없습니다.</p>
                ) : (
                    <div className="divide-y divide-[#f2f4f6] dark:divide-[#222632] rounded-xl border border-[#e5e8eb] dark:border-[#282c38] bg-white dark:bg-[#181a21]">
                        {maskedTelegramItems.map(item => (
                            <div key={item.id} className="px-4 py-2.5 flex items-center justify-between gap-3">
                                <div className="min-w-0">
                                    <div className="flex items-center gap-2 flex-wrap">
                                        <span className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
                                            item.success
                                                ? 'bg-emerald-500/12 text-emerald-700 dark:text-emerald-300'
                                                : 'bg-rose-500/12 text-rose-700 dark:text-rose-300'
                                        }`}>
                                            {item.success ? '성공' : '실패'}
                                        </span>
                                        <span className="text-xs font-semibold text-[#191f28] dark:text-white">{item.type}</span>
                                        {item.sessionLabel && (
                                            <span className="text-xs text-[#8b95a1]">{item.sessionLabel}</span>
                                        )}
                                    </div>
                                    <p className="text-[11px] text-[#4e5968] dark:text-[#b0b8c5] mt-1 truncate">
                                        {item.messageText}
                                    </p>
                                </div>
                                <span className="text-[11px] text-[#8b95a1] tabular-nums shrink-0">
                                    {fmtKstShort(item.sentAt) ?? '—'}
                                </span>
                            </div>
                        ))}
                    </div>
                )}
            </ExpandableRow>
        </div>
    );
}
