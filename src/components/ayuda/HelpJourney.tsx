'use client';

import { useEffect, useRef, useState } from 'react';
import { Check, ChevronLeft, ChevronRight, MousePointer2, Pause, Play, RotateCcw } from 'lucide-react';
import type { HelpGuide } from '@/lib/help-catalog';
import { journeyForGuide } from '@/lib/help-journeys';
import styles from './HelpJourney.module.css';

export function HelpJourney({ guide, onBack }: { guide: HelpGuide; onBack: () => void }) {
  const steps = journeyForGuide(guide);
  const [index, setIndex] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [clicked, setClicked] = useState(false);
  const [complete, setComplete] = useState(false);
  const completion = useRef<HTMLElement>(null);
  const step = steps[index];

  useEffect(() => {
    if (complete) completion.current?.focus();
  }, [complete]);

  useEffect(() => {
    if (!playing || complete) return;
    // Allow time to read, show the click, then move to the next scene.
    const click = window.setTimeout(() => setClicked(true), 2900);
    const advance = window.setTimeout(() => {
      if (index === steps.length - 1) { setComplete(true); setPlaying(false); }
      else { setIndex(index + 1); setClicked(false); }
    }, 6500);
    return () => { window.clearTimeout(click); window.clearTimeout(advance); };
  }, [playing, complete, index, steps.length]);

  function goTo(next: number) {
    setPlaying(false); setClicked(false); setComplete(false); setIndex(next);
  }
  function advance() {
    if (index === steps.length - 1) { setComplete(true); setPlaying(false); }
    else goTo(index + 1);
  }

  return <div className="space-y-5">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <button onClick={onBack} className="flex items-center gap-1 rounded-lg py-2 font-semibold text-sky-800"><ChevronLeft size={18} />Volver a la guía</button>
      <span className="rounded-full bg-sky-100 px-3 py-1 text-xs font-semibold text-sky-900">Demostración · Sin cambios reales</span>
    </div>
    <div className="flex items-center gap-2" aria-label="Progreso del recorrido">
      {steps.map((item, position) => <button key={position} onClick={() => goTo(position)} aria-label={`Paso ${position + 1}: ${item.action}`} aria-current={!complete && index === position ? 'step' : undefined} className={`h-2 min-w-0 flex-1 rounded-full focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-sky-700 ${complete || position <= index ? 'bg-sky-700' : 'bg-slate-200'}`} />)}
    </div>
    {complete ? <section ref={completion} tabIndex={-1} className="rounded-xl outline-none border border-emerald-200 bg-emerald-50 p-6" role="status">
      <Check className="mb-3 text-emerald-700" size={32} aria-hidden="true" /><h3 className="text-xl font-bold">¡Recorrido completado!</h3>
      <p className="mt-3">{guide.result}</p><p className="mt-3 text-sm text-slate-600">Ya puedes seguir estos pasos en el módulo con los permisos de tu cuenta.</p>
      <button onClick={() => goTo(0)} className="mt-5 flex items-center gap-2 rounded-lg border border-emerald-700 px-4 py-2 font-semibold text-emerald-900"><RotateCcw size={16} />Repetir recorrido</button>
    </section> : <>
      <section aria-live="polite" aria-atomic="true"><p className="text-sm font-semibold text-sky-700">Paso {index + 1} de {steps.length}</p><h3 className="mt-1 text-xl font-bold">{step.action}</h3><p className="mt-2 leading-relaxed">{step.description}</p></section>
      <section className="overflow-hidden rounded-xl border border-slate-200 bg-slate-50" aria-label={`Vista ilustrativa de ${guide.title}`}>
        <div className="flex items-center justify-between gap-3 bg-[#284965] px-4 py-3 text-white"><span className="font-semibold">{guide.title}</span><span className="text-xs text-blue-100">Vista ilustrativa</span></div>
        <div className="grid min-h-60 gap-4 p-4 sm:grid-cols-[140px_1fr]">
          <ol className="space-y-2 border-b border-slate-200 pb-3 sm:border-b-0 sm:border-r sm:pr-3">{steps.map((item, position) => <li key={position} className={`flex gap-2 rounded-md p-2 text-xs ${position === index ? 'bg-sky-100 font-bold text-sky-900' : 'text-slate-500'}`}><span>{position < index ? <Check size={14} aria-hidden="true" /> : `${position + 1}.`}</span>{item.action}</li>)}</ol>
          <div className="flex min-w-0 flex-col justify-center rounded-lg border border-slate-200 bg-white p-4">
            <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">{index === 0 ? 'Comienza aquí' : 'Siguiente acción'}</p>
            <p className="mb-5 text-sm text-slate-600">{clicked ? 'Clic demostrado. Revisa la indicación y continúa.' : 'Haz clic en el control resaltado o reproduce el recorrido.'}</p>
            <div className="relative self-start pb-5 pr-5" key={`${index}-${playing}`}>
              <button onClick={() => { setClicked(true); setPlaying(false); }} className={`relative rounded-lg border-2 px-4 py-3 text-left font-semibold outline-offset-4 ${clicked ? 'border-emerald-600 bg-emerald-50 text-emerald-900' : 'border-sky-700 bg-sky-900 text-white ring-4 ring-sky-200'}`}>
                {step.action}{clicked && <Check className="ml-2 inline" size={18} aria-hidden="true" />}
              </button>
              {!clicked && <MousePointer2 aria-hidden="true" className={`pointer-events-none absolute bottom-0 right-0 h-8 w-8 fill-white text-slate-900 drop-shadow ${playing ? styles.cursor : ''}`} />}
            </div>
            <p role="status" className="min-h-5 text-xs font-medium text-emerald-800">{clicked ? 'Acción simulada: no se enviaron ni guardaron datos.' : ''}</p>
          </div>
        </div>
      </section>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <button disabled={index === 0} onClick={() => goTo(index - 1)} className="flex items-center gap-1 rounded-lg border border-slate-300 px-3 py-2 font-semibold disabled:opacity-40"><ChevronLeft size={16} />Anterior</button>
        <button onClick={() => { setPlaying(!playing); setClicked(false); }} className="flex items-center gap-2 rounded-lg px-3 py-2 font-semibold text-sky-800">{playing ? <Pause size={16} /> : <Play size={16} />}{playing ? 'Pausar' : 'Reproducir'}</button>
        <button onClick={advance} className="flex items-center gap-1 rounded-lg bg-sky-900 px-3 py-2 font-semibold text-white">{index === steps.length - 1 ? 'Finalizar' : 'Siguiente'}<ChevronRight size={16} /></button>
      </div>
    </>}
    <p className="text-xs leading-relaxed text-slate-500">Los controles son ilustrativos. Su ubicación y disponibilidad pueden variar según tus permisos y los datos del módulo.</p>
  </div>;
}
