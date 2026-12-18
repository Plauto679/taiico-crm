'use client';

import Link from 'next/link';
import { useEffect, useState } from 'react';
import { Mail, RefreshCw } from 'lucide-react';
import { fetchFromApi } from '@/lib/api';

type Connection = {
  account:string; enabled:boolean; busy:boolean; error:boolean; last_success?:string;
  history?:{months:number;start:string;end:string;status:'queued'|'running'|'done'|'cancelled'|'error';counts:Record<string,number>};
  start?:string; total:number; counts:Record<string,number>;
};
const format=(stamp?:string)=>stamp?new Date(stamp).toLocaleString('es-MX',{timeZone:'America/Mexico_City'}):'Pendiente';
const button='inline-flex items-center gap-2 rounded-lg border border-blue-200 bg-white px-3 py-2 text-sm font-semibold text-blue-800 hover:bg-blue-50 disabled:opacity-50';

export function GmailPilot({refresh}:{refresh:()=>void}){
  const [data,update]=useState<Connection>();
  useEffect(()=>{
    const controller=new AbortController();
    fetchFromApi<Connection>('/contact-gmail',{signal:controller.signal}).then(update).catch(()=>{});
    return ()=>controller.abort();
  },[]);
  if(!data?.account)return null;
  return <div className="flex items-center gap-1">
    <Link className={button} href="/configuracion-mail#contacto"><Mail size={16}/>Gmail · {data.error?'Revisar':data.enabled?'Activo':'Pausado'}</Link>
    <button type="button" className="rounded-lg p-2 text-blue-800 hover:bg-blue-50" title="Actualizar historial" aria-label="Actualizar historial" onClick={refresh}><RefreshCw size={16}/></button>
  </div>;
}

