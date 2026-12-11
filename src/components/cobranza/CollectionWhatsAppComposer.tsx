'use client';
import { FormEvent, useEffect, useState } from 'react';
import { CollectionFollowUp, CollectionFollowUpContext, CollectionWhatsAppDraft, WhatsAppChannelStatus } from '@/lib/types/cobranza';
import { getCollectionWhatsAppStatus, prepareCollectionWhatsApp, sendCollectionWhatsApp } from '@/modules/cobranza/service';

export function CollectionWhatsAppComposer({ context, policy, disabled, onBusy, onSent }: {
    context: CollectionFollowUpContext; policy: string; disabled: boolean;
    onBusy: (busy: boolean) => void; onSent: (entry: CollectionFollowUp) => void;
}) {
    const [status, setStatus] = useState<WhatsAppChannelStatus | null>(null);
    const [draft, setDraft] = useState<CollectionWhatsAppDraft | null>(null);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState('');
    const [consent, setConsent] = useState(false);
    const [attempted, setAttempted] = useState(false);
    const [sent, setSent] = useState(false);
    const [reload, setReload] = useState(0);
    useEffect(() => {
        let active = true;
        getCollectionWhatsAppStatus().then(value => { if (active) setStatus(value); })
            .catch(error => { if (active) setError(error instanceof Error ? error.message : 'No se pudo consultar WhatsApp.'); });
        return () => { active = false; };
    }, [reload]);

    async function prepare() {
        setBusy(true); onBusy(true); setError(''); setConsent(false);
        try { const result = await prepareCollectionWhatsApp(context, policy); setDraft(result); setStatus(result.channel); }
        catch (error) { setError(error instanceof Error ? error.message : 'No fue posible preparar el aviso.'); }
        finally { setBusy(false); onBusy(false); }
    }
    async function send(event: FormEvent) {
        event.preventDefault();
        if (!draft || !status?.ready || !consent || busy || sent) return;
        setBusy(true); onBusy(true); setError(''); setAttempted(true);
        try { const entry = await sendCollectionWhatsApp(draft.id, draft.recipient, consent); setSent(true); onSent(entry); }
        catch (error) { setError(error instanceof Error ? error.message : 'No se pudo confirmar el envío.'); }
        finally { setBusy(false); onBusy(false); }
    }
    return <section aria-label="Aviso por WhatsApp" className="space-y-3 rounded-xl border border-emerald-200 bg-emerald-50 p-4">
        <h3 className="font-semibold">Aviso de cancelación por WhatsApp</h3>
        {!status && !error && <p className="text-sm" role="status">Consultando configuración…</p>}
        {status && !status.ready && <div className="space-y-2 text-sm text-slate-700">
            <p className="font-semibold">Pendiente de vincular y configurar WhatsApp de Taiico</p>
            <p>Puedes revisar el aviso. El envío se habilitará cuando el número y la plantilla estén configurados.</p>
            <details><summary className="cursor-pointer font-medium">Qué falta para activarlo</summary><ul className="mt-2 list-disc space-y-1 pl-5">{status.pending.map(item => <li key={item}>{item}</li>)}</ul></details>
        </div>}
        {status?.ready && <p className="text-sm">Número de Taiico: <strong>{status.sender}</strong>{status.test_mode && ' · Modo de pruebas: solo números autorizados'}</p>}
        {!attempted && <button type="button" disabled={busy || disabled} onClick={() => { setError(''); setReload(value => value + 1); setDraft(null); setConsent(false); }} className="text-xs font-semibold text-emerald-800 underline">Actualizar estado del canal</button>}
        {!draft && <button type="button" disabled={busy || disabled || !status} onClick={prepare} className="block rounded-lg bg-emerald-700 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50">{busy ? 'Preparando…' : 'Preparar aviso por WhatsApp'}</button>}
        {draft && !sent && <form onSubmit={send} className="space-y-3">
            <label className="block text-sm font-medium">WhatsApp del cliente<input type="tel" required maxLength={30} placeholder="+525512345678" disabled={busy || attempted} value={draft.recipient} onChange={event => { setDraft({ ...draft, recipient: event.target.value }); setConsent(false); }} className="mt-1 w-full rounded-lg border border-slate-300 bg-white p-2 text-slate-900" /></label>
            <p className="text-xs text-slate-600">Incluye + y código de país. Para México: +52 seguido de los 10 dígitos.</p>
            <div className="rounded-lg border border-emerald-200 bg-white p-3"><h4 className="mb-2 text-sm font-semibold">Vista previa de la plantilla</h4><p className="whitespace-pre-wrap break-words text-sm">{draft.message}</p></div>
            <label className="flex items-start gap-2 text-sm"><input type="checkbox" className="mt-1" disabled={busy || attempted} checked={consent} onChange={event => setConsent(event.target.checked)} />Confirmo que este número pertenece al cliente y tengo su autorización para contactarlo por WhatsApp.</label>
            <p className="text-xs text-slate-600">Se registrarán el usuario, la fecha y la aceptación de WhatsApp. La entrega y lectura no se confirmarán desde esta pantalla.</p>
            <div className="flex flex-wrap gap-2"><button disabled={disabled || busy || !status?.ready || !consent || !draft.recipient.trim()} className="rounded-lg bg-emerald-700 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50">{busy ? 'Enviando…' : attempted ? 'Reintentar / recuperar registro WA' : 'Enviar WhatsApp y registrar'}</button>
            {!attempted && <button type="button" disabled={busy || disabled} onClick={() => { setDraft(null); setConsent(false); setError(''); }} className="rounded-lg border border-slate-300 px-4 py-2 text-sm">Cancelar aviso WA</button>}</div>
        </form>}
        {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
        {sent && <p role="status" className="text-sm font-semibold text-emerald-800">WhatsApp aceptó el aviso y quedó registrado. Entrega y lectura pendientes de confirmar.</p>}
    </section>;
}
