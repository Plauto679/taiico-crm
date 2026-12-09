'use client';

import { usePathname, useRouter } from 'next/navigation';
import type { HelpGuide } from '@/lib/help-catalog';

export const START_HELP_JOURNEY = 'taiico:start-help-journey';
export function useStartHelpJourney() {
  const pathname = usePathname();
  const router = useRouter();
  return (guide: HelpGuide) => {
    if (pathname === guide.href) {
      window.dispatchEvent(new CustomEvent(START_HELP_JOURNEY, { detail: guide.id }));
    } else {
      router.push(`${guide.href}?journey=${encodeURIComponent(guide.id)}`);
    }
  };
}
