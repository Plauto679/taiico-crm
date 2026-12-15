'use client';

import Link from 'next/link';
import { useEffect, useState } from 'react';
import { RefreshCw } from 'lucide-react';
import { fetchFromApi } from '@/lib/api';

type Account = {
  account: string; status: string; issue: string; last_success: string | null; total: number;
};

export function GmailWidget() {
  const [rows, setRows] = useState<Account[]>();
  const [failed, setFailed] = useState(false);
  const [revision, refresh] = useState(0);
  const [filter, setFilter] = useState('');
  const [query, search] = useState('');
  useEffect(() => {
    const ctrl = new AbortController();
    fetchFromApi<{accounts:Account[];state:string}>('/dashboards/widgets/gmail', { signal: ctrl.signal })
      .then(data => { if (!ctrl.signal.aborted) { if(data.state==='ready') setRows(data.accounts); else setFailed(true); } })
      .catch(() => { if (!ctrl.signal.aborted) setFailed(true); });
    return () => ctrl.abort();
  }, [revision]);
  const visible = rows?.filter(r => (!filter || r.status === filter) && r.account.includes(query.trim().toLowerCase()));
  return <section aria-label="Supervisión de Gmail" className="min-w-0 rounded-2xl border border-slate-200 bg-white text-slate-900 shadow-sm">
    <header className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 p-5">
      <div><h2 className="font-bold">Supervisión de Gmail</h2>
        <p className="mt-1 text-xs text-slate-500">Contacto con Clientes · Hora de CDMX</p></div>
      <button className="rounded-lg bg-blue-50 p-2 text-blue-700" aria-label="Actualizar supervisión de Gmail" disabled={!rows&&!failed}
        onClick={() => { setRows(undefined); setFailed(false); refresh(v => v+1); }}>
        <RefreshCw size={18}/></button>
    </header>
    <div className="p-5">
    {failed ? <p role="alert">No se pudo consultar el panel. Comprueba tus permisos o vuelve a intentarlo.</p> : !rows ? <p role="status">Consultando cuentas…</p> : <>
      <dl className="grid grid-cols-2 gap-3">
        {Object.entries({'Administrativos':rows.length, 'Cuentas activas':rows.filter(r => r.status==='Activa').length,
          'Con incidencias':rows.filter(r => r.issue).length, 'Correos incorporados':rows.reduce((a,r)=>a+r.total,0)}).map(([label,count])=>
          <div key={label} className="rounded-xl bg-slate-50 px-3 py-2"><dt className="text-xs text-slate-600">{label}</dt>
          <dd className="mt-1 text-2xl font-bold text-[#093b5b]">{count.toLocaleString('es-MX')}</dd></div>)}
      </dl>
      <div className="my-5 flex flex-wrap items-center gap-3 text-sm">
        <input className="min-w-0 flex-1 basis-32 rounded-lg border bg-white p-2" aria-label="Buscar cuenta" placeholder="Buscar cuenta" value={query} onChange={e=>search(e.target.value)}/>
        <select className="rounded-lg border bg-white p-2" aria-label="Estado" value={filter} onChange={e=>setFilter(e.target.value)}>
          <option value="">Todos los estados</option>{Array.from(new Set(rows.map(r=>r.status))).map(s=><option key={s}>{s}</option>)}
        </select>
      </div>
      <ul className="max-h-72 divide-y divide-slate-100 overflow-y-auto pr-1 text-sm">
        {visible?.map(r=><li key={r.account} className="py-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <strong className="min-w-0 font-semibold text-slate-700 [overflow-wrap:anywhere]">{r.account}</strong>
            <span className={'rounded-full px-2 py-1 text-xs font-semibold '+(r.issue?'bg-amber-100 text-amber-900':r.status==='Activa'?'bg-emerald-100 text-emerald-900':'bg-slate-100 text-slate-700')}>{r.status}</span>
          </div>
          <p className="mt-1 text-xs text-slate-500">{r.last_success?'Última sincronización '+new Date(r.last_success).toLocaleString('es-MX',{timeZone:'America/Mexico_City',dateStyle:'medium',timeStyle:'short'}):'Sin sincronización'} · {r.total.toLocaleString('es-MX')} correos</p>
          {r.issue&&<p className="mt-1 text-xs text-amber-800">{r.issue}</p>}
        </li>)}
      </ul>
      {!visible?.length&&<p className="p-3">Sin cuentas para esta búsqueda.</p>}
    </>}
    </div>
    <footer className="border-t border-slate-100 px-5 py-3 text-sm"><Link href="/accesos" className="font-semibold text-blue-700">Gestionar permisos →</Link></footer>
  </section>;
}
