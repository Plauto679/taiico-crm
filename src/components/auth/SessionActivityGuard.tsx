'use client';

import { auditQuery } from '@/lib/audit-status';
import { switchView, VIEW_CHANGE } from '@/lib/switch-view';
import { useEffect, useState } from 'react';
import { usePathname, useRouter } from 'next/navigation';

const IDLE_TIMEOUT_MS = 60 * 60 * 1000;
const HEARTBEAT_MS = 5 * 60 * 1000;
const CHECK_INTERVAL_MS = 30 * 1000;
const LAST_ACTIVITY_KEY = 'taiico_last_activity';

function isPublicPath(pathname: string): boolean {
    return pathname === '/login'
        || pathname === '/olvide-password'
        || pathname === '/restablecer-password'
        || pathname.startsWith('/solicitud-datos/') || pathname.startsWith('/encuesta/');
}

export function SessionActivityGuard() {
    const pathname = usePathname();
    const router = useRouter();
    const [preview, setPreview] = useState('');
    const [leaving, setLeaving] = useState(false);

    useEffect(() => {
        if (isPublicPath(pathname)) return;

        let expiry: number | undefined;
        let active = true;
        const syncView = (event: StorageEvent) => {
            if (event.key !== VIEW_CHANGE) return;
            window.sessionStorage.removeItem('taiico_session_profile');
            window.location.replace('/');
        };
        const onRestore = (event: PageTransitionEvent) => {
            if (event.persisted) window.location.reload();
        };
        let lastHeartbeat = 0;
        let lastRecordedActivity = 0;
        let loggingOut = false;

        const readLastActivity = () => {
            const stored = Number(window.localStorage.getItem(LAST_ACTIVITY_KEY));
            return Number.isFinite(stored) && stored > 0 ? stored : Date.now();
        };

        const recordActivity = () => {
            const now = Date.now();
            if (now - lastRecordedActivity < 10_000) return;
            lastRecordedActivity = now;
            window.localStorage.setItem(LAST_ACTIVITY_KEY, String(now));
        };

        const finishLogout = () => {
            window.localStorage.removeItem(LAST_ACTIVITY_KEY);
            router.replace('/login' + (pathname === '/pendientes' ? auditQuery(new URLSearchParams(window.location.search)) : ''));
            router.refresh();
        };

        const logout = async () => {
            if (loggingOut) return;
            loggingOut = true;
            try {
                await fetch('/api/logout', {
                    method: 'POST',
                    credentials: 'same-origin',
                    cache: 'no-store',
                });
            } finally {
                finishLogout();
            }
        };

        const refreshSession = async () => {
            const response = await fetch('/api/session/refresh', {
                method: 'POST',
                credentials: 'same-origin',
                cache: 'no-store',
            });
            if (response.status === 401) {
                await logout();
                return;
            }
            if (response.ok && active) {
                const session = await response.json();
                if (!active) return;
                setPreview(session.preview || '');
                window.clearTimeout(expiry);
                if (session.preview) {
                    expiry = window.setTimeout(() => window.location.replace('/login'), Math.max(0, session.expires * 1000 - Date.now()));
                }
                lastHeartbeat = Date.now();
            }
        };

        const checkSession = () => {
            const now = Date.now();
            const lastActivity = readLastActivity();
            if (now - lastActivity >= IDLE_TIMEOUT_MS) {
                void logout();
                return;
            }
            if (now - lastActivity < HEARTBEAT_MS && now - lastHeartbeat >= HEARTBEAT_MS) {
                void refreshSession();
            }
        };

        recordActivity();
        void refreshSession();

        const activityEvents: Array<keyof WindowEventMap> = [
            'pointerdown',
            'keydown',
            'scroll',
            'touchstart',
            'focus',
        ];
        activityEvents.forEach((eventName) => {
            window.addEventListener(eventName, recordActivity, { passive: true });
        });
        window.addEventListener('storage', syncView);
        window.addEventListener('pageshow', onRestore);
        const interval = window.setInterval(checkSession, CHECK_INTERVAL_MS);

        return () => {
            active = false;
            window.clearTimeout(expiry);
            window.removeEventListener('storage', syncView);
            window.removeEventListener('pageshow', onRestore);
            window.clearInterval(interval);
            activityEvents.forEach((eventName) => {
                window.removeEventListener(eventName, recordActivity);
            });
        };
    }, [pathname, router]);

    if (!preview || isPublicPath(pathname)) return null;
    return <div role="status" className="relative z-[60] flex shrink-0 flex-wrap items-center justify-center gap-2 bg-amber-100 px-14 py-2 text-center text-sm text-amber-950">
        <span className="break-all">Solo lectura · <strong>{preview}</strong></span>
        <button disabled={leaving} className="rounded-lg bg-amber-950 px-3 py-2 font-semibold text-white" onClick={async () => {
            setLeaving(true);
            try { await switchView(); }
            catch { window.location.replace('/login'); }
        }}>Volver a mi cuenta</button>
    </div>;
}
