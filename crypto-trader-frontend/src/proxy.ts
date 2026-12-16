import { NextResponse } from 'next/server'
import type { NextRequest } from 'next/server'
import { constantTimeEqual } from '@/lib/proxyGuard'

export function proxy(request: NextRequest) {
  const { pathname } = request.nextUrl

  if (pathname.startsWith('/login') || pathname.startsWith('/api/auth')) {
    return NextResponse.next()
  }

  const authCookie = request.cookies.get('auth_session')
  const secret = process.env.AUTH_SECRET

  if (!secret || !authCookie || !constantTimeEqual(authCookie.value, secret)) {
    return NextResponse.redirect(new URL('/login', request.url))
  }

  return NextResponse.next()
}

export const config = {
  matcher: ['/((?!_next/static|_next/image|favicon.ico|mockServiceWorker.js).*)'],
}
