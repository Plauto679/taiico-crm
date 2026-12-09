'use client';

import { useEffect, useState } from 'react';
import { usePathname } from 'next/navigation';
import { CircleHelp } from 'lucide-react';
import { availableHelp, guideForPath, type HelpGuide, type HelpSession } from '@/lib/help-catalog';
import { HelpDialog } from './HelpDialog';

export function ModuleHelp() {
  const pathname = usePathname();
  const guide = guideForPath(pathname);
  return guide ? <ModuleHelpButton key={pathname} guide={guide} /> : null;
}
function ModuleHelpButton({ guide }: { guide: HelpGuide }) {
  const [allowed, setAllowed] = useState(false);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    let active = true;
    const refresh = () => fetch('/api/session', { cache: 'no-store', credentials: 'same-origin' })
      .then(response => response.ok ? response.json() : null)
      .then((session: HelpSession | null) => { if (active) { const permitted = !!session && availableHelp(session).some(item => item.id === guide.id); setAllowed(permitted); if (!permitted) setOpen(false); } })
      .catch(() => { if (active) { setAllowed(false); setOpen(false); } });
    void refresh();
    window.addEventListener('focus', refresh);
    return () => { active = false; window.removeEventListener('focus', refresh); };
  }, [guide.id]);
  if (!allowed) return null;
  return <>
    <button onClick={() => setOpen(true)} aria-haspopup="dialog" aria-label="¿Cómo usar este módulo?" title="¿Cómo usar este módulo?" className="fixed right-4 top-4 z-40 flex h-11 w-11 items-center justify-center rounded-full border border-white/30 bg-sky-900 text-white shadow-lg transition-colors hover:bg-sky-800 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-sky-500"><CircleHelp className="h-6 w-6" aria-hidden="true" /></button>
    {open && <HelpDialog guide={guide} onClose={() => setOpen(false)} />}
  </>;
}
