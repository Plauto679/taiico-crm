'use client';

import { useEffect, useMemo, useRef, useState } from 'react';
import { DateRangeFilter } from '@/components/ui/DateRangeFilter';
import { PlautoLoading } from '@/components/ui/PlautoLoading';
import { DataTable, type Column } from '@/components/ui/DataTable';
import { EditStatusModal } from '@/components/renovaciones/EditStatusModal';
import { prepareRenewalMail } from '@/modules/renovaciones/service';
import { exportToExcel } from '@/lib/utils/export';

type Source = { filename: string; sha256: string; loaded_at: string };
type Policy = { id: string; policy_key: string; office: string; branch: string; policy_number: string;
    start_date: string; end_date: string; contractors: string[]; risk_types: string[]; agent_codes: string[];
    statuses: string[]; line_count: number; duplicate_lines: number; warnings: string[]; source: Source;
    pending_reason?: string; sent_at?: string; sent_to?: string[]; delivery_status?: string;
    document_folder_url?: string | null; client_id?: string | null; client_rfc?: string | null; client_email?: string | null; expediente_url?: string | null; client_issue?: string | null };
type Detail = Policy & { common: Record<string, unknown>; varying: Record<string, unknown[]>;
    risk_details: Record<string, {common: Record<string, unknown>; varying: Record<string, unknown[]>}>;
    references: Record<string, number[]>; reported_periods: {start_date: string; end_date: string}[] };


export async function suraRequest<T>(path: string, init?: RequestInit): Promise<T> {
    const response = await fetch(`/api/sura-emision${path}`, { ...init, credentials: 'same-origin', cache: 'no-store' });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(typeof payload.detail === 'string' ? payload.detail : `No se pudo completar la consulta (${response.status})`);
    return payload as T;
}

const columns: Column<Policy>[] = [
    { header: 'Oficina / ramo / póliza', accessorKey: 'policy_key' },
    { header: 'Contratante', accessorKey: row => row.contractors.join(' · ') },
    { header: 'Tipos de riesgo', accessorKey: row => row.risk_types.join(' · ') },
    { header: 'Inicio vigencia', accessorKey: 'start_date' },
    { header: 'Fin vigencia', accessorKey: 'end_date' },
    { header: 'Estatus de renovación', accessorKey: row => row.statuses.join(' · ') },
    { header: 'Motivo pendiente', accessorKey: row => row.pending_reason || '—' },
    { header: 'Fecha de envío', accessorKey: row => row.sent_at ? new Date(row.sent_at).toLocaleString('es-MX') : '—' },
    { header: 'Enviado a', accessorKey: row => (row.sent_to || []).join(', ') || '—' },
    { header: 'RFC cliente', accessorKey: row => row.client_rfc || 'Pendiente' },
    { header: 'Expediente único', accessorKey: row => row.expediente_url ? 'Vinculado' : 'Pendiente',
        cell: row => row.expediente_url ? <a href={row.expediente_url} target="_blank" rel="noreferrer" onClick={e => e.stopPropagation()} className="text-blue-700 underline">Abrir expediente</a> : 'Pendiente' },
    { header: 'Documentación', accessorKey: row => row.document_folder_url ? 'Disponible' : '', cell: row => row.document_folder_url ? <a href={row.document_folder_url} target="_blank" rel="noreferrer" onClick={e => e.stopPropagation()} className="text-blue-700 underline">Abrir documentos</a> : '—' },
    { header: 'Revisión', accessorKey: row => [...row.warnings, row.client_issue || ''].filter(Boolean).join(' · ') },
];

type ViewProps = { view: 'cartera' | 'renovaciones'; startDate?: string; endDate?: string; canEditStatus?: boolean };

export function SuraEmissionView(props: ViewProps) {
    return <EmissionContent key={`${props.view}:${props.startDate}:${props.endDate}`} {...props} />;
}

