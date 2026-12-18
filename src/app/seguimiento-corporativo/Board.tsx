'use client';

import { useState, type FormEvent } from 'react';
import { ArrowLeft, ArrowRight, Plus, Landmark, Users, Briefcase, X } from 'lucide-react';
import { fetchFromApi } from '@/lib/api';

const path = '/seguimiento-corporativo';
const kinds = ['Asamblea de accionistas', 'Consejo familiar', 'Consejo de administración'] as const;
const icons = [Landmark, Users, Briefcase];
const guides = {
  'Propiedad y resultados': [
    'Revisar los resultados del ejercicio y los acuerdos anteriores.',
    '¿Qué parte de las utilidades queremos reinvertir y qué parte distribuir?',
    '¿Qué decisiones reservamos a los accionistas y cuáles delegamos a la dirección?',
    'Registrar las resoluciones, los votos y la fecha de seguimiento.',
  ],
  'Propósito familiar': [
    '¿Por qué fundamos Taiico y qué queremos conservar para la siguiente generación?',
    'Escuchar qué espera cada persona como familiar, accionista y colaborador.',
    '¿Cómo distinguimos el pago por trabajar de los beneficios de ser propietario?',
    'Acordar una regla de participación familiar y cuándo revisarla.',
  ],
  'Dirección y continuidad': [
    'Revisar indicadores, riesgos y decisiones pendientes.',
    '¿Qué decisiones dependen de una sola persona? Definir quién puede asumirlas.',
    'Definir facultades, información necesaria y rendición de cuentas.',
  ],
  'Conversación difícil': [
    '¿Qué ocurrió y qué interpretó cada persona? Separar hechos de supuestos.',
    'Antes de responder, resumir la postura del otro y pedirle que la confirme.',
    '¿Qué tendría que cambiar para que aceptáramos otra solución?',
    'Anotar coincidencias, desacuerdos y el próximo paso.',
  ],
  'Sucesión': [
    'Separar el relevo en la dirección de la transmisión de la propiedad.',
    '¿Qué experiencia y resultados necesita demostrar quien asuma cada función?',
    'Definir una responsabilidad a transferir, un mentor y una fecha de revisión.',
    '¿Quién tomaría decisiones ante una ausencia imprevista?',
  ],
  'Diagnóstico anual': [
    '¿Qué cambió en la familia, los socios y la complejidad de la operación?',
    '¿Qué órganos se reunieron y qué acuerdos se cumplieron?',
    'Revisar las reglas de ingreso, remuneración y evaluación de familiares.',
    '¿Qué información falta para decidir y cómo resolvemos las diferencias?',
    'Revisar la autonomía del equipo y el avance del relevo generacional.',
    'Elegir una mejora para el siguiente ejercicio y asignar responsable.',
  ],
};
const templates = Object.values(guides);
type Agreement = { task: string; owner: string; due: string; done: boolean };
export type Meeting = {
  id?: string; version?: number; year: number; kind: typeof kinds[number]; title: string;
  day: string | null; status: string; agenda: string; minutes: string; link: string | null;
  agreements: Agreement[];
};
const field = 'mt-1 block w-full rounded-lg border border-slate-300 bg-white p-2 text-sm font-normal text-slate-900';
const primary = 'rounded-lg bg-blue-900 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800 disabled:opacity-50';
const dateLabel = (day: string) => new Date(day+'T12:00:00').toLocaleDateString('es-MX',{day:'numeric',month:'short',year:'numeric'});

