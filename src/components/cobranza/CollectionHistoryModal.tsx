'use client';

import { FormEvent, useEffect, useRef, useState } from 'react';
import { CollectionWhatsAppComposer } from './CollectionWhatsAppComposer';
import { CollectionMailComposer } from './CollectionMailComposer';
import { Loader2, X } from 'lucide-react';
import { CollectionFollowUp, CollectionFollowUpContext } from '@/lib/types/cobranza';
import { createCollectionFollowUp, getCollectionFollowUps } from '@/modules/cobranza/service';

export function formatCollectionDate(value: string) {
    return new Intl.DateTimeFormat('es-MX', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'America/Mexico_City' }).format(new Date(value));
}

export function CollectionHistoryModal({ context, policy, client, onClose, onSaved }: {
    context: CollectionFollowUpContext; policy: string; client: string;
    onClose: () => void; onSaved: (entry: CollectionFollowUp, count: number) => void;
}) {
    const dialog = useRef<HTMLDialogElement>(null);
    const [history, setHistory] = useState<CollectionFollowUp[]>([]);
    const [canOperate, setCanOperate] = useState(false);
    const [loading, setLoading] = useState(true);
    const [saving, setSaving] = useState(false);
    const [sendingMail, setSendingMail] = useState(false);
    const [sendingWhatsApp, setSendingWhatsApp] = useState(false);
    const busy = saving || sendingMail || sendingWhatsApp;
    const [loadError, setLoadError] = useState('');
    const [saveError, setSaveError] = useState('');
    const [attempt, setAttempt] = useState(0);
    const [channel, setChannel] = useState<CollectionFollowUp['channel']>('Correo electrónico');
    const [outcome, setOutcome] = useState<CollectionFollowUp['outcome']>('Contacto realizado');
    const [comment, setComment] = useState('');
    const { insurer, branch } = context;

    useEffect(() => {
        dialog.current?.showModal();
    }, []);

    useEffect(() => {
        let active = true;
        getCollectionFollowUps({ insurer, branch }, policy).then(response => {
            if (active) { setHistory(response.entries); setCanOperate(response.can_operate); }
        }).catch(error => { if (active) setLoadError(error instanceof Error ? error.message : 'No fue posible consultar la bitácora.'); })
            .finally(() => { if (active) setLoading(false); });
        return () => { active = false; };
    }, [insurer, branch, policy, attempt]);

    async function save(event: FormEvent) {
        event.preventDefault();
        if (!comment.trim() || saving) return;
        setSaving(true); setSaveError('');
        try {
            const entry = await createCollectionFollowUp(context, { policy_number: policy, channel, outcome, comment: comment.trim() });
            setHistory(current => [entry, ...current]);
            onSaved(entry, history.length + 1);
            setComment('');
        } catch (error) {
            setSaveError(error instanceof Error ? error.message : 'No fue posible guardar el seguimiento.');
        } finally { setSaving(false); }
    }

    const inputClass = 'mt-1 w-full rounded-lg border border-slate-300 bg-white p-2 text-sm text-slate-900';
    return (
        <dialog ref={dialog} aria-labelledby="collection-history-title" onCancel={event => { event.preventDefault(); if (!busy) onClose(); }} className="fixed inset-0 m-auto max-h-[90dvh] w-[calc(100%-2rem)] max-w-2xl overflow-y-auto rounded-xl bg-white p-0 text-slate-900 shadow-xl backdrop:bg-black/50">
            <div className="flex items-start justify-between border-b p-5">
                <div><h2 id="collection-history-title" className="text-xl font-semibold">Bitácora de cobranza</h2><p className="mt-1 text-sm text-slate-600">{client || 'Cliente'} · Póliza {policy}</p><p className="text-xs text-slate-500">{insurer} {branch !== 'GENERAL' ? `· ${branch}` : ''} · Horario de Ciudad de México</p></div>
                <button type="button" disabled={busy} onClick={onClose} aria-label="Cerrar bitácora" className="rounded p-1 hover:bg-slate-100 disabled:opacity-50"><X size={22} /></button>
            </div>
            <div className="space-y-5 p-5">
                {loading && <p role="status" className="flex items-center gap-2"><Loader2 className="animate-spin" size={18} /> Cargando historial…</p>}
                {loadError && <div role="alert" className="rounded bg-red-50 p-3 text-sm text-red-700">{loadError}<button className="ml-3 underline" onClick={() => { setLoadError(''); setLoading(true); setAttempt(value => value + 1); }}>Reintentar</button></div>}
                {!loading && !loadError && canOperate && <CollectionMailComposer context={context} policy={policy} disabled={saving || sendingWhatsApp} onBusy={setSendingMail} onSent={entry => {
                    const entries = [entry, ...history.filter(item => item.id !== entry.id)];
                    setHistory(entries); onSaved(entry, entries.length);
                }} />}
                {!loading && !loadError && canOperate && <CollectionWhatsAppComposer context={context} policy={policy} disabled={saving || sendingMail} onBusy={setSendingWhatsApp} onSent={entry => {
                    const entries = [entry, ...history.filter(item => item.id !== entry.id)];
                    setHistory(entries); onSaved(entry, entries.length);
                }} />}
                {!loading && !loadError && canOperate && <form onSubmit={save} className="space-y-3 rounded-xl border border-blue-200 bg-blue-50 p-4">
                    <h3 className="font-semibold">Agregar seguimiento</h3>
                    <p className="text-xs text-slate-600">Registra la gestión realizada. Guardar esta nota no envía mensajes al cliente.</p>
                    <div className="grid gap-3 sm:grid-cols-2">
                        <label className="text-sm font-medium">Medio de contacto<select value={channel} disabled={busy} onChange={event => setChannel(event.target.value as CollectionFollowUp['channel'])} className={inputClass}>{['Correo electrónico', 'WhatsApp', 'Llamada', 'Otro'].map(value => <option key={value}>{value}</option>)}</select></label>
                        <label className="text-sm font-medium">Resultado / motivo<select value={outcome} disabled={busy} onChange={event => setOutcome(event.target.value as CollectionFollowUp['outcome'])} className={inputClass}>{['Contacto realizado', 'Sin respuesta', 'Aviso de cancelación', 'Promesa de pago', 'Nota interna'].map(value => <option key={value}>{value}</option>)}</select></label>
                    </div>
                    <label className="block text-sm font-medium">Detalle<textarea required maxLength={5000} rows={3} disabled={busy} value={comment} onChange={event => setComment(event.target.value)} placeholder="Ej. Se notificó por correo que la póliza está por cancelarse; pendiente de respuesta del cliente." className={inputClass} /></label>
                    {saveError && <p role="alert" className="text-sm text-red-700">{saveError}</p>}
                    <button disabled={busy || !comment.trim()} className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-50">{saving ? 'Guardando…' : 'Guardar seguimiento'}</button>
                </form>}
                {!loading && !loadError && <section aria-label="Historial de seguimientos" aria-live="polite" className="space-y-3">
                    <h3 className="font-semibold">Historial ({history.length})</h3>
                    {!history.length && <p className="text-sm text-slate-500">Sin seguimientos registrados.</p>}
                    {history.map(entry => <article key={entry.id} className="rounded-lg border border-slate-200 p-4">
                        <div className="flex flex-wrap justify-between gap-2 text-sm"><strong>{entry.channel} · {entry.outcome}</strong><time dateTime={entry.occurred_at} className="text-slate-500">{formatCollectionDate(entry.occurred_at)}</time></div>
                        <p className="mt-1 text-xs text-slate-500">Registrado por {entry.username}</p>
                        {entry.whatsapp && <p className="mt-1 break-words text-xs text-emerald-700">Aceptado por WhatsApp{entry.whatsapp.test_mode ? ' · Prueba' : ''} · Para: {entry.whatsapp.recipient} · ID: {entry.whatsapp.message_id}</p>}
                        {entry.email && <p className="mt-1 break-words text-xs text-emerald-700">Envío confirmado · De: {entry.email.sender} · Para: {entry.email.to}</p>}
                        <p className="mt-3 whitespace-pre-wrap break-words text-sm">{entry.comment}</p>
                    </article>)}
                </section>}
            </div>
        </dialog>
    );
}
