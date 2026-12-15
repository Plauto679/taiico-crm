'use client';

import { FormEvent, useEffect, useRef, useState } from 'react';
import { Bot, Check, ExternalLink, Eye, EyeOff, KeyRound, LockKeyhole, Plus, Search, Trash2, X } from 'lucide-react';
import { fetchFromApi } from '@/lib/api';

type Account = {
  id: string; name: string; url: string; username: string; code: string; version: number;
  agents: string[]; options: string[]; updated: string | null; fixed: boolean;
};
type Directory = { items: Account[]; edit: boolean };
const blank: Account = { id: 'new', name: '', url: '', username: '', code: '', version: 0, agents: [], options: [], updated: null, fixed: false };
const field = 'mt-1.5 w-full rounded-lg border border-slate-300 bg-white px-3 py-2.5 font-normal text-slate-900 outline-blue-600 read-only:bg-slate-50';
const primary = 'inline-flex items-center justify-center gap-2 rounded-lg bg-blue-700 px-4 py-2.5 font-semibold text-white hover:bg-blue-800 disabled:opacity-50';
const load = () => fetchFromApi<Directory>('/portales');
const message = (e: unknown) => e instanceof Error ? e.message : 'No se pudo completar la operación.';

function AccountDialog({ item, edit, close }: { item: Account; edit: boolean; close: (refresh?: boolean) => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [agents, setAgents] = useState(item.agents);
  const [shown, setShown] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const path = '/portales/' + item.id;
  useEffect(() => { dialog.current?.showModal(); }, []);
  useEffect(() => {
    if (!shown) return;
    const hide = () => setShown('');
    const timer = window.setTimeout(hide, 20000);
    window.addEventListener('blur', hide);
    return () => { clearTimeout(timer); window.removeEventListener('blur', hide); };
  }, [shown]);

  async function action(request: () => Promise<void>) {
    setError(''); setBusy(true);
    try { await request(); } catch (e) { setError(message(e)); }
    finally { setBusy(false); }
  }

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(event.currentTarget));
    void action(async () => {
      await fetchFromApi(path, { method: 'PUT', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...data, agents, version: item.version }) });
      close(true);
    });
  }

  return <dialog ref={dialog} onCancel={e => { e.preventDefault(); if (!busy) close(); }}
    aria-labelledby="account-title" className="m-auto max-h-[90dvh] w-[min(94vw,30rem)] overflow-y-auto rounded-2xl bg-white text-sm text-slate-800 shadow-xl backdrop:bg-slate-950/60">
    <form onSubmit={save} autoComplete="off" className="space-y-4 p-6">
      <header className="flex items-center gap-3 border-b border-slate-200 pb-4">
        <KeyRound className="text-blue-700" />
        <h2 id="account-title" className="flex-1 break-words text-lg font-semibold">{item.name || 'Agregar cuenta'}</h2>
        <button type="button" aria-label="Cerrar" disabled={busy} onClick={() => close()}><X size={20}/></button>
      </header>
      <fieldset disabled={busy} className="space-y-4 font-medium">
        <label className={item.fixed ? 'hidden' : 'block'}>Portal o alias de la cuenta
          <input className={field} name="name" required maxLength={100} readOnly={!edit || item.fixed} defaultValue={item.name} placeholder="Ej. AXA · Oficina central"/>
        </label>
        <label className="block">Página web
          <input className={field} name="url" type="url" autoCapitalize="none" spellCheck={false} maxLength={2083} readOnly={!edit} defaultValue={item.url} placeholder="https://portal.ejemplo.com"/>
          {edit && <span className="mt-1 block text-xs font-normal text-slate-500">Usa el enlace HTTPS de inicio de sesión sin datos de acceso.{item.options.length > 0 && ' Los agentes conservan su dirección de acceso.'}</span>}
        </label>
        <label className="block">Usuario o correo
          <input className={field} name="username" required maxLength={320} readOnly={!edit} defaultValue={item.username}/>
        </label>
        {item.version > 0 && <div>
          <div className="flex items-center justify-between gap-2">Contraseña guardada
            <button type="button" className="flex items-center gap-1 text-blue-700" onClick={() => shown ? setShown('') : action(async () => {
              const result = await fetchFromApi<{password:string}>(path + '/reveal', {method:'POST'});
              setShown(result.password);
            })}>{shown ? <EyeOff size={16}/> : <Eye size={16}/>}{shown ? 'Ocultar' : 'Mostrar 20 s'}</button>
          </div>
          <div className="mt-2 select-all rounded-lg bg-slate-100 p-3 font-mono whitespace-pre-wrap break-all">{shown || '••••••••••'}</div>
        </div>}
        {edit && <label className="block">{item.version ? 'Nueva contraseña' : 'Contraseña'}
          <input className={field} name="password" type="password" autoComplete="new-password" maxLength={4096} required={!item.version} placeholder={item.version ? 'Deja en blanco para conservar la actual' : ''}/>
        </label>}
        <label className="block">Clave de agente <span className="font-normal text-slate-500">(opcional)</span>
          <input className={field} name="code" maxLength={128} readOnly={!edit} defaultValue={item.code}/>
        </label>
        {item.options.length > 0 ? <div>
          <p className="mb-2">Agentes con acceso</p>
          <div className="flex flex-wrap gap-2">{item.options.map(agent => <label key={agent} className="flex items-center gap-2 rounded-lg border border-slate-200 px-3 py-2">
            <input type="checkbox" disabled={!edit} checked={agents.includes(agent)} onChange={e => setAgents(e.target.checked ? [...agents,agent] : agents.filter(a => a !== agent))}/>{agent}
          </label>)}</div>
        </div> : <p className="text-xs font-normal text-slate-600">Uso manual. Esta cuenta aún no tiene una integración automática.</p>}
      </fieldset>
      {error && <p role="alert" className="text-red-700">{error}</p>}
      <footer className="flex items-center justify-end gap-4 border-t border-slate-200 pt-4">
        {edit && item.version > 0 && <button type="button" className="mr-auto flex items-center gap-1 text-red-700" disabled={busy} onClick={() => {
          if (window.confirm('¿Eliminar esta cuenta y retirar el acceso de sus agentes?')) void action(async () => {
            await fetchFromApi(path + '/' + item.version, {method:'DELETE'}); close(true);
          });
        }}><Trash2 size={16}/>Eliminar</button>}
        <button type="button" disabled={busy} onClick={() => close()}>{edit ? 'Cancelar' : 'Cerrar'}</button>
        {edit && <button className={primary} disabled={busy}>Guardar</button>}
      </footer>
    </form>
  </dialog>;
}

