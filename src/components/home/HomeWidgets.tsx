'use client';

import { useRef, useState, type PointerEvent, type KeyboardEvent } from 'react';
import { ClipboardList, GripVertical, Pencil, Plus, RefreshCw, X } from 'lucide-react';
import { MODULE_CATALOG } from '@/lib/module-catalog';
import { SmartLink } from '@/components/navigation/SmartLink';
import { DashboardCard, type Widget } from '@/components/dashboards/ControlDashboard';
import { fetchFromApi } from '@/lib/api';

type Dimensions = {columns: number; height: number};
const columnClasses = ['', '', 'sm:col-span-2', 'sm:col-span-2 lg:col-span-3', 'sm:col-span-2 lg:col-span-4'];
type TileSize = 'compact' | 'medium' | 'wide';
const sizeClasses: Record<TileSize, string> = { compact: '', medium: 'sm:col-span-2', wide: 'sm:col-span-2 lg:col-span-4' };
const defaultSize = (key: string): TileSize => key.startsWith('indicator:') ? 'medium' : 'compact';

export type HomeWidgetPreference = { allowed: string[]; selected: string[]; customized: boolean; indicators: Widget[]; sizes?: Record<string, TileSize>; dimensions?: Record<string, Dimensions> };
const moduleCatalog = [...MODULE_CATALOG, ['mesa_control', 'Mesa de control', '/mesa-control', 'Expedientes, documentos y revisión de siniestros', ClipboardList] as const];
const button = 'inline-flex items-center justify-center gap-2 rounded-lg border border-white/60 bg-white/10 px-4 py-2.5 text-sm font-semibold text-white hover:bg-white/20 disabled:opacity-50';

