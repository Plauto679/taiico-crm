'use client';

import { MetlifeLoadDetail } from './MetlifeLoadDetail';
import { BaseLoadMetric as Metric } from './BaseLoadMetric';
import { SuraEmissionUpload } from '@/components/sura/SuraEmissionUpload';
import { ChangeEvent, useEffect, useState } from 'react';
import { AlertTriangle, CheckCircle2, FileSpreadsheet, Loader2, ShieldCheck, Upload } from 'lucide-react';
import type { BaseLoadApplyResult, BaseLoadPreview, LatestBaseLoads } from '@/lib/types/baseLoads';
import {
    fetchLatestBaseLoads,
    previewAarcoBase,
    applyAarcoBase,
    applyMetlifeGmmBase,
    applyMetlifeVidaBase,
    previewMetlifeGmmBase,
    previewMetlifeVidaBase,
} from '@/modules/base-loads/service';

const number = new Intl.NumberFormat('es-MX');
const MAX_UPLOAD_BYTES = 100 * 1024 * 1024;


export function BaseLoadsView({ allowedProducts }: { allowedProducts: ('gmm' | 'vida' | 'aarco' | 'sura')[] }) {
    const [product, setProduct] = useState<'gmm' | 'vida' | 'aarco' | 'sura'>(allowedProducts[0]);
    const [file, setFile] = useState<File | null>(null);
    const [preview, setPreview] = useState<BaseLoadPreview | null>(null);
    const [result, setResult] = useState<BaseLoadApplyResult | null>(null);
    const [loading, setLoading] = useState(false);
    const [applying, setApplying] = useState(false);
    const [error, setError] = useState('');

    const [latestLoads, setLatestLoads] = useState<LatestBaseLoads>({ gmm: null, vida: null, aarco: null });
    const [historyLoading, setHistoryLoading] = useState(true);
    const [historyError, setHistoryError] = useState('');

    async function refreshLatestLoads() {
        setHistoryLoading(true);
        setHistoryError('');
        try {
            setLatestLoads(await fetchLatestBaseLoads());
        } catch {
            setHistoryError('No se pudo consultar la última carga.');
        } finally {
            setHistoryLoading(false);
        }
    }

    useEffect(() => { void refreshLatestLoads(); }, []);

    function selectProduct(nextProduct: 'gmm' | 'vida' | 'aarco' | 'sura') {
        setProduct(nextProduct);
        setFile(null);
        setPreview(null);
        setResult(null);
        setError('');
    }

    function selectFile(event: ChangeEvent<HTMLInputElement>) {
        const selected = event.target.files?.[0] || null;
        if (selected && selected.size > MAX_UPLOAD_BYTES) {
            setFile(null);
            setPreview(null);
            setResult(null);
            setError('El archivo supera el límite de 100 MB');
            event.target.value = '';
            return;
        }
        setFile(selected);
        setPreview(null);
        setResult(null);
        setError('');
    }

    async function createPreview() {
        if (!file || loading) return;
        setLoading(true);
        setError('');
        try {
            setPreview(await (product === 'gmm'
                ? previewMetlifeGmmBase(file)
                : product === 'aarco' ? previewAarcoBase(file) : previewMetlifeVidaBase(file)));
        } catch (caught) {
            setError(caught instanceof Error ? caught.message : 'No se pudo analizar el archivo');
        } finally {
            setLoading(false);
        }
    }

    async function applyLoad() {
        if (!preview || applying || preview.preview.rows_after_agent_filter === 0) return;
        setApplying(true);
        setError('');
        try {
            const applied = await (product === 'gmm'
                ? applyMetlifeGmmBase(preview.token)
                : product === 'aarco' ? applyAarcoBase(preview.token) : applyMetlifeVidaBase(preview.token));
            setResult(applied);
            void refreshLatestLoads();
            setPreview(null);
        } catch (caught) {
            setError(caught instanceof Error ? caught.message : 'No se pudo actualizar la base');
        } finally {
            setApplying(false);
        }
    }

    const stats = preview?.preview;
    const noMatches = stats?.rows_after_agent_filter === 0;

    return (
        <div className="h-full overflow-y-auto overscroll-contain">
            <div className="mx-auto max-w-6xl space-y-6 p-4 pb-24 sm:p-8 sm:pb-24">
            <div>
                <h1 className="text-3xl font-bold text-white">Carga de bases</h1>
                <p className="mt-2 text-blue-100">Actualiza fuentes canónicas con conciliación, deduplicación y respaldo.</p>
            </div>

            <div className="inline-flex flex-wrap rounded-xl bg-white/15 p-1" role="tablist" aria-label="Fuente del reporte">
                {allowedProducts.map((option) => (
                    <button
                        key={option}
                        type="button"
                        role="tab"
                        aria-selected={product === option}
                        disabled={loading || applying}
                        onClick={() => selectProduct(option)}
                        className={`rounded-lg px-5 py-2 font-semibold transition ${product === option ? 'bg-white text-blue-800 shadow' : 'text-white hover:bg-white/10'}`}
                    >
                        {option === 'sura' ? 'SURA' : option === 'aarco' ? 'AARCO & AXA' : option === 'gmm' ? 'MetLife GMM' : 'MetLife Vida'}
                    </button>
                ))}
            </div>

            {product === 'sura' ? <SuraEmissionUpload /> : <>
            <section className="rounded-2xl bg-white p-6 shadow-xl">
                <div className="flex items-start gap-4">
                    <div className="rounded-xl bg-blue-100 p-3 text-blue-700"><FileSpreadsheet className="h-7 w-7" /></div>
                    <div className="flex-1">
                        <h2 className="text-xl font-semibold text-slate-900">{product === 'aarco' ? 'AARCO & AXA' : `MetLife ${product === 'gmm' ? 'GMM' : 'Vida'}`}</h2>
                        <p className="mt-1 text-sm text-slate-600">
                            {product === 'gmm'
                                ? 'Cartera GMM. Se filtra por clave definitiva y se conservan la promotoría KC y los datos internos.'
                                : product === 'aarco' ? 'Carga mensual por póliza y vigencia anual. Conserva contactos, prospectadores, enlaces y gestiones internas cuando no vienen en el reporte.' : 'Cartera Vida. Se concilia por POLIZA_ORIGEN y se conservan la promotoría KC y los datos internos.'}
                        </p>
                    </div>
                </div>

                <div role="status" className="mt-5 rounded-xl border border-blue-100 bg-blue-50 p-4">
                    <p className="text-sm font-semibold text-slate-800">Último archivo cargado correctamente</p>
                    {historyLoading ? <p className="mt-1 text-sm text-slate-600">Consultando última carga…</p>
                        : historyError ? <p className="mt-1 text-sm text-amber-800">{historyError} <button type="button" onClick={() => void refreshLatestLoads()} className="underline">Reintentar</button></p>
                        : latestLoads[product] ? <>
                            <p className="mt-1 break-all font-medium text-blue-800">{latestLoads[product]!.filename}</p>
                            <p className="mt-1 text-xs text-slate-600">Aplicado el {new Date(latestLoads[product]!.applied_at).toLocaleString('es-MX', { dateStyle: 'medium', timeStyle: 'short' })}</p>
                            {product !== 'aarco' && <MetlifeLoadDetail load={latestLoads[product]!} />}
                        </> : <p className="mt-1 text-sm text-slate-600">No hay una carga aplicada registrada para este producto.</p>}
                </div>

                <div className="mt-6 rounded-xl border-2 border-dashed border-slate-300 bg-slate-50 p-6">
                    <label className="flex cursor-pointer flex-col items-center gap-2 text-center">
                        <Upload className="h-8 w-8 text-slate-500" />
                        <span className="font-medium text-slate-800">Seleccionar reporte .xlsx</span>
                        <span className="text-xs text-slate-500">Máximo 100 MB. La vista previa no modifica la base.</span>
                        <input type="file" accept=".xlsx" onChange={selectFile} className="sr-only" />
                    </label>
                    {file && <p className="mt-4 truncate text-center text-sm font-medium text-blue-700">{file.name}</p>}
                </div>

                <button
                    type="button"
                    onClick={createPreview}
                    disabled={!file || loading || applying}
                    className="mt-4 inline-flex items-center rounded-lg bg-blue-600 px-5 py-2.5 font-semibold text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-50"
                >
                    {loading ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : <ShieldCheck className="mr-2 h-4 w-4" />}
                    {loading ? 'Analizando…' : 'Generar vista previa'}
                </button>
                {loading && product === 'gmm' && (
                    <p role="status" className="mt-3 text-sm text-slate-600">
                        Preparando la vista previa. Los reportes grandes pueden tardar varios minutos; mantén esta página abierta.
                    </p>
                )}
            </section>

            {error && (
                <div className="flex items-start gap-3 rounded-xl border border-red-200 bg-red-50 p-4 text-red-800">
                    <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0" /><p>{error}</p>
                </div>
            )}

            {stats && (
                <section className="space-y-5 rounded-2xl bg-slate-50 p-6 shadow-xl">
                    <div>
                        <h2 className="text-xl font-semibold text-slate-900">Vista previa obligatoria</h2>
                        <p className="mt-1 text-sm text-slate-600">Archivo: {preview.filename}. Revisa el impacto antes de aplicar.</p>
                    </div>
                    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                        <Metric label="Filas del reporte" value={stats.source_rows} />
                        <Metric label={product === 'aarco' ? 'Agentes en el reporte' : 'Claves definitivas'} value={stats.allowed_agent_keys} />
                        <Metric label={product === 'aarco' ? 'Filas de cartera' : 'Filas después del filtro'} value={stats.rows_after_agent_filter} />
                        <Metric label="Pólizas únicas" value={stats.unique_incoming_policies} />
                        {product === 'gmm' && <Metric label="Vigencias únicas" value={stats.unique_policy_periods || 0} />}
                        <Metric label="Pólizas actualizadas" value={stats.existing_policies_updated} tone="success" />
                        <Metric label="Pólizas nuevas" value={stats.new_policies_added} tone="success" />
                        {product === 'gmm'
                            ? <Metric label="Filas duplicadas omitidas" value={stats.duplicate_a_x_rows || 0} />
                            : <Metric label="Estatus modificados" value={stats.statuses_changed || 0} tone="warning" />}
                        <Metric
                            label={product === 'gmm' ? 'Filas históricas conservadas' : 'Pólizas ausentes conservadas'}
                            value={product === 'gmm' ? stats.current_rows_preserved_as_exceptions || 0 : stats.current_policies_preserved_as_exceptions}
                            tone="warning"
                        />
                    </div>
                    {product !== 'aarco' && !noMatches && (stats.promotorias_kc && Object.keys(stats.promotorias_kc).length ? (
                        <section className="rounded-xl border border-slate-200 bg-white p-4">
                            <h3 className="font-semibold text-slate-900">Promotorías KC</h3>
                            <p className="text-sm text-slate-600">Filas del reporte después del filtro de agentes y la eliminación de duplicados.</p>
                            <dl className="mt-3 grid gap-x-6 gap-y-2 text-sm sm:grid-cols-2 lg:grid-cols-3">
                                {Object.entries(stats.promotorias_kc).map(([name, count]) => (
                                    <div key={name} className="flex justify-between gap-2 border-t border-slate-100 pt-2">
                                        <dt>{name}</dt><dd className="font-semibold tabular-nums">{number.format(count)}</dd>
                                    </div>
                                ))}
                            </dl>
                        </section>
                    ) : <p className="rounded-xl bg-amber-50 p-4 text-sm text-amber-900">Este archivo no incluye Promotoria KC. Se conservarán los valores existentes en las filas coincidentes.</p>)}
                    {noMatches ? (
                        <div role="status" className="rounded-xl border border-blue-200 bg-blue-50 p-4 text-sm text-blue-900">
                            No es necesario actualizar la base con el archivo cargado. No hay claves de agente con coincidencias en el módulo de Agentes.
                        </div>
                    ) : (<>
                    <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-900">
                        {product === 'gmm' ? (
                            <>Se conservarán datos internos en <strong>{number.format(stats.rows_with_preserved_y_plus_data || 0)}</strong> filas. El resultado tendrá <strong>{number.format(stats.final_policy_count)}</strong> pólizas y <strong>{number.format(stats.final_row_count)}</strong> filas de cartera.</>
                        ) : (
                            <>Se preservarán ESTATUS_DE_RENOVACION, EXPEDIENTE y Email en <strong>{number.format(stats.rows_with_preserved_internal_data || 0)}</strong> pólizas. El resultado tendrá <strong>{number.format(stats.final_policy_count)}</strong> pólizas.</>
                        )}{' '}Se creará un respaldo antes de reemplazar la base.
                    </div>
                    <div className="sticky bottom-0 z-10 -mx-2 border-t border-slate-200 bg-slate-50/95 px-2 py-4 backdrop-blur">
                        <button
                            type="button"
                            onClick={applyLoad}
                            disabled={applying}
                            className="inline-flex w-full items-center justify-center rounded-lg bg-emerald-600 px-5 py-3 font-semibold text-white hover:bg-emerald-700 disabled:cursor-not-allowed disabled:opacity-50 sm:w-auto"
                        >
                            {applying ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : <CheckCircle2 className="mr-2 h-4 w-4" />}
                            {applying ? 'Actualizando…' : 'Aplicar actualización y crear respaldo'}
                        </button>
                    </div>
                    </>)}
                </section>
            )}

            {result && (
                <section className="rounded-2xl border border-emerald-200 bg-emerald-50 p-6 shadow-xl">
                    <div className="flex items-start gap-3 text-emerald-900">
                        <CheckCircle2 className="mt-0.5 h-6 w-6 shrink-0" />
                        <div>
                            <h2 className="text-xl font-semibold">Base actualizada</h2>
                            <p className="mt-1 text-sm">Se consolidaron {number.format(result.final_policy_count)} pólizas en {number.format(result.final_row_count)} filas. La copia local y Drive quedaron sincronizados.</p>
                            {!!result.renewal_sync?.policy_number_conflicts?.length && <p className="mt-2 text-sm text-amber-900">Hay {result.renewal_sync.policy_number_conflicts.length} números de póliza compartidos con otra aseguradora: visibles en Renovaciones, pendientes de conciliar en Clientes.</p>}
                            <div className="mt-3 flex flex-wrap gap-4 text-sm font-semibold">
                                <a href={result.drive_url} target="_blank" rel="noopener noreferrer" className="underline hover:text-emerald-700">
                                    Abrir base en Drive
                                </a>
                                <a href={result.backup_url} target="_blank" rel="noopener noreferrer" className="underline hover:text-emerald-700">
                                    Abrir respaldo histórico
                                </a>
                            </div>
                        </div>
                    </div>
                </section>
            )}
            </>}
            </div>
        </div>
    );
}
