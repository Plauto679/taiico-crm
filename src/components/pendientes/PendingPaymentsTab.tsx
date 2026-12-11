'use client';

import { useEffect, useState } from 'react';
import { fetchFromApi } from '@/lib/api';
import { PendingRow } from '@/lib/types/pendientes';

type Evidence = { amount: string | null; page: number; quote: string; note?: string; breakdown?: Record<string, Evidence | null> };
type Analysis = {
    engine?: string; generated_at: string; generated_by: string; stale: boolean;
    documents: Record<'solicitud' | 'finiquito', { id: string; name: string; url?: string }>;
    extractions: Record<'solicitud' | 'finiquito', { used_ocr: boolean; pages_read: number; total: Evidence | null }>;
    comparison: { claimed_total: string | null; paid_total: string | null; difference_total: string | null; currency: string | null; warnings: string[]; notice: string;
        rows: { concept: string; request_concept?: string; invoice: string; settlement_claimed?: string | null; settlement_not_covered?: string | null; settlement_paid?: string | null; claimed: string | null; paid: string | null; difference: string | null; status: string; request_evidence: Evidence | null; settlement_evidence: Evidence | null }[] };
};
type Directory = { folder_id: string | null; documents: { id: string; name: string; webViewLink?: string }[]; analysis: Analysis | null; ocr_ready: boolean; analysis_ready: boolean };
const money = (value: string | null, currency: string | null) => value === null ? 'No identificado' : `${Number(value).toLocaleString('es-MX', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}${currency ? ` ${currency}` : ''}`;

