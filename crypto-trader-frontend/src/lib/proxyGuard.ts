/**
 * FD16 — 프론트엔드 공개 진입점(:3000) 백엔드 프록시 경로 검증 및 상수시간 비교 유틸.
 *
 * <p>브라우저가 {@code /api/proxy/...} 를 통해 {@code /api/v1/} 외부 경로(예: {@code /actuator/*})나
 * 경로 순회({@code ..})로 내부 백엔드에 접근하는 것을 원천 차단한다.</p>
 */

/**
 * 프록시 대상 경로 세그먼트가 허용된 {@code /api/v1/...} 하위 안전한 경로인지 검증한다.
 *
 * @param segments Next.js catch-all route 의 {@code path} 세그먼트 배열
 * @returns 안전하면 {@code /api/v1/...} 정규 경로, 위반 시 {@code null}
 */
export function validateProxyPath(segments: readonly string[] | null | undefined): string | null {
    if (!Array.isArray(segments) || segments.length < 3) {
        return null;
    }
    if (segments[0] !== 'api' || segments[1] !== 'v1') {
        return null;
    }
    const encodedSegments: string[] = [];
    for (const seg of segments) {
        if (typeof seg !== 'string' || seg.length === 0) {
            return null;
        }
        // 경로 순회, 역슬래시·슬래시·제어문자·인코딩된 점/구분자 차단
        if (seg === '.' || seg === '..' || /[\u0000-\u001f\u007f/\\@]/.test(seg)) {
            return null;
        }
        let decoded = seg;
        try {
            decoded = decodeURIComponent(seg);
        } catch {
            return null;
        }
        if (decoded === '.' || decoded === '..' || decoded.includes('..') || /[\u0000-\u001f\u007f/\\]/.test(decoded)) {
            return null;
        }
        // 세그먼트 내 '?', '#' 등 특수문자를 재인코딩하여 /api/v1 내부 쿼리/프래그먼트 주입을 차단한다.
        encodedSegments.push(encodeURIComponent(decoded));
    }
    return '/' + encodedSegments.join('/');
}

/**
 * Edge Runtime / Node 양쪽에서 동작하는 상수시간 문자열 비교(길이 차이에 따른 조기 종료 방지).
 *
 * @param a 첫 번째 문자열
 * @param b 두 번째 문자열
 * @returns 두 문자열이 비어 있지 않고 완전히 일치하면 {@code true}
 */
export function constantTimeEqual(a: string, b: string): boolean {
    if (!a || !b) {
        return false;
    }
    const maxLen = Math.max(a.length, b.length);
    let diff = a.length ^ b.length;
    for (let i = 0; i < maxLen; i++) {
        const ca = i < a.length ? a.charCodeAt(i) : 0;
        const cb = i < b.length ? b.charCodeAt(i) : 0;
        diff |= ca ^ cb;
    }
    return diff === 0;
}