export default function Board({initial}: {initial: Meeting[]}) {
  const today = new Date().toLocaleDateString('sv-SE',{timeZone:'America/Mexico_City'});
  const [year,setYear] = useState(Number(today.slice(0,4)));
  const [rows,setRows] = useState(initial);
  const [draft,setDraft] = useState<Meeting|null>(null);
  const [busy,setBusy] = useState(false);
  const [error,setError] = useState('');
  const list = rows.filter(m=>m.year===year).sort((a,b)=>(a.day||'9999').localeCompare(b.day||'9999'));
  const open = rows.flatMap(m=>m.status==='Cancelada'?[]:m.agreements.filter(a=>!a.done).map(a=>({m,a})))
    .sort((x,y)=>x.a.due.localeCompare(y.a.due));
  function edit(m:Meeting|null){setError('');setDraft(m);}
  function start(i:number){
    edit({year,kind:kinds[i],title:i===0?'Asamblea anual de Taiico '+year:kinds[i],status:'Por programar',
      day:null,agenda:templates[i].join('\n'),minutes:'',link:null,agreements:[]});
  }
  function patch(data:Partial<Meeting>){if(draft)setDraft({...draft,...data});}
  function change(i:number,data:Partial<Agreement>){
    patch({agreements:draft!.agreements.map((a,j)=>j===i?{...a,...data}:a)});
  }
  async function save(event:FormEvent){
    event.preventDefault();
    if(!draft||busy)return;
    setBusy(true); setError('');
    const {id,...body}=draft;
    try{
      const saved=await fetchFromApi<Meeting>(id?path+'/'+id:path,{
        method:id?'PUT':'POST', headers:{'Content-Type':'application/json'},body:JSON.stringify(body)
      });
      setRows(prev=>[...prev.filter(m=>m.id!==saved.id),saved]);
      setYear(saved.year); edit(null);
    }catch(e){
      setError(e instanceof Error && !e.message.includes('[{')?e.message:'Revisa los campos y el enlace HTTPS del acta.');
    }finally{setBusy(false);}
  }
  return <div className="h-full overflow-y-auto bg-slate-50 text-slate-900">
    <div className="mx-auto max-w-6xl space-y-6 p-4 md:p-8">
      <header className="flex flex-wrap items-center justify-between gap-4">
        <div><p className="text-xs font-bold uppercase tracking-widest text-teal-700">Taiico · Empresa familiar</p>
          <h1 className="mt-1 text-2xl font-bold sm:text-3xl">Seguimiento corporativo</h1></div>
        <div className="flex items-center gap-3 rounded-xl border border-slate-200 bg-white p-2">
          <button aria-label="Ejercicio anterior" disabled={year<=1900} onClick={()=>setYear(year-1)}><ArrowLeft size={18}/></button>
          <strong>Ejercicio {year}</strong>
          <button aria-label="Ejercicio siguiente" disabled={year>=2200} onClick={()=>setYear(year+1)}><ArrowRight size={18}/></button>
        </div>
      </header>
      <div className="grid gap-3 md:grid-cols-3">{kinds.map((kind,i)=>{
        const Icon=icons[i];
        const meetings=list.filter(m=>m.kind===kind && m.status!=='Cancelada');
        return <section key={kind} className="rounded-xl border border-slate-200 bg-white p-5">
          <Icon className="mb-3 text-teal-700"/><h2 className="font-semibold">{kind}</h2>
          <p className="mb-4 mt-1 text-sm text-slate-500">{meetings.length?meetings.filter(m=>m.status==='Celebrada').length+' de '+meetings.length+' celebradas':i===0?'Sin asamblea registrada':'Sin sesiones registradas'}</p>
          <button onClick={()=>start(i)} className="flex items-center gap-1 text-sm font-semibold text-blue-900"><Plus size={16}/>{i===0?'Registrar asamblea':'Registrar sesión'}</button>
        </section>;
      })}</div>
      <div className="grid gap-6 lg:grid-cols-[3fr_2fr]">
        <section><h2 className="mb-3 text-lg font-semibold">Reuniones del ejercicio</h2>
          {!list.length && <p className="rounded-xl border border-dashed border-slate-300 p-6 text-sm text-slate-600">Registra la asamblea anual para preparar el orden del día. Puedes definir la fecha después.</p>}
          {list.map(m=><article key={m.id} className="mb-3 rounded-xl border border-slate-200 bg-white p-4">
            <div className="flex flex-wrap justify-between gap-2 text-xs text-slate-600"><span>{m.kind}</span><span className="font-semibold text-teal-800">{m.status}</span></div>
            <button className="my-2 block w-full break-words text-left font-bold text-blue-900 hover:underline" onClick={()=>edit(m)}>{m.title}</button>
            <p className="text-sm text-slate-600">{m.day?dateLabel(m.day):'Sin fecha'} · {m.agreements.length} acuerdos</p>
            <div className="mt-3 flex gap-4 text-sm font-semibold text-blue-800">
              <button onClick={()=>edit(m)}>Ver y editar</button>
              {m.link && <a href={m.link} target="_blank" rel="noreferrer">Abrir acta ↗</a>}
              {year<2200 && <button onClick={()=>edit({...m,id:undefined,version:undefined,year:year+1,title:m.title.replace(String(year),String(year+1)),day:null,status:'Por programar',minutes:'',link:null,agreements:[]})}>Preparar {year+1}</button>}
            </div>
          </article>)}
        </section>
        <section><h2 className="mb-3 text-lg font-semibold">Acuerdos pendientes · {open.length}</h2>
          <div className="divide-y divide-slate-100 rounded-xl border border-slate-200 bg-white px-4 text-sm">
            {!open.length && <p className="py-4 text-slate-500">Sin pendientes en ningún ejercicio.</p>}
            {open.map(({a,m},i)=><button key={i} onClick={()=>edit(m)} className="block w-full break-words py-4 text-left">
              <span className={a.due<today?'font-bold text-red-700':'text-teal-700'}>{a.due<today?'Vencido · ':''}{dateLabel(a.due)}</span> · {a.owner}
              <strong className="my-1 block">{a.task}</strong><span className="text-slate-500">{m.title} · {m.year}</span>
            </button>)}
          </div>
        </section>
      </div>
    </div>
    {draft && <div className="fixed inset-0 z-[100] overflow-y-auto bg-slate-950/50 p-2 md:p-6">
      <form onSubmit={save} role="dialog" aria-modal="true" aria-label={draft.kind} className="mx-auto max-w-3xl space-y-4 rounded-xl bg-white p-5 text-sm font-medium shadow-lg">
        <h2 className="text-xl font-bold">{draft.kind} · {draft.year}</h2>
        <label className="block">Nombre de la reunión<input className={field} required maxLength={180} value={draft.title} onChange={e=>patch({title:e.target.value})}/></label>
        <div className="grid gap-3 sm:grid-cols-2">
          <label>Fecha<input className={field} type="date" required={['Programada','Celebrada'].includes(draft.status)} value={draft.day||''} onChange={e=>patch({day:e.target.value||null,status:draft.status==='Por programar'&&e.target.value?'Programada':draft.status})}/></label>
          <label>Estado<select className={field} value={draft.status} onChange={e=>patch({status:e.target.value})}>{['Por programar','Programada','Celebrada','Cancelada'].map(s=><option key={s}>{s}</option>)}</select></label>
        </div>
        <label className="block">Añadir preguntas de empresa familiar<select className={field} value="" onChange={e=>patch({agenda:[draft.agenda,...templates[Number(e.target.value)]].filter(Boolean).join('\n')})}>
          <option disabled value="">Elegir guía…</option>{Object.keys(guides).map((g,i)=><option key={g} value={i}>{g}</option>)}
        </select></label>
        <label className="block">Orden del día<textarea className={field} rows={5} maxLength={8000} value={draft.agenda} onChange={e=>patch({agenda:e.target.value})}/></label>
        <label className="block">Asistentes y resoluciones<textarea className={field} rows={3} maxLength={16000} value={draft.minutes} onChange={e=>patch({minutes:e.target.value})}/></label>
        <label className="block">Enlace privado al acta<input className={field} type="url" pattern="https://.*" placeholder="https://…" value={draft.link||''} onChange={e=>patch({link:e.target.value||null})}/></label>
        <p className="text-xs font-normal text-slate-500">El archivo conserva sus permisos de origen. Revisa quién tiene acceso antes de enlazarlo.</p>
        <h3 className="font-bold">Acuerdos</h3>
        {draft.agreements.map((a,i)=><div key={i} className="space-y-2 rounded-lg bg-slate-50 p-3">
          <label>Compromiso<input className={field} required maxLength={600} value={a.task} onChange={e=>change(i,{task:e.target.value})}/></label>
          <div className="grid gap-3 sm:grid-cols-2">
            <label>Responsable<input className={field} required maxLength={120} value={a.owner} onChange={e=>change(i,{owner:e.target.value})}/></label>
            <label>Vencimiento<input className={field} required type="date" value={a.due} onChange={e=>change(i,{due:e.target.value})}/></label>
          </div>
          <div className="flex justify-between"><label><input type="checkbox" checked={a.done} onChange={e=>change(i,{done:e.target.checked})}/> Cumplido</label>
            <button type="button" className="flex items-center text-red-700" onClick={()=>patch({agreements:draft.agreements.filter((_,j)=>j!==i)})}><X size={14}/>Quitar</button></div>
        </div>)}
        <button type="button" className="text-blue-800" onClick={()=>patch({agreements:[...draft.agreements,{task:'',owner:'',due:'',done:false}]})}>+ Añadir acuerdo</button>
        {error && <p role="alert" className="text-red-700">{error}</p>}
        <div className="flex justify-end gap-5 border-t border-slate-200 pt-4">
          <button type="button" disabled={busy} onClick={()=>edit(null)}>Cancelar</button>
          <button className={primary} disabled={busy}>{busy?'Guardando…':'Guardar reunión'}</button>
        </div>
      </form>
    </div>}
  </div>;
}
