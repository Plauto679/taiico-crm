'use client';

import { useEffect, useState } from 'react';
import { usePathname } from 'next/navigation';
import { CircleHelp } from 'lucide-react';
import { availableHelp, guideForPath, type HelpGuide, type HelpSession } from '@/lib/help-catalog';
import { HelpDialog } from './HelpDialog';
import { HelpJourney } from './HelpJourney';
import { START_HELP_JOURNEY } from './useStartHelpJourney';

export function ModuleHelp() {
  const pathname = usePathname();
  const guide = guideForPath(pathname);
  return guide ? <ModuleHelpButton key={pathname} guide={guide} /> : null;
}
function ModuleHelpButton({ guide }: { guide: HelpGuide }) {
  const [allowed, setAllowed] = useState(false);
  const [open, setOpen] = useState(false);
  const [journey, setJourney] = useState(false);
  useEffect(() => {
    let active = true;
    const refresh = () => fetch('/api/session', { cache: 'no-store', credentials: 'same-origin' })
      .then(response => response.ok ? response.json() : null)
      .then((session: HelpSession | null) => { if (active) { const permitted = !!session && availableHelp(session).some(item => item.id === guide.id); setAllowed(permitted); if (!permitted) { setOpen(false); setJourney(false); } } })
      .catch(() => { if (active) { setAllowed(false); setOpen(false); setJourney(false); } });
    void refresh();
    window.addEventListener('focus', refresh);
    return () => { active = false; window.removeEventListener('focus', refresh); };
  }, [guide.id]);
  useEffect(() => {
    if (!allowed) return;
    const start = (event: Event) => {
      if ((event as CustomEvent<string>).detail !== guide.id) return;
      setOpen(false); setJourney(true);
    };
    window.addEventListener(START_HELP_JOURNEY, start);
    const frame = requestAnimationFrame(() => {
      const url = new URL(window.location.href);
      if (url.searchParams.get('journey') === guide.id) {
        url.searchParams.delete('journey');
        window.history.replaceState(window.history.state, '', url);
        setJourney(true);
      }
    });
    return () => { cancelAnimationFrame(frame); window.removeEventListener(START_HELP_JOURNEY, start); };
  }, [allowed, guide.id]);
  if (!allowed) return null;
  return <>
    {!journey && <button onClick={() => setOpen(true)} aria-haspopup="dialog" aria-label="¿Cómo usar este módulo?" title="¿Cómo usar este módulo?" className="fixed right-4 top-4 z-40 flex h-11 w-11 items-center justify-center rounded-full border border-white/30 bg-sky-900 text-white shadow-lg transition-colors hover:bg-sky-800 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-sky-500"><CircleHelp className="h-6 w-6" aria-hidden="true" /></button>}
    {journey && <HelpJourney guide={guide} onClose={() => setJourney(false)} />}
    {open && <HelpDialog guide={guide} onClose={() => setOpen(false)} />}
  </>;
}
