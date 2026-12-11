'use client';

import { useEffect, useState } from 'react';
import { CheckCircle2, FileSpreadsheet, Loader2, ShieldCheck, Upload } from 'lucide-react';
import { BaseLoadMetric as Metric } from '../base-loads/BaseLoadMetric';
import { suraRequest } from './SuraEmissionView';

type Preview = { token: string; filename: string; stats: {
    source_rows: number; policies: number; consolidated_rows: number; duplicate_lines: number;
    unclassified_lines: number; invalid_date_lines: number; risk_types: string[]; replaced_policies: number;
    preserved_policies: number; skipped_sheets: string[];
} };

type AppliedResult = { filename: string; stats: Preview['stats']; client_sync: { created: number; linked: number; review_required: number } };

export function SuraEmissionUpload() {
    const [file, setFile] = useState<File | null>(null);
    const [preview, setPreview] = useState<Preview | null>(null);
    const [complete, setComplete] = useState(false);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState('');
    const [result, setResult] = useState<AppliedResult | null>(null);
    const [latest, setLatest] = useState<{ filename: string; applied_at: string } | null>(null);
    const [historyLoading, setHistoryLoading] = useState(true);
    const [historyError, setHistoryError] = useState('');
    const [historyRevision, setHistoryRevision] = useState(0);
    useEffect(() => {
        const controller = new AbortController();
        suraRequest<{ latest: { filename: string; applied_at: string } | null }>('/latest', { signal: controller.signal })
            .then(data => { setLatest(data.latest); setHistoryError(''); })
            .catch(() => { if (!controller.signal.aborted) setHistoryError('No se pudo consultar la última carga.'); })
            .finally(() => { if (!controller.signal.aborted) setHistoryLoading(false); });
        return () => controller.abort();
    }, [historyRevision]);
    function refreshLatest() {
        setHistoryLoading(true);
        setHistoryError('');
        setHistoryRevision(value => value + 1);
    }
    async function analyze() {
        if (!file) return;
        setBusy(true); setError(''); setResult(null); setPreview(null); setComplete(false);
        try {
            const body = new FormData(); body.append('file', file);
            setPreview(await suraRequest<Preview>('/preview', { method: 'POST', body }));
        } catch (e) { setError(e instanceof Error ? e.message : 'No se pudo leer el archivo'); }
        finally { setBusy(false); }
    }
    async function apply() {
        if (!preview) return;
        setBusy(true); setError('');
        try {
            const applied = await suraRequest<{client_sync: AppliedResult['client_sync']}>(`/apply/${preview.token}`, { method: 'POST',
                headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ complete_policies: complete }) });
            setResult({ filename: preview.filename, stats: preview.stats, client_sync: applied.client_sync });
            setPreview(null);
            refreshLatest();
        } catch (e) { setError(e instanceof Error ? e.message : 'No se pudo aplicar el reporte'); }
        finally { setBusy(false); }
    }
    return <div className="space-y-6 text-slate-900">
            <section className="rounded-2xl bg-white p-6 shadow-xl">
                <div className="flex items-start gap-4">
                    <div className="rounded-xl bg-blue-100 p-3 text-blue-700"><FileSpreadsheet className="h-7 w-7" /></div>
                    <div className="flex-1">
                        <h2 className="text-xl font-semibold text-slate-900">SURA</h2>
                        <p className="mt-1 text-sm text-slate-600">Reporte de emisión acumulado. Se concilia por oficina, ramo y número de póliza, se reúnen los tipos de riesgo y se conservan las pólizas no incluidas.</p>
                    </div>
                </div>

                <div role="status" className="mt-5 rounded-xl border border-blue-100 bg-blue-50 p-4">
                    <p className="text-sm font-semibold text-slate-800">Último archivo cargado correctamente</p>
                    {historyLoading ? <p className="mt-1 text-sm text-slate-600">Consultando última carga…</p>
                        : historyError ? <p className="mt-1 text-sm text-amber-800">{historyError} <button type="button" onClick={() => refreshLatest()} className="underline">Reintentar</button></p>
                        : latest ? <>
                            <p className="mt-1 break-all font-medium text-blue-800">{latest.filename}</p>
                            <p className="mt-1 text-xs text-slate-600">Aplicado el {new Date(latest.applied_at).toLocaleString('es-MX', { dateStyle: 'medium', timeStyle: 'short' })}</p>
                        </> : <p className="mt-1 text-sm text-slate-600">No hay una carga aplicada registrada para este producto.</p>}
                </div>

                <div className="mt-6 rounded-xl border-2 border-dashed border-slate-300 bg-slate-50 p-6 focus-within:ring-2 focus-within:ring-blue-600">
                    <label className="flex cursor-pointer flex-col items-center gap-2 text-center">
                        <Upload className="h-8 w-8 text-slate-500" />
                        <span className="font-medium text-slate-800">Seleccionar reporte .xlsx</span>
                        <span className="text-xs text-slate-500">Máximo 25 MB. La vista previa no modifica la base.</span>
                        <input type="file" accept=".xlsx" disabled={busy} onChange={e => {
                            const selected = e.target.files?.[0] || null;
                            setPreview(null); setComplete(false); setResult(null);
                            setError(selected && selected.size > 25 * 1024 * 1024 ? 'El archivo supera 25 MB' : '');
                            setFile(selected && selected.size <= 25 * 1024 * 1024 ? selected : null);
                            if (selected && selected.size > 25 * 1024 * 1024) e.target.value = '';
                        }} className="sr-only" />
                    </label>
                    {file && <p className="mt-4 truncate text-center text-sm font-medium text-blue-700">{file.name}</p>}
                </div>

                <button
                    type="button"
                    onClick={analyze}
                    disabled={!file || busy}
                    className="mt-4 inline-flex items-center rounded-lg bg-blue-600 px-5 py-2.5 font-semibold text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-50"
                >
                    {busy ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : <ShieldCheck className="mr-2 h-4 w-4" />}
                    {busy ? 'Analizando…' : 'Generar vista previa'}
                </button>
            </section>
        {error && <p role="alert" className="rounded bg-red-50 p-3 text-red-800">{error}</p>}
        {result && <section role="status" className="space-y-5 rounded-2xl border border-emerald-200 bg-emerald-50 p-6">
            <div className="flex items-start gap-3 text-emerald-900">
                <CheckCircle2 aria-hidden="true" className="mt-0.5 h-6 w-6 shrink-0" />
                <div className="min-w-0">
                    <h3 className="text-xl font-semibold">Base actualizada</h3>
                    <p className="mt-1 break-words text-sm">Archivo: {result.filename}. La carga se aplicó correctamente.</p>
                </div>
            </div>
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                <Metric label="Pólizas en el reporte" value={result.stats.policies} />
                <Metric label="Pólizas nuevas" value={result.stats.policies - result.stats.replaced_policies} tone="success" />
                <Metric label="Pólizas actualizadas" value={result.stats.replaced_policies} tone="success" />
                <Metric label="Otras pólizas conservadas" value={result.stats.preserved_policies} />
                <Metric label="Clientes creados" value={result.client_sync.created} tone="success" />
                <Metric label="Pólizas vinculadas a Clientes" value={result.client_sync.linked} tone="success" />
                <Metric label="Requieren revisión de identidad" value={result.client_sync.review_required} tone={result.client_sync.review_required ? 'warning' : 'default'} />
                <Metric label="Repeticiones exactas eliminadas" value={result.stats.duplicate_lines} />
            </div>
            <a className="inline-flex rounded-lg bg-emerald-700 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-800" href="/cartera?insurer=SURA">Abrir Cartera SURA</a>
        </section>}
        {preview && <section className="space-y-5 rounded-2xl bg-slate-50 p-6 text-slate-900 shadow-xl">
            <div>
                <h3 className="text-xl font-semibold">Vista previa obligatoria</h3>
                <p className="mt-1 break-words text-sm text-slate-600">Archivo: {preview.filename}. Revisa el impacto antes de aplicar.</p>
            </div>
            <p className="text-sm text-slate-600">Carga un reporte acumulado completo. Al aplicarlo se actualizan las pólizas incluidas; las demás se conservan. El Excel original queda como respaldo de origen.</p>
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                <Metric label="Filas del reporte" value={preview.stats.source_rows} />
                <Metric label="Pólizas únicas" value={preview.stats.policies} />
                <Metric label="Pólizas nuevas" value={preview.stats.policies - preview.stats.replaced_policies} tone="success" />
                <Metric label="Pólizas que se actualizan" value={preview.stats.replaced_policies} tone="success" />
                <Metric label="Filas consolidadas" value={preview.stats.consolidated_rows} />
                <Metric label="Repeticiones exactas eliminadas" value={preview.stats.duplicate_lines} />
                <Metric label="Otras pólizas conservadas" value={preview.stats.preserved_policies} />
                <Metric label="Líneas sin riesgo clasificado" value={preview.stats.unclassified_lines} tone={preview.stats.unclassified_lines ? 'warning' : 'default'} />
                <Metric label="Líneas con fechas invertidas" value={preview.stats.invalid_date_lines} tone={preview.stats.invalid_date_lines ? 'warning' : 'default'} />
            </div>
            <p className="text-sm">Tipos de riesgo: {preview.stats.risk_types.join(', ')}.</p>
            {!!preview.stats.invalid_date_lines && <p className="text-amber-800">Las fechas invertidas se señalan para revisión. Una póliza sin ninguna vigencia válida no se incluye en Vencimientos.</p>}
            {!!preview.stats.skipped_sheets.length && <p className="text-amber-800">Hojas sin formato de emisión, no importadas: {preview.stats.skipped_sheets.join(', ')}.</p>}
            <p className="text-sm text-slate-600">Los importes diferentes se conservan como atributos por riesgo. No se suman importes repetidos ni movimientos para inventar una prima de la póliza.</p>
            <label className="flex items-start gap-2 text-sm"><input type="checkbox" checked={complete} disabled={busy} onChange={e => setComplete(e.target.checked)} />Este reporte contiene la información completa de las pólizas que voy a actualizar.</label>
            <button className="rounded bg-emerald-700 px-4 py-2 text-white disabled:opacity-50" disabled={!complete || busy} onClick={apply}>Aplicar reporte de emisión</button>
        </section>}
    </div>;
}
