'use client';
import { useEffect, useRef, useState } from 'react';
import { EvidenceReview, EvidenceCandidate, ReviewDecision } from './EvidenceReview';

export type DocumentExtraction = { document_sha256: string; document_id: string; document_name: string; revision: number; notice: string; used_ocr: boolean; partial?: boolean; page_errors?: { page: number; error: string }[]; pages: { page: number; text: string; method: string; partial: boolean }[]; candidates: EvidenceCandidate[] };
export type SavedEvidenceReview = { candidate_id: string; decision: string; role: string; person: string; value: string; reason: string; actor: string; at: string };
const labels: Record<string,string> = { rfc:'RFC',curp:'CURP',email:'Correo electrónico',phone:'Teléfono',given_names:'Nombre(s)',paternal_surname:'Apellido paterno',maternal_surname:'Apellido materno',birth_date:'Fecha de nacimiento',legal_name:'Razón social',postal_code:'Código postal',street:'Calle',exterior_number:'Número exterior',interior_number:'Número interior',country:'País',state:'Estado',identification_number:'Número de identificación' };
function PageImage({ url, page, zoom }: { url:string; page:number; zoom:number }) {
    const [state,setState]=useState('loading');
    return <>{state==='loading' && <p role="status" className="p-3 text-sm">Cargando página original…</p>}{state==='error' && <p role="alert" className="p-3 text-sm text-red-800">No se pudo cargar la imagen. Comprueba tu conexión o vuelve a leer el documento; podría haber cambiado de versión.</p>}
        {/* Native image keeps the authenticated cookie and avoids a public image optimizer. */}
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={url} alt={`Página original ${page}`} onLoad={()=>setState('loaded')} onError={()=>setState('error')} style={{width:`${zoom}%`,maxWidth:'none',display:state==='error'?'none':undefined}} />
    </>;
}
export function DocumentEvidenceWorkspace({ caseId, extraction, reviews, disabled, onReview }: { caseId:string; extraction:DocumentExtraction; reviews:SavedEvidenceReview[]; disabled:boolean; onReview:(decision:ReviewDecision)=>void }) {
    const [page,setPage]=useState(extraction.pages[0]?.page || 1);
    const [zoom,setZoom]=useState(100);
    const [expanded,setExpanded]=useState(false);
    const [selected,setSelected]=useState('');
    const expandButton=useRef<HTMLButtonElement>(null);
    const closeButton=useRef<HTMLButtonElement>(null);
    const panel=useRef<HTMLElement>(null);
    useEffect(()=>{
        if(!expanded)return;
        const previousOverflow=document.body.style.overflow;
        document.body.style.overflow='hidden'; closeButton.current?.focus();
        function key(e:KeyboardEvent){
            if(e.key==='Escape'){setExpanded(false);expandButton.current?.focus();}
            if(e.key==='Tab'){
                const nodes=Array.from(panel.current?.querySelectorAll<HTMLElement>('button:not([disabled]),a[href],input:not([disabled]),select:not([disabled]),textarea:not([disabled]),summary') || []);
                const first=nodes[0],last=nodes[nodes.length-1];
                if(e.shiftKey && document.activeElement===first){e.preventDefault();last?.focus();}
                else if(!e.shiftKey && document.activeElement===last){e.preventDefault();first?.focus();}
            }
        }
        document.addEventListener('keydown',key);return()=>{document.body.style.overflow=previousOverflow;document.removeEventListener('keydown',key);};
    },[expanded]);
    const base=`/api/mesa-control/cases/${caseId}/documents/${extraction.document_id}`;
    const url=`${base}/pages/${page}/image?sha256=${encodeURIComponent(extraction.document_sha256)}`;
    const current=extraction.pages.find(p=>p.page===page);
    const fields=extraction.candidates.filter(c=>c.page===page);
    function changePage(value:number){setPage(value);setSelected('');setZoom(100);}
    return <section ref={panel} role={expanded?'dialog':undefined} aria-modal={expanded || undefined} aria-label="Revisión visual del documento" className={expanded?'fixed inset-2 z-[100] overflow-auto rounded-xl bg-white p-4 shadow-2xl':'space-y-3 rounded-xl border bg-white p-4'}>
        <div className="flex flex-wrap items-center justify-between gap-2"><h3 className="font-semibold">Documento y campos extraídos · {extraction.document_name}</h3>{expanded?<button ref={closeButton} type="button" className="underline" onClick={()=>{setExpanded(false);expandButton.current?.focus();}}>Cerrar vista ampliada</button>:<button ref={expandButton} type="button" className="underline" onClick={()=>setExpanded(true)}>Ampliar revisión</button>}</div>
        <p className="my-2 text-sm">Compara cada valor con la imagen. Son candidatos sin confirmar; no se certifican firmas ni cotejo físico.</p>
        {extraction.partial && <p className="text-sm text-amber-800">Lectura parcial: revisa las páginas con advertencias.</p>}
        <div className="my-3 flex flex-wrap items-center gap-3 text-sm">
            <button type="button" disabled={page<=1} onClick={()=>changePage(page-1)}>← Anterior</button>
            <label>Página <select aria-label="Página del documento" value={page} onChange={e=>changePage(Number(e.target.value))} className="rounded border p-2">{extraction.pages.map(p=><option key={p.page} value={p.page}>{p.page}</option>)}</select> de {extraction.pages.length}</label>
            <button type="button" disabled={page>=extraction.pages.length} onClick={()=>changePage(page+1)}>Siguiente →</button>
            <label>Zoom <select value={zoom} onChange={e=>setZoom(Number(e.target.value))} className="rounded border p-2">{[100,150,200,300].map(z=><option key={z} value={z}>{z}%</option>)}</select></label>
            <a className="underline" href={`${base}?preview=true#page=${page}`} target="_blank" rel="noopener noreferrer">Abrir original</a>
        </div>
        <div className="grid gap-4 lg:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)]">
            <div className="min-w-0"><div className="max-h-[75vh] min-h-64 overflow-auto rounded border bg-slate-100"><PageImage key={url} url={url} page={page} zoom={zoom}/></div><p className="mt-1 text-xs text-slate-600">Imagen de la misma versión usada en la extracción · página {page}. No se señalan recuadros de campos porque aún no contamos con coordenadas verificadas.</p></div>
            <div className="min-w-0 space-y-3 lg:max-h-[75vh] lg:overflow-auto">
                <h4 className="font-semibold">Valores extraídos · página {page} ({fields.length})</h4>
                {extraction.page_errors?.filter(p=>p.page===page).map(p=><p key={p.page} role="alert" className="text-sm text-amber-800">{p.error}</p>)}
                {!fields.length && <p className="rounded bg-amber-50 p-3 text-sm">No se reconocieron campos estructurados en esta página. Esto no significa que esté vacía ni completa. Revisa la imagen y el texto leído.</p>}
                {fields.map(c=><article key={c.id} className={`rounded border p-3 ${selected===c.id?'border-sky-600 bg-sky-50':'border-slate-200'}`}>
                    <button type="button" className="w-full text-left" aria-expanded={selected===c.id} onClick={()=>setSelected(selected===c.id?'':c.id)}><span className="block text-xs text-slate-600">{labels[c.field] || c.field}</span><strong className="block break-words">{c.value}</strong><span className="text-xs underline">{selected===c.id?'Ocultar revisión':'Revisar este dato'}</span></button>
                    {reviews.filter(r=>r.candidate_id===c.id).map((r,i)=><p key={i} className="mt-2 text-xs">{({confirmed:'Confirmado',corrected:'Corregido',rejected:'Descartado'} as Record<string,string>)[r.decision]}: {r.value} · {r.person} · {r.actor} · {new Date(r.at).toLocaleString('es-MX')}{r.reason?` · ${r.reason}`:''}</p>)}
                    {selected===c.id && <><p className="mt-2 whitespace-pre-wrap break-words text-xs">Evidencia leída: {c.excerpt}</p><EvidenceReview key={c.id} candidate={c} documentUrl={base} disabled={disabled} onReview={onReview}/></>}
                </article>)}
                <details><summary className="cursor-pointer text-sm underline">Ver texto completo leído en esta página</summary><pre className="mt-2 whitespace-pre-wrap break-words text-xs">{current?.text || 'Sin texto reconocido.'}</pre></details>
            </div>
        </div>
    </section>;
}
