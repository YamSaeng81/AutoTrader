import { isProtectedPaper } from './paperSessionProtection.mjs';

/** 전송 이력 화면에 표시하는 알림 유형 이름과 배지 스타일. */
type TelegramNotificationTypeInfo = Readonly<{ label: string; color: string }>;

/** 필터 버튼과 테이블 배지가 공유하는 등록 알림 유형. */
const TYPE_LABELS = {
    TRADE_SUMMARY: { label: '거래 요약', color: 'bg-blue-100 text-blue-900 dark:bg-blue-950 dark:text-blue-200' },
    SESSION_START: { label: '세션 시작', color: 'bg-green-100 text-green-900 dark:bg-green-950 dark:text-green-200' },
    SESSION_STOP: { label: '세션 종료', color: 'bg-slate-100 text-slate-900 dark:bg-slate-950 dark:text-slate-200' },
    STOP_LOSS: { label: '손절', color: 'bg-red-100 text-red-900 dark:bg-red-950 dark:text-red-200' },
    EXCHANGE_DOWN: { label: '거래소 장애', color: 'bg-orange-100 text-orange-900 dark:bg-orange-950 dark:text-orange-200' },
    RISK_LIMIT: { label: '리스크 한도', color: 'bg-yellow-100 text-yellow-900 dark:bg-yellow-950 dark:text-yellow-200' },
    DYN_EMERGENCY: { label: '동적 비상', color: 'bg-amber-100 text-amber-900 dark:bg-amber-950 dark:text-amber-200' },
    LIVE_EMERGENCY: { label: '실거래 비상', color: 'bg-rose-100 text-rose-900 dark:bg-rose-950 dark:text-rose-200' },
    TEST: { label: '테스트', color: 'bg-purple-100 text-purple-900 dark:bg-purple-950 dark:text-purple-200' },
    CANDLE_REFRESH_REPORT: { label: '캔들 갱신 보고', color: 'bg-cyan-100 text-cyan-900 dark:bg-cyan-950 dark:text-cyan-200' },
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
    return { label: type, color: 'bg-slate-100 text-slate-900 dark:bg-slate-950 dark:text-slate-200' };
}

/** 현재 이력 페이지에서 선택한 유형과 정확히 일치하는 항목을 반환한다. */
export function filterTelegramNotificationLogs<T extends { type: string }>(
    logs: readonly T[],
    filter: TelegramNotificationFilter,
): readonly T[] {
    return filter === 'ALL' ? logs : logs.filter(log => log.type === filter);
}

const PROTECTED_LABEL = '보호 세션';
const PROTECTED_MESSAGE = '비열람 정책에 따라 내용을 숨겼습니다.';

function hasProtectedPaperReference(text: string | null | undefined): boolean {
    if (!text) return false;
    const normalized = text.normalize('NFKC')
        .replace(/[*'\x60\\]/g, '');
    const identifiers = normalized
        .matchAll(/(?<![\p{L}\p{N}_-])(?:PAPER(?:[ \t]+(?:SESSION|세션))?|\[모의투자\][ \t]*세션|모의(?:투자|거래)?(?:[ \t]*세션)?)[ \t]*#\s*(\d+)/giu);
    // 시작·종료 알림은 모의투자 제목과 다음 줄의 세션 ID를 함께 표시한다.
    const lifecycleIds = normalized.matchAll(
        /\[모의투자\][ \t]*세션[^\r\n]*\r?\n(?:[ \t]*\r?\n)*[ \t]*[•-]?[ \t]*세션[ \t]+ID[ \t]*:[ \t]*(\d+)/giu,
    );
    return [...identifiers, ...lifecycleIds].some(match => isProtectedPaper(Number(match[1])));
}

export function maskProtectedTelegramLog<T extends { sessionLabel: string; messageText: string }>(log: T): T {
    if (!hasProtectedPaperReference(log.sessionLabel) && !hasProtectedPaperReference(log.messageText)) return log;
    return { ...log, sessionLabel: PROTECTED_LABEL, messageText: PROTECTED_MESSAGE };
}
