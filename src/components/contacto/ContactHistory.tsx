'use client';

import { FormEvent, useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { WhatsAppStatus, WhatsAppActions } from './WhatsApp';
import { GmailPilot } from './GmailPilot';
import { ContactTasks } from './ContactTasks';
import { ArrowLeft, BrainCircuit, Check, ChevronDown, ChevronRight, FileSpreadsheet, FileText, Mail, MessageCircle, NotebookPen, Paperclip, Phone, PhoneIncoming, PhoneOutgoing, Plus, Search, SlidersHorizontal, ThumbsDown, ThumbsUp, X } from 'lucide-react';
import { fetchFromApi } from '@/lib/api';

type Policy = {name: string; client_id: string; policy: string; branch: string};
type Entry = Policy & {
  waiting_reason?:string; id: string; occurred_at: string|null; recorded_at:string; username: string|null; area: string; source: string;
  direction: string; channel: string; reason: string; outcome: string; notes: string;
  provenance?: {filename:string;sheet:string;row:number;imported_at:string;imported_by:string};
  analysis?: {id:string;decision?:string;result:{summary:string;categories:string[];suggestions:{intent:string;operation:string}[]}};
  media?:boolean; mine?:boolean; kind?:string; next_step?: string; recipient?: string; sender?: string; attachments?: string[];
};
type Client = Policy & {phone:string;email:string;policies:Policy[]};
type Page = {can_follow:boolean; items: Entry[]; total:number; imports:number; client?: Client; cursor?: string; can_write: boolean};
const channels = ['Llamada','Correo electrónico','WhatsApp','Otro'];
const areas = ['Atención','Cobranza','Renovaciones','Siniestros','Cotizaciones','Emisión y Servicios'];
const field = 'w-full min-w-0 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-800 focus:outline-2 focus:outline-blue-500';
const action = 'inline-flex items-center justify-center gap-2 rounded-lg bg-blue-700 px-4 py-2.5 text-sm font-semibold text-white hover:bg-blue-800 disabled:opacity-50';
const zone = 'America/Mexico_City';
const format = new Intl.DateTimeFormat('es-MX', {dateStyle:'medium', timeStyle:'short', timeZone:zone});

function Options({items}: {items: string[]}) {
  return items.map(v => <option key={v}>{v}</option>);
}

function Register({scope, close}: {scope: string; close: (saved:boolean)=>void}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [search, setSearch] = useState('');
  const [results, setResults] = useState<{items:Policy[]; total:number;intents?:Record<string,string>}>();
  const [intent,setIntent]=useState('');
  const [general,setGeneral]=useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [request] = useState(() => crypto.randomUUID());
  const [now] = useState(() => new Date().toLocaleString('sv-SE',{timeZone:zone}).slice(0,16).replace(' ','T'));
  useEffect(() => { dialog.current?.showModal(); }, []);
  useEffect(() => {
    const controller = new AbortController();
    const timer = setTimeout(() => {
      fetchFromApi<{items:Policy[];total:number}>('/communications/policies?' + scope + '&q=' + encodeURIComponent(search),
        {signal: controller.signal}).then(setResults).catch(e => { if (!controller.signal.aborted) setError(e.message); });
    }, 200);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [search,scope]);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const values = Object.fromEntries(new FormData(e.currentTarget));
    const selected = results?.items.find(i => general ? i.client_id === values.policy : i.policy === values.policy);
    if (general) values.policy='';
    if (!selected || saving) return;
    setSaving(true); setError('');
    try {
      await fetchFromApi('/communications/manual', {method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({...values,client_id:selected.client_id,request_id:request,follow_intent:intent||null,follow_due:values.follow_due||null})});
      close(true);
    } catch (err) {
      setSaving(false);
      setError(err instanceof Error ? err.message : 'No se guardó el contacto.');
    }
  }

  return <dialog ref={dialog} aria-labelledby="manual-title" className="m-auto max-h-[92dvh] w-[94vw] max-w-xl rounded-2xl bg-white p-6 text-slate-800 shadow-xl backdrop:bg-slate-950/50"
    onCancel={e=>{e.preventDefault(); if(!saving) close(false);}}>
    <div className="mb-4 flex justify-between"><h2 id="manual-title" className="text-xl font-semibold">Registrar contacto</h2>
      <button aria-label="Cerrar" disabled={saving} onClick={()=>close(false)}><X /></button></div>
    <form onSubmit={submit} className="grid gap-3 text-sm sm:grid-cols-2">
      <label className="sm:col-span-2">Buscar cliente o póliza
        <input className={field} value={search} onChange={e=>{setResults(undefined);setSearch(e.target.value);}} placeholder="Nombre o número de póliza" /></label>
      <label className="sm:col-span-2 flex items-center gap-2">
        <input type="checkbox" checked={general} onChange={e=>{setGeneral(e.target.checked);setIntent('');}}/>
        Contacto general sin póliza (cumpleaños o información general)
      </label>
      <label className="sm:col-span-2">{general?'Cliente':'Cliente y póliza de cartera directa'}
        <select key={String(general) + search + ':' + results?.total} className={field} name="policy" required defaultValue={results?.total===1 ? (general?results.items[0].client_id:results.items[0].policy) : ''}>
          <option value="">{!results?'Buscando…':results.total ? (general?'Selecciona un cliente':'Selecciona una póliza'):'Sin coincidencias'}</option>
          {general ? Array.from(new Map(results?.items.map(p=>[p.client_id,p])).values()).map(p=>
            <option key={p.client_id} value={p.client_id}>{p.name} · {p.client_id.slice(-6)}</option>) :
          results?.items.map(p=><option key={p.policy} value={p.policy}>{p.name} · {p.branch} {p.policy}</option>)}
        </select>{(results?.total||0)>80 && <small>Primeras 80 coincidencias. Escribe para acotar.</small>}</label>
      <label>Canal<select className={field} name="channel"><Options items={channels}/></select></label>
      <label>Sentido<select className={field} name="direction"><Options items={['Entrante','Saliente']}/></select></label>
      <label>Fecha y hora • CDMX<input className={field} type="datetime-local" name="occurred_at" defaultValue={now} required /></label>
      <label>Área<select className={field} name="area"><Options items={areas}/></select></label>
      <label>Motivo<input className={field} name="reason" maxLength={160} required /></label>
      <label>Resultado<input className={field} name="outcome" maxLength={160} required /></label>
      <label className="sm:col-span-2">Notas<textarea rows={3} className={field} name="notes" maxLength={5000}/></label>
      <label className="sm:col-span-2">Próximo paso<input className={field} name="next_step" maxLength={500}/></label>
      {!general&&results?.intents&&Object.keys(results.intents).length>0&&<>
        <label>Seguimiento<select className={field} value={intent} onChange={e=>setIntent(e.target.value)}>
          <option value="">Guardar solo la nota</option>
          {Object.entries(results.intents).map(([key,value])=><option key={key} value={key}>{value}</option>)}
        </select></label>
        {intent&&<label>Fecha del pendiente<input className={field} type="date" name="follow_due"/></label>}
      </>}
      {error && <p role="alert" className="text-red-700 sm:col-span-2">{error}</p>}
      <button className={action+' sm:col-span-2'} disabled={saving || !results?.total}>{saving?'Guardando…':'Guardar contacto'}</button>
    </form>
  </dialog>;
}

const day = new Intl.DateTimeFormat('es-MX',{weekday:'long',day:'numeric',month:'long',year:'numeric',timeZone:zone});
const hour = new Intl.DateTimeFormat('es-MX',{hour:'2-digit',minute:'2-digit',timeZone:zone});
const timeOf = (row:Entry)=>new Date(row.occurred_at || row.recorded_at);
const intents: Record<string,string> = {
  enviar_poliza:'Enviar póliza', enviar_factura:'Enviar factura', cotizar:'Preparar cotización',
  verificar_pago:'Verificar pago', renovar:'Renovar', tramitar_siniestro:'Tramitar siniestro',
  modificar_poliza:'Modificar póliza', devolver_llamada:'Devolver llamada', responder:'Responder',
};

function presentation(row:Entry) {
  const incoming=row.direction==='Entrante';
  if(row.source==='Muse') return {icon:MessageCircle,title:row.reason,tone:'text-teal-800 bg-teal-50'};
  if(row.provenance) return {icon:FileSpreadsheet,title:'Seguimiento importado',tone:'text-amber-800 bg-amber-50'};
  if(row.direction==='Registro') return {icon:NotebookPen,title:'Nota de bitácora',tone:'text-slate-600 bg-slate-100'};
  if(row.channel==='WhatsApp') return {icon:MessageCircle,title:incoming?'WhatsApp recibido':'WhatsApp saliente',tone:'text-emerald-700 bg-emerald-50'};
  if(row.channel==='Correo electrónico') return {icon:Mail,title:incoming?'Correo recibido':'Correo saliente',tone:'text-blue-700 bg-blue-50'};
  if(row.channel==='Llamada') return {icon:incoming?PhoneIncoming:PhoneOutgoing,title:incoming?'Llamada entrante':'Llamada saliente',tone:'text-indigo-700 bg-indigo-50'};
  return {icon:NotebookPen,title:'Contacto manual',tone:'text-slate-600 bg-slate-100'};
}

function Fact({label,value}:{label:string;value?:string|null}) {
  return <div className="min-w-0"><dt className="text-xs text-slate-500">{label}</dt>
    <dd className="mt-0.5 text-sm font-medium text-slate-800 [overflow-wrap:anywhere]">{value||'Sin registro'}</dd></div>;
}

function Analysis({analysis,onReview}:{analysis:NonNullable<Entry['analysis']>;onReview:(id:string,decision:string)=>void}) {
  const [edit,setEdit]=useState(false);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  async function review(correction='') {
    if(busy)return;
    setBusy(true);
    const decision=correction?'incorrecto':'correcto';
    try {
      await fetchFromApi('/ai/runs/'+analysis.id+'/review',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({decision,correction})});
      onReview(analysis.id,decision);
    } catch(e) { setError(e instanceof Error?e.message:'No se pudo guardar la revisión.'); }
    finally { setBusy(false); }
  }
  return <div className="mt-4 rounded-xl bg-indigo-50 p-4 text-sm text-indigo-950">
    <div className="mb-2 flex items-center gap-2 font-semibold"><BrainCircuit size={17}/> Análisis de IA · Solo sugerencias</div>
    <p>{analysis.result.summary}</p><p className="my-1 text-xs">{analysis.result.categories.join(' · ')}</p>
    {analysis.result.suggestions.map(a=><p key={a.intent}>{a.operation.replaceAll('_',' ')} · {intents[a.intent]||a.intent}</p>)}
    {analysis.decision?<p className="mt-2 font-medium">{analysis.decision==='correcto'?'Análisis validado':'Corrección registrada'}</p>:
      <div className="mt-3 flex flex-wrap gap-4 text-xs font-semibold">
        <button type="button" disabled={busy} className="flex items-center gap-1" onClick={()=>review()}><ThumbsUp size={15}/>Validar análisis</button>
        <button type="button" disabled={busy} className="flex items-center gap-1" onClick={()=>setEdit(!edit)}><ThumbsDown size={15}/>Corregir</button>
      </div>}
    {edit&&!analysis.decision&&<form className="mt-3 space-y-2" onSubmit={e=>{e.preventDefault();const value=String(new FormData(e.currentTarget).get('correction')).trim();if(value)review(value);}}>
      <input className={field} aria-label="Corrección" placeholder="¿Qué debe cambiar?" required name="correction" maxLength={400}/>
      <button disabled={busy} className={action}>Guardar corrección</button></form>}
    {error&&<p role="alert" className="mt-2 text-red-800">{error}</p>}
  </div>;
}

