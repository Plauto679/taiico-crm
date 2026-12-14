'use client';

import { StatementList } from '@/components/finanzas/StatementList';
import type { FinanceSource } from '@/modules/finanzas/service';
import Link from 'next/link';
import { useEffect, useState } from 'react';
import { ArrowDown, ArrowUp, ArrowUpRight, Check, LayoutDashboard, RefreshCw, Settings2, X } from 'lucide-react';
import { fetchFromApi } from '@/lib/api';

export type Widget = {id:string;title:string;module:string;href:string;description:string};
export type DashboardConfig = {catalog:Widget[];selected:string[];customized:boolean;can_view_cobranza:boolean};
type Summary = {statements?:FinanceSource[];state:'ready'|'error';message?:string;updated_at:string;note?:string;href?:string;metrics?:{label:string;value:number}[];semaphores?:{label:string;counts:Record<string,number>}[];items?:{label:string;status:string;detail:string}[];progress?:{value:number;total:number}};
const button='inline-flex min-h-10 items-center justify-center gap-2 rounded-xl border border-slate-200 bg-white px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50';
const statusNames:Record<string,string>={enabled:'Habilitada',paused:'Pausada',started:'Iniciada',running:'En proceso',processing:'Procesando',completed:'Completada',completed_with_errors:'Con incidencias',failed:'Fallida',aborted:'Interrumpida',interrupted:'Interrumpida',unverified:'Sin confirmar',preview:'Vista previa',borrador:'Borrador',preparada:'Preparada',completada:'Completada',enviando:'Enviando',envio_parcial:'Envío parcial'};
const colors=[{key:'rojo',label:'Rojo',classes:'bg-rose-50 text-rose-800 border-rose-100',dot:'bg-rose-500'},{key:'amarillo',label:'Amarillo',classes:'bg-amber-50 text-amber-800 border-amber-100',dot:'bg-amber-400'},{key:'verde',label:'Verde',classes:'bg-emerald-50 text-emerald-800 border-emerald-100',dot:'bg-emerald-500'}];
function Badge({value}:{value:string}){
 const color=['failed','aborted','interrupted','completed_with_errors','envio_parcial'].includes(value)?'bg-amber-50 text-amber-800':['completed','completada','enabled'].includes(value)?'bg-emerald-50 text-emerald-800':'bg-slate-100 text-slate-600';
 return <span className={`shrink-0 rounded-full px-2 py-1 text-xs font-semibold ${color}`}>{statusNames[value]||value.replaceAll('_',' ')}</span>;
}
function Card({widget,revision}:{widget:Widget;revision:number}){
 const [retry,setRetry]=useState(0);
 const requestKey = `${widget.id}:${revision}:${retry}`;
 const [result,setResult] = useState<{key:string; data:Summary|null} | null>(null);
 const loading = result?.key !== requestKey;
 const data = loading ? null : result.data;
 const failed = !loading && (!data || data.state === 'error');
 useEffect(()=>{
  const controller = new AbortController();
  function finish(data: Summary | null) {
   if (!controller.signal.aborted) setResult({key:requestKey, data});
  }
  fetchFromApi<Summary>('/dashboards/widgets/'+widget.id,{signal:controller.signal})
   .then(finish, () => finish(null));
  return () => controller.abort();
 },[widget.id,requestKey]);
 return <section aria-label={widget.title} className="flex min-w-0 flex-col rounded-2xl border border-slate-200 bg-white shadow-sm">
  <header className="flex items-start justify-between gap-3 border-b border-slate-100 p-5"><div><h2 className="font-bold text-slate-900">{widget.title}</h2><p className="mt-1 text-xs leading-5 text-slate-500">{widget.description}</p></div><Link href={data?.href||widget.href} prefetch={false} aria-label={'Abrir '+widget.title} className="rounded-lg bg-blue-50 p-2 text-blue-700 hover:bg-blue-100"><ArrowUpRight size={19}/></Link></header>
  <div className="flex-1 space-y-5 p-5" aria-busy={loading}>
   {loading&&<p role="status" className="flex items-center gap-2 text-sm text-slate-500"><RefreshCw className="animate-spin" size={15}/>Actualizando indicador…</p>}
   {failed?<div role="alert" className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900"><p>Fuente no disponible. No se muestran cifras hasta poder verificarlas.</p><button className={button+' mt-3'} onClick={()=>setRetry(r=>r+1)} disabled={loading}>Reintentar</button></div>:data&&<>
    {data.statements && <StatementList sources={data.statements} />}
    {!!data.metrics?.length&&<dl className="grid grid-cols-2 gap-4">{data.metrics.map(m=><div key={m.label}><dt className="text-xs text-slate-500">{m.label}</dt><dd className="mt-1 text-3xl font-bold tracking-tight text-[#093b5b]">{m.value.toLocaleString('es-MX')}</dd></div>)}</dl>}
    {data.progress&&<div><p className="mb-2 text-xs text-slate-500">{data.progress.value} de {data.progress.total} gestiones procesadas</p><progress aria-label="Avance de la corrida" className="h-2 w-full accent-cyan-600" value={Math.min(data.progress.value,data.progress.total)} max={Math.max(1,data.progress.total)}/></div>}
    {data.semaphores?.map(s=><div key={s.label}><h3 className="mb-2 text-xs font-semibold leading-5 text-slate-600">{s.label}</h3><div className="grid grid-cols-3 gap-2">{colors.map(c=><div key={c.key} className={`rounded-xl border px-2 py-3 text-center ${c.classes}`}><div className="flex items-center justify-center gap-1.5 text-xs"><span aria-hidden className={`h-2 w-2 rounded-full ${c.dot}`}/>{c.label}</div><strong className="mt-1 block text-2xl">{(s.counts[c.key]||0).toLocaleString('es-MX')}</strong></div>)}</div></div>)}
    {!!data.items?.length&&<ul className="max-h-72 divide-y divide-slate-100 overflow-y-auto pr-1">{data.items.map((item,i)=><li key={i} className="py-3 first:pt-0"><div className="flex flex-wrap items-start justify-between gap-2"><span className="min-w-0 flex-1 text-sm font-semibold text-slate-700">{item.label}</span><Badge value={item.status}/></div><p className="mt-1 break-words text-xs leading-5 text-slate-500">{item.detail}</p></li>)}</ul>}
    {data.note&&<p className="rounded-lg bg-slate-50 p-3 text-xs leading-5 text-slate-500">{data.note}</p>}
   </>}
  </div>
  <footer className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 px-5 py-3"><span className="text-xs text-slate-400">{data?.updated_at&&!failed?'Consultado '+new Date(data.updated_at).toLocaleTimeString('es-MX',{hour:'2-digit',minute:'2-digit'}):'Sin consulta disponible'}</span><Link href={data?.href||widget.href} prefetch={false} className="inline-flex items-center gap-1 text-sm font-semibold text-blue-700">Ver detalle<ArrowUpRight size={15}/></Link></footer>
 </section>;
}

