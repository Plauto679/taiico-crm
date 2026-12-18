import { auditQuery } from '@/lib/audit-status';
import { NextResponse } from 'next/server';
import type { NextRequest } from 'next/server';

function sameOriginRedirect(request: NextRequest, path: string) {
    const forwardedHost = request.headers.get('x-forwarded-host')
        ?.split(',')[0]
        .trim()
        .toLowerCase();
    const host = forwardedHost || request.headers.get('host')?.toLowerCase();
    const publicHosts = new Set(['taiico-crm.com', 'www.taiico-crm.com']);
    const origin = host && publicHosts.has(host)
        ? `https://${host}`
        : request.nextUrl.origin;

    return NextResponse.redirect(new URL(path, origin));
}

export function middleware(request: NextRequest) {
    const path = request.nextUrl.pathname;

    // Public OpenAI directory verification. Only this exact proof is public.
    if (path === '/.well-known/openai-apps-challenge') {
        return new NextResponse('LJ8M6oCO5iZh_457T8IBvJO5xPLm6pyAecj-MRe4rIA', {
            headers: { 'Content-Type': 'text/plain; charset=utf-8', 'Cache-Control': 'no-store' },
        });
    }

    // Define public paths that don't require authentication
    const isPublicPath = path.startsWith('/.well-known/oauth-protected-resource/')
        || path.startsWith('/.well-known/oauth-authorization-server/')
        || path === '/login'
        || path === '/olvide-password'
        || path === '/restablecer-password'
        || path.startsWith('/encuesta/')
        || path.startsWith('/solicitud-datos')
        || path.startsWith('/_next')
        || path.startsWith('/static')
        || path === '/manifest.webmanifest'
        || path === '/logo.png'
        || path === '/plauto/plauto.png';

    const token = request.cookies.get('taiico_session')?.value;

    if (isPublicPath) {
        return NextResponse.next();
    }

    // If no token and trying to access protected route, redirect to login
    if (!token) {
        return sameOriginRedirect(request, '/login' + (path === '/pendientes' ? auditQuery(request.nextUrl.searchParams) : ''));
    }

    return NextResponse.next();
}

export const config = {
    matcher: [
        /*
         * Match all request paths except for the ones starting with:
         * - api (API routes)
         * - _next/static (static files)
         * - _next/image (image optimization files)
         * - favicon.ico (favicon file)
         */
        '/((?!api|_next/static|_next/image|favicon.ico).*)',
    ],
};
