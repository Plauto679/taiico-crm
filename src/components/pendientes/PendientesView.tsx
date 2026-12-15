'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import { AlertTriangle, Bot, CheckCircle2, Download, Mail, Plus } from 'lucide-react';
import { auditLabels, type AuditStatus } from '@/lib/audit-status';
import { pendingDate, pendingSortValue } from './pendingSort';
import { DataTable } from '@/components/ui/DataTable';
import { CommercialPendingData, PendingRow, PendingSourceData } from '@/lib/types/pendientes';
import { exportToExcel } from '@/lib/utils/export';
import { getPendingSource } from '@/modules/pendientes/service';
import { formatHistoryDate, PendingHistoryModal } from './PendingHistoryModal';
import { RegisterPendingModal } from './RegisterPendingModal';
import { PendingReportModal } from './PendingReportModal';
import { AuditReport, auditLabel, forRow, Signal, useExpedientes } from './ExpedienteAudit';
import { CommercialPendingPanel } from './CommercialPendingPanel';

interface PendientesViewProps {
    emisionServicios: PendingSourceData;
    siniestros: PendingSourceData;
    commercial: CommercialPendingData;
    initialSource?: 'emision-servicios' | 'siniestros';
    initialMesaId?: string;
    initialAudit?: AuditStatus;
    initialOwner?: string;
}

