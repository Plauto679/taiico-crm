'use client';

import { useEffect, useState } from 'react';
import { CheckCircle2, Upload } from 'lucide-react';
import { fetchFromApi } from '@/lib/api';
import { ClaimData, workflowLabels } from './ReimbursementFields';

type Options = Pick<ClaimData, 'workflow' | 'claim_stage' | 'hospital_phase'> & { recognition: boolean };
type Props = {
    agents: { name: string; rfc: string; promotoria: string }[];
    agent: string;
    onAgent: (value: string) => void;
    existing: { requirements: string[]; documents: { name: string; kind: string; id: string }[]; data: Options } | null;
    disabled: boolean;
    upload: (options: Options, category: string, files: File[]) => void;
};
const field = 'mt-1 block w-full rounded-xl border border-slate-300 bg-white p-3 text-sm';
const initial: Options = { workflow: 'emision_gmm', recognition: false, claim_stage: '', hospital_phase: '' };

export function DocumentIntake({ agents, agent, onAgent, existing, disabled, upload }: Props) {
    const [choice, setChoice] = useState(initial);
    const [preview, setPreview] = useState<{key: string; requirements: string[]; error?: string}>();
    const options = existing?.data ?? choice;
    const key = JSON.stringify(choice);
    const ready = options.workflow === 'emision_gmm' || (!!options.claim_stage &&
        (options.workflow !== 'pago_directo_gmm' || !!options.hospital_phase));
    useEffect(() => {
        if (existing || !ready) return;
        let active = true;
        fetchFromApi<{requirements: string[]}>('/mesa-control/intake/requirements', {
            method: 'POST', headers: {'Content-Type':'application/json'}, body: key,
        }).then(result => { if (active) setPreview({key, requirements: result.requirements}); })
          .catch(() => { if (active) setPreview({key, requirements: [], error: 'No se pudo cargar la lista. Vuelve a abrir la solicitud.'}); });
        return () => { active = false; };
    }, [key, existing, ready]);
    const list = existing?.requirements ?? (key === preview?.key ? preview.requirements : []);
    const docs = existing?.documents ?? [];
    const emission=options.workflow==='emision_gmm';
    const required=list.filter(k=>!emission || k!=='Comprobante de domicilio');
    const count = required.filter(name => docs.some(d => d.kind === name)).length;
    return <section className="space-y-5 rounded-2xl bg-white p-5 shadow-sm">
        <h2 className="text-lg font-semibold">{existing ? workflowLabels[options.workflow] + ' · ' + existing.documents.length + ' archivos' : 'Carga los documentos del trámite'}</h2>
        {!existing && <fieldset disabled={disabled} className="grid min-w-0 gap-4 text-sm sm:grid-cols-2">
            <label>Trámite<select className={field} value={choice.workflow} onChange={e => setChoice({...initial, workflow:e.target.value as Options['workflow']})}>
                {Object.entries(workflowLabels).map(([k,label])=><option key={k} value={k}>{k==='emision_gmm' ? 'Emisión GMM · Persona física' : label}</option>)}
            </select></label>
            {agents.length !== 1 && <label>Agente responsable<select className={field} value={agent} onChange={e=>onAgent(e.target.value)}>
                <option value="">Selecciona un agente</option>{agents.map(a=><option key={a.rfc} value={a.rfc}>{a.name} · {a.promotoria}</option>)}
            </select></label>}
            {choice.workflow === 'emision_gmm' ?
                <label className="flex items-center gap-2 sm:col-span-2"><input type="checkbox" checked={choice.recognition} onChange={e=>setChoice({...choice,recognition:e.target.checked})}/>Solicita reconocimiento de antigüedad</label> :
                <label>Tipo de solicitud<select className={field} value={choice.claim_stage} onChange={e=>setChoice({...choice,claim_stage:e.target.value as Options['claim_stage']})}>
                    <option value="">Selecciona una opción</option><option value="initial">Inicial</option><option value="complement">Complemento</option>
                </select></label>}
            {choice.workflow === 'pago_directo_gmm' && <label>Etapa hospitalaria<select className={field} value={choice.hospital_phase} onChange={e=>setChoice({...choice,hospital_phase:e.target.value as Options['hospital_phase']})}>
                <option value="">Selecciona la etapa</option><option value="admission">Ingreso</option><option value="stay">Estancia</option><option value="discharge">Egreso</option>
            </select></label>}
        </fieldset>}
        {options.workflow==='pago_directo_gmm' && <p className="text-sm text-amber-900">Esta carga no reporta el ingreso al hospital. En una emergencia, busca atención de inmediato.</p>}
        {ready && !list.length && <p role="status">{preview?.key===key && preview.error || 'Consultando requisitos…'}</p>}
        {!!list.length && <>
            <div className="rounded-xl bg-sky-50 p-4">
                <h3 className="font-semibold text-sky-950">{count} de {required.length} requisitos base con archivo</h3>
                <p className="mt-1 text-sm text-slate-700">{options.workflow === 'emision_gmm' ? 'Mesa leerá la solicitud y la cotización para identificar al contratante, su RFC y el producto.' : 'Administración revisará los datos y podrá solicitar soportes adicionales.'} Puedes adjuntar varios archivos por categoría.</p>
                {!existing && <p className="mt-1 text-xs">{agent ? 'El primer archivo crea el expediente y fija el trámite seleccionado.' : 'Selecciona el agente para habilitar la carga.'}</p>}
            </div>
            <ul className="divide-y divide-slate-200">{[...list,'Documentos adicionales'].map(kind=>{
                const files=docs.filter(d=>d.kind===kind);
                const identity=emission && kind==='Identificación oficial';
                const locked=disabled || (!existing && !agent);
                return <li key={kind} className="flex flex-wrap items-center justify-between gap-3 py-4">
                    <div className="min-w-0 flex-1 basis-48"><div className="flex items-start gap-2 text-sm font-medium">
                        {!!files.length && <CheckCircle2 size={18} className="shrink-0 text-emerald-700"/>}{kind}{kind==='Documentos adicionales'?' (opcional)':''}
                    </div>
                    {identity && <p className="mt-1 text-xs text-slate-600">{files.length} identificaciones recibidas. Adjunta un archivo por persona con ambas caras completas y la leyenda de cotejo del agente. Puedes seleccionar varios a la vez.</p>}
                    {emission && kind==='Comprobante de domicilio' && <p className="mt-1 text-xs text-slate-600">Obligatorio si falta el domicilio completo o difiere de la solicitud. Adjunta los comprobantes que correspondan.</p>}
                    {kind==='Carta Firma SUD' && <p className="mt-1 text-xs text-slate-600">Formato físico firmado o firma digital, incluido Sign Now.</p>}
                    {files.map(d=><p key={d.id} className="mt-1 break-all text-xs text-emerald-800">{d.name}</p>)}</div>
                    <label className={'inline-flex items-center gap-2 rounded-lg border border-sky-800 px-3 py-2 text-sm font-medium text-sky-900 focus-within:ring-2 ' + (locked?'opacity-40':'cursor-pointer hover:bg-sky-50')}>
                        <Upload size={16}/>{identity ? (files.length?'Agregar otra identificación':'Subir identificaciones') : files.length?'Agregar otro':'Subir archivo'}
                        <input type="file" multiple disabled={locked} className="sr-only" aria-label={'Subir ' + kind}
                            accept={kind==='Facturas XML'?'.xml':kind==='Facturas PDF'?'.pdf':'.pdf,.jpg,.jpeg,.png'}
                            onChange={e=>{const files=Array.from(e.target.files || []);e.target.value='';if(files.length) upload(options,kind,files);}}/>
                    </label>
                </li>;
            })}</ul>
            <p className="text-xs text-slate-600">PDF, JPG o PNG de hasta 25 MB. Para lectura automática, imágenes de hasta 4 MB y PDF de hasta 120 páginas. {options.workflow==='reembolso_gmm' && 'XML de hasta 1 MB en su categoría.'}</p>
        </>}
    </section>;
}