export function ControlDashboard({initial}:{initial:DashboardConfig}){
 const [config,setConfig]=useState(initial),[editing,setEditing]=useState(false),[draft,setDraft]=useState(initial.selected),[saving,setSaving]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState(''),[revision,setRevision]=useState(0);
 function move(id:string,delta:number){setDraft(items=>{const next=[...items],index=next.indexOf(id),target=index+delta;if(target<0||target>=next.length)return items;[next[index],next[target]]=[next[target],next[index]];return next})}
 async function save(){setSaving(true);setError('');try{setConfig(await fetchFromApi<DashboardConfig>('/dashboards/layout',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({widgets:draft})}));setEditing(false);setNotice('Tu tablero quedó guardado para tu usuario.')}catch{setError('No se pudo guardar. Tu tablero anterior sigue disponible; vuelve a intentarlo.')}finally{setSaving(false)}}
 const active=config.selected.map(id=>config.catalog.find(w=>w.id===id)).filter((w):w is Widget=>!!w);
 return <div className="h-full overflow-y-auto bg-[#f4f7fb] p-4 text-slate-900 sm:p-7">
  <header className="mb-6 flex flex-wrap items-start justify-between gap-4"><div><div className="mb-2 flex items-center gap-2 text-xs font-bold uppercase tracking-widest text-cyan-700"><LayoutDashboard size={16}/>Mi centro de control</div><h1 className="text-3xl font-bold tracking-tight text-[#093b5b]">Dashboards</h1><p className="mt-2 max-w-xl text-sm text-slate-500">Lo que necesitas atender, en un solo lugar. Abre cada módulo para investigar y actuar.</p></div><div className="flex flex-wrap gap-2"><button className={button} onClick={()=>setRevision(r=>r+1)}><RefreshCw size={16}/>Actualizar</button><button className={button+' !border-blue-600 !bg-blue-600 !text-white'} onClick={()=>{setDraft(config.selected);setEditing(!editing);setError('');setNotice('')}}><Settings2 size={16}/>Personalizar</button></div></header>
  {notice&&<p role="status" className="mb-4 flex items-center gap-2 rounded-xl bg-emerald-50 p-3 text-sm text-emerald-800"><Check size={16}/>{notice}</p>}
  {editing&&<section aria-label="Personalizar tablero" className="mb-6 rounded-2xl border border-blue-200 bg-white p-5 shadow-sm"><div className="flex items-start justify-between"><div><h2 className="font-bold">Elige y ordena tus indicadores</h2><p className="mt-1 text-sm text-slate-500">Los cambios solo afectan a tu tablero. Se muestran las fuentes autorizadas para tu cuenta.</p></div><button aria-label="Cerrar personalización" className="p-2" onClick={()=>setEditing(false)} disabled={saving}><X size={18}/></button></div><div className="mt-4 grid gap-2 sm:grid-cols-2">{[...draft,...config.catalog.map(w=>w.id).filter(id=>!draft.includes(id))].map(id=>{const w=config.catalog.find(x=>x.id===id);if(!w)return null;const checked=draft.includes(id),index=draft.indexOf(id);return <div key={id} className={'flex items-center gap-3 rounded-xl border p-3 '+(checked?'border-blue-200 bg-blue-50/50':'border-slate-200')}><label className="flex min-w-0 flex-1 cursor-pointer items-center gap-3 text-sm font-semibold"><input className="h-4 w-4 accent-blue-600" type="checkbox" checked={checked} disabled={saving} onChange={e=>setDraft(items=>e.target.checked?[...items,id]:items.filter(k=>k!==id))}/>{w.title}</label>{checked&&<div className="flex gap-1"><button className="rounded border bg-white p-2 disabled:opacity-30" aria-label={'Subir '+w.title} disabled={saving||index===0} onClick={()=>move(id,-1)}><ArrowUp size={14}/></button><button className="rounded border bg-white p-2 disabled:opacity-30" aria-label={'Bajar '+w.title} disabled={saving||index===draft.length-1} onClick={()=>move(id,1)}><ArrowDown size={14}/></button></div>}</div>})}</div>{error&&<p role="alert" className="mt-3 text-sm text-red-700">{error}</p>}<div className="mt-4 flex flex-wrap gap-2"><button className={button+' !bg-blue-600 !text-white'} disabled={saving} onClick={save}>{saving?'Guardando…':'Guardar mi tablero'}</button><button className={button} disabled={saving} onClick={()=>setDraft(config.catalog.map(w=>w.id))}>Seleccionar todos</button><button className={button} disabled={saving} onClick={()=>setEditing(false)}>Cancelar</button></div></section>}
  <div className="mb-4 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500"><span>{active.length} indicadores · consulta bajo demanda · hora de consulta local</span>{config.can_view_cobranza&&<Link prefetch={false} className="font-semibold text-blue-700" href="/dashboards/cobranza">Abrir análisis de cobranza →</Link>}</div>
  {active.length?<div className="grid items-start gap-5 lg:grid-cols-2 2xl:grid-cols-3">{active.map(w=><Card key={w.id} widget={w} revision={revision}/>)}</div>:<div className="rounded-2xl border border-dashed border-slate-300 bg-white p-10 text-center"><h2 className="font-bold">Tu tablero está listo para personalizar</h2><p className="mt-2 text-sm text-slate-500">{config.catalog.length?'Selecciona Personalizar para agregar los indicadores que te interesan.':'No tienes acceso a las fuentes de estos indicadores. Solicita acceso al módulo que necesites.'}</p></div>}
 </div>;
}
