'use client';
export function fieldName(key:string){
  return key==='direccion'?'Dirección':key.replaceAll('_',' ');
}
export type Report = {
  remaining?:number;unresolved?:string[];revision?:number; reference?:string; manual?:boolean;
  records:{id?:string;doc:string;names:string[];status:string;fields:Record<string,{value:string;page:number}[]>}[];
  results:{name:string;status:string;detail:string;source?:string;evidence:{doc:string;key:string;page:number;value:string}[]}[];
};
const captions:Record<string,string>={pending:'Pendiente',unknown:'Versión desconocida',ambiguous:'Varias versiones coinciden',unconfigured:'Sin formato configurado',unread:'Lectura pendiente',pass:'Cumple',error:'Error',warning:'Aviso',review:'Revisión manual',skip:'No aplica'};
export const docs:Record<string,string>={sud:'SUD',proof:'Comprobante de domicilio',quote:'Cotización',letter:'Carta Firma SUD',id:'Identificación',other:'Adicionales'};
export function RuleResults({report,files=[]}:{report:Report;files?:{id:string;name:string}[]}) {
  return <section className="min-w-0 space-y-3 rounded-2xl border border-slate-200 bg-white p-5 text-sm text-slate-900">
    <h3 className="font-semibold">{report.revision?'Reglas de Mesa · versión '+report.revision:report.remaining!==undefined?'Validaciones de Mesa':'Resultado de la prueba'}</h3>
    {!!report.remaining&&<p>Faltan {report.remaining} datos por revisar en el expediente.</p>}
    {!!report.unresolved?.length&&<p className="text-amber-800">Lectura pendiente o parcial · {report.unresolved.map(id=>files.find(f=>f.id===id)?.name||'Documento').join(', ')}</p>}
    {report.reference && <p>Fecha de recepción · {report.reference}</p>}
    {report.records.map((r,i)=><details key={i} open={!report.revision} className="rounded-lg border border-slate-200 p-3">
      <summary className="cursor-pointer break-words">{files.find(d=>d.id===r.id)?.name || docs[r.doc]} · {r.status==='matched'?r.names[0]:[captions[r.status],...r.names].join(' · ')}</summary>
      {Object.entries(r.fields).map(([k,v])=><div key={k} className="mt-2 break-words border-t border-slate-100 pt-2"><strong>{fieldName(k)}</strong> · {v.map(x=>x.value+' (pág. '+x.page+')').join(' / ')||'Sin lectura'}</div>)}
    </details>)}
    {report.results.map((r,i)=><div key={i} className={'rounded-xl p-3 '+(r.status==='error'?'bg-red-50 text-red-900':r.status==='pass'?'bg-emerald-50 text-emerald-900':r.status==='skip'?'bg-slate-50':'bg-amber-50 text-amber-950')}>
      <strong>{captions[r.status]} · {r.name}</strong>
      <p>{files.find(f=>f.id===r.source)?.name} {r.detail}</p>
      {r.evidence.map((v,j)=><p key={j} className="mt-1 break-words text-xs">{docs[v.doc]} · pág. {v.page} · {fieldName(v.key)} · {v.value}</p>)}
    </div>)}
  </section>;
}