export function GmailSettings({email}:{email?:string}){
  const [access,setAccess]=useState<{eligible:boolean;account:string;can_view?:boolean;reason?:string}>();
  const [data,setData]=useState<Connection>();
  const [months,setMonths]=useState(1);
  const [confirmed,confirmPeriod]=useState(false);
  const [accepted,agree]=useState(false);
  const [busy,setBusy]=useState(false);
  const [error,fail]=useState('');
  const [notice,report]=useState('');
  useEffect(()=>{
    const ctrl=new AbortController();
    async function load(){
      const info=await fetchFromApi<{eligible:boolean;account:string;can_view?:boolean;reason?:string}>('/contact-gmail/availability',{signal:ctrl.signal});
      if(ctrl.signal.aborted)return;
      setAccess(info);
      if(info.eligible)setData(await fetchFromApi<Connection>('/contact-gmail',{signal:ctrl.signal}));
    }
    load().catch(e=>{if(!ctrl.signal.aborted&&e.status!==403)fail('No se pudo consultar el estado de Gmail.');});
    return ()=>ctrl.abort();
  },[email]);
  useEffect(()=>{
    if(!access?.eligible)return;
    const ctrl=new AbortController();
    const timer=setInterval(()=>fetchFromApi<Connection>('/contact-gmail',{signal:ctrl.signal})
      .then(next=>{if(!ctrl.signal.aborted){setData(next);if(!next.busy)report('');}}).catch(()=>{}),6000);
    return ()=>{clearInterval(timer);ctrl.abort();};
  },[access]);
  async function command(operation:'pause'|'resume'|'sync'|'history'){
    setBusy(true);fail('');report('');
    try{
      setData(await fetchFromApi<Connection>('/contact-gmail/'+operation,{method:'POST',
        ...(operation==='history'?{headers:{'Content-Type':'application/json'},body:JSON.stringify({months,confirm:confirmed})}:{})}));
      confirmPeriod(false);
      report(operation==='history'?'':operation==='pause'?'Sincronización pausada.':'Sincronización solicitada. El estado se actualizará automáticamente.');
      agree(false);
    }catch{fail('No se pudo actualizar el estado. Comprueba los permisos de tu cuenta.');}
    finally{setBusy(false);}
  }
  if(!access&&!error)return null;
  const job=data?.history;
  const importing=job?.status==='queued'||job?.status==='running';
  const matches=email?.toLowerCase()===access?.account?.toLowerCase();
  return <section id="contacto" className="scroll-mt-5 rounded-xl bg-white p-6 text-sm leading-6 text-slate-700 shadow lg:col-span-2">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <h2 className="flex items-center gap-2 text-xl font-semibold text-slate-900"><Mail size={20}/>Gmail para Contacto con Clientes</h2>
      <span className={'rounded-full px-3 py-1 text-xs font-semibold '+(data?.enabled&&!data.error?'bg-emerald-50 text-emerald-800':'bg-slate-100 text-slate-700')}>
        {!access?.eligible?'Sin habilitar':!data?'Consultando…':data.error?'Revisar conexión':!data.enabled?'En pausa':data.busy?'Sincronizando':'Activo'}
      </span>
    </div>
    <p className="mt-2">La cuenta remitente permite enviar por SMTP. La sincronización lee correos por IMAP y se activa por separado. Guardar la contraseña o probar el envío no activa la lectura.</p>
    <div className="mt-5 grid gap-6 md:grid-cols-2">
      <div>
        <h3 className="font-semibold text-slate-900">Cómo autorizar tu buzón</h3>
        <ol className="mt-2 list-decimal space-y-2 pl-5">
          <li>Usa tu cuenta corporativa de acceso al CRM <strong className="break-all">{access?.account}</strong>. Si ya está configurada arriba, no tienes que volver a escribir la contraseña.</li>
          <li>Comprueba con el administrador de Google Workspace que tu cuenta admite IMAP y contraseñas de aplicación. Usa solo la clave de aplicación en el formulario de arriba.</li>
          <li>Solicita a Dirección la habilitación de la sincronización de correo de tu cuenta. No envíes contraseñas por correo o chat.</li>
          <li>Una vez habilitada, revisa el alcance aquí y confirma la activación. Puedes pausar la lectura sin interrumpir los envíos del CRM.</li>
        </ol>
      </div>
      <div className="rounded-xl bg-slate-50 p-4">
        <h3 className="font-semibold text-slate-900">Qué se guarda en el CRM</h3>
        <p className="mt-2">Se comprueban encabezados de recibidos y enviados, incluidos los archivados. Se conserva el original con adjuntos solo si el contacto directo coincide con un cliente autorizado de cartera TAIICO.</p>
        <p className="mt-2">Quedan fuera prospectos, mensajes internos, copias de otros administrativos, direcciones ambiguas y correos de cartera mixta sin póliza verificable. La lectura no marca mensajes como leídos.</p>
        <p className="mt-2">La sincronización inicia con siete días y revisa novedades cada cinco minutos. Pausar mantiene lo ya registrado. Para retirar la clave por completo, revócala en Google. Eso también interrumpe los envíos que usan esa clave.</p>
      </div>
    </div>
    {access&&!access.eligible&&<p className="mt-4 rounded-lg bg-blue-50 p-3 text-blue-900">{access.reason||'Solicita a Dirección el permiso de sincronización.'} Puedes consultar la guía sin dar acceso al correo.</p>}
    {data&&<div className="mt-5 space-y-3 border-t border-slate-200 pt-4">
      <div className="grid gap-3 sm:grid-cols-3">
        <div>Última revisión · CDMX<strong className="block">{format(data.last_success)}</strong></div>
        <div>Correos incorporados<strong className="block">{data.total}</strong></div>
        <div>Inicio de sincronización regular · CDMX<strong className="block">{format(data.start)}</strong></div>
      </div>
      {!matches&&<p className="text-amber-800">Configura la misma dirección con la que accedes al CRM.</p>}
      {data.error&&<p role="alert" className="text-red-700">No se completó la lectura. Comprueba la cuenta remitente y el acceso IMAP en Google.</p>}
      {!!data.counts?.oversize&&<p>Se omitieron {data.counts.oversize} mensajes de más de 25 MB en esta revisión.</p>}
      {!data.enabled&&<label className="flex items-start gap-2"><input type="checkbox" checked={accepted} onChange={e=>agree(e.target.checked)} className="mt-1"/>Autorizo la lectura de mi buzón para los fines descritos.</label>}
      <div className="flex flex-wrap items-center gap-3">
        {data.enabled?<><button type="button" className={button} disabled={busy||data.busy} onClick={()=>command('sync')}>Sincronizar ahora</button>
          <button type="button" className={button} disabled={busy} onClick={()=>command('pause')}>Pausar lectura</button></>:
          <button type="button" className={button} disabled={busy||!accepted||!matches} onClick={()=>command('resume')}>Activar lectura</button>}
        {access?.can_view&&<Link href="/contacto" className="font-semibold text-blue-700 hover:underline">Ver Contacto con Clientes</Link>}
      </div>
      {data.enabled&&<div className="rounded-xl border border-blue-100 bg-blue-50/50 p-4">
        <h3 className="font-semibold text-slate-900">Importar historial de Gmail</h3>
        <p className="mt-1">Revisa los correos enviados y recibidos hasta hoy. Se conserva la fecha original de cada mensaje y se evitan duplicados. Puedes cerrar esta página mientras se procesa.</p>
        <div className="mt-3 flex flex-wrap items-end gap-3">
          <label className="font-medium">Periodo
            <select className="mt-1 block rounded-lg border border-slate-300 bg-white px-3 py-2" value={months}
              disabled={busy||importing} onChange={e=>{setMonths(Number(e.target.value));confirmPeriod(false);}}>
              {Array.from({length:12},(_,i)=><option key={i} value={i+1}>{i===0?'Último mes':i===11?'Últimos 12 meses (1 año)':`Últimos ${i+1} meses`}</option>)}
            </select>
          </label>
          <button type="button" className="rounded-lg bg-blue-700 px-4 py-2 font-semibold text-white hover:bg-blue-800 disabled:opacity-50"
            disabled={busy||importing||!confirmed||!matches} onClick={()=>command('history')}>{importing?'Importando…':'Importar historial'}</button>
        </div>
        {!importing&&<label className="mt-3 flex items-start gap-2">
          <input type="checkbox" className="mt-1" disabled={busy||!matches} checked={confirmed} onChange={e=>confirmPeriod(e.target.checked)}/>
          <span>Autorizo la lectura de <strong className="break-all">{data.account}</strong> y compartir en el expediente los correos elegibles del periodo, incluidos los ya registrados. Los operadores autorizados verán el contenido. Solo yo podré descargar el original con adjuntos.</span>
        </label>}
        {importing&&<p className="mt-2">Pausar lectura cancela esta importación y conserva los correos ya incorporados.</p>}
      </div>}
      {job&&<div role="status" className="rounded-lg bg-slate-50 p-3">
        <strong>{{queued:'Importación solicitada',running:'Importación en curso',done:'Importación completada',cancelled:'Importación cancelada',error:'Importación interrumpida. Revisa la conexión y vuelve a intentarlo.'}[job.status]}</strong>
        <p>Del {format(job.start)} al {format(job.end)} · CDMX</p>
        <p>{job.counts.checked||0} revisados · {job.counts.saved||0} nuevos · {job.counts.duplicate||0} duplicados · {job.counts.excluded||0} fuera de alcance</p>
        {!!job.counts.oversize&&<p>Se omitieron {job.counts.oversize} mensajes de más de 25 MB.</p>}
      </div>}
      {notice&&<p role="status">{notice}</p>}
    </div>}
    {error&&<p role="alert" className="text-red-700">{error}</p>}
  </section>;
}
