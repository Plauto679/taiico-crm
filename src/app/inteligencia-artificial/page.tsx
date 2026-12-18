'use client';

import { FormEvent, useEffect, useState } from 'react';
import Link from 'next/link';
import { Activity, BarChart3, BrainCircuit, CirclePause, RefreshCw, Settings2 } from 'lucide-react';
import { fetchFromApi } from '@/lib/api';

type Policy = {
  mode:'pausa'|'observacion'|'acciones'; automatic_intents:string[]; close_renewal:boolean; assign_whatsapp:boolean; own_gmail:boolean; model:string; history_model:string; escalation:boolean; monthly_usd:number; historical_usd:number;
  silence_seconds:number; max_seconds:number; context_tokens:number;
  classify:boolean; summarize:boolean; extract:boolean; closures:boolean; auto_close:boolean;
};
type Benchmark = {n:number;precision:number;recall:number;correct:number;valid:number;p95_ms:number;p50_ms:number;usd:number};
type Run = {
  id:string; state:string; date:string; revision:number; version:string;historical:boolean; client_id:string; usage:{model:string;ms:number;usd:number}[];
  result?:{closed_task_id?:string;summary:string; categories:string[]; suggestions:{intent:string; operation:string;waiting_for:string;evidence:number[];deadline_text?:string}[]};
  feedback?:{decision:string;correction:string};
  evidence:{channel:string;reason:string;notes:string;outcome:string;next_step:string}[];
};
type Overview = {
  policy:Policy;revision:number;provider_ready:boolean;version:string;history_enabled:boolean;
  stats:{today_usd:number;today_batches:number;live:number;historical:number;messages:number;batches:number;pending:number;review:number;errors:number;
    tokens:number;p95_ms:number|null;reserved:number;escalated:number;corrections:number};
  benchmark:Record<string,Benchmark>;recent:Run[];
};
const tabs = [['Comparativa',BarChart3],['Análisis',Activity],['Configuración',Settings2]] as const;
const box='rounded-2xl border border-slate-200 bg-white p-5 shadow-sm';
const input='mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 font-normal';
const button='rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800 disabled:opacity-50';
const money=(n:number)=>'$'+n.toFixed(5);
const seconds=(ms:number)=>(ms/1000).toFixed(2)+' s';
const models:Record<string,string>={'gpt-6-luna':'GPT-6 Luna','gpt-5.4-mini':'GPT-5.4 mini'};
const actions:Record<string,string>={enviar_poliza:'Enviar póliza',enviar_factura:'Enviar factura',cotizar:'Preparar cotización',
  verificar_pago:'Verificar pago',renovar:'Renovar',tramitar_siniestro:'Tramitar siniestro',modificar_poliza:'Modificar póliza',
  devolver_llamada:'Devolver llamada',responder:'Responder'};
const features = [['classify','Clasificar asuntos'],['summarize','Resumir conversaciones'],['extract','Detectar solicitudes y compromisos'],
  ['closures','Identificar posibles cierres'],['escalation','Consultar GPT-5.4 mini si Luna detecta ambigüedad']] as const;
const numbers = [['monthly_usd','Nuevos · USD al mes',0,100,0.01],['historical_usd','Histórico · USD al mes',0,50,0.01],
  ['silence_seconds','Silencio en segundos',1,5,1],['max_seconds','Espera máxima en segundos',5,30,1],
  ['context_tokens','Contexto aproximado en tokens',500,4000,100]] as const;

