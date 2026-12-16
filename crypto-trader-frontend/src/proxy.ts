import { NextResponse } from 'next/server';
import type { NextRequest } from 'next/server';
import {
    resolveSessionSigningSecret,
    SESSION_COOKIE_NAME,
    verifySignedSessionToken,
} from '@/lib/sessionToken';

/** 모든 비인증 요청을 로그인 화면으로 리다이렉트한다 (HMAC-SHA256 서명 세션 검증). */
export async function proxy(request: NextRequest) {
    const { pathname } = request.nextUrl;

    if (pathname.startsWith('/login') || pathname.startsWith('/api/auth')) {
        return NextResponse.next();
    }

    const authCookie = request.cookies.get(SESSION_COOKIE_NAME);
    const signingSecret = resolveSessionSigningSecret();

    const valid = await verifySignedSessionToken(authCookie?.value, signingSecret);
    if (!valid) {
        return NextResponse.redirect(new URL('/login', request.url));
    }

    return NextResponse.next();
}

export const config = {
    matcher: ['/((?!_next/static|_next/image|favicon.ico|mockServiceWorker.js).*)'],
};
