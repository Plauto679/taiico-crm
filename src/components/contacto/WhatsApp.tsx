'use client';

import { useEffect, useState } from 'react';
import { MessageCircle } from 'lucide-react';
import { fetchFromApi } from '@/lib/api';

type Status = { pending: string[]; test: boolean; sending: boolean; sender: string };
const base='/communications/whatsapp/';
const button='rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm font-semibold text-emerald-900 disabled:opacity-50';

export function WhatsAppStatus(){
  const [state,set]=useState<Status>();
  const [open,toggle]=useState(false);
  useEffect(()=>{
    const ctrl=new AbortController();
    fetchFromApi<Status>(base+'status',{signal:ctrl.signal}).then(set).catch(()=>{});
    return ()=>ctrl.abort();
  },[]);
  if(!state)return null;
  return <div className="contents">
    <button className={button+' inline-flex items-center gap-2'} aria-expanded={open} onClick={()=>toggle(!open)}>
      <MessageCircle size={16}/>WhatsApp · {state.pending.length?'Por configurar':state.test?'Pruebas':'Configurado'}
    </button>
    {open&&<div className="order-last w-full rounded-xl border border-slate-200 bg-slate-50 p-4 text-sm leading-6">
      <strong>Línea general de TAIICO {state.sender}</strong>
      <p>Solo se incluyen clientes identificados de cartera directa. Los chats personales de los administrativos quedan fuera.</p>
      {state.pending.length>0&&<ul className="list-inside list-disc">{state.pending.map(p=><li key={p}>{p}</li>)}</ul>}
      <p>{state.sending&&!state.pending.length?'Respuestas con autorización dentro de las 24 horas del mensaje recibido.':'Envíos deshabilitados.'}</p>
    </div>}
  </div>;
}

type Message={can_reply?:boolean;id:string;direction:string;username:string|null;mine?:boolean;media?:boolean;kind?:string;notes:string;occurred_at:string|null};
export function WhatsAppActions({row,refresh}:{row:Message;refresh:()=>void}){
  const [mode,choose]=useState('');
  const [text,write]=useState('');
  const [consent,accept]=useState(false);
  const [busy,wait]=useState(false);
  const [error,report]=useState('');
  const [request,renew]=useState(()=>crypto.randomUUID());
  const url=base+row.id+'/';
  const [recent]=useState(()=>row.occurred_at&&Date.now()-Date.parse(row.occurred_at)<86400000);
  async function run(action:string){
    wait(true);report('');
    try{
      await fetchFromApi(url+action,{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify(action==='reply'?{text,consent,request_id:request}:action==='transcript'?{text}:{})});
      choose('');write('');accept(false);renew(crypto.randomUUID());refresh();
    }catch(e){report(e instanceof Error?e.message:'No se pudo guardar.');}
    finally{wait(false);}
  }
  if(row.direction!=='Entrante')return null;
  return <div className="mt-3 flex flex-wrap items-center gap-2">
    {row.media&&<a href={'/api'+url+'media'} download className="font-semibold text-blue-700">Descargar adjunto</a>}
    {!row.username&&<button className={button} disabled={busy} onClick={()=>run('claim')}>Tomar mensaje</button>}
    {row.mine&&!mode&&<>
      {!row.can_reply?<span className="text-slate-500">Envíos de WhatsApp desactivados</span>:recent?<button className={button} onClick={()=>choose('reply')}>Responder por WhatsApp</button>:<span>Ventana de respuesta cerrada.</span>}
      {row.kind==='audio'&&<button className={button} onClick={()=>{choose('transcript');write(row.notes);}}>Transcribir audio</button>}
    </>}
    {mode&&<div className="w-full space-y-3">
      <textarea className="w-full rounded-lg border p-3" placeholder={mode==='reply'?'Respuesta al cliente':'Transcripción manual'} value={text} maxLength={mode==='reply'?4096:30000} onChange={e=>write(e.target.value)}/>
      {mode==='reply'&&<label className="block"><input type="checkbox" checked={consent} onChange={e=>accept(e.target.checked)}/> Confirmo la autorización del cliente para recibir esta respuesta.</label>}
      <button className={button} disabled={busy||!text.trim()||(mode==='reply'&&!consent)} onClick={()=>run(mode)}>{mode==='reply'?'Enviar respuesta':'Guardar transcripción'}</button>
      <button className="ml-3" disabled={busy} onClick={()=>{choose('');write('');accept(false);report('');}}>Cancelar</button>
    </div>}
    {error&&<p className="w-full text-red-700" role="alert">{error}</p>}
  </div>;
}
