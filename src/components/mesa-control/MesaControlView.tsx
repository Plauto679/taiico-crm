'use client';

import { FormEvent, useCallback, useEffect, useRef, useState } from 'react';
import Image from 'next/image';
import Link from 'next/link';
import { fetchFromApi } from '@/lib/api';
import { ClaimData, emptyClaim, claimTextFields, claimConditions, ReimbursementFields, workflowLabels, hospitalTextFields, hospitalConditions } from './ReimbursementFields';

import { ClaimReviewPanel, ClaimAssessment } from './ClaimReviewPanel';
import { DocumentEvidenceWorkspace, DocumentExtraction } from './DocumentEvidenceWorkspace';
import type { IdentityResult } from './IdentityCheck';
import { RuleResults, type Report } from './RuleResults';
import { DocumentIntake } from './DocumentIntake';
import { HospitalFields } from './HospitalFields';

type ClaimForm = { can_generate: boolean; notice: string; version: string; source_url: string; medical_url: string; medical_version: string; consent_url?: string; source_page?: string };
type Data = ClaimData & { client_name: string; rfc: string; product: string; recognition: boolean; notes: string; paternal_surname: string; maternal_surname: string; maternal_surname_not_applicable: boolean; given_names: string; curp: string; email: string; phone: string };
type Agent = { email?:string; rfc: string; name: string; promotoria: string };
type Config = { can_view_review:boolean; can_create:boolean; can_manage_rules?:boolean; username: string; hospital_forms?: Partial<Record<Data['workflow'], ClaimForm>>; can_operate: boolean; can_review: boolean; agents: Agent[]; reasons: string[]; chat_ready: boolean; uploads_ready: boolean; ocr_ready: boolean; claim_form: ClaimForm; official_form: { can_generate: boolean; notice: string; version: string; source_url: string } };
type Document = { identity_check?: IdentityResult; extraction_reviews?: { candidate_id: string; decision: string; role: string; person: string; value: string; reason: string; actor: string; at: string }[]; id: string; name: string; kind: string; at: string };
type Event = { action: string; actor: string; at: string; revision: number; status: string; comment?: string; reason?: string; target?: string };
type FormProgress = { supported: boolean; filled_count: number; mapped_count: number; pending_fields: { key: string; label: string; question: string; page: number; required_for_draft: boolean }[]; next_question: string; next_field: string | null; ready_for_partial_draft: boolean; manual_sections: { id: string; title: string; pages: string; question: string }[] };
type Proposal = { data: Data; revision: number; case_id: string; source_document?: string; evidence?: { field: string; value: string; page: number; method: string }[] };
type Case = { review_notes?:string; rule_report?:Report; intake?: boolean; intake_confirmed?: boolean; missing_documents?: string[]; suggestions?: Record<string,{value:string;page:number;document_id:string}>; claim_assessment?: ClaimAssessment | null; notices?: string[]; id: string; agent_rfc: string; promotoria: string; status: string; revision: number; data: Data; documents: Document[]; history: Event[]; requirements: string[]; missing: string[]; form_progress: FormProgress; review_checks: Record<string, string>; pending_registration?: { status: 'not_registered' | 'failed' | 'registered'; notice: string; url?: string; source?: string; source_row?: number; changed_after_registration?: boolean } };
const empty: Data = { ...emptyClaim, client_name: '', rfc: '', product: '', recognition: false, notes: '', paternal_surname: '', maternal_surname: '', maternal_surname_not_applicable: false, given_names: '', curp: '', email: '', phone: '' };
function title(item: Case) {
    return item.data.client_name || 'Expediente ' + item.id.slice(0,8);
}
function reviewData(item: Case | null) {
    const values = { ...empty, ...item?.data };
    if (item?.intake && ['submitted','reviewing'].includes(item.status) && !item.intake_confirmed) {
        for (const k of ['client_name','rfc','product'] as const) {
            if (item.suggestions?.[k]) values[k] = item.suggestions[k].value;
        }
    }
    return values;
}
const states: Record<string, string> = { draft: 'En preparación', submitted: 'Pendiente de revisión administrativa', reviewing: 'Revisión en curso', correction: 'Requiere corrección', validated: 'Validado por mesa' };
const actions: Record<string, string> = { review_notes_saved:'Notas de la revisión actualizadas', identity_checked:'Identificación revisada', intake_confirmed:'Datos confirmados por mesa', claim_check_reviewed: 'Requisito de siniestro revisado', evidence_reviewed: 'Dato documental revisado', created: 'Expediente creado', edited: 'Datos actualizados', document_uploaded: 'Documento aportado', submit: 'Revisión automática solicitada', claim: 'Revisión administrativa iniciada', correct: 'Corrección solicitada', validate: 'Validado por mesa', extraction_confirmed: 'Dato extraído confirmado', form_generated: 'Borrador oficial generado', pending_registered: 'Registro operativo vinculado', pending_registration_failed: 'Registro operativo pendiente de confirmar' };
const reasons: Record<string, string> = { documento_faltante: 'Documento faltante', ilegible: 'Documento ilegible', vigencia: 'Vigencia', datos_inconsistentes: 'Datos inconsistentes', captura: 'Error de captura', firma: 'Firma', otro: 'Otro' };
const identityFields = { paternal_surname: 'Apellido paterno', maternal_surname: 'Apellido materno', given_names: 'Nombre(s)', curp: 'CURP', email: 'Correo electrónico', phone: 'Teléfono' } as const;
type Extraction = DocumentExtraction;
const field = 'w-full rounded-xl border border-slate-300 bg-white px-3 py-2.5 text-slate-900 disabled:bg-slate-100';
const button = 'rounded-xl bg-[#234b69] px-4 py-2.5 font-semibold text-white disabled:opacity-40';

function api<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
    return fetchFromApi<T>('/mesa-control' + path, { method, ...(body === undefined ? {} : { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }) });
}

