'use client';

import { FormEvent, useState, useEffect, useRef } from 'react';
import { CollectionFollowUp, CollectionFollowUpContext, CollectionMailDraft } from '@/lib/types/cobranza';
import { prepareCollectionMail, sendCollectionMail } from '@/modules/cobranza/service';

export function CollectionMailComposer({ context, policy, disabled, onBusy, onSent }: {
    context: CollectionFollowUpContext; policy: string; disabled: boolean;
    onBusy: (busy: boolean) => void; onSent: (entry: CollectionFollowUp) => void;
}) {
    const [draft, setDraft] = useState<CollectionMailDraft | null>(null);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState('');
    const [sent, setSent] = useState(false);
    const [attempted, setAttempted] = useState(false);
    const initialized = useRef(false);
    useEffect(() => { if (!initialized.current) { initialized.current = true; void prepare(); } }, []); // eslint-disable-line react-hooks/exhaustive-deps
    const inputClass = 'mt-1 w-full rounded-lg border border-slate-300 bg-white p-2 text-sm text-slate-900 disabled:bg-slate-100';

    async function prepare() {
        setBusy(true); onBusy(true); setError('');
        try { setDraft(await prepareCollectionMail(context, policy)); }
        catch (error) { setError(error instanceof Error ? error.message : 'No fue posible preparar el correo.'); }
        finally { setBusy(false); onBusy(false); }
    }

    async function send(event: FormEvent) {
        event.preventDefault();
        if (!draft || busy || sent) return;
        setBusy(true); onBusy(true); setError(''); setAttempted(true);
        try {
            const entry = await sendCollectionMail(draft.id, { to: draft.to, subject: draft.subject, body: draft.body });
            setSent(true); onSent(entry);
        } catch (error) { setError(error instanceof Error ? error.message : 'No fue posible confirmar el envío.'); }
        finally { setBusy(false); onBusy(false); }
    }

    return <section className="space-y-3" aria-label="Aviso de cancelación por correo">
        <h3 className="font-semibold">Aviso de cancelación por correo</h3>
        {!draft && <><p className="text-sm text-slate-600">Revisa el mensaje y el correo del cliente antes de enviarlo desde tu cuenta configurada.</p>
            <button type="button" disabled={disabled || busy} onClick={prepare} className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50">{busy ? 'Preparando…' : 'Enviar aviso de cancelación'}</button></>}
        {draft && !sent && <form onSubmit={send} className="space-y-3">
            <p className="break-words text-sm"><strong>De:</strong> {draft.sender}</p>
            <label className="block text-sm font-medium">Correo del cliente<input type="email" required maxLength={254} value={draft.to} disabled={busy || attempted} onChange={event => setDraft({ ...draft, to: event.target.value })} placeholder="cliente@ejemplo.com" className={inputClass} /></label>
            {!draft.to && <p className="text-xs text-amber-900">No hay un correo disponible. Introduce y verifica el correo del cliente para este envío.</p>}
            <label className="block text-sm font-medium">Asunto<input required maxLength={250} value={draft.subject} disabled={busy || attempted} onChange={event => setDraft({ ...draft, subject: event.target.value })} className={inputClass} /></label>
            <label className="block text-sm font-medium">Mensaje<textarea aria-label="Mensaje" required maxLength={10000} rows={8} value={draft.body} disabled={busy || attempted} onChange={event => setDraft({ ...draft, body: event.target.value })} className={inputClass} /></label>
            <p className="text-xs text-slate-600">Al enviar, se registrarán automáticamente el destinatario, el mensaje, la fecha y tu usuario en la bitácora.</p>
            <div className="flex flex-wrap gap-2">
                <button disabled={disabled || busy || !draft.to.trim() || !draft.subject.trim() || !draft.body.trim()} className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50">{busy ? 'Enviando…' : attempted ? 'Reintentar / recuperar registro' : 'Enviar correo y registrar'}</button>
                {!attempted && <button type="button" disabled={disabled || busy} onClick={() => { setDraft(null); setError(''); }} className="rounded-lg border border-slate-300 px-4 py-2 text-sm">Cancelar</button>}
            </div>
        </form>}
        {error && <p role="alert" className="whitespace-pre-wrap text-sm text-red-700">{error}</p>}
        {sent && <p role="status" className="text-sm font-semibold text-emerald-800">Correo enviado y registrado en la bitácora.</p>}
    </section>;
}
