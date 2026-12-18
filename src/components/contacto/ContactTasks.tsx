'use client';

import { FormEvent, useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { ClipboardList, ExternalLink, Plus, X } from 'lucide-react';
import { fetchFromApi } from '@/lib/api';
import { getQuoteConfig } from '@/modules/cotizaciones/service';

type Evidence={linked_tasks?:Pick<Task,'id'|'title'>[];source?:string;occurred_at?:string|null;id:string;client_id:string;policy:string;next_step?:string;analysis?:{
  id:string;decision?:string;result:{suggestions:{intent:string;operation:string}[]}}};
type Task={
  id:string;name:string;client_id:string;branch:string;policy:string;status:string;owner:string;
  grant_until?:string;policy_service?:boolean;revision:number;due:string|null;intent:string;module:string;title:string;context:string;
  reference:string;quote_id?:string;opportunity_id?:string;events:string[];can_write:boolean;can_convert:boolean;
  history:{actor:string;note:string;at:string;automatic?:boolean;status?:string;owner?:string;due?:string}[];
};
type Inbox={items:Task[];states:Record<string,string>;intents:Record<string,string>};
const field='mt-1 block min-w-0 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-normal text-slate-900';
const btn='inline-flex items-center justify-center gap-1.5 rounded-lg bg-blue-700 px-3 py-2 text-sm font-semibold text-white hover:bg-blue-800 disabled:opacity-50';
const link='inline-flex items-center gap-1 text-sm font-semibold text-blue-700 hover:underline';
const labels:Record<string,string>={pendientes:'Atención a Clientes',renovaciones:'Renovaciones',cobranza:'Cobranza',cotizaciones:'Cotizaciones',gestion_comercial:'Gestión Comercial'};
const closed=(row:Task)=>['completed','cancelled'].includes(row.status);
const message=(e:unknown)=>e instanceof Error?e.message:'No fue posible realizar la operación.';
const command=(path:string,body:object,method='POST')=>fetchFromApi('/contact-cases'+path,{method,headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
type Refresh=(notice:string)=>void;

function Convert({task,refresh}:{task:Task;refresh:Refresh}){
  const [config,setConfig]=useState<Awaited<ReturnType<typeof getQuoteConfig>>>();
  const [branch,setBranch]=useState('');
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  async function load(){
    setBusy(true);setError('');
    try{setConfig(await getQuoteConfig());}catch(e){setError(message(e));}finally{setBusy(false);}
  }
  async function submit(e:FormEvent<HTMLFormElement>){
    e.preventDefault();
    const data=new FormData(e.currentTarget);
    const agent=config?.agents[Number(data.get('agent'))];
    if(!agent||busy)return;
    setBusy(true);setError('');
    try{
      await command('/'+task.id+'/quote',{revision:task.revision,ramo:branch,producto:data.get('product'),agent_rfc:agent.rfc,agent_promotoria:agent.promotoria});
      refresh('Cotización registrada y vinculada a Gestión Comercial. El seguimiento permanece abierto.');
    }catch(e){setError(message(e));}finally{setBusy(false);}
  }
  return <div>
    {!config?<button disabled={busy} className={link} onClick={load}>Completar solicitud de cotización</button>:
    <form onSubmit={submit} className="space-y-3 rounded-xl bg-blue-50 p-4">
      <p>Se registrará una cotización de MetLife para <strong>{task.name}</strong> y su oportunidad comercial. No se enviará un correo.</p>
      <label className="block">Ramo solicitado<select className={field} value={branch} required onChange={e=>setBranch(e.target.value)}><option value="">Seleccionar ramo</option>{Object.keys(config.products).map(k=><option key={k}>{k}</option>)}</select></label>
      <label className="block">Producto<select className={field} key={branch} name="product" required><option value="">Seleccionar producto</option>{config.products[branch]?.map(k=><option key={k}>{k}</option>)}</select></label>
      <label className="block">Agente de cartera directa<select className={field} name="agent" required><option value="">Seleccionar agente</option>{config.agents.map((a,i)=>
        ['16200','18412','73640'].includes(a.key.replace(/\.0$/,'').replace(/^0+/,''))&&<option key={i} value={i}>{a.name} · {a.key} · {a.promotoria}</option>)}</select></label>
      <button className={btn} disabled={busy}>Registrar cotización y oportunidad</button>
    </form>}
    {error&&<p role="alert" className="text-red-700">{error}</p>}
  </div>;
}

function PolicyService({task,refresh}:{task:Task;refresh:Refresh}){
  const [check,setCheck]=useState<{enabled:boolean;binding:string;ending:string}>();
  const [verified,verify]=useState(false);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const path='/contact-cases/'+task.id+'/self-service';
  const preview=path+'?revision='+task.revision;
  async function run(mode:'check'|'approve'|'revoke'){
    setBusy(true);setError('');
    try{
      if(mode==='check'){
        verify(false);setCheck(undefined);
        setCheck(await fetchFromApi<{enabled:boolean;binding:string;ending:string}>(preview));
      }else{
        await command(path+(mode==='revoke'?'/revoke':''),mode==='revoke'?{revision:task.revision}:
          {revision:task.revision,binding:check?.binding,verified});
        refresh(mode==='revoke'?'Validación revocada.':'Validación registrada. El cierre requiere confirmación de entrega.');
      }
    }catch(e){setError(message(e).replace(/^API Error: /,''));}
    finally{setBusy(false);}
  }
  return <div className="space-y-2 rounded-lg border border-slate-200 bg-slate-50 p-3">
    <h4 className="font-semibold">Autoservicio de póliza por WhatsApp</h4>
    {task.grant_until&&<div>Validación hasta {new Date(task.grant_until).toLocaleString('es-MX',{timeZone:'America/Mexico_City'})} CDMX
      <button className={link+' ml-2'} disabled={busy} onClick={()=>run('revoke')}>Revocar validación</button></div>}
    {task.status==='pending'&&<button className={link} disabled={busy} onClick={()=>run('check')}>{busy?'Verificando…':'Comprobar requisitos sin enviar'}</button>}
    {error&&<p role="alert" className="text-amber-900">{error}</p>}
    {check&&<>
      <p>El contratante y la vigencia coinciden. WhatsApp terminado en {check.ending}.</p>
      <a className={link} href={'/api'+preview+'&download='+encodeURIComponent(check.binding)} download>Revisar el PDF seleccionado</a>
      {!check.enabled?<p>Envíos de autoservicio desactivados.</p>:<>
        <label className="flex items-start gap-2"><input type="checkbox" checked={verified} onChange={e=>verify(e.target.checked)}/>
          Verifiqué la identidad del contratante por un medio independiente, su consentimiento, el número y el PDF de esta vigencia.</label>
        <p>La validación permite enviar esta copia ahora y atender nuevas solicitudes idénticas por 24 horas.</p>
        <button className={btn} disabled={busy||!verified} onClick={()=>run('approve')}>Validar y autorizar el envío por WhatsApp</button>
      </>}
    </>}
  </div>;
}

function Manage({task,states,refresh}:{task:Task;states:Inbox['states'];refresh:Refresh}){
  const [editing,setEditing]=useState(false);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const [owners,setOwners]=useState<string[]>([]);
  const [related,setRelated]=useState<{kind:string;request:string;status:string;update:string}[]>();
  async function lookup(key:'owners'|'related'){
    setBusy(true);setError('');
    const url='/contact-cases/'+task.id+'/'+key+'?revision='+task.revision;
    try{
      if(key==='owners'){setOwners(await fetchFromApi<string[]>(url));setEditing(true);}
      else setRelated(await fetchFromApi<NonNullable<typeof related>>(url));
    }catch(e){setError(message(e));}finally{setBusy(false);}
  }
  async function submit(e:FormEvent<HTMLFormElement>){
    e.preventDefault();
    if(busy)return;
    const values=Object.fromEntries(new FormData(e.currentTarget));
    setBusy(true);setError('');
    try{
      await command('/'+task.id,{...values,revision:task.revision,due:values.due||null},'PATCH');
      refresh('Seguimiento actualizado.');
    }catch(e){setError(message(e));}finally{setBusy(false);}
  }
  return <div className="space-y-3">
    {task.intent==='cotizar'&&!task.quote_id&&!closed(task)&&task.can_convert&&<Convert task={task} refresh={refresh}/>}
    {['tramitar_siniestro','modificar_poliza'].includes(task.intent)&&<button disabled={busy} className={link} onClick={()=>lookup('related')}>Consultar trámites con la misma póliza y RFC</button>}
    {related&&(!related.length?<p>Sin coincidencias verificables.</p>:related.map((r,i)=><p key={i} className="rounded-lg bg-slate-100 p-3">{[r.kind,r.request,r.status,r.update].filter(Boolean).join(' · ')}</p>))}
    {!editing?<button disabled={busy} className={btn} onClick={()=>lookup('owners')}>{closed(task)?'Reabrir o revisar':'Dar seguimiento'}</button>:
    <form className="grid gap-3 sm:grid-cols-2" onSubmit={submit}>
      <label>Estado del pendiente<select className={field} name="status" defaultValue={task.status}>{Object.entries(states).map(([key,value])=><option key={key} value={key}>{value}</option>)}</select></label>
      <label>Fecha de seguimiento<input className={field} type="date" name="due" defaultValue={task.due||''}/></label>
      <label className="sm:col-span-2">Responsable<select className={field} name="owner" defaultValue={task.owner}>{Array.from(new Set([task.owner,...owners])).map(k=><option key={k}>{k}</option>)}</select></label>
      <label className="sm:col-span-2">Resultado o motivo del cambio<textarea className={field} name="note" maxLength={600} required/></label>
      <p className="text-xs text-slate-600 sm:col-span-2">El cambio aplica al seguimiento. La póliza, el pago y el trámite conservan su estado.</p>
      <button disabled={busy} className={btn}>Guardar seguimiento</button>
      <button type="button" onClick={()=>setEditing(false)}>Cancelar</button>
    </form>}
    {error&&<p role="alert" className="text-red-700">{error}</p>}
  </div>;
}

function NewTask({row,intents,refresh}:{row:Evidence;intents:Inbox['intents'];refresh:Refresh}){
  const suggestion=row.analysis?.decision!=='incorrecto'?row.analysis?.result.suggestions.find(s=>s.operation!=='posible_cierre'&&intents[s.intent]):undefined;
  const [open,setOpen]=useState(false);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const [intent,choose]=useState(suggestion?.intent||'');
  async function submit(e:FormEvent<HTMLFormElement>){
    e.preventDefault();
    const values=Object.fromEntries(new FormData(e.currentTarget));
    if(busy)return;
    setBusy(true);setError('');
    try{
      await command('',{...values,policy:row.policy,client_id:row.client_id,event_id:row.id,due:values.due||null,
        waiting:values.waiting==='on',run_id:suggestion?.intent===intent?row.analysis?.id:null});
      setOpen(false);refresh('Pendiente vinculado a este contacto.');
    }catch(e){setError(message(e));}finally{setBusy(false);}
  }
  return open?<form className="grid gap-3 rounded-xl bg-slate-50 p-4 sm:grid-cols-2" onSubmit={submit}>
    <label className="sm:col-span-2">Acción<select required className={field} value={intent} name="intent" onChange={e=>choose(e.target.value)}>
      <option value="">Seleccionar acción</option>{Object.entries(intents).map(([k,t])=><option key={k} value={k}>{t}</option>)}</select></label>
    {intent!=='renovar'&&<label>Referencia del asunto<input className={field} name="reference" maxLength={100} placeholder="Recibo, cobertura o folio"/></label>}
    <label>Fecha de seguimiento<input type="date" className={field} name="due"/></label>
    <label className="sm:col-span-2">Detalle<textarea className={field} name="note" maxLength={600} defaultValue={row.next_step}/></label>
    <label className="sm:col-span-2"><input type="checkbox" name="waiting"/> En espera del cliente</label>
    <p className="text-xs text-slate-600 sm:col-span-2">Si existe un pendiente abierto con la misma acción, póliza y referencia, se añadirá este contacto a su historial. Usa otra referencia para un asunto independiente.</p>
    {error&&<p role="alert" className="text-red-700 sm:col-span-2">{error}</p>}
    <button disabled={busy} className={btn}>Guardar pendiente</button><button type="button" onClick={()=>setOpen(false)}>Cancelar</button>
  </form>:<button className={link} onClick={()=>setOpen(true)}><Plus size={16}/>{suggestion?'Revisar sugerencia y crear pendiente':'Crear pendiente'}</button>;
}

export function ContactTasks({module='pendientes',row,taskId=''}:{module?:string;row?:Evidence;taskId?:string}){
  const [data,setData]=useState<Inbox>();
  const [error,setError]=useState('');
  const [notice,setNotice]=useState('');
  const [revision,setRevision]=useState(0);
  const [filter,setFilter]=useState(row||taskId?'all':'open');
  const [q,search]=useState('');
  const params=new URLSearchParams({module,task_id:taskId,...(row?{client_id:row.client_id,policy:row.policy,event_id:row.id}:{})}).toString();
  function refresh(msg:string){setError('');setNotice(msg);setRevision(n=>n+1);}
  const watch=row?.source==='WhatsApp'||row?.source==='Gmail';
  const stamp=row?.occurred_at;
  useEffect(()=>{
    const abort=new AbortController();
    let timer:ReturnType<typeof setTimeout>;
    let retries=0, checks=0;
    async function load(){
      try{
        const result=await fetchFromApi<Inbox>('/contact-cases?'+params,{signal:abort.signal});
        if(abort.signal.aborted)return;
        setData(result);
        setError('');
        if(watch&&stamp&&!result.items.length&&Date.now()-Date.parse(stamp)<120000&&checks++<4)
          timer=setTimeout(load,5000);
      }catch(e){
        if(abort.signal.aborted)return;
        const status=(e as {status?:number}).status;
        if((e instanceof TypeError||[502,503,504].includes(status||0))&&retries<3){
          timer=setTimeout(load,1000*2**retries++);
          return;
        }
        setData(undefined);
        setError(status===403?'Sin acceso a Pendientes.':'No se pudo consultar el detalle de los pendientes.');
      }
    }
    void load();
    return ()=>{abort.abort();clearTimeout(timer);};
  },[params,revision,stamp,watch]);
  const filtered=data?.items.filter(t=>(filter==='all'||(filter==='closed')===closed(t))&&
    [t.title,t.name,t.policy,t.owner,t.reference,t.context].join(' ').toLowerCase().includes(q.toLowerCase()));
  return <div className="space-y-3 text-sm text-slate-800">
    {error&&<p role="alert" className="text-red-700">{error} <button className={link} onClick={()=>refresh('')}>Reintentar</button></p>}
    {notice&&<p role="status" className="rounded-lg bg-emerald-50 p-2 text-emerald-900">{notice}</p>}
    {!data&&!error&&<p>Consultando pendientes…</p>}
    {row&&(filtered??row.linked_tasks)?.map(t=><Link key={t.id} className={link+' mr-3'} href={'/pendientes?contacto='+encodeURIComponent(t.id)}>Ver en Pendientes · {t.title} <ExternalLink size={14}/></Link>)}
    {data&&row?.policy&&Object.keys(data.intents).length>0&&<NewTask row={row} intents={data.intents} refresh={refresh}/>}
    {!row&&data&&<div className="flex flex-wrap items-center gap-2">
      <input className={field+' flex-1 basis-48'} placeholder="Cliente, póliza, asunto o responsable" aria-label="Buscar pendientes" value={q} onChange={e=>search(e.target.value)}/>
      <select aria-label="Estado" className="mt-1 rounded-lg border border-slate-300 p-2" value={filter} onChange={e=>setFilter(e.target.value)}>
        <option value="open">Abiertos</option><option value="closed">Resueltos y cancelados</option><option value="all">Todos</option></select>
      <button className={link} onClick={()=>{setError('');refresh('');}}>Actualizar</button>
    </div>}
    {filtered?.length===0&&!row&&<p className="rounded-lg bg-slate-50 p-5 text-center">Sin pendientes de contacto para esta consulta.</p>}
    {data&&filtered?.map(t=><details open={taskId===t.id||undefined} key={t.id+t.revision} className="rounded-xl border border-slate-200 bg-white p-3 [overflow-wrap:anywhere]">
      <summary className="cursor-pointer font-semibold text-blue-950">{!row&&t.name+' · '}{t.title} · {data.states[t.status]}
        <span className="mt-1 block text-xs font-normal text-slate-600">{labels[t.module]} · {t.policy?t.branch+' '+t.policy:'Sin póliza específica'} · {t.owner} · {t.due?'Seguimiento '+t.due:'Sin fecha'}</span>
      </summary>
      <div className="mt-3 space-y-3">
        {t.reference&&<p>Referencia · {t.reference}</p>}
        {t.context&&<p className="rounded-lg bg-blue-50 p-3">{t.context}</p>}
        <div className="flex flex-wrap gap-3">
          {t.events.map((id,i)=><Link key={id} className={link} href={'/contacto?'+new URLSearchParams({client_id:t.client_id,policy:t.policy,event:id})}>Contacto {i+1}<ExternalLink size={13}/></Link>)}
          {t.module!=='pendientes'&&<Link className={link} href={t.module==='renovaciones'?'/renovaciones?'+new URLSearchParams({insurer:'Metlife',renewalType:t.branch,startDate:t.reference,endDate:t.reference,policy:t.policy}):t.module==='cobranza'?'/cobranza?'+new URLSearchParams({insurer:'Metlife',policy:t.policy,branch:t.branch}):'/cotizaciones'+(t.quote_id?'#quote-'+t.quote_id:'')}>{labels[t.module]}</Link>}
          {t.opportunity_id&&<Link className={link} href={'/gestion-comercial#opportunity-'+t.opportunity_id}>Gestión Comercial</Link>}
          {['tramitar_siniestro','modificar_poliza'].includes(t.intent)&&<Link className={link} href={'/pendientes?source='+(t.intent==='tramitar_siniestro'?'siniestros':'emision-servicios')}>Abrir trámites</Link>}
        </div>
        {t.history.map((h,i)=><div className="border-l-2 border-slate-200 pl-3" key={i}>
          <div className="text-xs text-slate-500">{new Date(h.at).toLocaleString('es-MX',{timeZone:'America/Mexico_City'})} · {h.automatic?'Automático · ':''}{h.actor}{h.status&&' · '+data.states[h.status]}</div>
          <p>{h.note}</p>{h.owner&&<p className="text-xs text-slate-500">{h.owner} · {h.due||'Sin fecha'}</p>}
        </div>)}
        {t.policy_service&&<PolicyService task={t} refresh={refresh}/>}
        {t.can_write&&<Manage task={t} states={data.states} refresh={refresh}/>}
      </div>
    </details>)}
  </div>;
}

export function ContactTray({module}:{module:string}){
  const dialog=useRef<HTMLDialogElement>(null);
  const [allowed,setAllowed]=useState(false);
  const [count,setCount]=useState<number>();
  const [open,setOpen]=useState(false);
  useEffect(()=>{
    const abort=new AbortController();
    fetchFromApi<{module_permissions:Record<string,string>;role:string}>('/session',{signal:abort.signal}).then(s=>{
      if(!abort.signal.aborted)setAllowed(s.role==='admin'&&['contacto','pendientes',module].every(k=>['lectura','operacion'].includes(s.module_permissions[k])));
    }).catch(()=>{});
    return ()=>abort.abort();
  },[module]);
  useEffect(()=>{
    if(!allowed||open||module!=='pendientes')return;
    const ctrl=new AbortController();
    fetchFromApi<Inbox>('/contact-cases',{signal:ctrl.signal}).then(v=>{if(!ctrl.signal.aborted)setCount(v.items.filter(t=>!closed(t)).length);}).catch(()=>{});
    return ()=>ctrl.abort();
  },[allowed,module,open]);
  if(!allowed)return null;
  return <>
    <button type="button" className="inline-flex shrink-0 items-center gap-2 rounded-lg border border-white/40 bg-white px-3 py-2 text-sm font-semibold text-blue-900" onClick={()=>{setOpen(true);dialog.current?.showModal();}}>
      <ClipboardList size={16}/>{module==='pendientes'?'Atención a Clientes':module==='cotizaciones'?'Solicitudes de clientes':'Seguimientos de contacto'}{count!==undefined&&<span className="rounded-full bg-blue-100 px-2 text-xs">{count} {count===1?'abierto':'abiertos'}</span>}
    </button>
    <dialog aria-label={labels[module]} className="m-auto max-h-[90dvh] w-[94vw] max-w-3xl overflow-y-auto rounded-2xl bg-white p-5 text-slate-900 shadow-xl backdrop:bg-slate-950/50"
      ref={dialog} onClose={()=>setOpen(false)}>
      <div className="mb-4 flex items-center justify-between"><h2 className="text-lg font-semibold">{labels[module]} · Contacto con Clientes</h2>
        <button aria-label="Cerrar" onClick={()=>dialog.current?.close()}><X size={20}/></button></div>
      {open&&<ContactTasks module={module}/>}
    </dialog>
  </>;
}
