'use client';

import { FormEvent, useEffect, useRef, useState } from 'react';
import { Car, History, Laptop, Package, Pencil, Plus, Search, Smartphone, X } from 'lucide-react';
import { fetchFromApi } from '@/lib/api';
import { getHrData } from '@/modules/rrhh/service';

type Movement = { holder: string | null; note: string; at: string; by: string };
type Asset = {
  id: string; name: string; code: string; category: string; serial: string;
  history: Movement[]; version: number;
};
type Inventory = { items: Asset[]; edit: boolean; hr: boolean };
type Selection = { asset: Asset; action: 'Nuevo activo' | 'Editar activo' | 'Asignar' | 'Transferir' | 'Devolver' | 'Historial' };
const empty: Asset = { id: '', name: '', code: '', category: 'Teléfono', serial: '', history: [], version: 0 };
const categories = ['Teléfono', 'Computadora', 'Vehículo', 'Tableta', 'Accesorio', 'Mobiliario', 'Otro'];
const field = 'w-full rounded-lg border border-slate-300 bg-white px-3 py-2.5 text-slate-900 focus:outline-blue-600';
const primary = 'inline-flex items-center justify-center gap-2 rounded-lg bg-blue-700 px-4 py-2.5 font-semibold text-white hover:bg-blue-800 disabled:opacity-50';
const normalize = (s: string) => s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().trim();
const date = (s: string) => new Date(s).toLocaleString('es-MX', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'America/Mexico_City' });
const message = (e: unknown) => e instanceof Error ? e.message.replace(/^API Error: /, '') : 'No se pudo completar la operación.';
const current = (a: Asset) => a.history.at(-1)?.holder;