export function PendientesView({ emisionServicios, siniestros, commercial, initialSource, initialMesaId, initialAudit, initialOwner }: PendientesViewProps) {
    const initialTab = initialSource || (!emisionServicios.load_error
        ? 'emision-servicios'
        : !siniestros.load_error
            ? 'siniestros'
            : 'commercial');
    const [activeTab, setActiveTab] = useState<'emision-servicios' | 'siniestros' | 'commercial'>(initialTab);
    const linkedRow = (initialTab === 'siniestros' ? siniestros.rows : emisionServicios.rows).find(row => initialMesaId && row.mesa_case_id === initialMesaId);
    const [selectedRow, setSelectedRow] = useState<PendingRow | null>(linkedRow || null);
    const [emisionData, setEmisionData] = useState(emisionServicios);
    const [siniestrosData, setSiniestrosData] = useState(siniestros);
    const [showRegisterModal, setShowRegisterModal] = useState(false);
    const [showReportModal, setShowReportModal] = useState(false);
    const filters = useState<Record<string, string[]>>({ Expediente: initialAudit ? [auditLabels[initialAudit]] : [], Responsable: initialOwner ? [initialOwner] : [] });
    const [selectedFilters,setFilters] = filters;
    const states = selectedFilters.Expediente;
    const owners = selectedFilters.Responsable;
    const [visibleRows, setVisibleRows] = useState<PendingRow[]>(
        initialAudit || initialOwner ? [] : initialTab === 'siniestros' ? siniestros.rows : emisionServicios.rows,
    );
    const [notice, setNotice] = useState<string | null>(initialMesaId && !linkedRow ? 'El registro vinculado no está disponible en esta vista. Revisa tu alcance o recarga la base.' : null);
    const tabularSource = activeTab === 'commercial' ? 'emision-servicios' : activeTab;
    const activeData = tabularSource === 'emision-servicios' ? emisionData : siniestrosData;
    const [reviewOnly, setReviewOnly] = useState(false);
    const unclassified = useMemo(() => emisionData.rows.filter(row => row.summary.Casificacion === ''), [emisionData.rows]);
    const reviewing = activeTab === 'emision-servicios' && reviewOnly && unclassified.length > 0;
    const canOperate = activeData.access.can_operate;
    const canOperateCommercial = emisionData.access.can_operate || siniestrosData.access.can_operate;
    const inconsistencyCount = (
        emisionData.inconsistencies.length + siniestrosData.inconsistencies.length
    );

    const [showAudit,setShowAudit] = useState(false);
    const audit = useExpedientes(activeData.rows,tabularSource);
    const waitingForAudit = !!(states?.length || owners?.length) && !audit.data;
    useEffect(() => {
        const url = new URL(window.location.href);
        if (!url.searchParams.has('audit') && !url.searchParams.has('responsable')) return;
        if (owners?.length === 1) url.searchParams.set('responsable',owners[0]);
        else url.searchParams.delete('responsable');
        const selected = states?.length === 1 && Object.entries(auditLabels).find(([,label]) => label === states[0]);
        if (selected) url.searchParams.set('audit',selected[0]);
        else url.searchParams.delete('audit');
        if (activeTab === 'commercial') url.searchParams.delete('source');
        else url.searchParams.set('source',activeTab);
        if (url.href !== window.location.href) window.history.replaceState(null,'',url);
    },[states,owners,activeTab]);
    const columns = useMemo(() => [
        {
            header: 'Expediente',
            sortValue: (row: PendingRow) => auditLabel(forRow(audit.data,row)),
            accessorKey: (row: PendingRow) => auditLabel(forRow(audit.data,row)),
            cell: (row: PendingRow) => <Signal item={forRow(audit.data,row)} />,
        },
        ...activeData.core_headers.map((header) => ({
            header: header === 'Casificacion' ? 'Clasificación' : header,
            sortValue: (row: PendingRow) => pendingSortValue(header, row.summary[header]),
            omitEmptyFilter: header === 'Casificacion',
            filterValue: header === 'Casificacion' ? (row: PendingRow) => row.summary[header] || '' : header === 'Responsable' ? (row: PendingRow) =>
                forRow(audit.data,row)?.owner || row.summary[header]?.trim().toLowerCase() || 'sin asignar' : undefined,
            accessorKey: (row: PendingRow) => formatSummaryValue(header, row.summary[header]) || '—',
        })),
        {
            header: 'Última actualización',
            sortValue: (row: PendingRow) => pendingDate(row.latest_update.date),
            accessorKey: (row: PendingRow) => row.latest_update.update
                ? `(${formatHistoryDate(row.latest_update.date)}) ${row.latest_update.update}`
                : '—',
        },
    ], [activeData,audit.data]);

    useEffect(() => {
        if (!notice) return;
        const timeout = window.setTimeout(() => setNotice(null), 3500);
        return () => window.clearTimeout(timeout);
    }, [notice]);

    const handleProcessedDataChange = useCallback((rows: PendingRow[]) => {
        setVisibleRows(rows);
    }, []);

    const selectTab = (tab: 'emision-servicios' | 'siniestros') => {
        if (activeTab === tab) return;
        setFilters({});
        setReviewOnly(false);
        setActiveTab(tab);
        setVisibleRows(tab === 'emision-servicios' ? emisionData.rows : siniestrosData.rows);
    };

    const downloadExcel = () => {
        const rows = visibleRows.map((row) => ({
            ...Object.fromEntries(
                activeData.core_headers.map((header) => [header === 'Casificacion' ? 'Clasificación' : header, formatSummaryValue(header, row.summary[header])]),
            ),
            'Integración':auditLabel(forRow(audit.data,row)),
            'Link al expediente': row.folder_url || '',
            'Última actualización': row.latest_update.update
                ? `(${formatHistoryDate(row.latest_update.date)}) ${row.latest_update.update}`
                : '',
        }));
        const date = new Intl.DateTimeFormat('en-CA', {
            timeZone: 'America/Mexico_City',
            year: 'numeric',
            month: '2-digit',
            day: '2-digit',
        }).format(new Date());
        exportToExcel(rows, `Pendientes-${activeTab}-${date}.xlsx`, ['Link al expediente']);
    };

    const handleCreated = (row: PendingRow) => {
        if (tabularSource === 'emision-servicios') {
            setEmisionData((current) => ({ ...current, rows: [...current.rows, row] }));
        } else {
            setSiniestrosData((current) => ({ ...current, rows: [...current.rows, row] }));
        }
        setShowRegisterModal(false);
        setNotice('Pendiente registrado correctamente. Se notificará al responsable asignado.');
    };

    const handleUpdated = (row: PendingRow) => {
        const replaceRow = (current: PendingSourceData) => ({
            ...current,
            rows: current.rows.map((item) => item.id === row.id ? row : item),
        });
        if (tabularSource === 'emision-servicios') setEmisionData(replaceRow);
        else setSiniestrosData(replaceRow);
        setSelectedRow(row);
    };

    const handleDeleted = async () => {
        const refreshed = await getPendingSource(tabularSource);
        if (tabularSource === 'emision-servicios') setEmisionData(refreshed);
        else setSiniestrosData(refreshed);
        setSelectedRow(null);
        setNotice('Pendiente eliminado correctamente. El expediente de Drive se conservó.');
    };

    return (
        <>
            <div className="flex h-full min-h-0 max-w-full flex-col gap-4">
                {activeData.access.central_admin && inconsistencyCount > 0 && (
                    <div className="flex flex-none items-center gap-2 rounded-lg border border-amber-300 bg-amber-50 px-4 py-3 text-sm font-semibold text-amber-900">
                        <AlertTriangle className="h-5 w-5" />
                        {inconsistencyCount} registros necesitan asignación de promotoría o agente.
                    </div>
                )}
                <div className="flex flex-none flex-wrap items-center justify-between gap-4 border-b border-gray-300">
                    <div className="flex flex-wrap gap-2">
                        <button
                            type="button"
                            onClick={() => selectTab('emision-servicios')}
                            className={`border-b-2 px-4 py-3 text-sm font-semibold ${activeTab === 'emision-servicios' ? 'border-white text-white' : 'border-transparent text-blue-100 hover:text-white'}`}
                        >
                            Emisión y Servicios {emisionData.load_error && <AlertTriangle className="ml-1 inline h-4 w-4" />}
                        </button>
                        <button
                            type="button"
                            onClick={() => selectTab('siniestros')}
                            className={`border-b-2 px-4 py-3 text-sm font-semibold ${activeTab === 'siniestros' ? 'border-white text-white' : 'border-transparent text-blue-100 hover:text-white'}`}
                        >
                            Siniestros {siniestrosData.load_error && <AlertTriangle className="ml-1 inline h-4 w-4" />}
                        </button>
                        <button
                            type="button"
                            onClick={() => { setFilters({}); setActiveTab('commercial'); setSelectedRow(null); setShowRegisterModal(false); }}
                            className={`border-b-2 px-4 py-3 text-sm font-semibold ${activeTab === 'commercial' ? 'border-white text-white' : 'border-transparent text-blue-100 hover:text-white'}`}
                        >
                            Comerciales
                        </button>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                        <p className="text-sm text-blue-100">{waitingForAudit ? '—' : activeTab === 'commercial' ? commercial.rows.length : visibleRows.length} registros</p>
                        {activeTab === 'emision-servicios' && unclassified.length > 0 && (
                            <button type="button" aria-pressed={reviewing}
                                className="rounded-full bg-amber-100 px-3 py-1.5 text-xs font-semibold text-amber-950 hover:bg-amber-200"
                                onClick={() => {
                                    setFilters(current => ({ ...current, 'Clasificación': [] }));
                                    setReviewOnly(!reviewing);
                                }}>
                                {reviewing ? 'Mostrar todos los ramos ×' : unclassified.length + ' sin clasificar'}
                            </button>
                        )}
                        {!!owners?.length && <button type="button" aria-label="Quitar filtro de responsable"
                            onClick={()=>setFilters(current=>({...current,Responsable:[]}))}
                            className="inline-flex min-w-0 max-w-full items-center gap-2 rounded-full bg-blue-50 px-3 py-1.5 text-xs font-semibold text-blue-900 hover:bg-blue-100">
                            <span className="truncate">{owners.join(', ')}</span><span aria-hidden="true">×</span>
                        </button>}
                        {!!states?.length && <button type="button" aria-label="Quitar filtro de expediente"
                            onClick={()=>setFilters(current=>({...current,Expediente:[]}))}
                            className="inline-flex items-center gap-2 rounded-full bg-blue-50 px-3 py-1.5 text-xs font-semibold text-blue-900 hover:bg-blue-100">
                            {states.join(', ')} <span aria-hidden="true">×</span>
                        </button>}
                        {activeTab !== 'commercial' && !activeData.load_error && <>
                        {activeData.access.role==='admin' &&
                            <button type="button" onClick={()=>setShowAudit(true)} className="inline-flex items-center gap-2 rounded-lg bg-white px-3 py-2 text-sm font-semibold text-blue-800">
                                <Bot size={17}/> Auditor de expedientes {audit.error && <AlertTriangle size={15}/>}
                            </button>}
                        <button type="button" disabled={waitingForAudit || !visibleRows.length} onClick={downloadExcel} className="inline-flex items-center gap-2 rounded-lg border border-white/60 px-3 py-2 text-sm font-semibold text-white hover:bg-white/10">
                            <Download className="h-4 w-4" /> Descargar Excel
                        </button>
                        {canOperate && <>
                            <button type="button" onClick={() => setShowReportModal(true)} className="inline-flex items-center gap-2 rounded-lg border border-white/60 px-3 py-2 text-sm font-semibold text-white hover:bg-white/10">
                                <Mail className="h-4 w-4" /> Enviar informe
                            </button>
                            <button type="button" onClick={() => setShowRegisterModal(true)} className="inline-flex items-center gap-2 rounded-lg bg-white px-3 py-2 text-sm font-semibold text-blue-700 shadow-sm hover:bg-blue-50">
                                <Plus className="h-4 w-4" /> Registrar Pendiente
                            </button>
                        </>}
                        </>}
                    </div>
                </div>

                {activeTab === 'commercial' ? (
                    <CommercialPendingPanel initialData={commercial} canOperate={canOperateCommercial} />
                ) : activeData.load_error ? (
                    <div role="alert" className="flex min-h-0 flex-1 items-center justify-center rounded-lg border border-amber-200 bg-amber-50 p-8 text-center shadow">
                        <div className="max-w-xl text-amber-900">
                            <AlertTriangle className="mx-auto mb-3 h-10 w-10" />
                            <h2 className="text-lg font-bold">No fue posible cargar {activeData.title}</h2>
                            <p className="mt-2 text-sm">{activeData.load_error}</p>
                        </div>
                    </div>
                ) : (
                    <div className="min-h-0 min-w-0 flex-1 overflow-hidden rounded-lg bg-white shadow">
                        {waitingForAudit ? (
                            <div role="status" className="p-6 text-center text-sm text-slate-700">
                                {audit.error ? <>No se pudo consultar la auditoría. <button onClick={audit.refresh} className="font-semibold text-blue-700 underline">Reintentar</button></> : 'Consultando expedientes…'}
                            </div>
                        ) : <DataTable multiFilterState={filters} key={activeTab} data={reviewing ? unclassified : activeData.rows} columns={columns} filterMode="multi-select" contextualFilterOptions onRowClick={setSelectedRow} onProcessedDataChange={handleProcessedDataChange} className="h-full max-w-full overflow-auto border-0 shadow-none" />}
                    </div>
                )}
                {activeTab !== 'commercial' && !activeData.load_error && <p className="flex-none text-sm text-blue-100">
                    Haz clic en un registro para consultar el historial completo de actualizaciones.
                </p>}
            </div>

            {notice && (
                <div role="status" className="fixed right-4 top-4 z-[70] flex items-center gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm font-semibold text-emerald-800 shadow-lg">
                    <CheckCircle2 className="h-5 w-5" />
                    {notice}
                </div>
            )}
            {showAudit && <AuditReport {...audit} canRun={activeData.access.central_admin && activeData.access.can_operate}
                close={()=>setShowAudit(false)} open={entry=>{
                    const target=activeData.rows.find(r=>r.source_row===entry.row && (r.folder_id || null)===entry.folder);
                    if (target) {setShowAudit(false);setSelectedRow(target);}
                    else setNotice('El registro cambió. Actualiza Pendientes.');
                }}/>}
            {selectedRow && <PendingHistoryModal audit={forRow(audit.data,selectedRow)} key={`${tabularSource}:${selectedRow.id}`} row={selectedRow} source={tabularSource} access={activeData.access} onUpdated={handleUpdated} onDeleted={handleDeleted} onClose={() => setSelectedRow(null)} />}
            {showRegisterModal && (
                <RegisterPendingModal
                    source={tabularSource}
                    onClose={() => setShowRegisterModal(false)}
                    onCreated={handleCreated}
                    access={activeData.access}
                />
            )}
            {showReportModal && <PendingReportModal onClose={() => setShowReportModal(false)} />}
        </>
    );
}

function formatSummaryValue(header: string, value = ''): string {
    const normalizedHeader = header
        .normalize('NFKD')
        .replace(/[\u0300-\u036f]/g, '')
        .trim()
        .toLocaleLowerCase('es-MX');
    if (normalizedHeader === 'monto') {
        if (!value.trim()) return '';
        const amount = Number(value.replace(/[$,\s]/g, ''));
        if (!Number.isFinite(amount)) return value;
        return new Intl.NumberFormat('es-MX', {
            style: 'currency',
            currency: 'MXN',
            minimumFractionDigits: 2,
        }).format(amount);
    }
    if (normalizedHeader !== 'fecha inicio') return value;

    const isoDate = value.trim().match(/^(\d{4})-(\d{1,2})-(\d{1,2})/);
    if (!isoDate) return value;
    return `${isoDate[1]}-${isoDate[2].padStart(2, '0')}-${isoDate[3].padStart(2, '0')}`;
}
