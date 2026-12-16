/**
 * 외부 링크(뉴스 RSS, Notion 보고서 등)의 URL 스킴을 검증해 안전한 http/https URL만 반환한다.
 *
 * <p>{@code javascript:}, {@code data:}, {@code vbscript:}, {@code file:} 등 비허용 스킴과
 * 제어 문자·파싱 불가 문자열을 모두 차단하여 {@code undefined}를 반환한다.</p>
 *
 * @param raw 원본 URL 문자열
 * @returns 정규화된 안전한 http/https URL 또는 차단 시 {@code undefined}
 */
export function safeExternalUrl(raw?: string | null): string | undefined {
    if (typeof raw !== 'string') {
        return undefined;
    }
    const trimmed = raw.trim();
    if (!trimmed || /[\u0000-\u001F\u007F]/.test(trimmed)) {
        return undefined;
    }
    try {
        const parsed = new URL(trimmed);
        if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
            return undefined;
        }
        return parsed.toString();
    } catch {
        return undefined;
    }
}