function AssetDialog({ selection, hr, close }: { selection: Selection; hr: boolean; close: (saved?: Asset) => void }) {
  const { asset, action } = selection;
  const dialog = useRef<HTMLDialogElement>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [people, setPeople] = useState<string[]>([]);
  const details = action === 'Nuevo activo' || action === 'Editar activo';
  const assigning = action === 'Asignar' || action === 'Transferir';
  useEffect(() => {
    dialog.current?.showModal();
    if (assigning && hr) {
      getHrData().then(data => setPeople(data.collaborators.map(p => p.nombre_completo))).catch(() => setPeople([]));
    }
  }, [assigning, hr]);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    const body = Object.fromEntries(form);
    if (['name', 'code', 'holder'].some(k => form.has(k) && !String(form.get(k)).trim())) {
      setError('Completa los campos obligatorios.'); return;
    }
    setBusy(true);
    setError('');
    const path = asset.id ? '/activos/' + asset.id : '/activos';
    try {
      const saved = await fetchFromApi<Asset>(details ? path : path + '/movimientos', {
        method: details && asset.id ? 'PUT' : 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...body, version: asset.version || undefined, ...(action === 'Devolver' && { holder: null }) }),
      });
      close(saved);
    } catch (err) { setError(message(err)); setBusy(false); }
  }

  return <dialog ref={dialog} aria-labelledby="asset-title" onCancel={e => { e.preventDefault(); if (!busy) close(); }}
    className="m-auto max-h-[90dvh] w-[min(94vw,31rem)] overflow-y-auto rounded-2xl bg-white p-6 text-sm text-slate-900 shadow-xl backdrop:bg-slate-950/60">
    <header className="mb-5 flex items-start justify-between gap-4 border-b border-slate-200 pb-4">
      <div className="min-w-0 break-words"><h2 id="asset-title" className="text-xl font-bold">{action}</h2>
        {asset.id && <p className="mt-1 text-slate-600">{asset.code} · {asset.name}</p>}
      </div>
      <button aria-label="Cerrar" disabled={busy} onClick={() => close()}><X size={20}/></button>
    </header>
    {action === 'Historial' ? <ol className="space-y-4">
      {!asset.history.length && <li>Este activo aún no se ha asignado.</li>}
      {asset.history.map((event, i) => {
        const from = asset.history[i - 1]?.holder;
        return <li key={i} className="break-words border-l-2 border-blue-300 pl-4">
          <p className="text-xs text-slate-500">{date(event.at)}</p>
          <p className="my-1 font-semibold">{event.holder ? (from ? from + ' → ' : 'Asignado a ') + event.holder : 'Devuelto por ' + from}</p>
          {event.note && <p className="mb-1 whitespace-pre-wrap">{event.note}</p>}
          <p className="text-xs text-slate-500">Registró {event.by}</p>
        </li>;
      }).reverse()}
    </ol> : <form onSubmit={submit}>
      <fieldset disabled={busy} className="space-y-4 [&_label]:grid [&_label]:gap-1.5">
        {details ? <>
          <label>Nombre o modelo<input className={field} name="name" required maxLength={150} defaultValue={asset.name} placeholder="Ej. Samsung Galaxy S25"/></label>
          <label>Categoría<select className={field} name="category" defaultValue={asset.category}>
            {categories.map(c => <option key={c}>{c}</option>)}
          </select></label>
          <label>Clave de inventario<input className={field} name="code" required maxLength={60} defaultValue={asset.code} placeholder="Ej. TAI-001"/></label>
          <label>Serie, IMEI o placas (opcional)<input className={field} name="serial" maxLength={100} defaultValue={asset.serial}/></label>
        </> : <>
          {current(asset) && <p className="break-words">Responsable actual · <strong>{current(asset)}</strong></p>}
          {assigning ? <label>{action === 'Transferir' ? 'Nuevo responsable' : 'Responsable'}
            <input className={field} name="holder" list="people" required maxLength={150} placeholder="Nombre completo"/>
            <datalist id="people">{people.map((name, i) => <option key={i} value={name}/>)}</datalist>
          </label> : <p>Al confirmar la devolución, el activo quedará disponible.</p>}
          <label>Notas (opcional)<textarea name="note" className={field} maxLength={500} placeholder="Estado del equipo, accesorios o lugar de entrega"/></label>
        </>}
      </fieldset>
      {error && <p role="alert" className="mt-4 text-red-700">{error}</p>}
      <footer className="mt-6 flex justify-end gap-5">
        <button type="button" disabled={busy} onClick={() => close()}>Cancelar</button>
        <button className={primary} disabled={busy}>{busy ? 'Guardando…' : details ? 'Guardar' : action === 'Devolver' ? 'Confirmar devolución' : action}</button>
      </footer>
    </form>}
  </dialog>;
}

