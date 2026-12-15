'use client';
import { useEffect, useRef, useState } from 'react';
import {Check,Pencil} from 'lucide-react';
import {regions,locate,type Box} from './evidenceRegions';
import type {Report} from './RuleResults';
import { IdentityCheck, IdentityResult, Signals } from './IdentityCheck';
import { EvidenceReview, EvidenceCandidate, ReviewDecision } from './EvidenceReview';

export type DocumentExtraction = { preview_report?:Report; variant?:{status:string;names:string[]}; identity_signals?:Signals; document_sha256: string; document_id: string; document_name: string; revision: number; notice: string; used_ocr: boolean; partial?: boolean; page_errors?: { page: number; error: string }[]; pages: { page: number; text: string; method: string; partial: boolean }[]; candidates: EvidenceCandidate[] };
export type SavedEvidenceReview = { candidate_id: string; decision: string; role: string; person: string; value: string; reason: string; actor: string; at: string };
const labels: Record<string,string> = {
    fecha_emision:'Fecha de emisión',direccion:'Dirección',suma_asegurada:'Suma asegurada',full_name:'Nombre completo',sex:'Sexo',address:'Domicilio',validity:'Vigencia',idmex:'IDMEX · primer bloque',mrz_name:'Nombre en la línea del reverso',
    letter_date:'Lugar y fecha de la carta',letter_product:'Producto indicado en la carta',coverage_term:'Periodo de cobertura',letter_folio:'Folio SUD',letter_email:'Correo indicado en la carta',
    letter_contractor:'Nombre del contratante',letter_applicant:'Nombre del solicitante',contractor_nationality:'Nacionalidad del contratante',applicant_nationality:'Nacionalidad del solicitante',
    interview_date:'Lugar y fecha de entrevista',interview_folio:'Folio de entrevista',agent_name:'Nombre del agente',agent_code:'Clave del agente',
    product:'Producto',plan:'Plan',quote_contractor:'Contratante',insured_sum:'Suma asegurada',deductible:'Deducible nacional',coinsurance:'Coaseguro nacional',
    payment_frequency:'Forma de pago',residence:'Residencia',additional_cover:'Coberturas adicionales',group_policy:'Póliza de grupo',company:'Empresa',
    net_premium:'Prima neta anual',fee:'Derecho de póliza',subtotal:'Subtotal',tax:'IVA',total_premium:'Prima total',quote_date:'Elaboración',quote_validity:'Vigencia de la cotización',
     rfc:'RFC',curp:'CURP',email:'Correo electrónico',phone:'Teléfono',given_names:'Nombre(s)',paternal_surname:'Apellido paterno',maternal_surname:'Apellido materno',birth_date:'Fecha de nacimiento',legal_name:'Razón social',postal_code:'Código postal',street:'Calle',exterior_number:'Número exterior',interior_number:'Número interior',country:'País',state:'Estado',identification_number:'Número de identificación' };
