'use client';

import { useEffect, useRef, useState } from 'react';
import { Bot, Download, RefreshCw, X } from 'lucide-react';
import { auditLabels as labels } from '@/lib/audit-status';
import { fetchFromApi } from '@/lib/api';
import type { PendingRow } from '@/lib/types/pendientes';
import { exportToExcel } from '@/lib/utils/export';

const endpoint = '/expedientes-auditoria';
const colors = {
  complete:'bg-emerald-50 text-emerald-800', review:'bg-amber-50 text-amber-900',
  empty:'bg-red-50 text-red-800', unknown:'bg-slate-100 text-slate-700',
};
type Result = {
  state: keyof typeof labels; count: number | null; missing: string[]; present: string[];
  issues: string[]; detected: string[]; methods: string[];
};
type Source = 'emision-servicios' | 'siniestros';
type Entry = { filter_owner?:string; reference?:string; row: number | null; folder: string | null; owner: string; client: string; policy: string; result: Result };
type Report = { source:Source; at: string | null; weeks: string[]; records: Entry[]; running: boolean; queued: boolean; failed: boolean };
export type Audit = { owner?:string; at: string | null; result: Result };
const stamp = (at: string | null) => at ? new Date(at).toLocaleString('es-MX', {dateStyle:'medium',timeStyle:'short',timeZone:'America/Mexico_City'}) : 'Sin corte';
const pending = (report?: Report) => report?.queued || report?.running;
export const auditLabel = (item?: Audit) => item ? labels[item.result.state] : '—';

export function useExpedientes(rows: PendingRow[], source:Source) {
  const [data,setData] = useState<Report>();
  const [error,setError] = useState(false);
  const [revision,setRevision] = useState(0);
  const refresh = () => setRevision(n => n+1);
  useEffect(() => {
    let active = true;
    let timer: number;
    async function query() {
      try {
        const next = await fetchFromApi<Report>(endpoint+'?source='+source);
        if (active) {
          setData(next); setError(false);
          timer = window.setTimeout(query,pending(next) ? 15000 : 300000);
        }
      } catch {
        if (active) { setError(true); setData(undefined); timer = window.setTimeout(query,60000); }
      }
    }
    void query();
    return () => { active = false; window.clearTimeout(timer); };
  },[rows,revision,source]);
  return {data:data?.source===source ? data : undefined,error,refresh,source};
}

export function forRow(data: Report | undefined, row: PendingRow): Audit | undefined {
  const item = data?.records.find(e => e.row===row.source_row && (row.folder_id || null)===e.folder);
  return item && data ? {at:data.at,result:item.result,owner:item.filter_owner || item.owner?.toLowerCase()} : undefined;
}

export function Signal({item}:{item?:Audit}) {
  if (!item) return <span className="text-slate-400">—</span>;
  const r = item.result;
  return <span title={[stamp(item.at),...r.missing,...r.issues].join(' · ')} className={'inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-1 text-xs font-semibold '+colors[r.state]}>
    <span className="h-2 w-2 rounded-full bg-current"/>{labels[r.state]}
  </span>;
}

export function Evidence({item}:{item:Audit}) {
  const r=item.result;
  return <section className="my-3 space-y-2 rounded-xl border border-slate-200 bg-slate-50 p-4 text-sm text-slate-800">
    <div className="flex flex-wrap items-center gap-2"><Bot size={18}/><strong>Auditor de expedientes</strong><Signal item={item}/>
      <span className="text-xs text-slate-600">{stamp(item.at)} {r.count!==null && ' · '+r.count+' archivos'} {r.methods.join(' · ')}</span></div>
    {!!r.present.length && <p><b>Detectado</b> · {r.present.join(', ')}</p>}
    {!!r.missing.length && <p className="text-amber-900"><b>Sin identificar</b> · {r.missing.join(', ')}</p>}
    {!!r.detected.length && <p><b>Póliza en los archivos</b> · {r.detected.join(', ')}</p>}
    {r.issues.map(x => <p key={x} className="font-medium">{x}</p>)}
    <p className="text-xs text-slate-600">Lectura automática del último corte. Confirma los documentos, firmas y excepciones antes de pedir correcciones.</p>
  </section>;
}

