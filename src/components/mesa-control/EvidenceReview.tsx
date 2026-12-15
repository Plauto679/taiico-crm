'use client';
import { useState } from 'react';

export type EvidenceCandidate = { id: string; parts?:string[]; field: string; value: string; page: number; excerpt: string; method: string; role: string; warnings: string[]; can_apply_to_case: boolean };
export type ReviewDecision = { candidate_id: string; decision: string; role: string; person: string; corrected_value: string; reason: string };
export function EvidenceReview({ candidate, documentUrl, disabled, onReview, initial='confirmed',previous }: { initial?:string;previous?:{role:string;person:string;value:string}; candidate: EvidenceCandidate; documentUrl: string; disabled: boolean; onReview: (decision: ReviewDecision) => void }) {
    const [decision, setDecision] = useState(initial);
    const [role, setRole] = useState(previous?.role||'unassigned');
    const [person, setPerson] = useState(previous?.person||'');
    const [value, setValue] = useState(previous?.value||candidate.value);
    const [reason, setReason] = useState('');
    return <div className="mt-3 space-y-2 border-t pt-3">
        <a href={`${documentUrl}?preview=true#page=${candidate.page}`} target="_blank" rel="noopener noreferrer" className="text-sm underline">Abrir evidencia original · página {candidate.page}</a>
        {candidate.warnings?.map(w => <p key={w} className="text-xs text-amber-800">{w}</p>)}
        <p className="text-xs">Esta decisión conserva la lectura original y no modifica los campos de Pendientes.</p>
        <label className="block text-sm">Persona o entidad<input value={person} onChange={e => setPerson(e.target.value)} maxLength={200} className="block w-full rounded border p-2" /></label>
        <label className="block text-sm">Rol<select value={role} onChange={e => setRole(e.target.value)} className="block rounded border p-2"><option value="unassigned">Solo lectura del dato</option>{Object.entries({ contractor: 'Contratante', insured: 'Asegurado', representative: 'Representante legal', agent: 'Agente', issuer: 'Emisor del documento', other: 'Otro' }).map(([k,v]) => <option key={k} value={k}>{v}</option>)}</select></label>
        <label className="block text-sm">Decisión<select value={decision} onChange={e => setDecision(e.target.value)} className="block rounded border p-2"><option value="confirmed">Confirmar dato</option><option value="corrected">Corregir lectura</option><option value="rejected">Descartar candidato</option></select></label>
        {decision === 'corrected' && <label className="block text-sm">Valor corregido<input autoFocus value={value} onChange={e => setValue(e.target.value)} maxLength={200} className="block w-full rounded border p-2" /></label>}
        <label className="block text-sm">Motivo{decision !== 'confirmed' ? ' (obligatorio)' : ''}<input value={reason} onChange={e => setReason(e.target.value)} maxLength={1000} className="block w-full rounded border p-2" /></label>
        <button type="button" className="text-sm font-semibold underline disabled:opacity-40" disabled={disabled || (role!=='unassigned' && !person.trim()) || (decision !== 'confirmed' && !reason.trim()) || (decision === 'corrected' && !value.trim())} onClick={() => onReview({ candidate_id: candidate.id, decision, role, person, corrected_value: decision === 'corrected' ? value : '', reason })}>Guardar revisión con evidencia</button>
    </div>;
}