function EmissionContent({ view, startDate, endDate, canEditStatus = false }: ViewProps) {
    const isRenewals = view === 'renovaciones';
    const [rows, setRows] = useState<Policy[]>([]);
    const [processedRows, setProcessedRows] = useState<Policy[]>([]);
    const [risk, setRisk] = useState('');
    const [risks, setRisks] = useState<string[]>([]);
    const [search, setSearch] = useState('');
    const [error, setError] = useState('');
    const [busy, setBusy] = useState(true);
    const [detail, setDetail] = useState<Detail | null>(null);
    const [selectedId, setSelectedId] = useState('');
    const [latest, setLatest] = useState<{filename: string; applied_at: string} | null>(null);
    const [refresh, setRefresh] = useState(0);
    const [excludedDates, setExcludedDates] = useState(0);
    const dialog = useRef<HTMLDialogElement>(null);
    useEffect(() => {
        const controller = new AbortController();
        const query = new URLSearchParams({ view });
        if (startDate) query.set('start_date', startDate);
        if (endDate) query.set('end_date', endDate);
        suraRequest<{rows: Policy[]; latest: typeof latest; excluded_date_policies: number; available_risks: string[]}>(`/policies?${query}`, { signal: controller.signal })
            .then(result => { setRows(result.rows); setRisks(result.available_risks || []); setLatest(result.latest); setExcludedDates(result.excluded_date_policies); })
            .catch(e => { if (!controller.signal.aborted) setError(e.message); })
            .finally(() => { if (!controller.signal.aborted) setBusy(false); });
        return () => controller.abort();
    }, [view, startDate, endDate, refresh]);
    useEffect(() => {
        if (!selectedId) return;
        const controller = new AbortController();
        suraRequest<Detail>(`/policies/${selectedId}?view=${view}`, { signal: controller.signal })
            .then(setDetail).catch(e => { if (!controller.signal.aborted) { setError(e.message); setSelectedId(''); } });
        return () => controller.abort();
    }, [selectedId, view]);
    useEffect(() => {
        const element = dialog.current;
        if (selectedId) element?.showModal();
        return () => element?.close();
    }, [selectedId]);
    const filtered = useMemo(() => rows.filter(row => (!risk || row.risk_types.includes(risk)) &&
        `${row.policy_key} ${row.contractors.join(' ')} ${row.risk_types.join(' ')}`.toLocaleLowerCase('es').includes(search.toLocaleLowerCase('es'))), [rows, risk, search]);
    async function saveRenewal(status: string | null, _documents: string | null, email: string | null) {
        if (!detail) return;
        await suraRequest(`/policies/${detail.id}/renewal-status`, {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                ...(status && status !== detail.statuses[0] ? { status } : {}),
                ...(email !== (detail.client_email || null) ? { email: email || '', client_id: detail.client_id } : {}),
                start_date: detail.start_date, end_date: detail.end_date,
            }),
        });
        setRefresh(value => value + 1);
    }
    const visibleColumns = isRenewals ? columns.filter(column => !['Expediente único', 'Motivo pendiente', 'Revisión'].includes(String(column.header))) : columns;
    function exportRows() {
        exportToExcel(processedRows.map(row => ({ 'Llave póliza': row.policy_key, 'Oficina': row.office,
            'Ramo': row.branch, 'Póliza': row.policy_number, 'Contratantes': row.contractors.join(' · '),
            'Tipos de riesgo': row.risk_types.join(' · '), 'Inicio vigencia': row.start_date,
            'Fin vigencia': row.end_date, 'Estatus reportados': row.statuses.join(' · '),
            'Motivo pendiente': row.pending_reason || '', 'Fecha de envío': row.sent_at || '', 'Enviado a': (row.sent_to || []).join(', '), 'RFC cliente': row.client_rfc || '', 'Expediente único': row.expediente_url || '', 'Archivo': row.source.filename })), `SURA-emision-${view}.xlsx`);
    }
    return <section className={`flex h-full min-h-0 flex-col gap-3 ${isRenewals ? '' : 'overflow-auto rounded-xl bg-white p-4 text-slate-900'}`}>
        {!isRenewals && <>
            <h2 className="text-lg font-semibold">Cartera SURA · Emisiones y documentos</h2>
            <p className="text-sm text-slate-600">Una fila por póliza. Los tipos de riesgo son atributos de la misma póliza y no generan registros adicionales.</p>
            {latest && <p className="text-xs text-slate-500">Última carga: {latest.filename} · {new Date(latest.applied_at).toLocaleString('es-MX')}</p>}
        </>}
        <div className="flex flex-none flex-wrap items-end gap-3 rounded-lg border border-gray-200 bg-white p-3 text-slate-900 shadow-sm">
            {isRenewals && <DateRangeFilter compact initialStartDate={startDate} initialEndDate={endDate} startLabel="Fin Vigencia desde" endLabel="Fin Vigencia hasta" />}
            <label className="text-sm">Ramo / tipo de riesgo<select disabled={!risks.length || busy} value={risk} onChange={e => setRisk(e.target.value)} className="mt-1 block rounded-md border border-slate-300 bg-white p-2"><option value="">{risks.length ? 'Todos los ramos' : 'Sin riesgos cargados'}</option>{risks.map(r => <option key={r} value={r}>{r === 'Home' ? 'Home · Casa' : r}</option>)}</select></label>
            <input aria-label="Buscar cliente o póliza" placeholder="Buscar cliente o póliza…" value={search} onChange={e => setSearch(e.target.value)} className="min-w-48 flex-1 rounded-md border border-slate-300 p-2 text-sm" />
            <button className="rounded-md bg-gray-100 px-3 py-2 text-sm" onClick={() => { setBusy(true); setError(''); setRefresh(n => n + 1); }} disabled={busy}>Actualizar</button>
        </div>
        <div className={`flex flex-none flex-wrap items-center justify-between gap-3 border-b pb-2 ${isRenewals ? 'text-white' : ''}`}>
            <div className="flex items-center gap-4">
                <span className="border-b-2 px-2 py-1.5 text-sm font-medium">{isRenewals ? 'SURA Renovaciones' : 'Cartera SURA'}</span>
                <span className="text-sm opacity-80">{processedRows.length} pólizas</span>
            </div>
            <button className="rounded-md bg-green-600 px-4 py-2 text-sm font-medium text-white disabled:opacity-50" disabled={busy || !!error || !processedRows.length} onClick={exportRows}>Exportar Excel</button>
        </div>
        {error && <p role="alert" className="text-red-700">{error}</p>}
        {!!excludedDates && !busy && <p className="text-sm text-amber-800">{excludedDates} pólizas sin una vigencia válida requieren revisión en Cartera y no se incluyen en esta lista.</p>}
        {busy ? <PlautoLoading compact label="Cargando reporte de emisión…" /> : !error && <>

            {!rows.length && <p className="text-sm text-slate-600">{latest ? 'No hay pólizas con fin de vigencia en el periodo seleccionado.' : 'Todavía no hay un reporte aplicado. Cárgalo desde Carga de bases → SURA.'}</p>}
            <div className="min-h-48 flex-1 overflow-auto rounded-lg border border-gray-200 bg-white text-slate-900"><DataTable filterMode="multi-select" data={filtered} columns={visibleColumns} pageSize={50} onProcessedDataChange={setProcessedRows} onRowClick={row => { setDetail(null); setSelectedId(row.id); }} /></div>
        </>}
        {isRenewals && selectedId && detail && <EditStatusModal
            key={detail.id} isOpen onClose={() => setSelectedId('')} onSave={saveRenewal}
            readOnly={!canEditStatus} documentReadOnly
            currentStatus={detail.statuses[0]} currentExpediente={detail.document_folder_url} currentEmail={detail.client_email}
            policyNumber={detail.policy_key} insurer="SURA" type="ALL" clientName={detail.contractors.join(' · ')} endDate={detail.end_date}
            onFolderLinked={() => {}} onEmailSent={async () => { setRefresh(value => value + 1); }}
            prepareMailDraft={(target, email) => prepareRenewalMail({
                insurer: 'SURA', type: 'ALL', policy_number: detail.policy_key, sura_policy_id: detail.id,
                start_date: detail.start_date, end_date: detail.end_date, target,
                ...(target === 'client' && email.trim() ? { contact_email: email.trim() } : {}),
            })}
        />}
        {isRenewals && selectedId && !detail && <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"><div role="dialog" aria-modal="true" aria-label="Cargando póliza" className="w-full max-w-md rounded-lg bg-white p-6 text-slate-900"><p role="status">Cargando póliza…</p><button className="mt-4 rounded border px-3 py-2" onClick={() => setSelectedId('')}>Cancelar</button></div></div>}
        {!isRenewals && selectedId && <dialog ref={dialog} aria-label="Detalle del reporte SURA" className="fixed inset-0 m-0 h-dvh max-h-none w-full max-w-none overflow-y-auto bg-transparent p-4 backdrop:bg-slate-950/50" onCancel={() => setSelectedId('')}>
            <div className="mx-auto max-w-6xl space-y-4 rounded-xl bg-white p-5">
                <button autoFocus className="rounded border px-3 py-2" onClick={() => setSelectedId('')}>Cerrar detalle</button>
                {!detail ? <p role="status">Cargando póliza…</p> : <>
                    <h3 className="text-xl font-semibold">{detail.policy_key} · {detail.start_date} a {detail.end_date}</h3>
                    {detail.pending_reason && <p className="text-sm text-amber-800">Pendiente de envío: {detail.pending_reason}</p>}
                    {detail.client_id && <p className="text-sm">Cliente registrado · RFC: {detail.client_rfc || 'pendiente de completar en Clientes'}. {detail.expediente_url && <a className="text-blue-700 underline" href={detail.expediente_url} target="_blank" rel="noreferrer">Abrir expediente único</a>}</p>}
                    {detail.client_issue && <p className="text-amber-800">{detail.client_issue}</p>}
                    {!!detail.warnings.length && <p className="text-amber-800">{detail.warnings.join(' · ')}</p>}
                    <p className="text-sm">Origen: {detail.source.filename}. Los datos están consolidados en una sola póliza. Los valores distintos se muestran como atributos; los importes no se suman automáticamente.</p>
                    <details><summary className="cursor-pointer font-medium">Campos comunes y valores que cambian</summary><dl className="grid gap-2 pt-3 sm:grid-cols-2">{Object.entries({...detail.common, ...detail.varying}).map(([key, value]) => <div key={key} className="break-words rounded bg-slate-50 p-2 text-sm"><dt className="font-semibold">{key}</dt><dd>{Array.isArray(value) ? value.map(v => v == null || v === '' ? 'Sin dato' : String(v)).join(' · ') : String(value)}</dd></div>)}</dl></details>
                    <button className="rounded border px-3 py-2 text-sm" onClick={() => exportToExcel([{
                        ...detail.common, ...Object.fromEntries(Object.entries(detail.varying).map(([key, values]) => [key, values.map(v => v == null ? 'Sin dato' : String(v)).join(' · ')])),
                        'Llave póliza': detail.policy_key, 'Tipos de riesgo': detail.risk_types.join(' · '),
                    }], `SURA-poliza-${detail.id.slice(0, 12)}.xlsx`)}>Exportar póliza consolidada</button>
                    <details><summary className="cursor-pointer font-medium">Atributos por tipo de riesgo</summary>
                        {Object.entries(detail.risk_details).map(([riskType, fields]) => <details key={riskType} className="mt-2 rounded border p-3"><summary className="cursor-pointer">{riskType}</summary><dl className="grid gap-2 pt-2 sm:grid-cols-2">{Object.entries({...fields.common, ...fields.varying}).map(([key, value]) => <div key={key} className="break-words text-sm"><dt className="font-semibold">{key}</dt><dd>{Array.isArray(value) ? value.map(v => v == null ? 'Sin dato' : String(v)).join(' · ') : String(value)}</dd></div>)}</dl></details>)}
                    </details>
                    <details><summary className="cursor-pointer font-medium">Vigencias reportadas y referencia al original</summary>
                        <p className="mt-2 text-sm">Vigencia mostrada: {detail.start_date} a {detail.end_date}. Se elige la vigencia válida con fin más reciente; las anteriores no generan filas adicionales.</p>
                        <p className="text-sm">{detail.reported_periods.map(p => `${p.start_date} a ${p.end_date}`).join(' · ')}</p>
                        {Object.entries(detail.references).map(([sheet, rows]) => <p key={sheet} className="break-words text-xs">{sheet}: filas {rows.join(', ')}</p>)}
                    </details>
                </>}
            </div>
        </dialog>}
    </section>;
}
