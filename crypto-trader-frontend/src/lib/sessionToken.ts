/**
 * FD16 2차 — Web Crypto API(HMAC-SHA256) 기반 만료·회수 가능한 서명 세션 토큰 유틸.
 *
 * <p>포맷: {@code v1.<expEpochSec>.<nonceHex>.<sigBase64Url>}</p>
 * <ul>
 *   <li>쿠키에 비밀키({@code AUTH_SECRET} / {@code AUTH_SESSION_KEY}) 원문을 절대 저장하지 않는다.</li>
 *   <li>서명 대상은 {@code v1.<exp>.<nonce>} 전체이며, {@code crypto.subtle.verify}로 상수시간 검증한다.</li>
 *   <li>만료 시각({@code exp})이 현재보다 과거이거나 최대 TTL(7일)을 초과하면 거부한다.</li>
 * </ul>
 */

export const SESSION_COOKIE_NAME = 'auth_session';
export const SESSION_TTL_SECONDS = 60 * 60 * 24 * 7; // 7일
const TOKEN_VERSION = 'v1';

const encoder = new TextEncoder();

let cachedKeyMaterial = '';
let cachedCryptoKeyPromise: Promise<CryptoKey> | null = null;

function toBase64Url(bytes: Uint8Array): string {
    let binary = '';
    for (let i = 0; i < bytes.length; i++) {
        binary += String.fromCharCode(bytes[i]);
    }
    return btoa(binary).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/g, '');
}

function fromBase64Url(value: string): Uint8Array<ArrayBuffer> | null {
    if (!/^[A-Za-z0-9_-]+$/.test(value)) {
        return null;
    }
    const padded = value.replace(/-/g, '+').replace(/_/g, '/') + '='.repeat((4 - (value.length % 4)) % 4);
    try {
        const binary = atob(padded);
        const buf = new ArrayBuffer(binary.length);
        const bytes = new Uint8Array(buf);
        for (let i = 0; i < binary.length; i++) {
            bytes[i] = binary.charCodeAt(i);
        }
        return bytes;
    } catch {
        return null;
    }
}

function getHmacKey(secret: string): Promise<CryptoKey> {
    if (cachedCryptoKeyPromise && cachedKeyMaterial === secret) {
        return cachedCryptoKeyPromise;
    }
    cachedKeyMaterial = secret;
    cachedCryptoKeyPromise = globalThis.crypto.subtle.importKey(
        'raw',
        encoder.encode(secret),
        { name: 'HMAC', hash: 'SHA-256' },
        false,
        ['sign', 'verify'],
    ).catch(err => {
        cachedCryptoKeyPromise = null;
        throw err;
    });
    return cachedCryptoKeyPromise;
}

/**
 * 서명에 사용할 서버 비밀키를 반환한다.
 * {@code AUTH_SESSION_KEY}가 별도 설정되면 우선 사용하고, 없으면 {@code AUTH_SECRET}을 사용한다.
 */
export function resolveSessionSigningSecret(env: Record<string, string | undefined> = process.env): string | null {
    const key = env.AUTH_SESSION_KEY?.trim() || env.AUTH_SECRET?.trim() || '';
    return key.length > 0 ? key : null;
}

/**
 * 만료 시각과 무작위 nonce를 포함한 HMAC-SHA256 서명 세션 토큰을 생성한다.
 *
 * @param secret     서버 서명 키
 * @param nowMs      기준 시각(ms, 테스트 주입용)
 * @param ttlSeconds 유효 기간(초, 기본 7일)
 */
export async function createSignedSessionToken(
    secret: string,
    nowMs: number = Date.now(),
    ttlSeconds: number = SESSION_TTL_SECONDS,
): Promise<string> {
    if (!secret) {
        throw new Error('서명 비밀키가 비어 있습니다.');
    }
    const exp = Math.floor(nowMs / 1000) + ttlSeconds;
    const nonceBytes = new Uint8Array(16);
    globalThis.crypto.getRandomValues(nonceBytes);
    const nonce = Array.from(nonceBytes, b => b.toString(16).padStart(2, '0')).join('');
    const payload = `${TOKEN_VERSION}.${exp}.${nonce}`;
    const key = await getHmacKey(secret);
    const signature = await globalThis.crypto.subtle.sign('HMAC', key, encoder.encode(payload));
    const sigB64Url = toBase64Url(new Uint8Array(signature));
    return `${payload}.${sigB64Url}`;
}

/**
 * 서명 세션 토큰의 형식·버전·만료 시각·HMAC-SHA256 서명을 상수시간 검증한다.
 * 옛 원문 {@code AUTH_SECRET} 쿠키는 허용하지 않는다(1회 재로그인으로 안전 전환).
 *
 * @param token  쿠키에 담긴 토큰 문자열
 * @param secret 서버 서명 키
 * @param nowMs  현재 시각(ms, 테스트 주입용)
 */
export async function verifySignedSessionToken(
    token: string | null | undefined,
    secret: string | null | undefined,
    nowMs: number = Date.now(),
): Promise<boolean> {
    if (!token || !secret) {
        return false;
    }
    const parts = token.split('.');
    if (parts.length !== 4) {
        return false;
    }
    const [version, expStr, nonce, sigStr] = parts;
    if (version !== TOKEN_VERSION) {
        return false;
    }
    if (!/^\d+$/.test(expStr) || !/^[0-9a-f]{32}$/.test(nonce)) {
        return false;
    }
    const exp = Number(expStr);
    const nowSec = Math.floor(nowMs / 1000);
    if (!Number.isSafeInteger(exp) || exp <= nowSec || exp > nowSec + SESSION_TTL_SECONDS + 60) {
        return false;
    }
    const sigBytes = fromBase64Url(sigStr);
    if (!sigBytes || sigBytes.length !== 32) {
        return false;
    }
    try {
        const key = await getHmacKey(secret);
        const payload = `${version}.${expStr}.${nonce}`;
        return await globalThis.crypto.subtle.verify('HMAC', key, sigBytes, encoder.encode(payload));
    } catch {
        return false;
    }
}