export function AuditReport({source,data,error,canRun,refresh,close,open}:{
  source:Source; data?:Report; error:boolean; canRun:boolean; refresh:()=>void; close:()=>void; open:(entry:Entry)=>void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [week,setWeek] = useState('');
  const [snapshot,setSnapshot] = useState<Report>();
  const [owner,setOwner] = useState('');
  const [failure,setFailure] = useState('');
  const [busy,setBusy] = useState(false);
  const [all,setAll] = useState(false);
  useEffect(()=>{dialog.current?.showModal();},[]);
  useEffect(()=>{
    if(!week) return;
    let active=true;
    fetchFromApi<Report>(endpoint+'?source='+source+'&week='+encodeURIComponent(week)).then(report=>{
      if(active) setSnapshot(report);
    }).catch(()=>{if(active) setFailure('No se pudo consultar el corte.');});
    return ()=>{active=false;};
  },[week,source]);
  const report = week ? snapshot : data;
  const records = report?.records || [];
  const owners = [...new Set(records.map(r=>r.owner))];
  const visible = records.filter(e=>(!owner || e.owner===owner) && (all || e.result.state!=='complete'));
  const groups = [...new Set(visible.map(e=>e.owner))];
  async function run() {
    setBusy(true); setFailure('');
    try {
      await fetchFromApi(endpoint+'/revisar',{method:'POST'});
      setWeek(''); refresh();
    } catch { setFailure('No se pudo solicitar la revisión.'); }
    finally { setBusy(false); }
  }
  function download() {
    exportToExcel(visible.map(e=>({
      Responsable:e.owner,...(source==='siniestros'?{'Fila':e.row,'Folio DCN o Titán':e.reference,'Contratante o asegurado':e.client}:{Contratante:e.client}),'Póliza CRM':e.policy,'Póliza detectada':e.result.detected.join(', '),
      Integración:labels[e.result.state],Archivos:e.result.count??'Sin verificar',
      'Sin identificar':e.result.missing.join(', '),Observaciones:e.result.issues.join(' · '),
      Detectado:e.result.present.join(', '),Corte:stamp(report?.at??null),
      Expediente:e.folder?'https://drive.google.com/drive/folders/'+e.folder:'',
    })), 'Expedientes-'+source+'-'+(week || report?.at?.slice(0,10) || 'actual')+'.xlsx',['Expediente']);
  }
  return <dialog ref={dialog} onCancel={close} className="m-auto max-h-[92dvh] w-[min(96vw,980px)] rounded-2xl bg-white text-sm text-slate-800 shadow-2xl backdrop:bg-slate-950/50" aria-labelledby="audit-title">
    <div className="space-y-4 p-5 sm:p-7">
      <header className="flex items-start justify-between gap-2"><div>
        <h2 id="audit-title" className="text-xl font-bold">Auditor de expedientes</h2>
        <p className="mt-1 text-slate-600">{source==='siniestros'?'Siniestros':'Emisiones de Vida y GMM'} · Reporte semanal los lunes a las 8:00, hora de CDMX.</p>
      </div><button aria-label="Cerrar auditoría" onClick={close}><X/></button></header>
      <div className="flex flex-wrap items-center gap-2">
        <select aria-label="Corte" value={week} onChange={e=>{setSnapshot(undefined);setOwner('');setWeek(e.target.value);setAll(false);setFailure('');}} className="max-w-full rounded-lg border border-slate-300 p-2">
          <option value="">Auditoría actual</option>{data?.weeks.map(w=><option key={w} value={w}>Semana del {w}</option>)}
        </select>
        <select aria-label="Responsable" value={owner} onChange={e=>setOwner(e.target.value)} className="max-w-full rounded-lg border border-slate-300 p-2">
          <option value="">Todos los responsables</option>{owners.map(o=><option key={o}>{o}</option>)}
        </select>
        {canRun && <button disabled={busy || pending(data)} onClick={run} className="inline-flex items-center gap-2 rounded-lg border border-blue-200 px-3 py-2 font-semibold text-blue-800 disabled:opacity-50"><RefreshCw size={16}/>Revisar ahora</button>}
        <button disabled={!visible.length} onClick={download} className="inline-flex items-center gap-2 rounded-lg bg-blue-700 px-3 py-2 font-semibold text-white disabled:opacity-50"><Download size={16}/>Descargar Excel</button>
      </div>
      {(error || failure || data?.failed) && <p role="alert" className="text-red-800">{failure || 'No se pudo actualizar la auditoría. Comprueba la fecha del último corte.'} <button className="underline" onClick={refresh}>Actualizar</button></p>}
      {pending(data) && <p role="status" className="rounded-lg bg-blue-50 p-3 text-blue-900">Revisión solicitada. Los resultados anteriores seguirán visibles mientras se procesan los archivos.</p>}
      {report ? <>
        <div className="flex flex-wrap items-center gap-3 text-slate-600"><span>Corte · {stamp(report.at)}</span>
          {!week && <label className="flex items-center gap-2"><input type="checkbox" checked={all} onChange={e=>setAll(e.target.checked)}/>Incluir completos</label>}
        </div>
        <div className="flex flex-wrap gap-2">{(Object.keys(labels) as Result['state'][]).filter(s=>s!=='complete'||!week).map(s=>
          <span key={s} className={'rounded-lg px-3 py-2 font-semibold '+colors[s]}>{labels[s]} · {records.filter(e=>(!owner||e.owner===owner)&&e.result.state===s).length}</span>)}</div>
        <p className="text-xs text-slate-600">Incluye trámites históricos y concluidos. Vacío indica una carpeta consultada sin archivos. Sin verificar requiere validar el vínculo, permisos o lectura. El análisis no certifica firmas.{source==='siniestros' && ' Se usan los requisitos de Mesa cuando están disponibles. En los demás casos, el finiquito se revisa al registrar el pago.'}</p>
        {!visible.length && <p>{report.at?'No hay casos para este filtro.':'Aún no hay un corte disponible.'}</p>}
        {groups.map(group=><section key={group}>
          <h3 className="break-all rounded-lg bg-slate-100 px-3 py-2 font-semibold">{group} · {visible.filter(e=>e.owner===group).length}</h3>
          {visible.filter(e=>e.owner===group).map((e,i)=><div key={i} className="grid items-start gap-3 border-b border-slate-100 px-3 py-4 sm:grid-cols-[1fr_130px_1.5fr]">
            <div><button disabled={!e.row} onClick={()=>open(e)} className="text-left font-semibold text-blue-800 hover:underline disabled:text-slate-600">{e.client || 'Sin contratante'}</button>
              <p className="mt-1 text-xs text-slate-600">{source==='siniestros' && e.reference && 'Folio '+e.reference+' · '}{e.policy || 'Sin póliza capturada'}{e.row?' · Fila '+e.row:''}</p></div>
            <div><Signal item={{at:report.at,result:e.result}}/><p className="mt-1 text-xs text-slate-600">{e.result.count!==null && e.result.count+' archivos'}</p></div>
            <div className="space-y-1">{!!e.result.missing.length && <p>Sin identificar · {e.result.missing.join(', ')}</p>}
              {e.result.issues.map(x=><p key={x}>{x}</p>)}{!!e.result.detected.length && <p className="text-xs text-slate-600">Póliza detectada · {e.result.detected.join(', ')}</p>}</div>
          </div>)}
        </section>)}
      </> : !failure && !error && <p>Cargando reporte…</p>}
    </div>
  </dialog>;
}
