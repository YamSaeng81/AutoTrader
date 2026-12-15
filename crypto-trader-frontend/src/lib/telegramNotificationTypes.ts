/** 전송 이력 화면에 표시하는 알림 유형 이름과 배지 스타일. */
type TelegramNotificationTypeInfo = Readonly<{ label: string; color: string }>;

/** 필터 버튼과 테이블 배지가 공유하는 등록 알림 유형. */
const TYPE_LABELS = {
    TRADE_SUMMARY: { label: '거래 요약', color: 'bg-blue-500/15 text-blue-400' },
    SESSION_START: { label: '세션 시작', color: 'bg-green-500/15 text-green-400' },
    SESSION_STOP: { label: '세션 종료', color: 'bg-slate-500/15 text-slate-400' },
    STOP_LOSS: { label: '손절', color: 'bg-red-500/15 text-red-400' },
    EXCHANGE_DOWN: { label: '거래소 장애', color: 'bg-orange-500/15 text-orange-400' },
    RISK_LIMIT: { label: '리스크 한도', color: 'bg-yellow-500/15 text-yellow-400' },
    DYN_EMERGENCY: { label: '동적 비상', color: 'bg-amber-100 text-amber-900 dark:bg-amber-950 dark:text-amber-200' },
    LIVE_EMERGENCY: { label: '실거래 비상', color: 'bg-rose-100 text-rose-900 dark:bg-rose-950 dark:text-rose-200' },
    TEST: { label: '테스트', color: 'bg-purple-500/15 text-purple-400' },
    CANDLE_REFRESH_REPORT: { label: '캔들 갱신 보고', color: 'bg-cyan-500/15 text-cyan-400' },
} satisfies Record<string, TelegramNotificationTypeInfo>;

type TelegramNotificationType = keyof typeof TYPE_LABELS;

/** 전체 또는 등록된 알림 유형 하나를 선택하는 필터. */
export type TelegramNotificationFilter = 'ALL' | TelegramNotificationType;

/** 전체 버튼에 이어 등록 순서대로 표시할 필터 목록. */
export const TELEGRAM_NOTIFICATION_FILTERS: readonly TelegramNotificationFilter[] = [
    'ALL', ...(Object.keys(TYPE_LABELS) as TelegramNotificationType[]),
];

/** API가 새 유형을 반환하면 원문과 기본 배지 스타일을 표시한다. */
export function getTelegramNotificationTypeInfo(type: string): TelegramNotificationTypeInfo {
    if (Object.hasOwn(TYPE_LABELS, type)) {
        return TYPE_LABELS[type as TelegramNotificationType];
    }
    return { label: type, color: 'bg-slate-500/15 text-slate-400' };
}

/** 현재 이력 페이지에서 선택한 유형과 정확히 일치하는 항목을 반환한다. */
export function filterTelegramNotificationLogs<T extends { type: string }>(
    logs: readonly T[],
    filter: TelegramNotificationFilter,
): readonly T[] {
    return filter === 'ALL' ? logs : logs.filter(log => log.type === filter);
}
