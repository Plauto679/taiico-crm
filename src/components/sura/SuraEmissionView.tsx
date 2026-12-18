'use client';

import { useEffect, useMemo, useRef, useState } from 'react';
import { Download, Search } from 'lucide-react';
import { SuraNewRecord } from './SuraNewRecord';
import { DateRangeFilter } from '@/components/ui/DateRangeFilter';
import { PlautoLoading } from '@/components/ui/PlautoLoading';
import { DataTable, type Column } from '@/components/ui/DataTable';
import { EditStatusModal } from '@/components/renovaciones/EditStatusModal';
import { prepareRenewalMail } from '@/modules/renovaciones/service';
import { exportToExcel } from '@/lib/utils/export';

type Source = { filename: string; sha256: string; loaded_at: string };
type Policy = { id: string; policy_key: string; office: string; branch: string; policy_number: string;
    start_date: string; end_date: string; contractors: string[]; risk_types: string[]; agent_codes: string[]; agent_names?: string[];
    statuses: string[]; line_count: number; duplicate_lines: number; warnings: string[]; source: Source;
    historical?: boolean; previous_agents?: string; pending_reason?: string; sent_at?: string; sent_to?: string[]; delivery_status?: string;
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

const agentName = (row: Policy) => row.agent_names?.join(' · ') || 'Sin dato';
const agentCode = (row: Policy) => row.agent_codes.filter(Boolean).join(' · ') || 'Sin dato';

const columns: Column<Policy>[] = [
    { header: 'Oficina / ramo / póliza', accessorKey: 'policy_key', cell: row => <div>
        {row.policy_key}
        {row.historical && <div className="mt-1 text-xs font-medium text-amber-800">Histórico · sep 2025</div>}
    </div> },
    { header: 'Contratante', accessorKey: row => row.contractors.join(' · ') },
    { header: 'Agente', accessorKey: agentName, sortValue: agentName },
    { header: 'Clave de agente', accessorKey: agentCode, sortValue: agentCode },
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
    { header: 'Agente anterior', accessorKey: row => row.previous_agents || '—' },
    { header: 'Revisión', accessorKey: row => [...row.warnings, row.client_issue || ''].filter(Boolean).join(' · ') },
];

type ViewProps = { view: 'cartera' | 'renovaciones'; startDate?: string; endDate?: string; canEditStatus?: boolean; creating?: boolean; onCloseCreate?: () => void };

export function SuraEmissionView(props: ViewProps) {
    return <EmissionContent key={`${props.view}:${props.startDate}:${props.endDate}`} {...props} />;
}

function EmissionContent({ view, startDate, endDate, canEditStatus = false, creating = false, onCloseCreate }: ViewProps) {
    const isRenewals = view === 'renovaciones';
    const [rows, setRows] = useState<Policy[]>([]);
    const [processedRows, setProcessedRows] = useState<Policy[]>([]);
    const [allDates, setAllDates] = useState(false);
    const [risk, setRisk] = useState('');
    const [risks, setRisks] = useState<string[]>([]);
    const [search, setSearch] = useState('');
    const [error, setError] = useState('');
    const [busy, setBusy] = useState(true);
    const [renewal, setRenewal] = useState<Policy | null>(null);
    const [detail, setDetail] = useState<Detail | null>(null);
    const [selectedId, setSelectedId] = useState('');
    const [latest, setLatest] = useState<{filename: string; applied_at: string} | null>(null);
    const [refresh, setRefresh] = useState(0);
    const [excludedDates, setExcludedDates] = useState(0);
    const dialog = useRef<HTMLDialogElement>(null);
    useEffect(() => {
        const controller = new AbortController();
        const query = new URLSearchParams({ view });
        if (!allDates && startDate) query.set('start_date', startDate);
        if (!allDates && endDate) query.set('end_date', endDate);
        suraRequest<{rows: Policy[]; latest: typeof latest; excluded_date_policies: number; available_risks: string[]}>(`/policies?${query}`, { signal: controller.signal })
            .then(result => { setRows(result.rows); setRisks(result.available_risks || []); setLatest(result.latest); setExcludedDates(result.excluded_date_policies); })
            .catch(e => { if (!controller.signal.aborted) setError(e.message); })
            .finally(() => { if (!controller.signal.aborted) setBusy(false); });
        return () => controller.abort();
    }, [view, startDate, endDate, refresh, allDates]);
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
        `${row.policy_key} ${row.contractors.join(' ')} ${row.risk_types.join(' ')} ${isRenewals ? [agentName(row), agentCode(row), row.previous_agents].join(' ') : ''}`.toLocaleLowerCase('es').includes(search.toLocaleLowerCase('es'))), [rows, risk, search, isRenewals]);
    function updateRenewalRow(policy: Policy, changes: Partial<Policy>) {
        setRows(previous => previous.map(row => row.id === policy.id ? { ...row, ...changes } : row));
    }

    async function saveRenewal(status: string | null, _documents: string | null, email: string | null) {
        if (!renewal) return;
        await suraRequest(`/policies/${renewal.id}/renewal-status`, {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                ...(status && status !== renewal.statuses[0] ? { status } : {}),
                ...(email !== (renewal.client_email || null) ? { email: email || '', client_id: renewal.client_id } : {}),
                start_date: renewal.start_date, end_date: renewal.end_date,
            }),
        });
        updateRenewalRow(renewal, {
            ...(status && status !== renewal.statuses[0] ? { statuses: [status] } : {}),
            client_email: email,
        });
        setRefresh(value => value + 1);
    }
    const hiddenColumns = isRenewals ? ['Expediente único', 'Motivo pendiente', 'Revisión'] : ['Agente', 'Clave de agente', 'Agente anterior'];
    const visibleColumns = columns.filter(column => !hiddenColumns.includes(String(column.header)));
    function exportRows() {
        exportToExcel(processedRows.map(row => ({ 'Llave póliza': row.policy_key, 'Oficina': row.office,
            'Ramo': row.branch, 'Póliza': row.policy_number, 'Contratantes': row.contractors.join(' · '),
            ...(isRenewals ? { 'Agente': agentName(row), 'Clave de agente': agentCode(row), 'Agente anterior': row.previous_agents || '', 'Histórico': row.historical ? 'Sí' : 'No' } : {}),
            'Tipos de riesgo': row.risk_types.join(' · '), 'Inicio vigencia': row.start_date,
            'Fin vigencia': row.end_date, 'Estatus reportados': row.statuses.join(' · '),
            'Motivo pendiente': row.pending_reason || '', 'Fecha de envío': row.sent_at || '', 'Enviado a': (row.sent_to || []).join(', '), 'RFC cliente': row.client_rfc || '', 'Expediente único': row.expediente_url || '', 'Archivo': row.source.filename })), `SURA-emision-${view}.xlsx`);
    }
    const exportButton = <button className="inline-flex items-center gap-2 rounded-lg bg-emerald-600 px-4 py-2.5 text-sm font-semibold text-white shadow hover:bg-emerald-700 disabled:cursor-not-allowed disabled:opacity-50" disabled={busy || !!error || !processedRows.length} onClick={exportRows}><Download className="h-4 w-4" />Exportar Excel</button>;
    return <section className={`flex h-full min-h-0 flex-col ${isRenewals ? 'gap-3' : 'gap-4'}`}>
        {!isRenewals && <>
            <div className="flex flex-none justify-end">{exportButton}</div>
            <div className="relative w-full max-w-2xl flex-none">
                <Search aria-hidden="true" className="pointer-events-none absolute left-3.5 top-1/2 h-5 w-5 -translate-y-1/2 text-slate-400" />
                <input type="search" aria-label="Buscar cliente o póliza" placeholder="Buscar cliente o póliza…" value={search} onChange={e => setSearch(e.target.value)} className="w-full rounded-lg border border-white/40 bg-white py-2.5 pl-11 pr-4 text-sm text-slate-900 shadow-sm outline-none placeholder:text-slate-400 focus:border-blue-300 focus:ring-2 focus:ring-blue-200" />
            </div>
        </>}
        {isRenewals && <>
        <div className="flex flex-none flex-wrap items-end gap-3 rounded-lg border border-gray-200 bg-white p-3 text-slate-900 shadow-sm">
            {!allDates && <DateRangeFilter compact initialStartDate={startDate} initialEndDate={endDate} startLabel="Fin Vigencia desde" endLabel="Fin Vigencia hasta" />}
            <button type="button" disabled={busy} aria-pressed={allDates} className="rounded-md border border-blue-200 px-3 py-2 text-sm font-medium text-blue-800" onClick={() => {
                setBusy(true);
                setError('');
                setAllDates(value => !value);
            }}>{allDates ? 'Volver al periodo' : 'Ver todas las vigencias'}</button>
            {isRenewals && <label className="text-sm">Ramo / tipo de riesgo<select disabled={!risks.length || busy} value={risk} onChange={e => setRisk(e.target.value)} className="mt-1 block rounded-md border border-slate-300 bg-white p-2"><option value="">{risks.length ? 'Todos los ramos' : 'Sin riesgos cargados'}</option>{risks.map(r => <option key={r} value={r}>{r === 'Home' ? 'Home · Casa' : r}</option>)}</select></label>}
            <input aria-label="Buscar cliente, póliza, agente o clave" placeholder="Buscar cliente, póliza, agente o clave…" value={search} onChange={e => setSearch(e.target.value)} className="min-w-48 flex-1 rounded-md border border-slate-300 p-2 text-sm" />
            <button className="rounded-md bg-gray-100 px-3 py-2 text-sm" onClick={() => { setBusy(true); setError(''); setRefresh(n => n + 1); }} disabled={busy}>Actualizar</button>
        </div>
        <div className={`flex flex-none flex-wrap items-center justify-between gap-3 border-b pb-2 ${isRenewals ? 'text-white' : ''}`}>
            <div className="flex items-center gap-4">
                <span className="border-b-2 px-2 py-1.5 text-sm font-medium">{isRenewals ? 'SURA Renovaciones' : 'Cartera SURA'}</span>
                <span className="text-sm opacity-80">{processedRows.length} pólizas{allDates ? ' · Todas las vigencias' : ''}</span>
            </div>
            {exportButton}
        </div>
        </>}
        {error && <p role="alert" className="rounded-lg bg-red-50 p-3 text-red-700">{error}</p>}
        {isRenewals && !busy && filtered.some(row => row.historical) && <p className="rounded-md bg-amber-50 px-3 py-2 text-sm text-amber-950">
            Las filas marcadas como históricas provienen del reporte de septiembre de 2025. Confirma la vigencia antes de gestionar la renovación.
        </p>}
        {!!excludedDates && !busy && <p className="rounded-md bg-amber-50 px-3 py-1 text-sm text-amber-900">{excludedDates} pólizas sin una vigencia válida requieren revisión en Cartera y no se incluyen en esta lista.</p>}
        {busy ? <PlautoLoading compact label="Cargando reporte de emisión…" /> : !error && <>

            {!rows.length && <p className="rounded-lg bg-white p-3 text-sm text-slate-600">{latest ? 'No hay pólizas con fin de vigencia en el periodo seleccionado.' : 'Todavía no hay un reporte aplicado. Cárgalo desde Carga de bases → SURA.'}</p>}
            <div className="min-h-48 flex-1 overflow-auto rounded-lg border border-gray-200 bg-white text-slate-900"><DataTable filterMode="multi-select" data={filtered} columns={visibleColumns} pageSize={50} onProcessedDataChange={setProcessedRows} onRowClick={row => {
                if (isRenewals) {
                    setRenewal(row);
                    return;
                }
                setDetail(null);
                setSelectedId(row.id);
            }} /></div>
        </>}
        {!isRenewals && creating && onCloseCreate && <SuraNewRecord onClose={onCloseCreate} onSaved={() => { onCloseCreate(); setBusy(true); setError(''); setRefresh(n => n + 1); }} />}
        {isRenewals && renewal && <EditStatusModal
            key={renewal.id} isOpen onClose={() => setRenewal(null)} onSave={saveRenewal}
            readOnly={!canEditStatus} documentReadOnly
            currentStatus={renewal.statuses[0]} currentExpediente={renewal.document_folder_url} currentEmail={renewal.client_email}
            policyNumber={renewal.policy_key} insurer="SURA" type="ALL" clientName={renewal.contractors.join(' · ')} endDate={renewal.end_date}
            suraFolder={renewal.client_id && renewal.client_rfc?.trim() ? {
                sura_policy_id: renewal.id, start_date: renewal.start_date, client_id: renewal.client_id,
            } : undefined}
            onFolderLinked={url => {
                updateRenewalRow(renewal, { document_folder_url: url });
                setRefresh(value => value + 1);
            }}
            onEmailSent={async () => { setRefresh(value => value + 1); }}
            prepareMailDraft={(target, email) => prepareRenewalMail({
                insurer: 'SURA', type: 'ALL', policy_number: renewal.policy_key, sura_policy_id: renewal.id,
                start_date: renewal.start_date, end_date: renewal.end_date, target,
                ...(target === 'client' && email.trim() ? { contact_email: email.trim() } : {}),
            })}
        />}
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