function Comparison({data}:{data:Overview}) {
  return <section className={box}>
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h2 className="text-lg font-semibold">Evaluación con conversaciones ficticias</h2>
      <span className="rounded-full bg-indigo-50 px-3 py-1 text-xs font-semibold text-indigo-800">Datos de prueba</span>
    </div>
    <p className="mt-2 text-sm text-slate-600">20 situaciones de seguros con 10 variantes de saludo. Se compara qué tareas sugiere crear cada modelo, sin tocar Pendientes.</p>
    <div className="my-5 overflow-x-auto">
      <table className="w-full whitespace-nowrap text-right text-sm">
        <thead className="bg-slate-50 text-slate-600"><tr>{['Modelo','Casos exactos','Precisión','Cobertura','Mediana','P95','USD / 1,000 lotes'].map(h=><th key={h} className="p-3 first:text-left">{h}</th>)}</tr></thead>
        <tbody>{Object.entries(data.benchmark).map(([model,v])=><tr className="border-b border-slate-100" key={model}>
          <th className="p-3 text-left">{models[model]}</th>
          {[v.correct+' / '+v.n,(100*v.precision).toFixed(1)+'%',(100*v.recall).toFixed(1)+'%',seconds(v.p50_ms),seconds(v.p95_ms),money(1000*v.usd/v.n)].map((value,i)=><td className="p-3 tabular-nums" key={i}>{value}</td>)}
        </tr>)}</tbody>
      </table>
    </div>
    <p className="text-xs leading-5 text-slate-600">Precisión mide qué proporción de sugerencias fue correcta. Cobertura mide cuántas solicitudes se detectaron. El 95 % de las llamadas terminó en el tiempo P95 o menos. El costo estimado excluye reintentos. Esta muestra no valida cierres automáticos.</p>
    <div className="mt-5 rounded-xl bg-slate-50 p-4">
      <h3 className="text-sm font-semibold">Ejemplo de agrupación</h3>
      <div className="my-3 flex flex-wrap gap-2">{['Hola','Buenos días','Oye','Me puedes mandar','Mi póliza por favor'].map(t=><span key={t} className="rounded-xl rounded-bl-sm border border-blue-100 bg-blue-50 px-3 py-1.5 text-sm text-blue-900">{t}</span>)}</div>
      <p className="text-sm">5 mensajes · 1 análisis por modelo · 1 sugerencia de envío de póliza</p>
    </div>
  </section>;
}