export function PendingPaymentsTab({ row, canOperate, onDocuments }: { row: PendingRow; canOperate: boolean; onDocuments: () => void }) {
    const [directory, setDirectory] = useState<Directory | null>(null);
    const [selection, setSelection] = useState({ solicitud: '', finiquito: '' });
    const [loading, setLoading] = useState(true);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState('');
    const endpoint = `/pendientes/siniestros/${row.source_row}/payment-relation`;
    useEffect(() => {
        let active = true;
        fetchFromApi<Directory>(endpoint).then(data => {
            if (!active) return;
            setDirectory(data);
            const choose = (kind: 'solicitud' | 'finiquito') => {
                const previous = data.analysis?.documents[kind].id;
                if (previous && data.documents.some(d => d.id === previous)) return previous;
                const candidates = data.documents.filter(d => kind === 'solicitud' ? /solicitud.*(asegurado|reembolso|reclamaci)/i.test(d.name) : /finiquito/i.test(d.name));
                return candidates.length === 1 ? candidates[0].id : '';
            };
            setSelection({ solicitud: choose('solicitud'), finiquito: choose('finiquito') });
        }).catch(e => { if (active) setError(e.message); }).finally(() => { if (active) setLoading(false); });
        return () => { active = false; };
    }, [endpoint]);
    const analyze = async () => {
        setBusy(true); setError('');
        try {
            const analysis = await fetchFromApi<Analysis>(endpoint, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ folder_id: directory?.folder_id, solicitud_id: selection.solicitud, finiquito_id: selection.finiquito }) });
            setDirectory(current => current ? { ...current, analysis } : current);
        } catch (e) { setError(e instanceof Error ? e.message : 'No fue posible analizar los documentos.'); }
        finally { setBusy(false); }
    };
    if (loading) return <p role="status" className="py-10 text-center text-slate-600">Consultando documentos del reembolso…</p>;
    const analysis = directory?.analysis;
    const changedSelection = analysis && (analysis.documents.solicitud.id !== selection.solicitud || analysis.documents.finiquito.id !== selection.finiquito);
    const comparison = analysis?.comparison;
    return <section className="space-y-5 text-sm text-slate-800">
        <div className="flex flex-wrap items-start justify-between gap-3"><div><h3 className="text-lg font-semibold">Relación de pagos</h3><p className="mt-1 text-slate-600">Compara lo reclamado con el desglose y el neto final del finiquito. Lectura local, sin envío a APIs de IA.</p></div><button type="button" onClick={onDocuments} disabled={busy} className="rounded-lg border px-3 py-2 font-medium text-blue-700">Cargar o ver documentos</button></div>
        {error && <p role="alert" className="rounded-lg bg-red-50 p-3 text-red-700">{error}</p>}
        {!directory?.folder_id && <p className="rounded-lg bg-amber-50 p-3 text-amber-900">Falta la carpeta del pendiente. Completa el RFC y crea la carpeta en Integración del expediente.</p>}
        <div className="grid gap-3 sm:grid-cols-2">{(['solicitud', 'finiquito'] as const).map(kind => <div key={kind} className="rounded-xl border border-slate-200 p-4">
            <label htmlFor={`payment-${kind}`} className="font-semibold">{kind === 'solicitud' ? 'Solicitud del asegurado' : 'Finiquito de la aseguradora'}</label>
            <p className={`my-2 ${selection[kind] ? 'text-emerald-700' : 'text-amber-800'}`}>{selection[kind] ? 'Documento seleccionado · verificar contenido' : `Falta cargar o seleccionar ${kind === 'solicitud' ? 'la solicitud' : 'el finiquito'}`}</p>
            <select id={`payment-${kind}`} value={selection[kind]} disabled={busy || !canOperate} onChange={e => setSelection(current => ({ ...current, [kind]: e.target.value }))} className="w-full rounded-lg border bg-white p-2 text-sm"><option value="">Seleccionar documento…</option>{directory?.documents.map(doc => <option key={doc.id} value={doc.id}>{doc.name}</option>)}</select>
            {directory?.documents.find(d => d.id === selection[kind])?.webViewLink && <a className="mt-2 inline-block text-blue-700 underline" href={directory.documents.find(d => d.id === selection[kind])!.webViewLink} target="_blank" rel="noreferrer">Abrir documento</a>}
        </div>)}</div>
        <p className="text-xs text-slate-500">PDF, JPG o PNG. Comprueba que ambos documentos correspondan al mismo asegurado y trámite. La lectura conserva la evidencia por página.</p>
        {!directory?.analysis_ready && <p className="text-amber-800">El análisis no está configurado en este servidor.</p>}
        {directory && !directory.ocr_ready && <p className="text-amber-800">OCR no disponible: los archivos escaneados no podrán analizarse.</p>}
        {canOperate && <button type="button" onClick={analyze} disabled={busy || !directory?.folder_id || !directory.analysis_ready || !selection.solicitud || !selection.finiquito || selection.solicitud === selection.finiquito} className="rounded-lg bg-blue-600 px-4 py-2 font-semibold text-white disabled:opacity-50">{busy ? 'Leyendo y comparando documentos…' : analysis ? 'Volver a analizar documentos' : 'Analizar y comparar'}</button>}
        {busy && <p role="status" className="text-blue-700">El análisis puede tardar unos minutos. Mantén esta ventana abierta.</p>}
        {analysis && comparison && <div className="space-y-4 border-t pt-4">
            <div className="flex flex-wrap justify-between gap-2"><h4 className="font-semibold">Resultado · pendiente de revisión</h4><span className="text-xs text-slate-500">{new Date(analysis.generated_at).toLocaleString('es-MX')} · {analysis.generated_by}</span></div>
            {(analysis.stale || changedSelection) && <p role="alert" className="rounded-lg bg-amber-100 p-3 text-amber-900">Resultado anterior: los documentos cambiaron o seleccionaste otros. Vuelve a analizar antes de usar esta relación.</p>}
            <p className="text-slate-600">{comparison.notice}</p>
            {!analysis.engine?.startsWith('local-') && <p className="rounded-lg bg-amber-50 p-3 text-amber-900">Este resultado anterior se obtuvo con la API de OpenAI. Vuelve a analizar para sustituirlo por una lectura local.</p>}
            <div className="grid gap-3 sm:grid-cols-3">{[['Total reclamado', comparison.claimed_total], ['Neto según finiquito', comparison.paid_total], ['Diferencia', comparison.difference_total]].map(([label, value]) => <div key={label} className="rounded-xl bg-slate-50 p-3"><p className="text-xs text-slate-500">{label}</p><p className="mt-1 text-lg font-semibold">{money(value, comparison.currency)}</p></div>)}</div>
            {comparison.warnings.length > 0 && <ul className="list-disc space-y-1 rounded-lg bg-amber-50 py-3 pl-8 pr-3 text-amber-900">{comparison.warnings.map((warning, i) => <li key={i}>{warning}</li>)}</ul>}
            <div className="overflow-x-auto"><table className="w-full text-left text-xs"><thead className="bg-slate-50"><tr>{['Concepto / factura', 'Reclamado · solicitud', 'Reclamado · finiquito', 'No cubierto · finiquito', 'Pagado · desglose', 'Diferencia*', 'Revisión'].map(h => <th key={h} className="p-2">{h}</th>)}</tr></thead><tbody>{comparison.rows.map((item, i) => <tr key={i} className="border-b align-top"><td className="min-w-40 p-2">{item.concept}{item.invoice && <p className="text-slate-500">Factura: {item.invoice}</p>}</td><td className="p-2">{money(item.claimed, comparison.currency)}</td>{(['settlement_claimed', 'settlement_not_covered', 'settlement_paid'] as const).map(key => <td key={key} className="p-2">{money(item[key] ?? null, comparison.currency)}</td>)}<td className="p-2">{money(item.difference, comparison.currency)}</td><td className="min-w-48 p-2"><p>{item.status}</p>{item.request_concept && item.request_concept !== item.concept && <p>Concepto en solicitud: {item.request_concept}</p>}{(['request_evidence', 'settlement_evidence'] as const).map(key => item[key] && <details key={key} className="mt-2"><summary className="cursor-pointer text-blue-700">{key === 'request_evidence' ? 'Solicitud' : 'Finiquito'} · pág. {item[key]!.page}</summary><p className="mt-1 whitespace-pre-wrap text-slate-600">{item[key]!.quote}</p>{item[key]!.note && <p>{item[key]!.note}</p>}{Object.entries(item[key]!.breakdown || {}).map(([field, evidence]) => evidence && <p key={field} className="mt-2 whitespace-pre-wrap">{{ claimed: 'Reclamado', not_covered: 'No cubierto', paid: 'Pagado' }[field]} · pág. {evidence.page}: {evidence.quote}</p>)}</details>)}</td></tr>)}</tbody></table></div>
            <p className="text-xs text-slate-600">El desglose conserva las columnas del finiquito. “Pagado · desglose” puede ser anterior al deducible y coaseguro globales; el neto final aparece arriba. *Diferencia entre lo reclamado en la solicitud y lo pagado en el desglose, solo con correspondencia verificable.</p>
            {!comparison.rows.length && <p>Los documentos solo permiten comparar totales; no se identificó un desglose por concepto.</p>}
            {(['solicitud', 'finiquito'] as const).map(kind => <details key={kind}><summary className="cursor-pointer text-blue-700">Total de {kind} · {analysis.documents[kind].name}</summary><p className="mt-1 whitespace-pre-wrap">{analysis.extractions[kind].total ? `Pág. ${analysis.extractions[kind].total!.page}: ${analysis.extractions[kind].total!.quote}` : 'No se identificó un total explícito.'}</p><p className="text-xs text-slate-500">{analysis.extractions[kind].pages_read} páginas · {analysis.extractions[kind].used_ocr ? 'Incluye OCR' : 'Texto del PDF'}</p></details>)}
        </div>}
    </section>;
}
