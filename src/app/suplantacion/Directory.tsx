'use client';

import { useState, type FormEvent } from 'react';
import { Eye, Search, ShieldCheck, UserRoundSearch, X } from 'lucide-react';
import { switchView } from '@/lib/switch-view';

export type Account = { username: string; role: string; promotorias: string[] };

export function Directory({ users }: { users: Account[] }) {
  const [query, setQuery] = useState('');
  const [selected, setSelected] = useState<Account>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const matches = users.filter(u => [u.username, u.role, ...u.promotorias].join(' ').toLowerCase().includes(query.trim().toLowerCase()));

  async function enter(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selected || busy) return;
    const form = event.currentTarget;
    setBusy(true);
    setError('');
    try {
      await switchView({ username: selected.username, password: String(new FormData(form).get('password')) });
    } catch (e) {
      form.reset();
      setError(e instanceof Error ? e.message.replace('API Error: ', '') : 'No se pudo abrir la vista.');
      setBusy(false);
    }
  }

  return <div className="h-full overflow-auto p-4 pt-20 md:p-8">
    <div className="mx-auto max-w-4xl">
      <h1 className="flex items-center gap-3 text-3xl font-bold text-white"><UserRoundSearch size={32}/>Suplantación</h1>
      <p className="mt-2 text-blue-100">Consulta el CRM con los permisos de otra cuenta.</p>
      <section className="mt-6 overflow-hidden rounded-2xl bg-white text-slate-900 shadow-lg">
        <div className="flex gap-3 border-b border-blue-100 bg-blue-50 p-5 text-sm text-blue-950">
          <ShieldCheck className="shrink-0"/>
          <p><strong>Solo lectura · 15 minutos.</strong> La vista cambia en todas las pestañas de este navegador. Puedes volver a tu cuenta en cualquier momento. Cada consulta queda registrada en Logs.</p>
        </div>
        <div className="flex items-center gap-3 p-4">
          <label className="flex min-w-0 flex-1 items-center gap-2 rounded-lg border border-slate-300 px-3 focus-within:ring-2 focus-within:ring-blue-500">
            <Search size={18} className="shrink-0 text-slate-500"/>
            <input type="search" className="w-full py-3 text-sm outline-none" placeholder="Buscar por correo, rol o promotoría" aria-label="Buscar cuenta" value={query} onChange={e => setQuery(e.target.value)}/>
          </label>
          <span className="text-sm text-slate-600">{matches.length} de {users.length}</span>
        </div>
        {!matches.length && <p className="p-6 text-center text-slate-600">No hay cuentas que coincidan con la búsqueda.</p>}
        <ul className="divide-y divide-slate-100">{matches.map(u => <li key={u.username} className="flex flex-wrap items-center justify-between gap-3 px-5 py-4 hover:bg-slate-50">
          <div className="min-w-0"><p className="break-all font-semibold">{u.username}</p>
            <p className="mt-1 text-sm text-slate-600">{u.role === 'admin' ? 'Administración' : u.role === 'agente' ? 'Agente' : u.role} · {u.promotorias.join(', ') || 'Sin promotoría'}</p>
          </div>
          <button className="flex items-center gap-2 rounded-lg border border-blue-200 px-4 py-2 text-sm font-semibold text-blue-700 hover:bg-blue-50" onClick={() => { setError(''); setSelected(u); }}><Eye size={17}/>Ver como</button>
        </li>)}</ul>
      </section>
    </div>
    {selected && <div className="fixed inset-0 z-[200] grid place-items-center bg-slate-950/60 p-4">
      <form onSubmit={enter} aria-label="Confirmar suplantación" role="dialog" aria-modal="true" className="w-full max-w-md rounded-2xl bg-white p-6 text-slate-900 shadow-xl" onKeyDown={e => { if (e.key === 'Escape' && !busy) setSelected(undefined); }}>
        <div className="flex justify-between"><h2 className="text-xl font-bold">Confirmar acceso</h2><button type="button" disabled={busy} aria-label="Cancelar" onClick={() => setSelected(undefined)}><X/></button></div>
        <p className="my-4 break-words text-sm">Verás el CRM como <strong>{selected.username}</strong>.</p>
        <label className="text-sm font-semibold">Tu contraseña de administrador
          <input autoFocus autoComplete="current-password" type="password" name="password" required className="mt-2 w-full rounded-lg border border-slate-300 p-3"/>
        </label>
        {error && <p role="alert" className="mt-3 text-sm text-red-700">{error}</p>}
        <button disabled={busy} className="mt-5 w-full rounded-lg bg-blue-700 p-3 font-semibold text-white disabled:opacity-60">{busy ? 'Abriendo…' : 'Abrir en solo lectura'}</button>
      </form>
    </div>}
  </div>;
}
