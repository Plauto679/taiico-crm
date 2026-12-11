'use client';
import { useState } from 'react';

type Decision = { result: string; comment: string; actor: string; at: string; evidence?: { document_id: string; page: number } };
type Rule = { id: string; label: string; applies: boolean | null; status: string; instruction: string; source_url: string; source_section: string; verified_on: string; review?: Decision };
export type ClaimAssessment = { fingerprint: string; version: string; notice: string; discrepancies: { person: string; field: string; evidence: { document_id: string; page: number; value: string }[] }[]; rules: Rule[]; case_management: { notice: string; agent_message: string; source_url: string; verified_on: string; review?: Decision } };
export type ClaimReviewRequest = { assessment_fingerprint: string; rule_id: string; result: string; comment: string; document_id: string; page: number; patient_diagnosis_documented: boolean };
const statuses: Record<string, string> = { needs_context: 'Condición por confirmar', not_applicable: 'No aplica según datos guardados', attached_unverified: 'Archivo localizado; revisar contenido', not_located: 'Documento no localizado en esta categoría' };
const outcomes: Record<string, string> = { reviewed: 'Revisado con evidencia', incomplete: 'Incompleto', needs_clarification: 'Requiere aclaración', not_applicable: 'No aplica', consider_program: 'Considerar programa' };
export function ClaimReviewPanel({ assessment, documents, caseId, canReview, busy, onReview }: { assessment: ClaimAssessment; documents: { id: string; name: string }[]; caseId: string; canReview: boolean; busy: boolean; onReview: (review: ClaimReviewRequest) => void }) {
    const [ruleId, setRuleId] = useState('');
    const [result, setResult] = useState('needs_clarification');
    const [comment, setComment] = useState('');
    const [document, setDocument] = useState('');
    const [page, setPage] = useState(1);
    const [diagnosis, setDiagnosis] = useState(false);
    const program = ruleId === 'case_management';
    const selectedRule = assessment.rules.find(r => r.id === ruleId);
    const needsEvidence = result === 'reviewed' || result === 'consider_program';
    function decision(value?: Decision) {
        return value && <p className="mt-2 rounded bg-sky-50 p-2 text-xs">{outcomes[value.result]} · {value.actor} · {new Date(value.at).toLocaleString('es-MX')} · {value.comment}{value.evidence && <a className="ml-2 underline" href={`/api/mesa-control/cases/${caseId}/documents/${value.evidence.document_id}?preview=true#page=${value.evidence.page}`} target="_blank" rel="noopener noreferrer">Evidencia · página {value.evidence.page}</a>}</p>;
    }
    return <section className="space-y-4 rounded-2xl bg-white p-5 shadow-sm">
        <h2 className="font-semibold">Recepción y revisión de Siniestros</h2>
        <p className="text-sm">{assessment.notice}</p>
        <p className="text-xs text-slate-500">Criterios consultados el 24/11/2026. Los cambios del expediente requieren revisar nuevamente las decisiones.</p>
        {assessment.discrepancies?.map((difference,i) => <div key={i} className="rounded border border-amber-300 bg-amber-50 p-3 text-sm"><strong>Datos revisados en conflicto: {difference.person} · {difference.field}</strong>{difference.evidence.map((e,n) => <p key={n}>{e.value} · <a className="underline" target="_blank" rel="noopener noreferrer" href={`/api/mesa-control/cases/${caseId}/documents/${e.document_id}?preview=true#page=${e.page}`}>Página {e.page}</a></p>)}<p>Revisar ambas evidencias; no se eligió un valor automáticamente.</p></div>)}
        {assessment.rules.map(rule => <article key={rule.id} className="rounded border p-3">
            <h3 className="text-sm font-semibold">{rule.label}</h3><p className="text-xs text-amber-800">{statuses[rule.status]}</p>
            <p className="mt-1 text-sm">{rule.instruction}</p>
            <a className="text-xs underline" href={rule.source_url} target="_blank" rel="noopener noreferrer">Fuente MetLife · {rule.source_section} · {rule.verified_on}</a>
            {decision(rule.review)}
            {canReview && <button type="button" className="ml-3 text-xs underline" disabled={busy} onClick={() => { setRuleId(rule.id); setResult('needs_clarification'); setDocument(''); setComment(''); setDiagnosis(false); }}>Registrar revisión</button>}
        </article>)}
        <aside className="rounded border border-sky-200 bg-sky-50 p-3">
            <h3 className="font-semibold">Oportunidad de acompañamiento: Case Management</h3><p className="text-sm">{assessment.case_management.notice}</p>
            <a className="text-sm underline" href={assessment.case_management.source_url} target="_blank" rel="noopener noreferrer">Consultar criterios y proceso oficial</a>
            <details className="mt-2 text-sm"><summary>Texto sugerido para el agente · no enviado</summary><p>{assessment.case_management.agent_message}</p></details>
            {decision(assessment.case_management.review)}
            {canReview && <button type="button" className="mt-2 text-sm underline" disabled={busy} onClick={() => { setRuleId('case_management'); setResult('needs_clarification'); setDocument(''); setComment(''); setDiagnosis(false); }}>Revisar oportunidad</button>}
        </aside>
        {canReview && ruleId && <div className="space-y-3 rounded border p-3">
            <h3 className="font-semibold">{program ? 'Case Management' : selectedRule?.label}</h3>
            <label className="block text-sm">Resultado<select className="ml-2 rounded border p-2" value={result} onChange={e => setResult(e.target.value)}>{Object.entries(outcomes).filter(([k]) => program ? k !== 'reviewed' && k !== 'incomplete' : k !== 'consider_program').map(([k,v]) => <option key={k} value={k} disabled={k === 'reviewed' && selectedRule?.applies !== true}>{v}</option>)}</select></label>
            <label className="block text-sm">Documento de evidencia<select className="block w-full rounded border p-2" value={document} onChange={e => { setDocument(e.target.value); setPage(1); }}><option value="">Seleccionar documento</option>{documents.map(d => <option key={d.id} value={d.id}>{d.name}</option>)}</select></label>
            <label className="block text-sm">Página<input type="number" min={1} max={120} className="ml-2 w-20 rounded border p-2" value={page} onChange={e => setPage(Number(e.target.value))} /></label>
            <label className="block text-sm">Observación<textarea maxLength={2000} value={comment} onChange={e => setComment(e.target.value)} className="block w-full rounded border p-2" /></label>
            {program && <label className="flex gap-2 text-sm"><input type="checkbox" checked={diagnosis} onChange={e => setDiagnosis(e.target.checked)} />Revisé un diagnóstico documentado del paciente; no una sospecha, negación ni antecedente familiar.</label>}
            <button type="button" className="text-sm font-semibold underline disabled:opacity-40" disabled={busy || comment.trim().length < 3 || !Number.isInteger(page) || page < 1 || page > 120 || (needsEvidence && !document) || (result === 'consider_program' && !diagnosis)} onClick={() => onReview({ assessment_fingerprint: assessment.fingerprint, rule_id: ruleId, result, comment, document_id: document, page, patient_diagnosis_documented: diagnosis })}>Guardar revisión; no enviar</button>
        </div>}
    </section>;
}
