'use client';

import { useEffect, useId, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { Check, ChevronLeft, MousePointer2, X } from 'lucide-react';
import type { HelpGuide } from '@/lib/help-catalog';
import { journeyForGuide } from '@/lib/help-journeys';
import { findJourneyTarget, journeyPanelPosition, visibleJourneyRect, type JourneyRect } from '@/lib/help-journey-dom';
import styles from './HelpJourney.module.css';

type Layout = { rect: JourneyRect | null; disabled: boolean; found: boolean; left: number; top: number; host: HTMLElement };

export function HelpJourney({ guide, onClose }: { guide: HelpGuide; onClose: () => void }) {
  const steps = journeyForGuide(guide);
  const [index, setIndex] = useState(0);
  const [skipped, setSkipped] = useState<number[]>([]);
  const [layout, setLayout] = useState<Layout | null>(null);
  const panel = useRef<HTMLElement>(null);
  const target = useRef<HTMLElement | null>(null);
  const close = useRef(onClose);
  const titleId = useId();
  const descriptionId = useId();
  const complete = index >= steps.length;
  const step = steps[index];

  useEffect(() => { close.current = onClose; }, [onClose]);
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    const escape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') { event.preventDefault(); event.stopImmediatePropagation(); close.current(); }
    };
    window.addEventListener('keydown', escape, true);
    return () => {
      window.removeEventListener('keydown', escape, true);
      if (previous?.isConnected) previous.focus({ preventScroll: true });
    };
  }, []);

  useEffect(() => {
    let frame = 0, advanceTimer = 0;
    let lastTarget: HTMLElement | null = null;
    let originalDescription: string | null = null;
    let originalTabIndex: string | null = null;
    let advancing = false;
    function restoreTarget() {
      if (!lastTarget) return;
      if (originalDescription === null) lastTarget.removeAttribute('aria-describedby');
      else lastTarget.setAttribute('aria-describedby', originalDescription);
      if (originalTabIndex === null) lastTarget.removeAttribute('tabindex');
      else lastTarget.setAttribute('tabindex', originalTabIndex);
    }
    function measure() {
      const element = step ? findJourneyTarget(step.target) : null;
      target.current = element;
      if (element !== lastTarget) {
        restoreTarget();
        lastTarget = element;
        if (element) {
          originalDescription = element.getAttribute('aria-describedby');
          originalTabIndex = element.getAttribute('tabindex');
          element.setAttribute('aria-describedby', [originalDescription, descriptionId].filter(Boolean).join(' '));
          // Make highlighted rows reachable without changing their application action.
          if (element.tabIndex < 0) element.setAttribute('tabindex', '0');
          element.scrollIntoView({ block: 'center', inline: 'nearest', behavior: 'instant' });
        }
      }
      const rect = element ? visibleJourneyRect(element) : null;
      const host = Array.from(document.querySelectorAll<HTMLElement>('dialog[open]')).at(-1) ?? document.body;
      const width = Math.min(344, window.innerWidth - 24);
      const height = panel.current?.getBoundingClientRect().height ?? Math.min(330, window.innerHeight - 24);
      const position = journeyPanelPosition(rect, width, height, window.innerWidth, window.innerHeight);
      const disabled = !!element && (element.matches(':disabled, [aria-disabled="true"]') || !!element.querySelector('input:disabled'));
      setLayout(old => {
        const next = { rect, disabled, found: !!element, ...position, host };
        return old && old.host === host && JSON.stringify({ ...old, host: null }) === JSON.stringify({ ...next, host: null }) ? old : next;
      });
    }
    const schedule = () => { cancelAnimationFrame(frame); frame = requestAnimationFrame(measure); };
    const clicked = (event: MouseEvent) => {
      const element = target.current;
      if (advancing || step?.advance !== 'click' || !element || !(event.target instanceof Node) || !element.contains(event.target) || element.matches(':disabled, [aria-disabled="true"]')) return;
      // Nested links/buttons may do something different from the highlighted row.
      const nested = event.target instanceof Element ? event.target.closest('button, a, input, select') : null;
      if (element.tagName === 'TR' && nested) return;
      advancing = true;
      advanceTimer = window.setTimeout(() => setIndex(value => value + 1), 180);
    };
    const activateRow = (event: KeyboardEvent) => {
      const element = target.current;
      if (element?.tagName === 'TR' && event.target === element && (event.key === 'Enter' || event.key === ' ')) {
        event.preventDefault(); element.click();
      }
    };
    schedule();
    // Poll only while a tour is active: handles asynchronous tables, modal portals and permissions.
    const interval = window.setInterval(measure, 350);
    document.addEventListener('click', clicked, true);
    document.addEventListener('keydown', activateRow);
    window.addEventListener('scroll', schedule, true);
    window.addEventListener('resize', schedule);
    window.visualViewport?.addEventListener('resize', schedule);
    return () => {
      restoreTarget(); target.current = null;
      clearInterval(interval); clearTimeout(advanceTimer); cancelAnimationFrame(frame);
      document.removeEventListener('click', clicked, true);
      document.removeEventListener('keydown', activateRow);
      window.removeEventListener('scroll', schedule, true);
      window.removeEventListener('resize', schedule);
      window.visualViewport?.removeEventListener('resize', schedule);
    };
  }, [step, descriptionId]);

  useEffect(() => { panel.current?.focus({ preventScroll: true }); }, [layout?.host, complete]);

  if (!layout) return null;
  const { rect } = layout;
  const skip = () => { setSkipped(values => [...new Set([...values, index])]); setIndex(value => value + 1); };
  return createPortal(<div data-journey-overlay className={styles.overlay}>
    {rect && !complete && <div aria-hidden="true" className={styles.spotlight} style={{ top: rect.top - 3, left: rect.left - 3, width: rect.width + 6, height: rect.height + 6 }} />}
    <section ref={panel} tabIndex={-1} role="region" aria-labelledby={titleId} className={styles.panel} style={{ left: layout.left, top: layout.top }}>
      <header className={styles.header}><span>{guide.title} · Recorrido en pantalla</span><button onClick={onClose} aria-label="Cerrar recorrido"><X size={20} /></button></header>
      {complete ? <div aria-live="polite">
        <Check size={26} className={styles.success} aria-hidden="true" /><h2 id={titleId}>Terminaste la guía</h2>
        <p>{skipped.length ? `Omitiste ${skipped.length} paso(s). Puedes repetir el recorrido cuando tengas los datos o permisos necesarios.` : 'Ya recorriste los controles de este módulo. Consulta los avisos de la pantalla para confirmar el resultado de tus acciones.'}</p>
        <div className={styles.actions}><button onClick={() => { setSkipped([]); setIndex(0); }}>Repetir</button><button className={styles.primary} onClick={onClose}>Cerrar</button></div>
      </div> : <>
        <p className={styles.progress}>Paso {index + 1} de {steps.length}</p>
        <div aria-live="polite" aria-atomic="true"><h2 id={titleId}>{step.title}</h2><p id={descriptionId}>{step.description}</p></div>
        {!layout.found ? <p role="status" className={styles.notice}>{step.missing} Si hay una ventana abierta, ciérrala para regresar a los controles de la pantalla.</p>
          : layout.disabled ? <p role="status" className={styles.notice}>El control está deshabilitado. Revisa los campos requeridos y tus permisos antes de usarlo.</p>
          : step.advance === 'click' ? <p className={styles.hint}><MousePointer2 size={16} aria-hidden="true" />Haz clic en el elemento resaltado para continuar.</p> : null}
        {layout.found && !layout.disabled && <button className={styles.focus} onClick={() => { target.current?.scrollIntoView({ block: 'center', inline: 'nearest', behavior: 'instant' }); target.current?.focus({ preventScroll: true }); }}>Ir al control resaltado</button>}
        <div className={styles.actions}>
          <button disabled={index === 0} onClick={() => setIndex(value => value - 1)}><ChevronLeft size={16} aria-hidden="true" />Anterior</button>
          {step.advance === 'manual' && layout.found ? <button className={styles.primary} onClick={() => setIndex(value => value + 1)}>{index === steps.length - 1 ? 'Terminar guía' : 'Siguiente'}</button> : <button onClick={skip}>Omitir paso</button>}
        </div>
        <p className={styles.footnote}>Estás en el módulo real. La guía no hace clic ni guarda por ti. Esc cierra el recorrido.</p>
      </>}
    </section>
  </div>, layout.host);
}