function fieldLabel(key:string) {
    const match=/^quote_(\d+)_(.+)$/.exec(key);
    if (!match) return labels[key] || key;
    const parts: Record<string,string>={applicant:'Nombre',sex:'Sexo',age:'Edad',premium:'Prima anual'};
    return 'Solicitante '+match[1]+' · '+parts[match[2]];
}
type VisualPage = {image:string;words:Box[];lines:Box[]};
function PageImage({url,page,zoom,focus,click}:{url:string;page:number;zoom:number;focus?:EvidenceCandidate;click:number}){
    const [data,setData]=useState<VisualPage>();
    const [failed,setFailed]=useState(false);
    const marker=useRef<HTMLSpanElement>(null);
    const viewport=useRef<HTMLDivElement>(null);
    function centerMarker(){
        const container=viewport.current;
        if(!container||!marker.current)return;
        const target=marker.current.getBoundingClientRect();
        const bounds=container.getBoundingClientRect();
        container.scrollBy({top:target.top-bounds.top+(target.height-container.clientHeight)/2,
            left:target.left-bounds.left+(target.width-container.clientWidth)/2,behavior:'instant'});
    }
    useEffect(()=>{
        const controller=new AbortController();
        fetch(url+'&visual=true',{signal:controller.signal,cache:'no-store'})
            .then(res=>{if(!res.ok)throw Error();return res.json();})
            .then(setData).catch(()=>{if(!controller.signal.aborted)setFailed(true);});
        return ()=>controller.abort();
    },[url]);
    useEffect(()=>{
        centerMarker();
    },[focus,data,zoom,click]);
    if(!data&&!failed)return <p role="status" className="p-4">Localizando datos en el original…</p>;
    const hit=focus&&{value:focus.value,page,label:focus.excerpt,parts:focus.parts};
    const matches=hit&&data?regions(data,data.lines,hit):[];
    const candidates=hit&&data&&!matches.length?[locate(data.words,hit.value),locate(data.lines,hit.value)].find(group=>group.length):undefined;
    const boxes=candidates?.flat()||matches;
    return <>
        {focus&&<div role="status" className="mb-2 rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-950 break-words">
            <strong>{fieldLabel(focus.field)}</strong> · {candidates?candidates.length+' coincidencias posibles. Verifica la persona.':boxes.length?'Zona de lectura':'Sin ubicación precisa. Revisa el original.'} · {focus.value}
        </div>}
        <div ref={viewport} className="max-h-[65dvh] min-h-64 overflow-auto rounded-lg border bg-slate-100">
            <div className="relative" style={{width:zoom+'%'}}>
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img className="block w-full" src={data?'data:image/jpeg;base64,'+data.image:url} alt={'Página original '+page} onLoad={centerMarker}/>
                {boxes.map((b,i)=><span key={i} ref={i===0?marker:null} data-evidence-marker="" className="pointer-events-none absolute rounded-sm bg-yellow-300/40 outline-2 outline-amber-600" style={{left:b.x*100+'%',top:b.y*100+'%',width:b.width*100+'%',height:b.height*100+'%'}}/>)}
            </div>
        </div>
    </>;
}
type WorkspaceProps = {
    report?:Report;
    caseId: string;
    clientName: string;
    onIdentity?: (result:IdentityResult)=>void;
    documents: { identity_check?: IdentityResult; id: string; name: string; kind: string }[];
    extraction: DocumentExtraction;
    reviews: SavedEvidenceReview[];
    disabled: boolean;
    message: string;
    error: string;
    readOnly?: boolean;
    onReview: (decision: ReviewDecision) => void;
    onDocument: (id: string) => void;
    onClose: () => void;
};