export function HomeWidgets({ initial }: { initial: HomeWidgetPreference }) {
  const [selected, setSelected] = useState(initial.selected);
  const [draft, setDraft] = useState(initial.selected);
  const [sizes, setSizes] = useState(initial.sizes || {});
  const [draftSizes, setDraftSizes] = useState(initial.sizes || {});
  const [dimensions, setDimensions] = useState(initial.dimensions || {});
  const [draftDimensions, setDraftDimensions] = useState(initial.dimensions || {});
  const [resizing, setResizing] = useState<string | null>(null);
  const grid = useRef<HTMLDivElement>(null);
  const resize = useRef<{key: string; x: number; y: number; width: number; height: number; unit: number; gap: number; max: number; previous?: Dimensions; columns: number; rows: number; rowUnit: number} | null>(null);
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [revision, setRevision] = useState(0);
  const [dragging, setDragging] = useState<string | null>(null);
  const [over, setOver] = useState<string | null>(null);
  const [point, setPoint] = useState<{x: number; y: number} | null>(null);
  const drag = useRef<{key: string; target: string; start: string[]; pointer: boolean} | null>(null);
  const allowed = new Set(initial.allowed);
  const modules = moduleCatalog.filter(([key]) => key !== 'inicio' && allowed.has(key));
  const indicators = initial.indicators.filter(w => allowed.has('indicator:' + w.id));
  const catalog = [...modules.map(([key, title, , description]) => ({key, title, description, kind: 'Módulo'})), ...indicators.map(w => ({key: 'indicator:' + w.id, title: w.title, description: w.description, kind: 'Indicador'}))];
  const title = (key: string) => catalog.find(item => item.key === key)?.title || key;
  const items = (editing ? draft : selected).filter(key => allowed.has(key));
  const available = catalog.filter(item => !draft.includes(item.key));

  function reorder(keys: string[], from: string, to: string) {
    const next = [...keys], source = next.indexOf(from), target = next.indexOf(to);
    if (source < 0 || target < 0 || source === target) return keys;
    next.splice(source, 1); next.splice(target, 0, from);
    return next;
  }
  function finish(cancel = false) {
    const active = drag.current;
    if (active) {
      if (cancel) setDraft(active.start);
      else if (active.pointer) setDraft(keys => reorder(keys, active.key, active.target));
      setNotice(cancel ? 'Movimiento cancelado.' : `${title(active.key)} colocado en el tablero.`);
    }
    drag.current = null; setDragging(null); setOver(null); setPoint(null);
  }
  function startPointer(event: PointerEvent<HTMLButtonElement>, key: string) {
    if (saving || event.button !== 0) return;
    event.preventDefault(); event.currentTarget.focus(); event.currentTarget.setPointerCapture(event.pointerId);
    drag.current = {key, target: key, start: [...draft], pointer: true};
    setDragging(key); setOver(key); setPoint({x: event.clientX, y: event.clientY});
  }
  function movePointer(event: PointerEvent<HTMLButtonElement>) {
    if (!drag.current?.pointer) return;
    setPoint({x: event.clientX, y: event.clientY});
    const target = document.elementFromPoint(event.clientX, event.clientY)?.closest<HTMLElement>('[data-home-item]')?.dataset.homeItem;
    if (target) { drag.current.target = target; setOver(target); }
    // Scroll the actual page container when dragging near its visible edges.
    let parent = event.currentTarget.parentElement;
    while (parent) {
      if (parent.scrollHeight > parent.clientHeight && /auto|scroll/.test(getComputedStyle(parent).overflowY)) {
        const bounds = parent.getBoundingClientRect();
        if (event.clientY > Math.min(bounds.bottom, window.innerHeight) - 70) parent.scrollBy(0, 22);
        else if (event.clientY < Math.max(bounds.top, 0) + 70) parent.scrollBy(0, -22);
        break;
      }
      parent = parent.parentElement;
    }
  }
  function keyboard(event: KeyboardEvent<HTMLButtonElement>, key: string) {
    if (saving) return;
    if (event.key === 'Escape' && drag.current) { event.preventDefault(); finish(true); return; }
    if (event.key === ' ' || event.key === 'Enter') {
      event.preventDefault();
      if (drag.current) finish();
      else { drag.current = {key, target: key, start: [...draft], pointer: false}; setDragging(key); setNotice(`${title(key)} seleccionado. Usa las flechas del teclado para moverlo y Enter para colocarlo.`); }
    } else if (drag.current?.key === key && ['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].includes(event.key)) {
      event.preventDefault();
      const offset = ['ArrowLeft', 'ArrowUp'].includes(event.key) ? -1 : 1;
      const target = draft[draft.indexOf(key) + offset];
      if (target) { setDraft(keys => reorder(keys, key, target)); setNotice(`${title(key)}: posición ${draft.indexOf(key) + offset + 1}.`); }
    }
  }
  function startResize(event: PointerEvent<HTMLButtonElement>, key: string) {
    if (saving || dragging || event.button !== 0 || !grid.current) return;
    event.preventDefault(); event.stopPropagation(); event.currentTarget.focus();
    event.currentTarget.setPointerCapture(event.pointerId);
    const tile = event.currentTarget.closest<HTMLElement>('[data-home-item]')!;
    const content = tile.querySelector<HTMLElement>('[data-home-content]')!;
    const styles = getComputedStyle(grid.current);
    const max = styles.gridTemplateColumns.split(' ').length;
    const gap = parseFloat(styles.columnGap) || 0;
    const unit = (grid.current.clientWidth + gap) / max;
    const previous = draftDimensions[key];
    const size = draftSizes[key] || defaultSize(key);
    resize.current = {key, x: event.clientX, y: event.clientY, width: tile.getBoundingClientRect().width,
      height: content.getBoundingClientRect().height, unit, gap, max, previous,
      rows: Number(tile.dataset.homeRows), rowUnit: parseFloat(styles.gridAutoRows) + gap,
      columns: previous?.columns || (size === 'wide' ? 4 : size === 'medium' ? 2 : 1)};
    setResizing(key);
  }
  function moveResize(event: PointerEvent<HTMLButtonElement>) {
    const active = resize.current;
    if (!active) return;
    const deltaX = event.clientX - active.x;
    const columns = active.max === 1 || Math.abs(deltaX) < 12 ? active.columns
      : Math.max(1, Math.min(active.max, Math.round((active.width + deltaX + active.gap) / active.unit)));
    const rows = Math.max(1, Math.min(4, Math.round(active.rows + (event.clientY - active.y) / active.rowUnit)));
    const height = rows * 256 - 16;
    setDraftDimensions(current => ({...current, [active.key]: {columns, height}}));
  }
  function finishResize(cancel = false) {
    const active = resize.current;
    if (active && cancel) setDraftDimensions(current => {
      const next = {...current};
      if (active.previous) next[active.key] = active.previous; else delete next[active.key];
      return next;
    });
    if (active) setNotice(cancel ? 'Cambio de tamaño cancelado.' : `Tamaño de ${title(active.key)} ajustado. Guarda los cambios para conservarlo.`);
    resize.current = null; setResizing(null);
  }
  function resizeKeyboard(event: KeyboardEvent<HTMLButtonElement>, key: string) {
    if (event.key === 'Escape' && resize.current) { event.preventDefault(); finishResize(true); return; }
    if (saving || dragging || resizing || !['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].includes(event.key)) return;
    event.preventDefault();
    const content = event.currentTarget.closest('[data-home-item]')!.querySelector<HTMLElement>('[data-home-content]')!;
    const size = draftSizes[key] || defaultSize(key);
    const previous = draftDimensions[key] || {columns: size === 'wide' ? 4 : size === 'medium' ? 2 : 1, height: Number(content.closest<HTMLElement>('[data-home-item]')!.dataset.homeRows) * 256 - 16};
    setDraftDimensions(current => ({...current, [key]: {
      columns: Math.max(1, Math.min(4, previous.columns + (event.key === 'ArrowLeft' ? -1 : event.key === 'ArrowRight' ? 1 : 0))),
      height: Math.max(208, Math.min(1200, previous.height + (event.key === 'ArrowUp' ? -256 : event.key === 'ArrowDown' ? 256 : 0))),
    }}));
  }
  async function save() {
    setSaving(true); setError(''); setNotice('');
    try {
      const result = await fetchFromApi<HomeWidgetPreference>('/home-widgets/layout', {
        method: 'PUT', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({items: draft, dimensions: Object.fromEntries(draft.filter(key => draftDimensions[key]).map(key => [key, draftDimensions[key]])), sizes: Object.fromEntries(draft.map(key => [key, draftSizes[key] || defaultSize(key)]))}),
      });
      setSelected(result.selected); setDraft(result.selected); setSizes(result.sizes || {}); setDraftSizes(result.sizes || {}); setDimensions(result.dimensions || {}); setDraftDimensions(result.dimensions || {}); setEditing(false); setNotice('Tu tablero de Inicio quedó guardado.');
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'No se pudo guardar el tablero.'); }
    finally { setSaving(false); }
  }

  return <div className="w-full max-w-6xl space-y-5">
    <div className="sticky top-0 z-30 flex flex-wrap items-center justify-between gap-3 rounded-xl bg-[#34587c] py-3">
      <div><h2 className="text-xl font-bold text-white">Mi tablero</h2>{editing && <p id="home-drag-help" className="mt-1 text-sm text-blue-100">Arrastra el asa para mover y la esquina inferior derecha para cambiar ancho y alto. Un indicador ocupa dos alturas de módulo por defecto. Con teclado: usa las flechas sobre la esquina.</p>}</div>
      <div className="flex flex-wrap gap-2">{editing ? <>
        <button className={button} disabled={saving || !!dragging || !!resizing} onClick={() => { setDraft(selected); setDraftSizes(sizes); setDraftDimensions(dimensions); setEditing(false); setError(''); setNotice(''); }}>Cancelar</button>
        <button className={button + ' !bg-white !text-blue-800'} disabled={saving || !!dragging || !!resizing} onClick={save}>{saving ? 'Guardando…' : 'Guardar cambios'}</button>
      </> : <>
        {selected.some(key => key.startsWith('indicator:')) && <button className={button} onClick={() => setRevision(value => value + 1)}><RefreshCw size={16} />Actualizar indicadores</button>}
        <button className={button} onClick={() => { setDraft(selected); setDraftSizes(sizes); setDraftDimensions(dimensions); setEditing(true); setError(''); setNotice(''); }}><Pencil size={16} />Personalizar Inicio</button>
      </>}</div>
    </div>
    <p role="status" aria-live="polite" className={notice ? 'rounded-lg bg-emerald-50 px-4 py-3 text-emerald-800' : 'sr-only'}>{notice}</p>
    {error && <p role="alert" className="rounded-lg bg-red-50 p-3 text-red-700">{error}</p>}
    {editing && <details className="rounded-xl bg-white p-4 text-slate-900"><summary className="cursor-pointer font-semibold">Agregar módulos e indicadores ({available.length})</summary><div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">{available.map(item => <button key={item.key} disabled={saving} onClick={() => setDraft(keys => [...keys, item.key])} aria-label={`Agregar ${item.kind.toLowerCase()}: ${item.title}`} className="flex items-start gap-3 rounded-lg border border-slate-200 p-3 text-left hover:bg-blue-50 disabled:opacity-50"><Plus className="mt-1 h-4 w-4 shrink-0 text-blue-700" /><span><span className="block text-xs font-semibold text-blue-700">{item.kind}</span><span className="block font-semibold">{item.title}</span><span className="mt-1 block text-xs text-slate-500">{item.description}</span></span></button>)}</div>{!available.length && <p className="mt-3 text-sm text-slate-500">Ya agregaste todos los elementos disponibles.</p>}</details>}
    <div ref={grid} aria-label="Tablero de Inicio" style={{gridAutoRows: editing ? 352 : 240}} className="grid grid-flow-row-dense grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
      {items.map(key => {
        const moduleEntry = modules.find(([id]) => id === key);
        const indicator = indicators.find(w => 'indicator:' + w.id === key);
        if (!moduleEntry && !indicator) return null;
        const tileSize = (editing ? draftSizes : sizes)[key] || defaultSize(key);
        const tileDimensions = (editing ? draftDimensions : dimensions)[key];
        const tileRows = tileDimensions ? Math.max(1, Math.min(5, Math.ceil((tileDimensions.height + 16) / 256))) : indicator ? 2 : 1;
        const Icon = moduleEntry?.[4];
        const content = moduleEntry && Icon ? <div className="flex min-h-52 flex-col items-center justify-center space-y-4 p-6 text-center"><div className="rounded-full bg-blue-100 p-4 text-blue-700"><Icon className="h-8 w-8" /></div><div><h3 className="text-xl font-bold text-slate-900">{moduleEntry[1]}</h3><p className="mt-2 text-sm text-slate-500">{moduleEntry[3]}</p></div></div> : null;
        return <div key={key} data-home-item={key} data-home-size={tileSize} data-home-columns={tileDimensions?.columns} data-home-height={tileDimensions?.height} data-home-rows={tileRows} style={{gridRow: `span ${tileRows}`}} className={`${tileDimensions ? columnClasses[tileDimensions.columns] : sizeClasses[tileSize]} relative flex min-h-0 min-w-0 flex-col rounded-2xl ${editing ? 'border-2 bg-white shadow-lg ' + (over === key || dragging === key ? 'border-cyan-300 ring-4 ring-cyan-200/50' : 'border-white/60') : ''}`}>
          {editing && <div className="flex items-center justify-between gap-2 shrink-0 rounded-t-xl border-b bg-slate-50 px-3 py-2">
            <button type="button" disabled={saving || !!resizing} aria-label={`Mover ${indicator ? 'indicador' : 'módulo'}: ${title(key)}`} aria-describedby="home-drag-help" aria-pressed={dragging === key} onPointerDown={event => startPointer(event, key)} onPointerMove={movePointer} onPointerUp={() => finish()} onPointerCancel={() => finish(true)} onKeyDown={event => keyboard(event, key)} style={{touchAction: 'none'}} className="inline-flex min-h-11 min-w-11 cursor-grab items-center gap-2 rounded-lg px-2 text-sm font-semibold text-slate-700 active:cursor-grabbing focus-visible:outline-2 focus-visible:outline-blue-600"><GripVertical size={20} /><span>{indicator ? 'Indicador' : 'Módulo'}</span></button>
            <button type="button" disabled={saving || !!dragging || !!resizing} aria-label={`Quitar ${indicator ? 'indicador' : 'módulo'}: ${title(key)}`} onClick={() => setDraft(keys => keys.filter(item => item !== key))} className="rounded-lg p-2 text-slate-500 hover:bg-red-50 hover:text-red-700"><X size={18} /></button>
          </div>}
          {editing && <label className="flex items-center justify-between gap-2 shrink-0 border-b bg-slate-50 px-3 pb-3 text-xs font-semibold text-slate-600">Tamaño
            <select aria-label={`Tamaño de ${indicator ? 'indicador' : 'módulo'}: ${title(key)}`} value={tileDimensions ? 'custom' : tileSize} disabled={saving || !!dragging || !!resizing} onChange={event => { setDraftSizes(current => ({...current, [key]: event.target.value as TileSize})); setDraftDimensions(current => { const next = {...current}; delete next[key]; return next; }); }} className="min-w-0 rounded-lg border border-slate-300 bg-white px-2 py-2 text-sm text-slate-900">
              {tileDimensions && <option value="custom" disabled>Personalizado</option>}<option value="compact">Compacto</option><option value="medium">Mediano</option><option value="wide">Ancho completo</option>
            </select>
          </label>}
          <div data-home-content className="min-h-0 flex-1 overflow-auto rounded-2xl bg-white [&>div>section]:min-h-full [&>div]:h-full [&>a]:min-h-full">
            {indicator ? <div inert={editing || undefined}><DashboardCard widget={indicator} revision={revision} /></div> : moduleEntry && (editing ? content : <SmartLink href={moduleEntry[2]} className="block rounded-2xl border border-transparent bg-white shadow-lg transition-colors hover:border-blue-300 hover:bg-blue-50">{content}</SmartLink>)}
          </div>
          {editing && <button type="button" aria-label={`Redimensionar ${indicator ? 'indicador' : 'módulo'}: ${title(key)}`} title="Arrastra para cambiar ancho y alto; usa las flechas del teclado para ajustar" disabled={saving || !!dragging} onPointerDown={event => startResize(event, key)} onPointerMove={moveResize} onPointerUp={() => finishResize()} onPointerCancel={() => finishResize(true)} onLostPointerCapture={() => finishResize()} onKeyDown={event => resizeKeyboard(event, key)} style={{touchAction: 'none'}} className="absolute bottom-0 right-0 z-10 flex h-11 w-11 cursor-nwse-resize items-end justify-end rounded-br-xl rounded-tl-xl bg-blue-100/95 p-2 text-blue-800 hover:bg-blue-200 focus-visible:outline-2 focus-visible:outline-blue-600">
            <svg width="22" height="22" viewBox="0 0 22 22" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true"><path d="M4 18L18 4M10 18L18 10M16 18L18 16" /></svg>
          </button>}
        </div>;
      })}
    </div>
    {!items.length && <p className="rounded-xl bg-white p-8 text-center text-slate-700">{editing ? 'Agrega módulos o indicadores para empezar tu tablero.' : 'Tu tablero está vacío. Usa “Personalizar Inicio” para agregar elementos.'}</p>}
    {dragging && point && <div aria-hidden="true" style={{left: Math.min(point.x + 12, window.innerWidth - 220), top: point.y + 12}} className="pointer-events-none fixed z-[100] max-w-52 rounded-xl bg-blue-800 px-4 py-3 text-sm font-semibold text-white shadow-xl">{title(dragging)}</div>}
  </div>;
}