function Content({row,onReview}:{row:Entry;onReview:(id:string,decision:string)=>void}) {
  const imported=row.provenance;
  const chat=row.channel==='WhatsApp' && row.direction!=='Registro' && row.source!=='Manual';
  return <div className="border-t border-slate-100 p-4 text-sm [overflow-wrap:anywhere]">
    <dl className="grid gap-3 sm:grid-cols-2">
      <Fact label="Motivo o asunto" value={row.reason}/>
      {row.outcome!==row.reason&&<Fact label="Resultado" value={row.outcome}/>}
      {row.sender&&<Fact label="De" value={row.sender}/>}
      {row.recipient&&<Fact label="Para" value={row.recipient}/>}
    </dl>
    {row.notes&&<div className={'mt-3 whitespace-pre-wrap rounded-xl px-4 py-3 leading-6 '+(chat?(row.direction==='Entrante'?'mr-auto max-w-[85%] bg-slate-100':'ml-auto max-w-[85%] bg-emerald-50'):'bg-slate-50')}>
      {(imported||row.source==='Manual'||row.direction==='Registro')&&<p className="mb-1 text-xs font-semibold text-slate-500">{imported?'Nota del archivo':'Notas del registro'}</p>}{row.notes}
    </div>}
    {row.source==='Gmail'&&row.mine&&<a className="mt-3 inline-flex items-center gap-1 text-sm font-semibold text-blue-700" href={'/api/contact-gmail/original/'+row.id.slice(6)} download><Mail size={16}/>Descargar correo original con adjuntos (.eml)</a>}
    {row.attachments?.map((name,i)=><div key={i} className="mt-2 flex gap-2"><Paperclip size={15}/>{name}</div>)}
    {row.next_step&&<p className="mt-3"><strong>Próximo paso · </strong>{row.next_step}</p>}
    {imported?<section className="mt-4 rounded-xl border border-amber-200 bg-amber-50/50 p-4">
      <h3 className="mb-3 flex items-center gap-2 font-semibold text-amber-900"><FileSpreadsheet size={16}/>Origen del seguimiento</h3>
      <dl className="grid gap-3 sm:grid-cols-2">
        <Fact label="Archivo de Cobranza" value={imported.filename}/>
        <Fact label="Ubicación" value={[imported.sheet,imported.row?'Fila '+imported.row:''].filter(Boolean).join(' · ')}/>
        <Fact label="Importado el" value={format.format(timeOf(row))}/>
        <Fact label="Importado por" value={imported.imported_by}/>
        <Fact label="Fecha del contacto original" value="Desconocida"/>
        <Fact label="Responsable de la gestión" value="Desconocido"/>
      </dl>
      <p className="mt-3 text-xs leading-5 text-amber-900">Esta nota documenta un seguimiento. La carga del archivo no confirma que se haya contactado al cliente.</p>
    </section>:<dl className="mt-4 grid gap-3 sm:grid-cols-2">
      <Fact label="Registrado por" value={row.username||'Sin asignar'}/><Fact label="Incorporado al CRM" value={format.format(new Date(row.recorded_at || row.occurred_at!))}/>
    </dl>}
    {row.analysis&&<Analysis analysis={row.analysis} onReview={onReview}/>}
  </div>;
}

