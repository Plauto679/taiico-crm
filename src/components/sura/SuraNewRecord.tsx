'use client';

import { useEffect, useRef, useState, type FormEvent } from 'react';
import { X } from 'lucide-react';
import { fetchFromApi } from '@/lib/api';

export function SuraNewRecord({ onClose, onSaved }: { onClose: () => void; onSaved: () => void }) {
    const dialog = useRef<HTMLDialogElement>(null);
    const [saving, setSaving] = useState(false);
    const [error, setError] = useState('');
    useEffect(() => { const element = dialog.current; element?.showModal(); return () => element?.close(); }, []);
    async function submit(event: FormEvent<HTMLFormElement>) {
        event.preventDefault();
        const form = new FormData(event.currentTarget);
        const values = Object.fromEntries(form.entries());
        setSaving(true); setError('');
        try {
            await fetchFromApi('/sura-emision/records', {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ ...values, risk_types: String(values.risk_types || '').split(',').map(v => v.trim()).filter(Boolean) }),
            });
            onSaved();
        } catch (cause) {
            setError(cause instanceof Error ? cause.message.replace(/^API Error:\s*/, '') : 'No fue posible guardar el registro.');
        } finally { setSaving(false); }
    }
    const field = (label: string, name: string, required = true, type = 'text') => <label className="grid gap-1.5 text-sm font-semibold text-slate-700">{label}<input name={name} type={type} required={required} maxLength={type === 'text' ? 200 : undefined} className="min-w-0 rounded-lg border border-slate-300 px-3 py-2.5 font-normal text-slate-900" /></label>;
    return <dialog ref={dialog} aria-labelledby="sura-new-title" onCancel={event => { event.preventDefault(); if (!saving) onClose(); }} className="m-auto max-h-[90dvh] w-[calc(100%-2rem)] max-w-2xl overflow-y-auto rounded-2xl bg-white p-0 text-slate-900 shadow-2xl backdrop:bg-slate-950/50">
        <form onSubmit={submit}>
            <header className="flex items-start justify-between border-b px-6 py-5"><div><h2 id="sura-new-title" className="text-2xl font-bold">Nuevo registro</h2><p className="text-sm text-slate-500">SURA</p></div><button type="button" disabled={saving} onClick={onClose} aria-label="Cerrar nuevo registro" className="rounded-full p-2 text-slate-500"><X /></button></header>
            <fieldset disabled={saving} className="grid gap-4 p-6 sm:grid-cols-2">
                {field('Oficina', 'office')}{field('Ramo', 'branch')}
                {field('Póliza', 'policy_number')}{field('Contratante', 'contractor')}
                {field('Inicio vigencia', 'start_date', true, 'date')}{field('Fin vigencia', 'end_date', true, 'date')}
                {field('Tipos de riesgo (separados por coma)', 'risk_types')}{field('Clave de agente', 'agent_code')}
            </fieldset>
            {error && <p role="alert" className="mx-6 mb-4 rounded-lg bg-red-50 p-3 text-sm text-red-700">{error}</p>}
            <footer className="flex justify-end gap-3 border-t bg-slate-50 px-6 py-4"><button type="button" onClick={onClose} disabled={saving} className="rounded-lg border border-slate-300 px-4 py-2 font-semibold">Cancelar</button><button disabled={saving} className="rounded-lg bg-blue-600 px-5 py-2 font-semibold text-white disabled:opacity-60">{saving ? 'Guardando…' : 'Guardar'}</button></footer>
        </form>
    </dialog>;
}