function Settings({data,save,busy}:{data:Overview;save:(p:Policy,consent:boolean,history:boolean)=>void;busy:boolean}) {
  const [p,set]=useState(data.policy);
  const [consent,agree]=useState(false);
  const [history,include]=useState(false);
  const active=p.mode!=='pausa';
  return <form className={box+' space-y-5 text-sm'} onSubmit={e=>{e.preventDefault();save(p,active&&consent,active&&history);}}>
    <h2 className="text-lg font-semibold">Análisis de Contacto con Clientes</h2>
    <div className="grid gap-4 sm:grid-cols-2">
      <label>Modo<select className={input} value={p.mode} onChange={e=>{agree(false);set({...p,mode:e.target.value as Policy['mode'],automatic_intents:[],close_renewal:false,auto_close:false});}}>
        <option value="pausa">Pausado</option><option value="observacion">Observación</option><option value="acciones">Acciones por categoría</option></select></label>
      <label>OpenAI · Contactos nuevos<select className={input} value={p.model} onChange={e=>set({...p,model:e.target.value,escalation:false})}>
        {Object.entries(models).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>
      <label>OpenAI · Histórico<select className={input} value={p.history_model} onChange={e=>set({...p,history_model:e.target.value,escalation:false})}>
        {Object.entries(models).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>
    </div>
    <fieldset className="grid gap-3 sm:grid-cols-2"><legend className="mb-2 font-semibold">Funciones de texto</legend>
      {features.map(([k,label])=><label className="flex items-center gap-2" key={k}><input type="checkbox" checked={p[k]} disabled={(k==='closures'&&!p.extract)||(k==='escalation'&&p.model!=='gpt-6-luna'&&p.history_model!=='gpt-6-luna')}
        onChange={e=>set({...p,[k]:e.target.checked,...(k==='extract'&&!e.target.checked?{closures:false,auto_close:false}:{}),...(k==='closures'&&!e.target.checked?{auto_close:false}:{})})}/>{label}</label>)}
    </fieldset>
    <div className="grid gap-4 sm:grid-cols-3">{numbers.map(([k,label,min,max,step])=><label key={k}>{label}
      <input type="number" className={input} required min={min} max={max} step={step} value={p[k]} onChange={e=>set({...p,[k]:Number(e.target.value)})}/></label>)}</div>
    <p className="text-xs text-slate-500">Los límites reservan el costo máximo estimado de cada consulta. Si guardas sin autorizar de nuevo el histórico, se detendrá su procesamiento. El tiempo de agrupación aplica a mensajes con hilo compartido. Cada registro manual se analiza por separado.</p>
    {p.mode==='acciones'&&<fieldset className="space-y-3 rounded-lg border border-blue-200 bg-blue-50 p-4">
      <legend className="font-semibold">Crear y actualizar pendientes de contactos entrantes nuevos</legend>
      <p>Selecciona únicamente categorías validadas por Operaciones. El histórico, las notas importadas y los casos ambiguos quedan fuera. Las cotizaciones se registran como solicitudes preliminares.</p>
      <div className="grid gap-2 sm:grid-cols-2">{Object.entries(actions).map(([key,title])=><label key={key}>
        <input type="checkbox" disabled={!p.extract} checked={p.automatic_intents.includes(key)} onChange={e=>set({...p,automatic_intents:e.target.checked?[...p.automatic_intents,key]:p.automatic_intents.filter(i=>i!==key)})}/> {title}</label>)}</div>
      <label className="block"><input type="checkbox" checked={p.close_renewal} onChange={e=>set({...p,close_renewal:e.target.checked})}/> Cerrar el pendiente de envío de renovación cuando SMTP acepte el correo con adjuntos de la misma vigencia.</label>
      <label className="flex gap-2"><input type="checkbox" checked={!!p.assign_whatsapp} onChange={e=>set({...p,assign_whatsapp:e.target.checked})}/> Asignarme los textos entrantes de la línea piloto con póliza identificada si soy el responsable de esa línea.</label>
      <label className="flex items-start gap-2"><input type="checkbox" className="mt-1" checked={!!p.auto_close}
        disabled={!p.closures||!p.extract} onChange={e=>set({...p,auto_close:e.target.checked})}/>
        Cerrar automáticamente solicitudes atendidas de las categorías seleccionadas cuando la IA identifique evidencia suficiente.</label>
      <p>Requiere activar «Identificar posibles cierres». Admite respuestas en el mismo hilo de Gmail, entregas de póliza, factura o cotización con adjunto compatible y devoluciones de llamada registradas como atendidas. Los casos ambiguos y en espera del cliente quedan abiertos.</p>
      <p>Los demás cierres requieren revisión humana. Ninguna acción modifica un pago, una póliza o un siniestro.</p>
    </fieldset>}
    {active && <div className="space-y-3 rounded-xl bg-amber-50 p-4 text-amber-950">
      <label className="flex gap-2"><input type="checkbox" checked={!!p.own_gmail} onChange={e=>set({...p,own_gmail:e.target.checked})}/> Incluir correos entrantes de mi buzón activo con póliza identificada. Al detectar cierres se analizan también respuestas enviadas desde mi buzón vinculadas a solicitudes abiertas. Se excluyen importaciones manuales y otros buzones.</label>
      <p>Se enviarán a OpenAI los textos de los contactos autorizados desde la primera activación, incluidos los acumulados durante pausas. Se omiten adjuntos e identificadores directos conocidos. El texto libre puede contener datos personales, médicos o financieros.</p>
      <label className="flex items-start gap-2"><input className="mt-1" type="checkbox" checked={consent} required onChange={e=>agree(e.target.checked)}/>Autorizo el procesamiento {p.mode==='acciones'?'y las acciones seleccionadas':'en modo de observación'}.</label>
      <label className="flex items-start gap-2"><input className="mt-1" type="checkbox" checked={history} onChange={e=>include(e.target.checked)}/>Incluir también los registros anteriores a la primera activación con presupuesto propio.</label>
    </div>}
    <button disabled={busy||(active&&(!data.provider_ready||!consent))} className={button}>Guardar configuración</button>
  </form>;
}

function Review({run,busy,onReview}:{run:Run;busy:boolean;onReview:(id:string,decision:string,correction:string)=>void}) {
  function submit(e:FormEvent<HTMLFormElement>){
    e.preventDefault();
    const note=String(new FormData(e.currentTarget).get('correction')||'').trim();
    onReview(run.id,note?'incorrecto':'correcto',note);
  }
  return <article className={box+' space-y-3 text-sm'}>
    <div className="flex flex-wrap items-center justify-between gap-2"><strong>{run.state.replaceAll('_',' ')} · {new Date(run.date).toLocaleString('es-MX',{timeZone:'America/Mexico_City'})}</strong>
      <Link className="text-blue-700" href={'/contacto?client_id='+encodeURIComponent(run.client_id)}>Abrir historial</Link></div>
    <p className="text-xs text-slate-500">{run.historical?'Histórico':'Nuevo'} · {run.version} · Configuración {run.revision}</p>
    <p>{run.result?.categories.join(' · ')}</p><p>{run.result?.summary}</p>
    {run.result?.suggestions.map(s=><p key={s.intent} className="rounded-lg bg-blue-50 p-3">{actions[s.intent]} · {s.operation==='posible_cierre'?(run.result?.closed_task_id?'cierre aplicado':'cierre sugerido'):s.operation.replaceAll('_',' ')+' · En espera de '+s.waiting_for} {s.deadline_text} · Evidencia {s.evidence.join(', ')}</p>)}
    {run.result?.closed_task_id&&<Link className="font-semibold text-emerald-800" href={'/pendientes?contacto='+run.result.closed_task_id}>Cierre automático registrado · Ver pendiente</Link>}
    <details><summary className="cursor-pointer text-blue-700">Ver evidencia y consumo</summary>
      {run.evidence.map((v,i)=><p key={i} className="my-2 whitespace-pre-wrap break-words">{i+1}. {[v.channel,v.reason,v.outcome,v.notes,v.next_step].filter(Boolean).join(' · ')}</p>)}
      {run.usage.map(u=><p key={u.model}>{models[u.model]} · {seconds(u.ms)} · {money(u.usd)} USD</p>)}</details>
    {run.feedback?<p>Revisión · {run.feedback.decision} {run.feedback.correction}</p>:run.result&&
      <form className="flex flex-wrap items-end gap-2" onSubmit={submit}>
        <label className="min-w-0 flex-1">Corrección si hay un error<input className={input} name="correction" maxLength={400} placeholder="Vacío para marcar como correcto"/></label>
        <button className={button} disabled={busy}>Registrar revisión</button>
      </form>}
  </article>;
}

export default function Intelligence(){
  const [data,setData]=useState<Overview>();
  const [tab,select]=useState(0);
  const [error,fail]=useState('');
  const [busy,setBusy]=useState(false);
  const [notice,notify]=useState('');
  useEffect(()=>{
    const controller=new AbortController();
    fetchFromApi<Overview>('/ai/overview',{signal:controller.signal}).then(setData).catch(e=>{if(!controller.signal.aborted)fail(e.message);});
    return ()=>controller.abort();
  },[]);
  async function update(path?:string,body?:unknown){
    setBusy(true);fail('');notify('');
    try{
      if(path)await fetchFromApi(path,{method:path.endsWith('settings')?'PATCH':'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
      setData(await fetchFromApi<Overview>('/ai/overview'));
      if(path)notify(path.endsWith('settings')?'Configuración guardada.':'Revisión guardada.');
    }catch(e){fail(e instanceof Error?e.message:'No se pudo completar la operación.');}
    finally{setBusy(false);}
  }
  const save=(policy:Policy,authorize_text:boolean,authorize_history:boolean)=>update('/ai/settings',{revision:data?.revision,policy,authorize_text,authorize_history});
  const s=data?.stats;
  return <div className="h-full overflow-y-auto p-4 text-slate-800 sm:p-8"><div className="mx-auto max-w-6xl space-y-5">
    <header className="flex flex-wrap items-center justify-between gap-3 text-white">
      <div><h1 className="flex items-center gap-2 text-2xl font-bold"><BrainCircuit/>Inteligencia Artificial</h1>
        <p className="mt-1 text-sm text-blue-100">Contacto con Clientes · {data?.policy.mode==='acciones'?'Acciones habilitadas por categoría':'Sin modificaciones automáticas de pendientes'}</p></div>
      <button className="flex items-center gap-2 rounded-lg bg-white/10 px-4 py-2 text-sm" disabled={busy} onClick={()=>update()}><RefreshCw size={15}/>Actualizar</button>
    </header>
    {error&&<p role="alert" className="rounded-xl bg-rose-50 p-4 text-red-800">{error}</p>}
    {notice&&<p role="status" className="rounded-xl bg-teal-50 p-3 text-teal-900">{notice}</p>}
    {!data&&!error&&<p className="text-white">Consultando configuración…</p>}
    {data&&s&&<>
      <section id="ai-status" className={box}>
        <div className="flex flex-wrap items-center gap-3">
          <span className={'rounded-full px-3 py-1 text-sm font-semibold '+(data.policy.mode==='pausa'?'bg-slate-100':'bg-teal-100 text-teal-900')}>{data.policy.mode==='pausa'?'En pausa':data.policy.mode==='acciones'?'Acciones activas':'En observación'}</span>
          <strong>{models[data.policy.model]}</strong>
          <span className="text-xs text-slate-500">{data.provider_ready?'Proveedor configurado':'Falta conexión'} · {data.version} · Revisión {data.revision} · Histórico {data.history_enabled?'activo':'apagado'}</span>
          {data.policy.mode!=='pausa'&&<button disabled={busy} onClick={()=>save({...data.policy,mode:'pausa'},false,false)} className="ml-auto flex items-center gap-2 text-sm text-red-700"><CirclePause size={16}/>Pausar</button>}
        </div>
        <div className="my-5 grid grid-cols-2 gap-5 lg:grid-cols-4">{[['Contactos del mes',s.messages],['Lotes analizados',s.batches],['Tiempo P95',s.p95_ms?seconds(s.p95_ms):'—'],['Consumo y reservas · USD',money(s.live+s.historical)]].map(([label,value])=><div key={label}><p className="text-xs text-slate-500">{label}</p><p className="mt-1 text-2xl font-semibold tabular-nums">{value}</p></div>)}</div>
        <p className="border-t border-slate-100 pt-3 text-xs leading-6 text-slate-600">Hoy · {s.today_batches} lotes · {money(s.today_usd)} USD<br/>Este mes · Nuevos {money(s.live)} de ${data.policy.monthly_usd} · Histórico {money(s.historical)} de ${data.policy.historical_usd} · Reservas {money(s.reserved)} · {s.tokens} tokens<br/>
          {s.pending} lotes en espera · {s.escalated} escalados · {s.review} señalados para revisión · {s.corrections} correcciones · {s.errors} incidencias</p>
      </section>
      <nav className="flex gap-1 overflow-x-auto rounded-xl bg-white/10 p-1">{tabs.map(([title,Icon],i)=><button key={i} onClick={()=>select(i)} aria-pressed={tab===i} className={'flex flex-1 items-center justify-center gap-2 rounded-lg px-3 py-2 text-sm font-semibold '+(tab===i?'bg-white text-blue-900':'text-white')}><Icon size={16}/>{title}</button>)}</nav>
      {tab===0&&<Comparison data={data}/>}
      {tab===1&&(data.recent.length? data.recent.map(run=><Review key={run.id} run={run} busy={busy} onReview={(id,decision,correction)=>update('/ai/runs/'+id+'/review',{decision,correction})}/>):<p className={box}>Aún no hay análisis de clientes. La comparativa utiliza únicamente conversaciones ficticias.</p>)}
      {tab===2&&<Settings key={data.revision} data={data} busy={busy} save={save}/>}
    </>}
  </div></div>;
}