export function MesaControlView() {
    const [config, setConfig] = useState<Config | null>(null);
    const [cases, setCases] = useState<Case[]>([]);
    const [partial, setPartial] = useState(false);
    const [selected, setSelected] = useState<Case | null>(null);
    const [data, setData] = useState<Data>(empty);
    const [agent, setAgent] = useState('');
    const [error, setError] = useState('');
    const [notice, setNotice] = useState('');
    const [busy, setBusy] = useState(false);
    const busyRef = useRef(false);
    const [loading, setLoading] = useState(true);
    const [filter, setFilter] = useState('all');
    const [requestId, setRequestId] = useState('');
    const [kind, setKind] = useState('');
    const [question, setQuestion] = useState('');
    const [answer, setAnswer] = useState('');
    const [extraction, setExtraction] = useState<Extraction | null>(null);
    const [proposal, setProposal] = useState<Proposal | null>(null);
    const [guideDocument, setGuideDocument] = useState<{ id: string; name: string; page_start: number } | null>(null);
    const [reason, setReason] = useState('documento_faltante');
    const [target, setTarget] = useState('');
    const [agentNotes,setAgentNotes]=useState('');
    const [comment, setComment] = useState('');
    const [reviewChecks, setReviewChecks] = useState<string[]>([]);
    const [reviewDraft,setReviewDraft]=useState<string|null>(null);
    const [creating, setCreating] = useState(false);
    const fileInput = useRef<HTMLInputElement>(null);

    const choose = useCallback((item: Case | null, agents: Agent[] = []) => {
        setReviewDraft(null);
        setAgentNotes(item?.data.notes || '');
        setReviewChecks([]); setSelected(item); setData(reviewData(item)); setExtraction(null); setGuideDocument(null); setCreating(!item);
        setKind(item?.requirements[0] || ''); setProposal(null); setAnswer(''); setQuestion(''); setComment(''); setTarget(''); setNotice(''); setError('');
        if (!item) { setRequestId(crypto.randomUUID()); setAgent(agents.length===1 ? agents[0].rfc : ''); }
    }, []);
    useEffect(() => {
        let active = true;
        Promise.all([api<Config>('/config'), api<{ cases: Case[]; partial: boolean }>('/cases')]).then(([cfg, list]) => {
            if (!active) return;
            const id = new URLSearchParams(window.location.search).get('expediente');
            if (id && /^[a-f0-9-]{36}$/i.test(id)) {
                const item = list.cases.find(row=>row.id===id);
                if (item) choose(item);
                else void api<Case>('/cases/'+id).then(row=>{if(active) choose(row);}).catch(()=>{if(active)setError('Expediente no disponible para tu cuenta.');});
            }
            setConfig(cfg); setCases(list.cases); setPartial(list.partial);
            if (cfg.agents.length === 1) setAgent(cfg.agents[0].rfc);
        }).catch(e => { if (active) setError(e.message); }).finally(() => { if (active) setLoading(false); });
        return () => { active = false; };
    }, [choose]);

    function save(item: Case) {
        setReviewChecks([]); setSelected(item); setData(reviewData(item)); setExtraction(null); setGuideDocument(null); setCreating(false); setProposal(null);
        setKind(current => item.requirements.includes(current) ? current : item.requirements[0]);
        setCases(current => [item, ...current.filter(c => c.id !== item.id)]);
    }
    async function run(work: () => Promise<void>) {
        if (busyRef.current) return;
        busyRef.current = true; setBusy(true); setError(''); setNotice('');
        try { await work(); } catch (e) { setNotice(''); setError(e instanceof Error ? e.message : 'No se pudo completar la operación.'); }
        finally { busyRef.current = false; setBusy(false); }
    }
    function submitData(event: FormEvent) {
        event.preventDefault();
        void run(async () => {
            if (!selected) return;
            save(await api<Case>(`/cases/${selected.id}`, 'PATCH', { revision: selected.revision, data }));
            setNotice(selected.intake ? 'Datos confirmados. Continúa con la revisión.' : 'Expediente guardado. Continúa con los documentos.');
        });
    }
    async function readDocument(item: Case, documentId: string) {
        const result = await api<Extraction>(`/cases/${item.id}/documents/${documentId}/extract`, 'POST');
        if (result.revision !== item.revision) {
            const fresh=await api<Case>('/cases/'+item.id);
            save(fresh);
            if(fresh.revision!==result.revision || fresh.status!==item.status) throw new Error('El expediente cambió. Vuelve a abrir la revisión.');
        }
        setExtraction(result);
    }
    function transition(action: string, documentId?:string) {
        if (!selected) return;
        void run(async () => {
            const updated = await api<Case>(`/cases/${selected.id}/transition`, 'POST', { revision: selected.revision, action, reason, target, comment, agent_notes:action==='submit' ? agentNotes : undefined, review_checks: reviewChecks });
            save(updated);
            if (action === 'claim' && readable.length && (!isClaim || documentId)) {
                setComment(''); setTarget('');
                await readDocument(updated, documentId || primary.id);
                return;
            }
            setComment(''); setTarget(''); setNotice(action === 'submit' ? 'Expediente recibido. La lectura automática comenzó. El equipo revisará los documentos. Código ' + updated.id.slice(0,8) : updated.pending_registration?.status === 'failed' ? 'Validación guardada. Falta confirmar el registro operativo; puedes reintentarlo abajo.' : 'Estado actualizado y registrado en el historial.');
        });
    }
    const reviewText=reviewDraft??selected?.review_notes??'';
    const notesDirty=reviewText!==(selected?.review_notes??'');
    const formDirty=!!selected && JSON.stringify(data)!==JSON.stringify(reviewData(selected));
    const dirty=notesDirty||formDirty;
    const addresses=[...new Set(config?.agents.filter(a=>a.rfc===selected?.agent_rfc&&a.promotoria===selected?.promotoria)
        .map(a=>a.email?.trim()).filter((a):a is string=>!!a&&/^[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}$/i.test(a)))];
    const recipient=addresses.length===1?addresses[0]:'';
    const subject='Mesa de Control · Observaciones del expediente '+selected?.id.slice(0,8);
    const mailLink='mailto:'+recipient+'?subject='+encodeURIComponent(subject)+'&body='+encodeURIComponent(reviewText);
    const canCollaborate=!!config?.can_review && selected?.status==='reviewing';
    const editable = !!config?.can_operate && !busy;
    const isClaim = data.workflow !== 'emision_gmm';
    const isHospital = data.workflow === 'cirugia_programada_gmm' || data.workflow === 'pago_directo_gmm';
    const claimForm = isHospital ? config?.hospital_forms?.[data.workflow] : config?.claim_form;
    const activeForm = isClaim ? claimForm : config?.official_form;
    const readable = selected?.documents.filter(doc => doc.kind !== 'Facturas XML') || [];
    const primary = readable.slice().reverse().find(doc => doc.kind === 'Solicitud Única Digital') || readable[0];
    const reviewer = selected?.history.slice().reverse().find(e => e.action === 'claim')?.actor;
    const mine = !!config?.can_review && selected?.status === 'reviewing' && !!config?.username && reviewer === config.username;
    const canView = !!config?.can_view_review && !!selected && ['submitted','reviewing','validated'].includes(selected.status);
    const consult = canView && !(mine && config?.can_review);
    function openReview(docId?:string) {
        if (!selected) return;
        if (selected.status==='submitted' && config?.can_review) transition('claim',docId);
        else if (docId) void run(()=>readDocument(selected,docId));
    }
    const preparing = !!selected?.intake && ['draft','correction'].includes(selected.status);
    const pending = preparing ? selected.missing_documents || [] : selected?.missing || [];
    const visible = cases.filter(c => filter === 'all' || c.status === filter);
    return <div className="h-full overflow-y-auto bg-[#f3f5f6] text-slate-900">
        <header className="border-b border-slate-200 bg-white px-5 py-5 sm:px-10">
            <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4">
                <div><Link href="/" className="text-xs font-semibold tracking-widest text-slate-500">TAIICO</Link><h1 className="text-2xl font-semibold">Mesa de control</h1><p className="mt-1 text-sm text-slate-600">Carga los documentos y sigue la revisión de tu trámite.</p></div>
                <div className="flex flex-wrap items-center gap-3">{config?.can_manage_rules && <Link href="/mesa-control/lector" className="rounded-xl border border-slate-300 px-3 py-2 font-semibold text-sky-900">Lector y reglas</Link>}<Link href="/pendientes" className="text-sm underline">Ver Pendientes</Link><button className={button} disabled={!editable || dirty || !config?.can_create} onClick={() => choose(null,config?.agents)}>Nueva solicitud</button></div>
            </div>
        </header>
        <div className="mx-auto max-w-6xl space-y-5 px-5 py-6 sm:px-10">
            {loading && <p role="status">Cargando tus expedientes…</p>}
            {error && <div role="alert" className="rounded-xl border border-red-200 bg-red-50 p-4 text-red-800">{error}{selected && <button className="ml-3 underline" disabled={busy} onClick={() => void run(async () => { choose(await api<Case>(`/cases/${selected.id}`)); })}>Recargar expediente</button>}</div>}
            {notice && <p role="status" className="rounded-xl bg-emerald-50 p-4 text-emerald-800">{notice}</p>}
            {!selected && !creating && config?.can_create && <section className="flex items-center gap-5 rounded-2xl bg-white p-6 shadow-sm"><Image src="/plauto/plauto.png" alt="Plauto" width={70} height={82} /><div><h2 className="text-xl font-semibold">Vamos a preparar tu expediente</h2><p className="mt-2 text-slate-600">Elige el trámite y sube los archivos. El equipo administrativo revisará la documentación.</p><button onClick={() => choose(null,config?.agents)} disabled={!editable} className={button + ' mt-4'}>Cargar documentos</button></div></section>}
            <div className="grid gap-6 lg:grid-cols-[270px_minmax(0,1fr)]">
                <aside className="space-y-3">
                    <h2 className="font-semibold">{config?.can_view_review ? 'Bandeja de expedientes' : 'Mis solicitudes'}</h2>
                    <button type="button" className="text-sm text-sky-800 underline" disabled={busy || dirty || creating}
                        onClick={() => void run(async () => {
                            const list = await api<{ cases: Case[]; partial: boolean }>('/cases');
                            setCases(list.cases); setPartial(list.partial);
                            const current = list.cases.find(c => c.id === selected?.id);
                            if (current) choose(current);
                            setNotice('Bandeja actualizada.');
                        })}>Actualizar bandeja</button>
                    <label className="block text-sm">Filtrar por estado<select className={field + ' mt-1'} value={filter} onChange={e => setFilter(e.target.value)}><option value="all">Todos</option>{Object.entries(states).map(([key, label]) => <option value={key} key={key}>{label}</option>)}</select></label>
                    {partial && <p className="text-xs text-amber-800">Mostrando los 200 expedientes más recientes.</p>}
                    {!loading && !visible.length && <p className="py-4 text-sm text-slate-500">No hay expedientes en este estado.</p>}
                    {visible.map(item => <button key={item.id} disabled={busy || notesDirty} onClick={() => choose(item)} className={`w-full rounded-xl border p-4 text-left ${selected?.id === item.id ? 'border-sky-700 bg-sky-50' : 'border-slate-200 bg-white'}`}><span className="block font-semibold">{title(item)}</span><span className="mt-1 block text-xs text-slate-600">{workflowLabels[item.data.workflow || 'emision_gmm']} · {states[item.status]} · {item.id.slice(0, 8)}</span></button>)}
                </aside>
                {(selected || creating) && <div className="min-w-0 space-y-5">
                    {selected && canView && (
                        <section className="rounded-2xl border border-sky-200 bg-sky-50 p-5">
                            <h2 className="font-semibold">Revisión administrativa · {title(selected)}</h2>
                            <p className="my-2 text-sm">{readable.length} archivos disponibles. {selected.status==='submitted'
                                ? (config?.can_review?'Al abrir la revisión quedarás a cargo del expediente.':'Pendiente de revisión · Solo consulta.')
                                : selected.status==='validated'?'Validado por Mesa · Solo consulta.':mine?'Revisa los originales y registra el resultado.':canCollaborate?'Revisión compartida. Puedes confirmar y editar valores. La decisión final corresponde a '+reviewer+'.':'Solo consulta · Revisión a cargo de '+reviewer+'.'}</p>
                            {(readable.length>0 || (selected.status==='submitted'&&config?.can_review)) && <button className={button} disabled={busy || dirty} onClick={() => openReview(isClaim && selected.status==='submitted' && config?.can_review ? undefined : primary?.id)}>{canCollaborate?'Abrir revisión':consult && (selected.status!=='submitted'||!config?.can_review)?'Ver revisión':'Abrir revisión'}</button>}
                            {busy && !extraction && <p role="status" className="mt-2 text-sm">Leyendo la solicitud y la cotización…</p>}
                        </section>
                    )}
                    {selected && config?.can_view_review && selected.review_notes!==undefined && selected.status!=='submitted' &&
                    <section className="space-y-3 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
                        <label className="block font-semibold">Notas de la revisión para el agente
                            <textarea className={field+' mt-2 font-normal'} rows={4} maxLength={6000} value={reviewText}
                                placeholder="Agrega hallazgos o instrucciones para el agente."
                                disabled={busy||!config.can_review||formDirty} onChange={e=>setReviewDraft(e.target.value)}/>
                        </label>
                        <p className="text-sm text-slate-600">El vencimiento del comprobante se anota aquí y permite continuar. Guardar las notas no envía ningún correo.</p>
                        {config.can_review&&<>
                            <div className="flex flex-wrap items-center gap-3">
                                <button className={button} disabled={busy||!notesDirty||formDirty} onClick={()=>void run(async()=>{
                                    const updated=await api<Case>('/cases/'+selected.id+'/review-notes','PUT',{revision:selected.revision,text:reviewText});
                                    save(updated);setReviewDraft(null);setNotice('Notas guardadas. El correo queda pendiente de envío manual.');
                                })}>Guardar notas</button>
                                {notesDirty&&<button disabled={busy} className="text-sm underline" onClick={()=>setReviewDraft(null)}>Descartar cambios de notas</button>}
                                {reviewText.trim()&&<button className="text-sm underline" onClick={()=>void run(async()=>{await navigator.clipboard.writeText(reviewText);setNotice('Notas copiadas.');})}>Copiar notas</button>}
                                {!dirty&&reviewText.trim()&&recipient&&mailLink.length<=1900&&<a className="rounded-lg border border-sky-800 px-3 py-2 text-sm font-semibold text-sky-900" href={mailLink}>Preparar correo al agente</a>}
                            </div>
                            <p className="break-words text-xs text-slate-600">{!recipient?'Confirma el correo del agente en el directorio antes de enviar. Puedes copiar las notas.':mailLink.length>1900?'Texto largo. Copia las notas a tu correo para '+recipient+'.':'Para '+recipient+' · El correo se abre en tu aplicación de correo. Revísalo y envíalo manualmente.'}</p>
                        </>}
                    </section>}
                    {selected?.intake && !preparing && selected.data.notes && <section className="rounded-xl border border-amber-200 bg-amber-50 p-4"><h3 className="font-semibold">Observaciones del agente para TAIICO</h3><p className="mt-1 whitespace-pre-wrap break-words text-sm">{selected.data.notes}</p></section>}
                    {(creating || preparing) && config && <DocumentIntake key={selected?.id || requestId}
                        agents={config.agents} agent={agent} onAgent={setAgent} existing={selected}
                        disabled={!editable} upload={(options, category, files) => void run(async () => {
                            let current = selected;
                            if (!current) {
                                const assigned = config.agents.find(a => a.rfc === agent);
                                if (!assigned) throw new Error('Selecciona un agente.');
                                current = await api<Case>('/intake','POST',{request_id:requestId, agent_rfc:agent, promotoria:assigned.promotoria, options});
                                save(current);
                            }
                            for (const file of files) {
                                setNotice('Cargando ' + file.name + '…');
                                const body = new FormData();
                                body.set('revision', String(current.revision)); body.set('kind',category); body.set('document', file);
                                current = await fetchFromApi<Case>(`/mesa-control/cases/${current.id}/documents`, {method:'POST',body});
                                save(current);
                            }
                            setNotice('Carga terminada. Revisa los archivos de cada categoría.');
                        })}/>}
                    {(creating || preparing) && <section className="rounded-2xl bg-white p-5 shadow-sm"><label className="text-sm font-semibold">Observaciones para TAIICO (opcional)
                        <textarea className={field+' mt-2 font-normal'} maxLength={4000} rows={3} disabled={!editable} value={agentNotes} onChange={e=>setAgentNotes(e.target.value)} placeholder="Agrega notas para el equipo administrativo"/>
                        </label><p className="text-xs text-slate-600">Las notas se guardan al enviar a revisión.</p></section>}
                    {selected && (!selected.intake || canView) && <section className="rounded-2xl bg-white p-5 shadow-sm">
                        <div className="mb-5 flex items-center gap-3"><Image src="/plauto/plauto.png" alt="Plauto" width={44} height={52} /><div><h2 className="font-semibold">{selected.intake ? (consult?'Datos del expediente':'Datos para confirmar en mesa') : title(selected)}</h2><p className="text-sm text-slate-500">{workflowLabels[data.workflow]}{selected && ` · ${states[selected.status]}`}</p></div></div>
                        <form onSubmit={submitData}><fieldset disabled={consult||notesDirty} className="grid min-w-0 gap-4 sm:grid-cols-2">
                            {selected.intake && <div className="rounded-xl bg-sky-50 p-3 text-sm sm:col-span-2">
                                {consult?'Consulta los datos y su origen en los documentos.':'Revisa las propuestas con los originales y completa los datos que falten antes de confirmar.'}
                                {Object.entries(selected.suggestions || {}).map(([key, source]) => <p key={key} className="mt-1 break-words">
                                    {({client_name:'Contratante',rfc:'RFC',product:'Producto'} as Record<string,string>)[key]} · {source.value} · {selected.documents.find(d=>d.id===source.document_id)?.name}, pág. {source.page}
                                </p>)}
                            </div>}
                            <label className="text-sm">{isClaim ? 'Nombre completo del asegurado titular' : 'Nombre del contratante'}<input required minLength={2} maxLength={200} className={field} disabled={!editable||notesDirty} value={data.client_name} onChange={e => setData({ ...data, client_name: e.target.value })} /></label>
                            <label className="text-sm">{isClaim ? 'RFC del asegurado titular' : 'RFC del contratante'}<input maxLength={13} className={field} disabled={!editable} placeholder="Puede completarse después" value={data.rfc} onChange={e => setData({ ...data, rfc: e.target.value.toUpperCase() })} /></label>
                            <label className="text-sm sm:col-span-2">{isClaim ? 'Producto de la póliza (si lo conoces)' : 'Producto'}<input maxLength={150} className={field} disabled={!editable||notesDirty} value={data.product} onChange={e => setData({ ...data, product: e.target.value })} /></label>
                            {(!selected.intake || isClaim) && <details className="sm:col-span-2 rounded-xl border border-slate-200 p-3"><summary className="cursor-pointer font-medium">Datos para llenar la solicitud oficial</summary><p className="my-3 text-xs text-slate-500">{isClaim ? 'Estos datos corresponden al asegurado titular. Captura al paciente por separado abajo.' : 'Confirma los nombres y apellidos por separado; Plauto no los separará por suposición.'}</p><div className="grid gap-3 sm:grid-cols-2">{Object.entries(identityFields).map(([key, label]) => <label className="text-sm" key={key}>{label}<input className={field} disabled={!editable} maxLength={key === 'curp' ? 18 : key === 'phone' ? 25 : 100} value={data[key as keyof typeof identityFields]} onChange={e => setData({ ...data, [key]: e.target.value })} /></label>)}</div><label className="mt-3 flex gap-2 text-sm"><input type="checkbox" checked={data.maternal_surname_not_applicable} disabled={!editable} onChange={e => setData({ ...data, maternal_surname_not_applicable: e.target.checked, maternal_surname: e.target.checked ? '' : data.maternal_surname })} />{isClaim ? 'El titular confirmó que no tiene apellido materno' : 'El contratante confirmó que no tiene apellido materno'}</label></details>}
                            {!isClaim && <label className="flex gap-2 text-sm sm:col-span-2"><input type="checkbox" disabled={!editable} checked={data.recognition} onChange={e => setData({ ...data, recognition: e.target.checked })} />Solicita reconocimiento de antigüedad</label>}
                            {isHospital && <HospitalFields data={data} disabled={!editable} onChange={patch => setData({ ...data, ...patch })} />}
                            {data.workflow === 'reembolso_gmm' && <ReimbursementFields data={data} disabled={!editable} onChange={patch => setData({ ...data, ...patch })} />}
                            {!selected.intake && <label className="text-sm sm:col-span-2">Contexto para la mesa<textarea rows={3} maxLength={4000} className={field} disabled={!editable||notesDirty} value={data.notes} onChange={e => setData({ ...data, notes: e.target.value })} /></label>}
                            {config?.can_operate && !consult && <div className="sm:col-span-2">
                                <button disabled={busy || (!dirty && (!selected.intake || selected.intake_confirmed))} className={button}>{busy ? 'Guardando…' : selected.intake ? (selected.intake_confirmed && !dirty ? 'Datos confirmados' : 'Confirmar datos del expediente') : 'Guardar cambios'}</button>
                                {!selected.intake && <p className="mt-2 text-xs text-slate-500">Cambiar datos o aportar documentos devuelve el expediente a preparación.</p>}
                            </div>}
                        </fieldset></form>
                    </section>}
                    {selected && <>
                        {!!selected.notices?.length && <section className="space-y-2 rounded-2xl border border-amber-200 bg-amber-50 p-5"><h2 className="font-semibold">Antes de continuar</h2>{selected.notices.map(message => <p key={message} className="text-sm">{message}</p>)}{isHospital && claimForm && <a href={claimForm.source_page} target="_blank" rel="noreferrer" className="text-sm underline">Consultar requisitos oficiales de este trámite ↗</a>}</section>}
                        {(!selected.intake || canView) && selected.claim_assessment && <ClaimReviewPanel key={selected.id} assessment={selected.claim_assessment} documents={selected.documents} caseId={selected.id} canReview={!!config?.can_review && !consult} busy={busy || dirty} onReview={review => void run(async () => { save(await api<Case>(`/cases/${selected.id}/claim-review`, 'POST', { ...review, revision: selected.revision })); setNotice('Revisión de Siniestros guardada. No se aceptó el trámite ni se enviaron mensajes.'); })} />}
                        {(!selected.intake || canView) && <section className="space-y-4 rounded-2xl bg-white p-5 shadow-sm"><h2 className="font-semibold">Documentos de tu solicitud</h2><p className="text-sm text-slate-600">Aportado significa recibido, todavía sin validar. Puedes leer PDF de hasta 25 MB y 120 páginas, o imágenes JPG/PNG de hasta 4 MB; conservamos cada versión para la revisión.</p>
                            {!isClaim && <ul className="space-y-2 text-sm">{selected.requirements.map(name => <li key={name} className="flex justify-between gap-3 border-b border-slate-100 pb-2"><span>{name}</span><span className={selected.documents.some(d => d.kind === name) ? 'text-emerald-700' : 'text-amber-800'}>{selected.documents.some(d => d.kind === name) ? 'Aportado' : name==='Comprobante de domicilio' && selected.intake ? 'Según domicilio' : 'Falta'}</span></li>)}</ul>}
                            <a href="https://www.metlife.com.mx/tramites-y-servicios/documentacion-y-solicitudes/" target="_blank" rel="noreferrer" className="inline-block text-sm underline">Consultar formatos oficiales en MetLife ↗</a>
                            {!selected.intake && !consult && config?.can_operate && <form className="space-y-3" onSubmit={e => { e.preventDefault(); const file = fileInput.current?.files?.[0]; if (!file) return; void run(async () => { const body = new FormData(); body.set('revision', String(selected.revision)); body.set('kind', kind); body.set('document', file); save(await fetchFromApi<Case>(`/mesa-control/cases/${selected.id}/documents`, { method: 'POST', body })); if (fileInput.current) fileInput.current.value = ''; setNotice('Documento guardado.'); }); }}>
                                {!config.uploads_ready && <p className="rounded-lg bg-amber-50 p-3 text-sm text-amber-900">La carpeta privada de documentos aún no está habilitada. Puedes guardar los datos del expediente.</p>}
                                <label className="block text-sm">Tipo de documento<select aria-label="Tipo de documento" className={field} value={kind} onChange={e => setKind(e.target.value)} disabled={busy}>{[...selected.requirements, 'Documentos adicionales'].map(name => <option key={name}>{name}</option>)}</select></label>
                                <label className="block text-sm">Archivo · {kind === 'Facturas XML' ? 'XML CFDI · Hasta 1 MB' : 'PDF, JPG o PNG · Hasta 25 MB'}<input ref={fileInput} required type="file" accept={kind === 'Facturas XML' ? '.xml' : kind === 'Facturas PDF' ? '.pdf' : '.pdf,.jpg,.jpeg,.png'} className="mt-2 block w-full text-sm" disabled={busy || !config.uploads_ready || dirty} /></label>
                                <button className={button} disabled={busy || !config.uploads_ready || dirty}>Aportar documento</button>
                            </form>}
                            {selected.documents.map(doc => <div key={doc.id} className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-3">
                                <a className="break-all text-sm text-sky-800 underline" href={`/api/mesa-control/cases/${selected.id}/documents/${doc.id}`}>{doc.name} · {doc.kind} · {new Date(doc.at).toLocaleDateString('es-MX')}</a>
                                {config?.can_view_review && doc.kind !== 'Facturas XML' && <button className="text-sm underline disabled:opacity-40"
                                    disabled={busy || dirty}
                                    onClick={() => openReview(doc.id)}>Revisar documento</button>}
                            </div>)}
                            {extraction && config?.can_view_review && <DocumentEvidenceWorkspace report={extraction.preview_report||selected.rule_report} readOnly={!canCollaborate && (consult || !config.can_review)} key={extraction.document_id}
                                caseId={selected.id} clientName={title(selected)} documents={readable}
                                extraction={extraction} reviews={selected.documents.find(d => d.id === extraction.document_id)?.extraction_reviews || []}
                                disabled={busy || dirty} error={error} message={notice}
                                onClose={() => setExtraction(null)}
                                onDocument={id => void run(() => readDocument(selected, id))}
                                onIdentity={selected.intake && !isClaim && mine && config.can_review ? result => void run(async () => {
                                    const updated = await api<Case>(`/cases/${selected.id}/documents/${extraction.document_id}/identity-check`, 'POST', {
                                        ...result, revision:extraction.revision, document_sha256:extraction.document_sha256
                                    });
                                    save(updated);
                                    setExtraction({...extraction,preview_report:undefined,revision:updated.revision});
                                    setNotice('Revisión de identificación guardada.');
                                }) : undefined}
                                onReview={decision => void run(async () => {
                                    const updated = await api<Case>(`/cases/${selected.id}/documents/${extraction.document_id}/review-extraction`, 'POST', {
                                        ...decision, revision: extraction.revision, document_sha256: extraction.document_sha256
                                    }).catch(async err=>{
                                        if(err.status!==409)throw err;
                                        const fresh=await api<Case>('/cases/'+selected.id);
                                        save(fresh);
                                        if(fresh.status==='reviewing') await readDocument(fresh,extraction.document_id);
                                        throw new Error('El expediente cambió. Actualizamos la revisión sin sobrescribir la decisión. Revisa el dato antes de volver a guardarlo.');
                                    });
                                    save(updated);
                                    setExtraction({ ...extraction, preview_report:undefined, revision: updated.revision });
                                    setNotice('Decisión guardada en el historial del expediente.');
                                })} />}
                            {!selected.intake && !consult && !isClaim && <div className="space-y-3 rounded-xl border border-sky-200 bg-sky-50 p-4"><h3 className="font-semibold">{isClaim ? 'Borrador de solicitud de reclamación GMM' : 'Borrador de solicitud MédicaLife Familiar'}</h3><p className="text-sm">{isHospital ? 'Prepara identidad, póliza y modalidad (programación o ingreso hospitalario). Completa con los responsables la información clínica, honorarios, declaraciones y firmas. El consentimiento se aporta por separado.' : isClaim ? 'Llena datos confirmados del titular y paciente, póliza y tipo de reclamación. Facturas, datos bancarios, información clínica, declaraciones y firmas se completan y revisan en el formato.' : 'Llena nombres, RFC, CURP, correo y teléfono confirmados sobre el formato oficial. El resto de la solicitud, declaraciones y firmas debe completarse y revisarse.'}</p><p className="text-xs">{activeForm?.version} · {activeForm?.notice}</p><button className={button} disabled={busy || dirty || !config?.can_operate || !activeForm?.can_generate || !selected.form_progress?.ready_for_partial_draft} onClick={() => void run(async () => { save(await api<Case>(`/cases/${selected.id}/generate-form`, 'POST', { revision: selected.revision })); setNotice('Borrador parcial guardado en la carpeta del movimiento. Descárgalo para revisar y completar.'); })}>Generar borrador oficial</button>{isClaim && claimForm && <p className="text-sm"><a className="underline" href={claimForm.medical_url} target="_blank" rel="noreferrer">Informe médico oficial · {claimForm.medical_version} ↗</a><br />Debe completarlo y firmarlo cada médico tratante. Puedes adjuntarlo y consultarlo con Plauto.{isHospital && <><br /><a className="underline" href={(claimForm as ClaimForm).consent_url} target="_blank" rel="noreferrer">Consentimiento informado oficial · Completar y firmar ↗</a><br />El consentimiento no se rellena ni firma automáticamente.</>}</p>}</div>}
                        </section>}
                        {!selected.intake && !consult && !isClaim && <section className="space-y-3 rounded-2xl bg-[#e8f0f5] p-5"><h2 className="font-semibold">Completa la solicitud con Plauto</h2>{selected.form_progress && <div className="space-y-3 rounded-xl bg-white p-4"><p className="text-sm font-medium">{selected.form_progress.supported ? `${selected.form_progress.filled_count} de ${selected.form_progress.mapped_count} ${isClaim ? 'datos y condiciones de preparación' : 'campos del llenado parcial'} resueltos` : 'Confirma el producto para comenzar la guía'}</p><p className="text-sm">{selected.form_progress.next_question}</p>{!!selected.form_progress.pending_fields.length && <p className="text-xs text-slate-600">Por completar: {selected.form_progress.pending_fields.map(f => f.label).join(', ')}. Algunos datos dependen del caso.</p>}<button type="button" className="text-sm font-semibold underline" disabled={busy} onClick={() => setQuestion('Guíame con el siguiente campo pendiente.')}>Ayúdame con el siguiente campo</button><details><summary className="cursor-pointer text-sm font-medium">Secciones que deben completarse en el formato</summary><p className="mt-2 text-xs text-slate-600">Capturar todos los campos anteriores no completa toda la solicitud. Estas secciones todavía se llenan y revisan directamente en el formato.</p>{selected.form_progress.manual_sections.map(section => <div key={section.id} className="mt-3"><h3 className="text-sm font-medium">{section.title} · Página(s) {section.pages}</h3><p className="text-xs text-slate-600">{section.question}</p></div>)}</details></div>}{guideDocument && <p className="text-sm">Documento seleccionado: {guideDocument.name}. Plauto usará hasta cinco páginas desde la página {guideDocument.page_start}. <button type="button" className="underline" onClick={() => setGuideDocument(null)}>Quitar contexto</button></p>}<p className="text-sm text-slate-600">Te ayudo con los requisitos y el siguiente paso. Puedes leer PDFs, fotos y escaneos y confirmar su procedencia; el borrador oficial solo usa datos que hayas guardado.</p><form className="flex gap-2" onSubmit={e => { e.preventDefault(); void run(async () => { const result = await api<{ answer: string; proposal?: Proposal }>(`/cases/${selected.id}/guide`, 'POST', { message: question, field_key: selected.form_progress?.next_field || '', document_id: guideDocument?.id || '', page_start: guideDocument?.page_start || 1 }); setAnswer(result.answer); setProposal(result.proposal || null); }); }}><input aria-label="Pregunta para Plauto" required maxLength={2000} className={field} placeholder="¿Qué falta para enviar a revisión?" value={question} onChange={e => setQuestion(e.target.value)} disabled={busy} /><button className={button} disabled={busy}>Consultar</button></form>{answer && <p aria-live="polite" className="whitespace-pre-wrap text-sm leading-relaxed">{answer}</p>}{proposal && <div className="space-y-3 rounded-xl border border-sky-200 bg-white p-4"><h3 className="font-semibold">Datos propuestos · Pendientes de confirmar</h3>{proposal.source_document && <div className="text-xs text-slate-600"><p>Documento consultado: {proposal.source_document}</p>{proposal.evidence?.map(e => <p key={e.field}>{identityFields[e.field as keyof typeof identityFields] || e.field}: {e.value} · Página {e.page}{e.method.includes('ocr') ? ' · Revisar OCR' : ''}</p>)}</div>}<dl className="space-y-1 text-sm"><div><dt className="inline font-semibold">{isClaim ? 'Titular: ' : 'Contratante: '}</dt><dd className="inline">{proposal.data.client_name}</dd></div><div><dt className="inline font-semibold">RFC: </dt><dd className="inline">{proposal.data.rfc || 'Pendiente'}</dd></div><div><dt className="inline font-semibold">Producto: </dt><dd className="inline">{proposal.data.product || 'Pendiente'}</dd></div><div><dt className="inline font-semibold">Antigüedad: </dt><dd className="inline">{proposal.data.recognition ? 'Sí' : 'No'}</dd></div><div><dt className="inline font-semibold">Sin apellido materno: </dt><dd className="inline">{proposal.data.maternal_surname_not_applicable ? 'Confirmado por el usuario' : 'No marcado'}</dd></div><div><dt className="inline font-semibold">Contexto: </dt><dd className="inline whitespace-pre-wrap">{proposal.data.notes || 'Sin notas'}</dd></div>{Object.entries(identityFields).map(([key, label]) => <div key={key}><dt className="inline font-semibold">{label}: </dt><dd className="inline">{proposal.data[key as keyof typeof identityFields] || 'Pendiente'}</dd></div>)}{isClaim && <><div><dt className="inline font-semibold">Etapa de reclamación: </dt><dd className="inline">{proposal.data.claim_stage === 'initial' ? 'Inicial' : proposal.data.claim_stage === 'complement' ? 'Complemento' : 'Por confirmar'}</dd></div>{Object.entries({ ...claimTextFields, ...claimConditions, ...(isHospital ? { ...hospitalTextFields, ...hospitalConditions, hospital_phase: 'Etapa hospitalaria' } : {}) }).map(([key, label]) => <div key={key}><dt className="inline font-semibold">{label}: </dt><dd className="inline">{typeof proposal.data[key as keyof ClaimData] === 'boolean' ? (proposal.data[key as keyof ClaimData] ? 'Sí' : 'No') : String(proposal.data[key as keyof ClaimData] || 'Por confirmar')}</dd></div>)}</>}</dl><p className="text-xs text-slate-500">Confirmar guarda estos datos y devuelve el expediente a preparación.</p><div className="flex gap-3"><button className={button} disabled={busy || dirty || !config?.can_operate} onClick={() => void run(async () => { save(await api<Case>(`/cases/${proposal.case_id}`, 'PATCH', { revision: proposal.revision, data: proposal.data })); setNotice('Datos propuestos por Plauto confirmados y guardados.'); })}>Confirmar y guardar</button><button className="underline" disabled={busy} onClick={() => setProposal(null)}>Descartar</button></div></div>}</section>}

                        {selected.rule_report && canView && <RuleResults report={selected.rule_report} files={selected.documents}/>}
                        <section className="space-y-4 rounded-2xl bg-white p-5 shadow-sm"><h2 className="font-semibold">{preparing ? 'Entrega a mesa' : 'Revisión administrativa'}</h2>
                            <p className="text-sm text-slate-600">{states[selected.status]}. {preparing ? 'Enviar a revisión entrega los archivos al equipo administrativo.' : 'Validar en mesa crea el registro operativo en Pendientes. No envía el trámite ni implica aceptación de MetLife.'}</p>
                            {(preparing || !selected.intake || canView) && !!pending.length && <p className="text-sm text-amber-800">Falta completar: {pending.join(', ')}.</p>}
                            {dirty && <p className="text-sm text-amber-800">Guarda los cambios antes de continuar.</p>}
                            {config?.can_operate && ['draft', 'correction'].includes(selected.status) && <button className={button} disabled={busy || dirty || !!pending.length} onClick={() => transition('submit')}>Enviar a revisión</button>}
                            {config?.can_review && mine && <div className="space-y-3"><p className="text-xs text-slate-500">Solo el administrativo que tomó la revisión puede emitir el resultado.</p>{Object.entries({...selected.review_checks,...(selected.rule_report?.manual ? {rules_reviewed:'Revisé las lecturas pendientes contra los originales y documenté el resultado.'} : {})}).map(([key, label]) => <label key={key} className="flex gap-2 text-sm"><input type="checkbox" checked={reviewChecks.includes(key)} onChange={e => setReviewChecks(current => e.target.checked ? [...current, key] : current.filter(v => v !== key))} />{label}</label>)}<label className="block text-sm">Resultado o corrección solicitada<textarea maxLength={2000} className={field} value={comment} onChange={e => setComment(e.target.value)} /></label><label className="block text-sm">Motivo de devolución<select className={field} value={reason} onChange={e => setReason(e.target.value)}>{config.reasons.map(r => <option key={r} value={r}>{reasons[r] || r}</option>)}</select></label><label className="block text-sm">Documento o campo afectado<input maxLength={200} className={field} value={target} onChange={e => setTarget(e.target.value)} /></label><div className="flex flex-wrap gap-3"><button className={button} disabled={busy || dirty || !comment.trim() || !target.trim()} onClick={() => transition('correct')}>Solicitar corrección</button><button className={button} disabled={busy || dirty || !comment.trim() || !!selected.missing.length || !!selected.rule_report?.remaining || selected.rule_report?.results.some(r=>r.status==='error') || (selected.rule_report?.manual && !reviewChecks.includes('rules_reviewed')) || Object.keys(selected.review_checks || {}).some(key => !reviewChecks.includes(key))} onClick={() => transition('validate')}>Validar y registrar en Pendientes</button></div></div>}
                        </section>
                        {(!selected.intake || selected.status === 'validated') && <section className="space-y-3 rounded-2xl bg-white p-5 shadow-sm"><h2 className="font-semibold">Registro operativo en Pendientes</h2><p className="text-sm">{selected.pending_registration?.notice || 'Se creará al validar el expediente.'}</p>{selected.pending_registration?.status === 'failed' && <p role="alert" className="text-sm text-amber-800">La validación de mesa está guardada. El registro en Pendientes necesita confirmación; reintentar no crea un segundo movimiento.</p>}{selected.pending_registration?.url && <Link className="inline-block font-semibold text-sky-800 underline" href={selected.pending_registration.url}>Abrir registro en {selected.pending_registration.source === 'siniestros' ? 'Siniestros' : 'Emisión y Servicios'}</Link>}{config?.can_review && selected.status === 'validated' && selected.pending_registration?.status !== 'registered' && <button className={button} disabled={busy || dirty} onClick={() => void run(async () => { const updated = await api<Case>(`/cases/${selected.id}/register-pending`, 'POST', { revision: selected.revision }); save(updated); setNotice(updated.pending_registration?.status === 'registered' ? 'Registro operativo confirmado.' : 'La validación sigue guardada; revisa el aviso del registro operativo.'); })}>{selected.pending_registration?.status === 'failed' ? 'Reintentar registro en Pendientes' : 'Registrar en Pendientes'}</button>}<p className="text-xs text-slate-500">Se reutiliza la carpeta del movimiento. Quien valida queda como responsable inicial. El seguimiento operativo continúa en Pendientes.</p></section>}
                        <section className="rounded-2xl bg-white p-5"><h2 className="mb-4 font-semibold">Historial del movimiento</h2><ol className="space-y-4">{[...selected.history].reverse().map((entry, index) => <li key={`${entry.revision}-${index}`} className="border-l-2 border-slate-200 pl-4 text-sm"><p className="font-medium">{actions[entry.action] || entry.action}</p><p className="text-xs text-slate-500">{entry.actor} · {new Date(entry.at).toLocaleString('es-MX')} · Versión {entry.revision}</p>{entry.comment && <p className="mt-1 whitespace-pre-wrap">{entry.target && `${entry.target}: `}{entry.comment}{entry.reason && ` (${reasons[entry.reason] || entry.reason})`}</p>}</li>)}</ol></section>
                    </>}
                </div>}
            </div>
        </div>
    </div>;
}