export function DocumentEvidenceWorkspace({ report, readOnly, caseId, clientName, documents, extraction, reviews, disabled, message, error, onReview, onDocument, onClose, onIdentity }: WorkspaceProps) {
    const [page,setPage]=useState(extraction.pages[0]?.page || 1);
    const [zoom,setZoom]=useState(100);
    const [selected,setSelected]=useState('');
    const [editor,setEditor]=useState({mode:'',revision:0});
    const edit=editor.revision===extraction.revision?editor.mode:'';
    function setEdit(mode:string){setEditor({mode,revision:extraction.revision});}
    const [click,setClick]=useState(0);
    function focusField(c:EvidenceCandidate,action=''){
        setSelected(c.id);setEdit(action);setClick(n=>n+1);
    }
    const panel=useRef<HTMLDialogElement>(null);
    useEffect(()=>{
        const dialog = panel.current!;
        dialog.showModal();
        return () => dialog.close();
    },[]);
    const activeDoc = documents.find(d=>d.id===extraction.document_id);
    const reviewed = new Set(reviews.map(r => r.candidate_id));
    const count = extraction.candidates.filter(c => reviewed.has(c.id)).length;
    const base=`/api/mesa-control/cases/${caseId}/documents/${extraction.document_id}`;
    const url=`${base}/pages/${page}/image?sha256=${encodeURIComponent(extraction.document_sha256)}`;
    const current=extraction.pages.find(p=>p.page===page);
    const fields=extraction.candidates.filter(c=>c.page===page);
    function changePage(value:number){setPage(value);setSelected('');setZoom(100);}
    const focus=fields.find(c=>c.id===selected);
    const checks=report?.results.filter(r=>r.status!=='skip')||[];
    return <dialog ref={panel} aria-label="Revisión administrativa" onCancel={event => {
        event.preventDefault();
        if (!disabled) onClose();
    }} className="m-auto h-[96dvh] max-h-[96dvh] w-[97vw] max-w-[97vw] overflow-auto rounded-xl bg-white text-slate-900 shadow-2xl backdrop:bg-slate-950/60">
        <header className="sticky top-0 z-10 flex flex-wrap items-center justify-between gap-3 bg-[#163b59] px-5 py-3 text-white">
            <h2 className="break-words font-semibold">Revisión administrativa · {clientName}</h2>
            <button type="button" disabled={disabled} className="rounded-lg border border-white/50 px-3 py-2 text-sm" onClick={onClose}>Volver al expediente</button>
        </header>
        <div className="px-4 pb-4">
        <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
            <label className="min-w-0 max-w-full text-sm font-semibold">Documento
                <select aria-label="Documento para revisar" className="ml-2 max-w-[65vw] rounded-lg border p-2 font-normal lg:max-w-[45vw]" disabled={disabled} value={extraction.document_id} onChange={e=>onDocument(e.target.value)}>
                    {documents.map((d,i)=><option key={d.id} value={d.id}>{i+1}. {d.kind} · {d.name}</option>)}
                </select>
            </label>
            <span className="rounded-full bg-teal-50 px-3 py-1 text-sm text-teal-900">{count} de {extraction.candidates.length} datos revisados en este archivo</span>
        </div>
        {checks.map((r,i)=><p key={i} className={'mt-1 rounded-lg px-3 py-1.5 text-sm '+(r.status==='error'?'bg-red-50 text-red-900':r.status==='pass'?'bg-teal-50 text-teal-900':r.status==='pending'?'bg-slate-100 text-slate-700':'bg-amber-50 text-amber-900')}>
            <strong>{r.name} · {({error:'Error',pass:'Cumple',review:'Revisión manual',pending:'Pendiente',warning:'Aviso'} as Record<string,string>)[r.status]}</strong> · {r.detail}
            {r.status!=='pending'&&r.evidence.map((e,i)=><span key={i} className="ml-2">{fieldLabel(e.key)} · {e.value} (pág. {e.page})</span>)}
            {r.status==='pending'&&!!report?.remaining&&' Faltan '+report.remaining+' datos del expediente.'}
            {r.status==='error'&&' Puedes solicitar corrección sin terminar la revisión.'}
        </p>)}
        {disabled && <p role="status" className="py-2 text-sm">Procesando…</p>}
        {error && <p role="alert" className="bg-red-50 p-2 text-red-900">{error}</p>}
        {message && <p role="status" className="text-sm text-teal-800">{message}</p>}
        {extraction.variant && extraction.variant.status!=='unconfigured' && <p className="mt-2 text-sm font-semibold text-sky-900">{extraction.variant.status==='matched'?'Formato reconocido · '+extraction.variant.names[0]:'Formato por verificar · '+(extraction.variant.names.join(', ')||'sin coincidencias')}</p>}
        {extraction.partial && <p className="text-sm text-amber-800">Lectura parcial: revisa las páginas con advertencias.</p>}
        <div className="my-3 flex flex-wrap items-center gap-3 text-sm">
            <button type="button" disabled={page<=1} onClick={()=>changePage(page-1)}>← Anterior</button>
            <label>Página <select aria-label="Página del documento" value={page} onChange={e=>changePage(Number(e.target.value))} className="rounded border p-2">{extraction.pages.map(p=><option key={p.page} value={p.page}>{p.page}</option>)}</select> de {extraction.pages.length}</label>
            <button type="button" disabled={page>=extraction.pages.length} onClick={()=>changePage(page+1)}>Siguiente →</button>
            <label>Zoom <select value={zoom} onChange={e=>setZoom(Number(e.target.value))} className="rounded border p-2">{[100,150,200,300].map(z=><option key={z} value={z}>{z}%</option>)}</select></label>
            <a className="underline" href={`${base}?preview=true#page=${page}`} target="_blank" rel="noopener noreferrer">Abrir original</a>
        </div>
        <div className="grid gap-4 lg:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)]">
            <div className="min-w-0"><PageImage key={url} url={url} page={page} zoom={zoom} focus={focus} click={click}/></div>
            <div key={page} className="min-w-0 space-y-3 lg:max-h-[70dvh] lg:overflow-auto">
                {activeDoc && extraction.identity_signals && <IdentityCheck doc={activeDoc} documents={documents} signals={extraction.identity_signals} disabled={disabled} save={onIdentity} label={fieldLabel}/>}
                {activeDoc?.kind==='Carta Firma SUD' && <p className="rounded-xl bg-sky-50 p-3 text-sm">Verifica los campos subrayados, ambos folios y las firmas del contratante, solicitante y agente según corresponda. La lectura no certifica firmas.</p>}
                <h4 className="font-semibold">Valores extraídos · página {page} ({fields.length})</h4>
                <p className="text-sm text-slate-600">{readOnly?'Solo consulta. Puedes ver los originales y las decisiones registradas.':'Comprueba el valor y a quién pertenece. Guardar una decisión conserva el original y no valida el trámite.'}</p>
                {extraction.page_errors?.filter(p=>p.page===page).map(p=><p key={p.page} role="alert" className="text-sm text-amber-800">{p.error}</p>)}
                {!fields.length && <p className="rounded bg-amber-50 p-3 text-sm">No se reconocieron campos estructurados en esta página. Esto no significa que esté vacía ni completa. Revisa la imagen y el texto leído.</p>}
                {fields.map(c=>{
                    const last=reviews.filter(r=>r.candidate_id===c.id).at(-1);
                    const title=fieldLabel(c.field);
                    const locked=disabled||!!readOnly;
                    return <article key={c.id} className={`rounded-xl border p-3 ${selected===c.id?'border-sky-600 bg-sky-50':last?'border-teal-300 bg-teal-50/40':'border-slate-200'}`}>
                    <div className="flex flex-wrap items-center gap-2">
                    <button type="button" className="min-w-0 flex-1 basis-40 break-words text-left" aria-pressed={selected===c.id} onClick={()=>focusField(c)}>
                        <span className="block text-xs text-slate-600">{title}</span>
                        <strong className="block">{last?.decision==='corrected'?last.value:c.value}</strong>
                        {last?.decision==='corrected'&&<span className="text-xs text-slate-600">Original · {c.value}</span>}
                        <span className="block text-xs text-sky-800">{last?({confirmed:'Confirmado',corrected:'Corregido',rejected:'Descartado'} as Record<string,string>)[last.decision]:'Ver en el original'}</span>
                    </button>
                    <div className="flex gap-2">
                    <button type="button" aria-label={'Confirmar '+title} title={readOnly?'Solo consulta':'Confirmar lectura original'} className="rounded-lg border border-teal-600 bg-teal-50 p-2 text-teal-800 hover:bg-teal-100 disabled:opacity-40" disabled={locked||last?.decision==='confirmed'} onClick={()=>{
                        focusField(c);
                        if(last&&!window.confirm('¿Sustituir la decisión previa y confirmar la lectura original?'))return;
                        onReview({candidate_id:c.id,decision:'confirmed',role:last?.role||'unassigned',person:last?.person||'',reason:'',corrected_value:''});
                    }}><Check size={18}/></button>
                    <button type="button" aria-label={'Editar '+title} title={readOnly?'Solo consulta':'Corregir lectura'} disabled={locked} className="rounded-lg border border-sky-300 bg-white p-2 text-sky-900 hover:bg-sky-100 disabled:opacity-40" onClick={()=>focusField(c,'corrected')}><Pencil size={18}/></button>
                    </div></div>
                    {reviews.filter(r=>r.candidate_id===c.id).map((r,i)=><p key={i} className="mt-2 break-words text-xs text-teal-800">{({confirmed:'Confirmado',corrected:'Corregido',rejected:'Descartado'} as Record<string,string>)[r.decision]} · {r.value} {r.person&&'· '+r.person} · {r.actor} · {new Date(r.at).toLocaleString('es-MX')}{r.reason?' · '+r.reason:''}</p>)}
                    {selected===c.id&&<>
                        <p className="mt-2 whitespace-pre-wrap break-words text-xs">Evidencia leída · {c.excerpt}</p>
                        {!readOnly&&<button className="mt-2 text-xs text-sky-800 underline" onClick={()=>setEdit(edit?'':'confirmed')}>{edit?'Cerrar edición':'Asignar persona o descartar dato'}</button>}
                        {!readOnly&&edit&&<EvidenceReview key={c.id+reviews.length+edit} initial={edit} previous={last} candidate={c} documentUrl={base} disabled={disabled} onReview={onReview}/>}
                    </>}
                </article>;
                })}
                <details><summary className="cursor-pointer text-sm underline">Ver texto completo leído en esta página</summary><pre className="mt-2 whitespace-pre-wrap break-words text-xs">{current?.text || 'Sin texto reconocido.'}</pre></details>
            </div>
        </div>
        </div>
    </dialog>;
}