function Inspector({client,row,policy}:{client:Client;row?:Entry;policy:string}) {
  const selected=row?.policy||policy;
  return <aside className="min-w-0 self-start rounded-xl border border-slate-200 bg-white text-sm shadow-sm lg:sticky lg:top-4 lg:max-h-[calc(100dvh-6rem)] lg:overflow-auto">
    <h2 className="border-b border-slate-100 px-5 py-4 font-semibold text-slate-900">Ficha del cliente</h2>
    <div className="space-y-3 p-5">
      <div className="flex items-start gap-3"><Phone className="mt-0.5 shrink-0 text-slate-400" size={16}/><span>{client.phone||'Sin teléfono registrado'}</span></div>
      <div className="flex items-start gap-3"><Mail className="mt-0.5 shrink-0 text-slate-400" size={16}/><span className="[overflow-wrap:anywhere]">{client.email||'Sin correo registrado'}</span></div>
    </div>
    {row&&<div className="border-t border-slate-100 p-5"><h3 className="mb-3 font-semibold">Registro seleccionado</h3>
      <dl className="space-y-3"><Fact label="Área" value={row.area}/><Fact label="Origen" value={row.provenance?'Bitácora de Cobranza · Excel':row.source}/>
        <Fact label="Póliza" value={row.policy?'MetLife · '+row.branch+' '+row.policy:'Sin póliza específica'}/><Fact label="Resultado" value={row.outcome}/>
        {row.next_step&&<Fact label="Próximo paso" value={row.next_step}/>}
        {row.analysis?.result.summary&&<Fact label="Resumen de IA" value={row.analysis.result.summary}/>}
      </dl></div>}
    <div className="border-t border-slate-100 p-4"><h3 className="mb-3 px-1 font-semibold">Pólizas de cartera directa ({client.policies.length})</h3>
      {policy&&<Link className="mb-2 block px-1 text-xs font-semibold text-blue-700" href={'/contacto?client_id='+encodeURIComponent(client.client_id)}>Todas las pólizas</Link>}
      {client.policies.map(p=><Link key={p.policy} className={'flex items-center gap-2 rounded-lg p-2 text-sm hover:bg-blue-50 '+(selected===p.policy?'bg-blue-50 font-semibold text-blue-800':'text-slate-700')}
        href={'/contacto?'+new URLSearchParams({client_id:p.client_id,policy:p.policy})}><FileText size={15}/>{p.branch} {p.policy}<ChevronRight size={14} className="ml-auto"/></Link>)}
    </div>
  </aside>;
}

