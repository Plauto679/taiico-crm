'use client';

import { useEffect, useRef, useState } from 'react';
import { ArrowLeft, Check, Download, Loader2, Mail, Paperclip } from 'lucide-react';
import { RenewalMailDraft, sendRenewalMailDraft } from '@/modules/renovaciones/service';

interface Props {
    draft: RenewalMailDraft;
    onBack: () => void;
    onSent: () => Promise<void>;
}
const inputClass = 'w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-blue-500 disabled:bg-slate-100';
const splitEmails = (value: string) => value.split(/[,;]+/).map(item => item.trim()).filter(Boolean);
const fileSize = (bytes: number) => bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`;

export function RenewalMailComposer({ draft, onBack, onSent }: Props) {
    const [to, setTo] = useState(draft.to.join(', '));
    const [prospectorId, setProspectorId] = useState(draft.prospector_id || '');
    const [cc, setCc] = useState(draft.cc.join(', '));
    const [subject, setSubject] = useState(draft.subject);
    const [body, setBody] = useState(draft.body);
    const [selected, setSelected] = useState(draft.attachments.map(item => item.id));
    const [sending, setSending] = useState(false);
    const [sent, setSent] = useState(false);
    const [error, setError] = useState('');
    const [agentEmailSaved, setAgentEmailSaved] = useState<boolean>();
    const [receipt, setReceipt] = useState('');
    const submitting = useRef(false);
    const panel = useRef<HTMLDivElement>(null);
    const toInput = useRef<HTMLInputElement>(null);
    const selectedBytes = draft.attachments.filter(item => selected.includes(item.id)).reduce((sum, item) => sum + item.size, 0);

    useEffect(() => {
        const previous = document.activeElement as HTMLElement | null;
        toInput.current?.focus();
        const before = document.body.style.overflow;
        document.body.style.overflow = 'hidden';
        return () => { document.body.style.overflow = before; previous?.focus(); };
    }, []);

    async function submit(event: React.FormEvent) {
        event.preventDefault();
        if (submitting.current || sent) return;
        submitting.current = true;
        setSending(true); setError('');
        try {
            const result = await sendRenewalMailDraft(draft.id, { to: splitEmails(to), cc: splitEmails(cc), subject, body, attachment_ids: selected, prospector_id: prospectorId || null });
            setAgentEmailSaved(result.agent_email_saved);
            setSent(true);
            setReceipt(`Enviado a ${result.actual_recipients.join(', ')} con ${result.attachment_count} adjunto${result.attachment_count === 1 ? '' : 's'}.`);
        } catch (error) {
            setError(error instanceof Error ? error.message : 'No se pudo enviar el correo.');
        } finally {
            setSending(false); submitting.current = false;
        }
    }

    async function finish() {
        setError('');
        try { await onSent(); }
        catch { setError('El correo ya fue enviado. No se pudo actualizar la tabla; recarga la página para ver el estado.'); }
    }

    return <div className="fixed inset-0 z-[60] flex items-center justify-center bg-slate-950/60 p-2 sm:p-6">
        <div ref={panel} role="dialog" aria-modal="true" aria-labelledby="renewal-mail-title"
            className="flex max-h-[calc(100dvh-1rem)] w-full max-w-4xl flex-col overflow-hidden rounded-2xl bg-white shadow-2xl sm:max-h-[calc(100dvh-3rem)]"
            onKeyDown={event => {
                if (event.key === 'Escape' && !sending && !sent) { event.preventDefault(); onBack(); }
                if (event.key !== 'Tab') return;
                const elements = panel.current?.querySelectorAll<HTMLElement>('button:not(:disabled), input:not(:disabled), textarea:not(:disabled), a[href]');
                if (!elements?.length) return;
                const first = elements[0], last = elements[elements.length - 1];
                if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
                else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
            }}>
            <header className="flex-none border-b border-slate-200 px-4 py-4 sm:px-6">
                <div className="flex items-center gap-3">
                    <div className="rounded-xl bg-blue-50 p-2.5 text-blue-700"><Mail size={22} /></div>
                    <div className="min-w-0">
                        <h2 id="renewal-mail-title" className="text-lg font-semibold text-slate-950">{sent ? 'Correo enviado' : `Correo de renovación al ${draft.target === 'agent' ? 'agente' : draft.target === 'prospector' ? 'prospectador' : 'cliente'}`}</h2>
                        <p className="break-words text-sm text-slate-600">Póliza {draft.policy_number} · {draft.client_name}</p>
                    </div>
                </div>
            </header>
            {sent ? <div className="overflow-y-auto p-6">
                <Check className="mb-3 text-green-600" size={32} />
                <p role="status" className="text-slate-800">{receipt}</p>
                {agentEmailSaved === true && <p className="mt-2 text-sm text-green-800">Dirección guardada en Agentes para futuros envíos.</p>}
                {agentEmailSaved === false && <p role="alert" className="mt-2 text-sm text-amber-800">El envío se completó. No se pudo confirmar el guardado de la dirección. Revisa la ficha en Agentes antes del próximo envío.</p>}
                {error && <p role="alert" className="mt-3 text-sm text-red-700">{error}</p>}
                <button onClick={finish} className="mt-6 rounded-lg bg-blue-600 px-5 py-2.5 font-semibold text-white">Volver a renovaciones</button>
            </div> : <form onSubmit={submit} className="flex min-h-0 flex-1 flex-col">
                <div className="min-h-0 flex-1 space-y-5 overflow-y-auto p-4 sm:p-6">
                    <p className="break-all text-sm text-slate-600">De: <span className="font-medium text-slate-900">{draft.sender}</span></p>
                    {draft.target === 'prospector' && <label className="block space-y-1 text-sm font-medium text-slate-700">Prospectador asignado
                        <select aria-label="Prospectador asignado" required value={prospectorId} disabled={sending} className={inputClass}
                            onChange={event => {
                                const selected = draft.prospector_options.find(person => person.id === event.target.value);
                                setProspectorId(event.target.value);
                                if (!draft.internal_only) setTo(selected?.email || '');
                            }}>
                            <option value="">Selecciona un prospectador</option>
                            {draft.prospector_options.map(person => <option key={person.id} value={person.id}>{person.name}{person.email ? ` — ${person.email}` : ' — sin correo registrado'}</option>)}
                        </select>
                        {prospectorId && !draft.prospector_options.find(person => person.id === prospectorId)?.email && <p className="text-xs text-amber-800">Completa el destinatario en Para para este envío.</p>}
                    </label>}
                    {draft.agent_name && <p className="text-sm text-slate-600">Agente: {draft.agent_name}</p>}
                    {draft.target === 'agent' && !draft.internal_only && !draft.to.length && !to.trim() && (
                        <p className="text-sm text-amber-800">El agente no tiene correo registrado. Escribe su dirección en «Para» para este envío.</p>
                    )}
                    {draft.internal_only && <p className="rounded-lg bg-amber-50 p-3 text-sm text-amber-900">Está activo el envío interno. El correo se enviará únicamente a los destinatarios configurados que aparecen aquí.</p>}
                    <fieldset disabled={sending} className="grid gap-4 sm:grid-cols-2">
                        <label className="space-y-1 text-sm font-medium text-slate-700">Para
                            <input ref={toInput} aria-label="Para" type="email" multiple required value={to} onChange={e => setTo(e.target.value)} disabled={draft.internal_only} className={inputClass} placeholder="nombre@ejemplo.com" />
                        </label>
                        <label className="space-y-1 text-sm font-medium text-slate-700">CC
                            <input aria-label="CC" type="email" multiple value={cc} onChange={e => setCc(e.target.value)} disabled={draft.internal_only} className={inputClass} placeholder="Opcional" />
                        </label>
                        <p className="-mt-2 text-xs text-slate-500 sm:col-span-2">{draft.save_agent_email
                            ? (splitEmails(to).length > 1
                                ? 'Hay varios destinatarios en «Para». No se guardará ninguna dirección en Agentes.'
                                : draft.create_agent_on_send
                                    ? 'Al enviar, se creará la ficha de AARCO & AXA en Agentes con la dirección de «Para». Las copias no se guardan.'
                                    : 'Al enviar, se guardará la dirección de «Para» en Agentes para futuros envíos. Las copias no se guardan.')
                            : 'Separa las direcciones con comas. Los cambios se aplican solo a este correo.'}</p>
                        <label className="space-y-1 text-sm font-medium text-slate-700 sm:col-span-2">Asunto
                            <input aria-label="Asunto" required maxLength={250} value={subject} onChange={e => setSubject(e.target.value)} className={inputClass} />
                        </label>
                        <label className="space-y-1 text-sm font-medium text-slate-700 sm:col-span-2">Mensaje
                            <textarea aria-label="Mensaje" required maxLength={100000} rows={11} value={body} onChange={e => setBody(e.target.value)} className={`${inputClass} min-h-52 resize-y leading-relaxed`} />
                        </label>
                    </fieldset>
                    <section aria-labelledby="mail-attachments-title" className="rounded-xl border border-slate-200">
                        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 bg-slate-50 p-3">
                            <h3 id="mail-attachments-title" className="flex items-center gap-2 text-sm font-semibold text-slate-800"><Paperclip size={16} />Adjuntos ({selected.length}/{draft.attachments.length})</h3>
                            {draft.attachments.length > 0 && <button type="button" disabled={sending} onClick={() => setSelected(selected.length === draft.attachments.length ? [] : draft.attachments.map(item => item.id))} className="text-sm font-medium text-blue-700">{selected.length === draft.attachments.length ? 'Desmarcar todos' : 'Seleccionar todos'}</button>}
                        </div>
                        {!draft.attachments.length && <p className="p-4 text-sm text-slate-500">El expediente no tiene documentos disponibles para adjuntar.</p>}
                        <ul className="divide-y divide-slate-100">{draft.attachments.map(item => <li key={item.id} className="flex items-center gap-3 px-3 py-2.5">
                            <label className="flex min-w-0 flex-1 cursor-pointer items-center gap-3 text-sm text-slate-800">
                                <input type="checkbox" disabled={sending} checked={selected.includes(item.id)} onChange={e => setSelected(previous => e.target.checked ? [...previous, item.id] : previous.filter(id => id !== item.id))} className="h-4 w-4 shrink-0 accent-blue-600" />
                                <span className="min-w-0 break-words">{item.name}<span className="ml-2 text-xs text-slate-500">{fileSize(item.size)}</span></span>
                            </label>
                            <a href={`/api/renovaciones/mail-drafts/${draft.id}/attachments/${item.id}`} target="_blank" rel="noopener noreferrer" aria-label={`Descargar ${item.name}`} className="rounded-md p-2 text-blue-700 hover:bg-blue-50"><Download size={17} /></a>
                        </li>)}</ul>
                    </section>
                    {!selected.length && <p className="text-sm text-amber-800">Este correo se enviará sin archivos adjuntos. Revisa que el mensaje lo refleje.</p>}
                    {error && <p role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-800">{error}</p>}
                </div>
                <footer className="flex flex-none flex-wrap items-center justify-between gap-3 border-t border-slate-200 bg-white px-4 py-4 sm:px-6">
                    <button type="button" onClick={onBack} disabled={sending} className="inline-flex items-center gap-2 rounded-lg border border-slate-300 px-3 py-2.5 text-sm font-medium text-slate-700 disabled:opacity-50"><ArrowLeft size={16} />Volver sin enviar</button>
                    <div className="flex items-center gap-3">
                        <span className="hidden text-xs text-slate-500 sm:block">{selected.length} adjuntos · {fileSize(selectedBytes)}</span>
                        <button type="submit" disabled={sending || !to.trim() || !subject.trim() || !body.trim() || (draft.target === 'prospector' && !prospectorId)} className="inline-flex items-center gap-2 rounded-lg bg-blue-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-50">
                            {sending ? <Loader2 size={17} className="animate-spin" /> : <Mail size={17} />}{sending ? 'Enviando…' : 'Enviar correo'}
                        </button>
                    </div>
                </footer>
            </form>}
        </div>
    </div>;
}
