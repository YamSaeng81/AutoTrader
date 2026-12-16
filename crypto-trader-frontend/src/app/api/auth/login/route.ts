import { createHash, timingSafeEqual } from 'node:crypto';
import { cookies } from 'next/headers';
import { NextResponse } from 'next/server';
import {
    createSignedSessionToken,
    resolveSessionSigningSecret,
    SESSION_COOKIE_NAME,
    SESSION_TTL_SECONDS,
} from '@/lib/sessionToken';

const MAX_FAILURES_PER_IP_WINDOW = 10;
const MAX_GLOBAL_FAILURES_PER_WINDOW = 30;
const FAILURE_WINDOW_MS = 60_000;
const MAX_TRACKED_KEYS = 1000;

const failureBuckets = new Map<string, { count: number; windowStart: number }>();
let globalFailureBucket = { count: 0, windowStart: 0 };

function safeHashEqual(input: string, expected: string): boolean {
    const a = createHash('sha256').update(input, 'utf8').digest();
    const b = createHash('sha256').update(expected, 'utf8').digest();
    return timingSafeEqual(a, b);
}

function clientKey(request: Request): string {
    const forwarded = request.headers.get('x-forwarded-for');
    if (forwarded) {
        return forwarded.split(',')[0].trim() || 'unknown';
    }
    return request.headers.get('x-real-ip')?.trim() || 'unknown';
}

function isRateLimited(key: string, now: number): boolean {
    if (now - globalFailureBucket.windowStart < FAILURE_WINDOW_MS
        && globalFailureBucket.count >= MAX_GLOBAL_FAILURES_PER_WINDOW) {
        return true;
    }
    const bucket = failureBuckets.get(key);
    if (!bucket) return false;
    if (now - bucket.windowStart >= FAILURE_WINDOW_MS) {
        failureBuckets.delete(key);
        return false;
    }
    return bucket.count >= MAX_FAILURES_PER_IP_WINDOW;
}

function recordFailure(key: string, now: number): void {
    if (now - globalFailureBucket.windowStart >= FAILURE_WINDOW_MS) {
        globalFailureBucket = { count: 1, windowStart: now };
    } else {
        globalFailureBucket.count += 1;
    }

    if (failureBuckets.size >= MAX_TRACKED_KEYS && !failureBuckets.has(key)) {
        for (const [k, v] of failureBuckets.entries()) {
            if (now - v.windowStart >= FAILURE_WINDOW_MS) {
                failureBuckets.delete(k);
            }
        }
        if (failureBuckets.size >= MAX_TRACKED_KEYS) {
            const firstKey = failureBuckets.keys().next().value;
            if (firstKey !== undefined) failureBuckets.delete(firstKey);
        }
    }
    const existing = failureBuckets.get(key);
    if (!existing || now - existing.windowStart >= FAILURE_WINDOW_MS) {
        failureBuckets.set(key, { count: 1, windowStart: now });
    } else {
        existing.count += 1;
    }
}

export async function POST(request: Request) {
    const expectedPassword = process.env.AUTH_PASSWORD;
    const signingSecret = resolveSessionSigningSecret();
    if (!expectedPassword || !signingSecret) {
        return NextResponse.json({ error: '서버 인증 설정이 완료되지 않았습니다.' }, { status: 503 });
    }

    const key = clientKey(request);
    const now = Date.now();
    if (isRateLimited(key, now)) {
        return NextResponse.json({ error: '로그인 시도가 너무 많습니다. 잠시 후 다시 시도하세요.' }, { status: 429 });
    }

    let body: unknown;
    try {
        body = await request.json();
    } catch {
        return NextResponse.json({ error: '잘못된 요청 형식입니다.' }, { status: 400 });
    }

    const password = typeof body === 'object' && body !== null && 'password' in body
        ? (body as { password?: unknown }).password
        : undefined;
    if (typeof password !== 'string' || password.length === 0) {
        return NextResponse.json({ error: '비밀번호를 입력하세요.' }, { status: 400 });
    }

    if (!safeHashEqual(password, expectedPassword)) {
        recordFailure(key, now);
        return NextResponse.json({ error: '비밀번호가 올바르지 않습니다.' }, { status: 401 });
    }

    failureBuckets.delete(key);
    const signedToken = await createSignedSessionToken(signingSecret, now, SESSION_TTL_SECONDS);
    const cookieStore = await cookies();
    cookieStore.set(SESSION_COOKIE_NAME, signedToken, {
        httpOnly: true,
        secure: process.env.SECURE_COOKIE === 'true',
        sameSite: 'strict',
        maxAge: SESSION_TTL_SECONDS,
        path: '/',
    });

    return NextResponse.json({ success: true });
}