function ClientPicker(){
  const [text,setText]=useState('');
  const [matches,setMatches]=useState<Policy[]>();
  const [failed,setFailed]=useState(false);
  useEffect(()=>{
    if(text.trim().length<2)return;
    const abort=new AbortController();
    const timer=setTimeout(()=>fetchFromApi<{items:Policy[]}>('/communications/policies?q='+encodeURIComponent(text),{signal:abort.signal})
      .then(data=>{if(!abort.signal.aborted)setMatches(Array.from(new Map(data.items.map(i=>[i.client_id,i])).values()).slice(0,8));})
      .catch(()=>{if(!abort.signal.aborted)setFailed(true);}),240);
    return ()=>{clearTimeout(timer);abort.abort();};
  },[text]);
  return <div className="relative min-w-0 flex-1" onKeyDown={e=>{if(e.key==='Escape')setText('');}} onBlur={e=>{if(!e.currentTarget.contains(e.relatedTarget))setText('');}}>
    <input className={field} placeholder="Abrir ficha por nombre o póliza" aria-label="Abrir ficha por nombre o póliza" value={text} onChange={e=>{setText(e.target.value);setMatches(undefined);setFailed(false);}}/>
    {text.trim().length>=2&&<div className="absolute inset-x-0 top-full z-20 mt-1 max-h-60 overflow-auto rounded-lg border border-slate-200 bg-white p-2 text-sm shadow-lg">
      {failed?'No se pudo consultar Clientes.':!matches?'Buscando…':!matches.length?'Sin coincidencias en cartera directa.':matches.map(i=><Link className="block rounded-md p-2 hover:bg-blue-50" key={i.client_id}
        href={'/contacto?client_id='+encodeURIComponent(i.client_id)}>{i.name}<span className="block text-xs text-slate-500">{i.branch} {i.policy}</span></Link>)}
    </div>}
  </div>;
}

