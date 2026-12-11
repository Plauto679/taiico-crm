'use client';

import Link from 'next/link';
import type { ComponentProps } from 'react';
import { useCallback } from 'react';
import { useRouter } from 'next/navigation';

const prefetchedRoutes = new Set<string>();

export function prefetchRoute(router: ReturnType<typeof useRouter>, href: string) {
  if (prefetchedRoutes.has(href)) return;
  prefetchedRoutes.add(href);
  router.prefetch(href);
}

type SmartLinkProps = ComponentProps<typeof Link>;

export function SmartLink({
  href,
  onMouseEnter,
  onFocus,
  onTouchStart,
  onClick,
  ...props
}: SmartLinkProps) {
  const router = useRouter();
  const route = typeof href === 'string' ? href : href.pathname || '/';
  const prefetch = useCallback(() => prefetchRoute(router, route), [router, route]);

  return (
    <Link
      href={href}
      prefetch
      onMouseEnter={(event) => {
        prefetch();
        onMouseEnter?.(event);
      }}
      onFocus={(event) => {
        prefetch();
        onFocus?.(event);
      }}
      onTouchStart={(event) => {
        prefetch();
        onTouchStart?.(event);
      }}
      onClick={(event) => {
        onClick?.(event);
        const target = event.currentTarget.target;
        const isModified = event.metaKey || event.ctrlKey || event.shiftKey || event.altKey;
        if (!event.defaultPrevented && event.button === 0 && !isModified && (!target || target === '_self')) {
          const nextUrl = new URL(event.currentTarget.href);
          if (nextUrl.origin === window.location.origin && nextUrl.pathname !== window.location.pathname) {
            window.dispatchEvent(new CustomEvent('taiico:navigation-start'));
          }
        }
      }}
      {...props}
    />
  );
}