export default function Portales() {
  const [data,setData] = useState<Directory>();
  const [error,setError] = useState('');
  const [query,setQuery] = useState('');
  const [selected,setSelected] = useState<Account>();
  useEffect(() => { load().then(setData).catch(e => setError(message(e))); }, []);
  const items = data?.items.filter(i => [i.name,i.url,i.username,...i.agents].join(' ').toLowerCase().includes(query.trim().toLowerCase()));
  return <main className="h-full overflow-y-auto p-4 text-sm text-white sm:p-8">
    <div className="mx-auto max-w-5xl space-y-6">
      <header className="flex flex-wrap items-center justify-between gap-4">
        <div><h1 className="text-3xl font-bold">Portales</h1>
          <p className="mt-2 flex items-center gap-2 text-blue-100"><LockKeyhole size={16}/>Cuentas cifradas para el equipo administrativo y sus agentes</p>
        </div>
        {data?.edit && <button className={primary} onClick={() => setSelected(blank)}><Plus size={18}/>Agregar cuenta</button>}
      </header>
      <label className="flex items-center gap-3 rounded-xl bg-white px-4 py-3 text-slate-500">
        <Search size={19}/><input type="search" aria-label="Buscar cuentas" placeholder="Buscar portal, página web, usuario o agente" value={query} onChange={e => setQuery(e.target.value)} className="w-full text-slate-900 outline-none"/>
      </label>
      {error ? <p role="alert">{error} <button className="underline" onClick={() => location.reload()}>Actualizar</button></p> : !items ? <p>Cargando cuentas…</p> : !items.length ? <p>Sin coincidencias.</p> :
        <div className="grid gap-4 md:grid-cols-2">{items.map(i => <article key={i.id} className="flex min-w-0 flex-col rounded-2xl bg-white p-5 text-slate-900 shadow-sm">
          <header className="flex items-center gap-3">
            <span className="rounded-xl bg-blue-50 p-2.5 text-blue-700"><KeyRound size={21}/></span>
            <h2 className="min-w-0 flex-1 break-words text-base font-semibold">{i.name}</h2>
            <span className={'flex items-center gap-1 rounded-full px-2 py-1 text-xs font-medium '+(i.version ? 'bg-teal-50 text-teal-800' : 'bg-amber-50 text-amber-800')}>{!!i.version && <Check size={13}/>}{i.version ? 'Guardada' : 'Sin cuenta'}</span>
          </header>
          {i.url?.startsWith('https://') ? (
            <a href={i.url} target="_blank" rel="noopener noreferrer" title={i.url} className="mt-3 flex w-fit max-w-full items-center gap-1.5 rounded text-sm font-medium text-blue-700 hover:underline">
              <span className="truncate">{new URL(i.url).host}</span><ExternalLink size={15} className="shrink-0"/>
              <span className="sr-only">Abrir {i.name} en otra pestaña</span>
            </a>
          ) : <p className="mt-3 text-sm text-slate-500">Sin página web</p>}
          <p className="mt-2 mb-4 break-all text-slate-600">{i.username || 'Falta configurar el acceso'}</p>
          <div className="mb-4 flex flex-wrap items-center gap-2 text-xs text-slate-600"><Bot size={17}/> {i.agents.length ? i.agents.map(a => <span key={a} className="rounded-md bg-blue-50 px-2 py-1 font-medium text-blue-800">{a}</span>) : i.options.length ? 'Sin agentes habilitados' : i.id === 'metlife-quote' ? 'Integración pendiente' : 'Uso manual'}</div>
          <footer className="mt-auto flex items-center justify-between gap-3 border-t border-slate-100 pt-3 text-xs text-slate-500">
            <span>{i.updated && 'Actualizada el '+new Date(i.updated).toLocaleDateString('es-MX',{day:'numeric',month:'short',year:'numeric'})}</span>
            {(data?.edit || !!i.version) && <button className="text-sm font-semibold text-blue-700 hover:underline" onClick={() => setSelected(i)}>{!i.version ? 'Configurar' : data?.edit ? 'Administrar' : 'Consultar'}</button>}
          </footer>
        </article>)}</div>}
      {selected && data && <AccountDialog item={selected} edit={data.edit} close={refresh => {
        setSelected(undefined);
        if (refresh) { setQuery(''); load().then(setData).catch(e => setError(message(e))); }
      }}/>}
    </div>
  </main>;
}