export default function ContactHistory({clientId='',policy='',event=''}:{clientId?:string;policy?:string;event?:string}) {
  const scope = new URLSearchParams({client_id:clientId,policy,event_id:event}).toString();
  const individual=!!(clientId||policy);
  const [query,setQuery]=useState('');
  const waiting=new URLSearchParams(query).has('awaiting_reply');
  const [cursor,setCursor]=useState('');
  const [page,setPage]=useState<Page>();
  const [error,setError]=useState('');
  const [busy,setBusy]=useState(true);
  const [show,setShow]=useState(false);
  const [revision,refresh]=useState(0);
  const [expanded,select]=useState<string|null>(null);
  const [inspector,inspect]=useState(false);
  const filters=useRef<HTMLFormElement>(null);
  const details=useRef<HTMLDetailsElement>(null);
  const rows=page?.items||[];
  const current=expanded??(individual?rows[0]?.id:'');
  const selected=rows.find(r=>r.id===current);
  useEffect(()=>{
    const controller=new AbortController();
    fetchFromApi<Page>('/communications?'+scope+'&'+query+'&cursor='+encodeURIComponent(cursor),{signal:controller.signal})
      .then(data=>{if(!controller.signal.aborted)setPage(prev=>cursor&&prev?{...data,items:[...prev.items,...data.items]}:data);})
      .catch(e=>{if(!controller.signal.aborted){if(e.status===403||e.status===404)setPage(undefined);setError(e.message);}})
      .finally(()=>{if(!controller.signal.aborted)setBusy(false);});
    return ()=>controller.abort();
  },[scope,query,cursor,revision]);

  function search(reset=false) {
    if(reset)filters.current?.reset();
    const params=new URLSearchParams();
    new FormData(filters.current!).forEach((v,k)=>{if(v)params.set(k,String(v));});
    if(details.current)details.current.open=false;
    setQuery(params.toString()); setCursor(''); setBusy(true);setError('');select(null);
    refresh(n=>n+1);
  }
  function onReview(id:string,decision:string) {
    setPage(prev=>prev&&({...prev,items:prev.items.map(r=>r.analysis?.id===id?{...r,analysis:{...r.analysis,decision}}:r)}));
  }

  return <div className="h-full overflow-y-auto px-3 pb-20 pt-5 sm:px-7 sm:pt-7">
    <div className="mx-auto max-w-[1440px]">
      <header className="mb-4 flex flex-wrap items-center gap-3 text-white">
        {individual&&<Link href="/contacto" className="flex items-center gap-2 rounded-lg p-1 text-sm text-blue-100 hover:text-white"><ArrowLeft size={16}/>Actividad general</Link>}
        <h1 className={individual?'text-sm font-medium text-blue-100':'text-2xl font-bold'}>Contacto con Clientes</h1>
        <span className="text-xs text-blue-100">MetLife · Cartera directa · CDMX</span>
      </header>
      <section className="rounded-2xl bg-white px-4 pb-6 pt-5 text-slate-800 shadow-sm sm:px-7 sm:pt-6">
        <div className="mb-5 flex flex-wrap items-center gap-3">
          <div className="min-w-0 flex-1 basis-48">
            <h2 className="text-xl font-semibold tracking-tight text-slate-900 [overflow-wrap:anywhere]">{individual?page?.client?.name||'Historial del cliente':'Actividad general'}</h2>
            <p className="mt-1 text-xs text-slate-500">{policy&&'Póliza '+policy+' · '}{page? waiting? `${page.total} ${page.total===1?'cliente':'clientes'} en espera de respuesta` : `${page.total} ${page.total===1?'registro':'registros'} · ${page.imports} de Excel`:'Historial de comunicaciones'}</p>
          </div>
          {!individual&&page?.can_write&&<WhatsAppStatus/>}
          {!individual&&page?.can_write&&<GmailPilot refresh={()=>refresh(n=>n+1)}/>}
          {!individual&&<div className="w-full sm:w-72"><ClientPicker/></div>}
          {event&&<Link className="text-sm font-semibold text-blue-700" href={'/contacto?client_id='+encodeURIComponent(clientId)}>Ver historial completo</Link>}
          {page?.can_write&&<button onClick={()=>setShow(true)} className={action}><Plus size={17}/>Registrar contacto</button>}
          {individual&&page?.client&&<button className="rounded-lg border border-slate-200 px-3 py-2 text-sm font-semibold lg:hidden" aria-expanded={inspector} onClick={()=>inspect(!inspector)}>{inspector?'Ocultar ficha':'Ficha del cliente'}</button>}
        </div>
        <div className={'grid items-start gap-5 '+(individual?'lg:grid-cols-[minmax(0,1fr)_280px] xl:grid-cols-[minmax(0,1fr)_312px]':'')}>
          <div className="min-w-0">
            <form ref={filters} onSubmit={e=>{e.preventDefault();search();}} className="mb-5 flex flex-wrap items-center gap-2">
              <div className="relative min-w-0 flex-1 basis-40">
                <input aria-label="Buscar en el historial" name="q" className={field+' pr-10'} maxLength={200} placeholder={individual?'Buscar en el historial':'Buscar cliente, póliza, nota o archivo'}/>
                <button className="absolute inset-y-0 right-0 px-3 text-slate-500" aria-label="Buscar"><Search size={17}/></button>
              </div>
              {!individual&&!event&&<label className="flex cursor-pointer items-center gap-2 rounded-lg border border-slate-300 px-3 py-2 text-sm font-medium has-checked:border-amber-400 has-checked:bg-amber-50 has-checked:text-amber-900">
                <input type="checkbox" name="awaiting_reply" value="true" onChange={()=>search()} className="size-4 accent-amber-700"/>
                Clientes en espera de respuesta
              </label>}
              <select aria-label="Canal" name="channel" onChange={()=>search()} className="max-w-full rounded-lg border border-slate-300 bg-white px-2 py-2 text-sm">
                <option value="">Todos los canales</option><Options items={[...channels,'Sin identificar']}/></select>
              {query&&<button className="text-xs font-semibold text-blue-700" type="button" onClick={()=>search(true)}>Limpiar</button>}
              <details ref={details} className="group open:order-last open:w-full">
                <summary className="flex w-fit cursor-pointer list-none items-center gap-2 rounded-lg border border-slate-300 px-3 py-2 text-sm font-medium"><SlidersHorizontal size={15}/>Filtros<ChevronDown size={14} className="group-open:rotate-180"/></summary>
                <div className="mt-2 grid gap-3 rounded-xl bg-slate-50 p-4 text-xs sm:grid-cols-3">
                  <label>Área<select name="area" className={field}><option value="">Todas</option><Options items={areas}/></select></label>
                  <label>Origen<select name="source" className={field}><option value="">Todos</option><option value="Importación">Importación de Excel</option><Options items={['Bitácora','Manual','CRM','Gmail','WhatsApp','Muse']}/></select></label>
                  <label>Sentido<select name="direction" className={field}><option value="">Todos</option><Options items={['Entrante','Saliente','Registro']}/></select></label>
                  <label>Responsable<input name="username" className={field}/></label>
                  <label>Desde<input type="date" name="start" className={field}/></label>
                  <label>Hasta<input type="date" name="end" className={field}/></label>
                  <button className={action}>Aplicar filtros</button>
                  <p className="self-center text-slate-500 sm:col-span-2">En Excel se filtra por fecha de importación. El importador no cuenta como responsable.</p>
                </div>
              </details>
            </form>
            {waiting&&<p className="mb-3 text-sm text-slate-600">Último contacto entrante sin respuesta registrada o pendiente abierto de responder o devolver la llamada. Se muestra una entrada por cliente.</p>}
            {page&&page.total>0&&page.total===page.imports&&<div className="mb-4 flex items-start gap-2 rounded-lg bg-amber-50 px-3 py-2.5 text-xs leading-5 text-amber-900">
              <FileSpreadsheet className="mt-0.5 shrink-0" size={16}/><span>Solo hay notas de Excel en esta vista. Las fechas indican cuándo se importaron. No se conoce la fecha del contacto original.</span>
            </div>}
            {error&&<p role="alert" className="py-4 text-red-700">{error}</p>}
            <div aria-busy={busy} className="space-y-2.5">
              {rows.map((row,i)=>{
                const {icon:Icon,title,tone}=presentation(row);
                const open=row.id===current;
                const date=(row.provenance?'Importación · ':'')+day.format(timeOf(row));
                const preview=[row.reason,row.notes].filter(Boolean).join(' · ');
                return <div key={row.id}>
                  {(!i||date!==(rows[i-1].provenance?'Importación · ':'')+day.format(timeOf(rows[i-1])))&&<h3 className="mb-3 mt-5 flex items-center gap-3 text-xs font-semibold text-slate-500">
                    <span className="first-letter:uppercase">{date}</span><span className="h-px flex-1 bg-slate-200"/></h3>}
                  <div className="relative flex items-start gap-2 sm:gap-3">
                    {i<rows.length-1&&<span className="absolute -bottom-5 left-4 top-7 w-px bg-slate-200"/>}
                    <div className={'relative mt-2 flex h-8 w-8 shrink-0 items-center justify-center rounded-full ring-4 ring-white '+tone}><Icon size={16}/></div>
                    <article className={'min-w-0 flex-1 overflow-hidden rounded-xl border bg-white transition-colors '+(open?'border-blue-300 shadow-sm':'border-slate-200 hover:border-slate-400')}>
                      {!individual&&<Link href={'/contacto?client_id='+encodeURIComponent(row.client_id)} className="flex w-fit max-w-full items-center gap-1 px-4 pt-3 text-sm font-semibold text-blue-800 hover:underline">
                        <span className="[overflow-wrap:anywhere]">{row.name}</span><ChevronRight className="shrink-0" size={14}/></Link>}
                      <button type="button" aria-expanded={open} onClick={()=>select(open?'':row.id)} className={'block w-full px-4 pb-3 text-left '+(individual?'pt-3':'pt-1.5')}>
                        <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                          <span className="text-sm font-semibold text-slate-900">{title}</span>
                          <span className="rounded-md bg-slate-100 px-1.5 py-0.5 text-xs text-slate-600">{row.area}</span>
                          {row.waiting_reason&&<span className="rounded-md bg-amber-50 px-2 py-0.5 text-xs font-semibold text-amber-900">{row.waiting_reason}</span>}
                          <time className="ml-auto text-xs tabular-nums text-slate-500" dateTime={timeOf(row).toISOString()}>{row.provenance?'Importación · ':''}{hour.format(timeOf(row))}</time>
                          <ChevronDown size={15} className={'shrink-0 text-slate-500 '+(open?'rotate-180':'')}/>
                        </div>
                        <div className="mt-1 text-xs text-slate-500 [overflow-wrap:anywhere]">{row.policy?row.branch+' '+row.policy:'Sin póliza específica'} · {row.provenance?'Excel · Bitácora de Cobranza':row.source+' · '+(row.username||'Sin asignar')}
                          {row.analysis&&<span className="ml-2 inline-flex items-center gap-1 text-indigo-700"><BrainCircuit size={13}/>IA{row.analysis.decision&&<Check size={12}/>}</span>}</div>
                        {!open&&<p className="mt-1 truncate text-sm text-slate-600">{preview}</p>}
                      </button>
                      {open&&<Content row={row} onReview={onReview}/>}
                      {open&&page?.can_write&&row.source==='WhatsApp'&&row.direction==='Entrante'&&<div className="px-4 pb-4"><WhatsAppActions row={row} refresh={()=>refresh(n=>n+1)}/></div>}
                      {open&&(row.policy||row.source==='Muse')&&page?.can_follow&&<section className="border-t border-slate-200 p-4">
                        <h3 className="mb-2 text-sm font-semibold">Pendientes vinculados</h3>
                        <ContactTasks row={row}/>
                      </section>}
                    </article>
                  </div>
                </div>;
              })}
            </div>
            {busy?<p role="status" className="p-6 text-center text-sm">Consultando actividad…</p>:!error&&!rows.length?
              <p className="rounded-xl bg-slate-50 p-8 text-center text-sm text-slate-500">{waiting?'No hay clientes en espera con estos filtros.':'Sin registros para esta consulta.'}</p>:page?.cursor&&
              <button className="w-full p-4 text-sm font-semibold text-blue-700" onClick={()=>{setBusy(true);setError('');setCursor(page.cursor!);refresh(n=>n+1);}}>Ver actividad anterior</button>}
          </div>
          {page?.client&&<div className={'order-first min-w-0 lg:sticky lg:top-4 lg:order-last lg:block '+(inspector?'block':'hidden')}>
            <Inspector client={page.client} row={selected} policy={policy}/></div>}
        </div>
      </section>
    </div>
    {show&&<Register scope={scope} close={ok=>{setShow(false);if(ok)search(true);}}/>}
  </div>;
}