export default function Activos() {
  const [data, setData] = useState<Inventory>();
  const [error, setError] = useState('');
  const [query, setQuery] = useState('');
  const [status, setStatus] = useState('Todos');
  const [selection, setSelection] = useState<Selection>();
  useEffect(() => { fetchFromApi<Inventory>('/activos').then(setData).catch(e => setError(message(e))); }, []);
  const items = data?.items ?? [];
  const assigned = items.filter(current).length;
  const counts = { Todos: items.length, Asignados: assigned, Disponibles: items.length - assigned };
  const visible = items.filter(a => (status === 'Todos' || Boolean(current(a)) === (status === 'Asignados'))
    && normalize([a.name, a.category, a.code, a.serial, current(a)].join(' ')).includes(normalize(query)));

  function close(saved?: Asset) {
    setSelection(undefined);
    if (!saved || !data) return;
    setData({ ...data, items: [saved, ...items.filter(a => a.id !== saved.id)] });
    setQuery('');
    setStatus('Todos');
  }

  return <main className="h-full overflow-y-auto p-4 text-sm text-white sm:p-8">
    <div className="mx-auto max-w-6xl space-y-6">
      <header className="flex flex-wrap items-center justify-between gap-4">
        <div><h1 className="text-3xl font-bold">Activos</h1>
          <p className="mt-1 text-blue-100">Inventario de Taiico y responsables actuales</p>
        </div>
        {data?.edit && <button className={primary} onClick={() => setSelection({ asset: empty, action: 'Nuevo activo' })}><Plus size={18}/>Nuevo activo</button>}
      </header>
      {error ? <p role="alert">{error} <button className="underline" onClick={() => location.reload()}>Actualizar</button></p> : !data ? <p>Cargando inventario…</p> :
        <section className="overflow-hidden rounded-2xl bg-white text-slate-900 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-200 p-4">
            <div id="asset-status" className="flex flex-wrap gap-1">
              {Object.entries(counts).map(([key, count]) => <button key={key} aria-pressed={status === key} onClick={() => setStatus(key)}
                className={'rounded-lg px-3 py-2 font-medium ' + (status === key ? 'bg-blue-100 text-blue-800' : 'text-slate-600 hover:bg-slate-100')}>{key} · {count}</button>)}
            </div>
            <label className="flex w-full items-center gap-2 rounded-lg border border-slate-300 px-3 py-2 text-slate-500 focus-within:border-blue-600 md:w-96">
              <Search size={18}/><input type="search" className="w-full text-slate-900 outline-none" aria-label="Buscar activos" placeholder="Buscar activo, clave, serie o responsable" value={query} onChange={e => setQuery(e.target.value)}/>
            </label>
          </div>
          {!visible.length && <div className="px-5 py-16 text-center">
            <Package className="mx-auto mb-3 text-blue-600" size={36}/>
            <h2 className="text-lg font-semibold">{items.length ? 'Sin coincidencias' : 'Aún no hay activos registrados'}</h2>
            <p className="mt-1 text-slate-500">{items.length ? 'Prueba con otro nombre o filtro.' : data.edit && 'Usa Nuevo activo para registrar un teléfono, computadora o vehículo.'}</p>
          </div>}
          <div className="divide-y divide-slate-200">{visible.map(asset => {
            const holder = current(asset);
            const Icon = asset.category === 'Teléfono' ? Smartphone : asset.category === 'Computadora' ? Laptop : asset.category === 'Vehículo' ? Car : Package;
            return <article key={asset.id} className="grid items-center gap-4 p-5 lg:grid-cols-[1fr_0.8fr_auto]">
              <div className="flex min-w-0 items-center gap-3">
                <span className="rounded-xl bg-slate-100 p-3 text-slate-600"><Icon size={22}/></span>
                <div className="min-w-0 break-words"><h2 className="text-base font-semibold">{asset.name}</h2>
                  <p className="text-slate-600">{asset.code} · {asset.category}</p>
                  {asset.serial && <p className="text-xs text-slate-500">{asset.serial}</p>}
                </div>
              </div>
              <div className="min-w-0 break-words">{holder ? <>
                <p className="font-semibold">{holder}</p>
                <p className="text-xs text-slate-500">Desde {date(asset.history[asset.history.length - 1].at)}</p>
              </> : <span className="rounded-full bg-emerald-50 px-3 py-1 font-medium text-emerald-800">Disponible</span>}</div>
              <div className="flex flex-wrap items-center gap-4 font-medium text-blue-700">
                <button className="flex items-center gap-1" onClick={() => setSelection({ asset, action: 'Historial' })}><History size={16}/>Historial</button>
                {data.edit && <>
                  <button title="Editar activo" aria-label={'Editar ' + asset.code} onClick={() => setSelection({ asset, action: 'Editar activo' })}><Pencil size={16}/></button>
                  {holder && <button onClick={() => setSelection({ asset, action: 'Devolver' })}>Devolver</button>}
                  <button className={primary} onClick={() => setSelection({ asset, action: holder ? 'Transferir' : 'Asignar' })}>{holder ? 'Transferir' : 'Asignar'}</button>
                </>}
              </div>
            </article>;
          })}</div>
        </section>}
    </div>
    {selection && <AssetDialog selection={selection} hr={!!data?.hr} close={close}/>}
  </main>;
}
