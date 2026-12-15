import type { EntryPauseStatus } from './types';

export const ENTRY_PAUSE_QUERY_KEY = ['trading', 'entry-pause'] as const;

const timeFormat = new Intl.DateTimeFormat('ko-KR', {
    dateStyle: 'medium', timeStyle: 'medium', timeZone: 'Asia/Seoul',
});

export function formatEntryPauseUpdatedAt(value: string | null): string {
    if (!value) return '—';
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? value : `${timeFormat.format(date)} KST`;
}

export function getActiveEntryPause(query: {
    data: EntryPauseStatus | string | undefined;
    isError: boolean;
}): EntryPauseStatus | null {
    const { data, isError } = query;
    return !isError && typeof data !== 'string' && data?.paused === true ? data : null;
}

export const ENTRY_PAUSE_UNSUPPORTED = '신규 진입 일시중지 API 미지원(서버 업데이트 필요)';
export const ENTRY_PAUSE_REASON_MAX_LENGTH = 500;
export const ENTRY_PAUSE_SCOPE = 'LIVE·DYNAMIC 신규 매수만 중단하며 기존 보유의 손절·청산·추적은 유지됩니다';

type ReasonValidation = { valid: true; reason: string } | { valid: false; message: string };

/** 성공 응답의 상태를 검증하고, 표시용 문자열의 양끝 공백을 제거한다. */
export function parseEntryPauseStatus(response: unknown): EntryPauseStatus {
    if (!response || typeof response !== 'object' || !('success' in response) ||
        response.success !== true || !('data' in response) ||
        !response.data || typeof response.data !== 'object') {
        throw new Error('신규 진입 상태 응답을 확인할 수 없습니다.');
    }

    const { paused, source, reason, updatedBy, updatedAt } = response.data as Record<string, unknown>;
    if (typeof paused !== 'boolean' ||
        (source !== null && source !== 'MANUAL' && source !== 'CALENDAR_MONTH_LOSS') ||
        (reason !== null && typeof reason !== 'string') ||
        (updatedBy !== null && typeof updatedBy !== 'string') ||
        (updatedAt !== null && typeof updatedAt !== 'string')) {
        throw new Error('신규 진입 상태 응답 형식이 올바르지 않습니다.');
    }

    return {
        paused,
        source,
        reason: reason?.trim() || null,
        updatedBy: updatedBy?.trim() || null,
        updatedAt: updatedAt?.trim() || null,
    };
}

/** 양끝 공백을 제거한 뒤 필수 여부와 길이를 검사한다. */
export function validateEntryPauseReason(input: string, required: boolean): ReasonValidation {
    const reason = input.trim();
    if (required && !reason) {
        return { valid: false, message: '일시중지 사유를 입력하세요.' };
    }
    if (reason.length > ENTRY_PAUSE_REASON_MAX_LENGTH) {
        return { valid: false, message: `사유는 ${ENTRY_PAUSE_REASON_MAX_LENGTH}자 이하로 입력하세요.` };
    }
    return { valid: true, reason };
}

/** Axios 응답이 HTTP 404인 경우에만 구버전 서버 안내를 반환한다. */
export function getEntryPauseFallback(error: unknown): string | null {
    if (error && typeof error === 'object' && 'response' in error &&
        error.response && typeof error.response === 'object' &&
        'status' in error.response && error.response.status === 404) {
        return ENTRY_PAUSE_UNSUPPORTED;
    }
    return null;
}

/** 중지 출처를 표시하고, 재개 확인에 사용할 출처별 문구를 반환한다. */
export function getEntryPauseSourceInfo(source: EntryPauseStatus['source']): {
    label: string;
    resumeMessage: string;
} {
    if (source === 'CALENDAR_MONTH_LOSS') {
        return {
            label: '달력월 손실 한도',
            resumeMessage: '달력월 손실 한도에 도달해 자동으로 중단된 상태입니다. 재개하면 LIVE·DYNAMIC 신규 매수가 다시 허용될 수 있습니다.',
        };
    }
    return {
        label: source === 'MANUAL' ? '수동' : '미확인',
        resumeMessage: '재개하면 LIVE·DYNAMIC 신규 매수가 다시 허용됩니다.',
    };
}
