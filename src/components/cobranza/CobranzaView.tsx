'use client';

import { COLLECTION_STATUSES } from '@/lib/collection-statuses';
import { CollectionDates, CollectionFilter, lifeCollectionIndicators, collectionRowClass, paidUntil, matchesCollectionFilter, mexicoToday, anniversaryDays } from '@/lib/collection-filters';
import { useEffect, useState } from 'react';
import { DataTable, type Column } from '@/components/ui/DataTable';
import { CobranzaMetlifeBase, CobranzaSura, CobranzaAarco } from '@/lib/types/cobranza';
import { CollectionFollowUpContext, CollectionFollowUpSummary, CollectionObservations } from '@/lib/types/cobranza';
import { getCollectionFollowUpSummaries } from '@/modules/cobranza/service';
import { CollectionHistoryModal, formatCollectionDate } from './CollectionHistoryModal';
import { exportToExcel } from '@/lib/utils/export';

interface CobranzaViewProps {
    vidaData?: CobranzaMetlifeBase[];
    gmmData?: CobranzaMetlifeBase[];
    suraData?: CobranzaSura[];
    aarcoData?: CobranzaAarco[];
    insurer?: string;
    initialStart?: string;
    initialEnd?: string;
    initialPolicy?: string;
    initialBranch?: 'GMM'|'VIDA';
}

export function CobranzaView({ vidaData = [], gmmData = [], suraData = [], aarcoData = [], insurer = 'Metlife', initialStart = '', initialEnd = '', initialPolicy, initialBranch='VIDA' }: CobranzaViewProps) {
    const [activeTab, setActiveTab] = useState<'VIDA' | 'GMM'>(initialBranch);

    const [filter, setFilter] = useState<CollectionFilter>(initialStart || initialEnd ? 'range' : 'all');
    const [start, setStart] = useState(initialStart);
    const [end, setEnd] = useState(initialEnd);
    const [range, setRange] = useState({ start: initialStart, end: initialEnd });
    const [month, setMonth] = useState('');
    const [today, setToday] = useState(() => mexicoToday());
    useEffect(() => { const timer = setInterval(() => setToday(mexicoToday()), 60000); return () => clearInterval(timer); }, []);
    const branch = insurer === 'Metlife' ? activeTab : 'GENERAL';
    const context: CollectionFollowUpContext = { insurer, branch };
    const contextKey = `${insurer}:${branch}`;
    const [summaryState, setSummaryState] = useState<{ key: string; data: Record<string, CollectionFollowUpSummary>; error?: string; observations?: Record<string, CollectionObservations> }>({ key: '', data: {} });
    const [selected, setSelected] = useState<{ policy: string; client: string; key: string } | null>(() => {
        if (!initialPolicy || insurer !== 'Metlife') return null;
        const match = (initialBranch === 'GMM' ? gmmData : vidaData).find(r=>r['# de Póliza'].trim()===initialPolicy);
        return match ? {policy: initialPolicy, client: match.Contratante || '', key:contextKey} : null;
    });
    const [attempt, setAttempt] = useState(0);
    const summaries = summaryState.key === contextKey ? summaryState.data : {};
    const policyObservations = summaryState.key === contextKey ? summaryState.observations || {} : {};
    const summaryError = summaryState.key === contextKey ? summaryState.error : undefined;
    const summariesLoading = summaryState.key !== contextKey;

    useEffect(() => {
        let active = true;
        getCollectionFollowUpSummaries({ insurer, branch }).then(response => {
            if (active) setSummaryState({ key: `${insurer}:${branch}`, data: response.summaries, observations: response.observations });
        }).catch(error => {
            if (active) setSummaryState({ key: `${insurer}:${branch}`, data: {}, error: error instanceof Error ? error.message : 'No fue posible cargar la bitácora.' });
        });
        return () => { active = false; };
    }, [insurer, branch, attempt]);

    function historyColumn<T>(policyNumber: (row: T) => string, clientName: (row: T) => string): Column<T> {
        const summaryText = (row: T) => {
            const summary = summaries[policyNumber(row).trim()];
            return summary ? `${summary.latest.channel} · ${summary.latest.outcome} · ${summary.latest.username} · ${summary.latest.comment}` : 'Sin seguimiento';
        };
        return {
            header: 'Bitácora', accessorKey: summaryText, filterValue: summaryText,
            cell: row => {
                const policy = policyNumber(row).trim();
                const summary = summaries[policy];
                return <button type="button" disabled={!policy} onClick={() => setSelected({ policy, client: clientName(row), key: contextKey })} className="block w-64 whitespace-normal rounded-lg border border-blue-100 bg-blue-50 p-2 text-left text-xs text-blue-900 hover:bg-blue-100 disabled:opacity-50" aria-label={`Ver bitácora de póliza ${policy}`}>
                    {summariesLoading ? 'Cargando bitácora…' : summaryError ? 'Consultar bitácora' : summary ? <>
                        <span className="block font-semibold">{summary.latest.channel} · {summary.latest.outcome}</span>
                        <span className="mt-1 block">{formatCollectionDate(summary.latest.occurred_at)} · {summary.latest.username}</span>
                        <span className="mt-1 line-clamp-2 break-words">{summary.latest.comment}</span>
                        <span className="mt-1 block font-semibold">Ver historial ({summary.count})</span>
                    </> : <span className="font-semibold">Sin seguimiento · Ver / agregar</span>}
                </button>;
            },
        };
    }

    function followUpColumns<T extends CollectionDates>(number: (row: T) => string, name: (row: T) => string): Column<T>[] {
        return [{ header: 'Observaciones', accessorKey: row => policyObservations[number(row).trim()]?.text || '',
            cell: row => <button type="button" className="block w-64 whitespace-normal text-left text-sm text-slate-700 hover:text-blue-800" onClick={() => setSelected({ policy: number(row).trim(), client: name(row), key: contextKey })}><span className="line-clamp-3" title={policyObservations[number(row).trim()]?.text}>{policyObservations[number(row).trim()]?.text || 'Sin observaciones'}</span></button> },
            { header: 'Seguimiento', accessorKey: row => summaries[number(row).trim()]?.follow_up?.outcome || 'Sin seguimiento',
            cell: row => <button type="button" className="max-w-64 whitespace-normal text-left text-blue-800 underline" onClick={() => setSelected({ policy: number(row).trim(), client: name(row), key: contextKey })}>{summaries[number(row).trim()]?.follow_up?.outcome || 'Sin seguimiento'}</button> },
            { header: 'Días al aniversario', accessorKey: row => anniversaryDays(row, today) ?? 'Sin fecha' }];
    }
    function filtered<T extends CollectionDates>(rows: T[], number: (row: T) => string, rangeDate: (row: T) => string | null | undefined): T[] {
        if (filter === 'supervision' && (summariesLoading || summaryError)) return [];
        return rows.filter(row => matchesCollectionFilter(row, filter, today, { month, ...range, rangeDate: rangeDate(row), followUp: summaries[number(row).trim()]?.follow_up?.outcome }));
    }
    const visibleVida = filtered(vidaData, row => row['# de Póliza'], row => row['Pagado Hasta']);
    const visibleGmm = filtered(gmmData, row => row['# de Póliza'], row => row['Pagado Hasta']);
    const visibleSura = filtered(suraData, row => row['Póliza'], row => row['Fecha aplicación de la póliza']);
    const visibleAarco = filtered(aarcoData, row => row.NUM_POL, row => row.F_COBRO);
    const activeRows = insurer === 'Metlife' ? (activeTab === 'VIDA' ? vidaData : gmmData) : insurer === 'SURA' ? suraData : aarcoData;
    const filterButton = (active: boolean) => `rounded-lg border px-3 py-2 text-sm font-semibold ${active ? 'border-blue-600 bg-blue-600 text-white' : 'border-slate-300 bg-white text-slate-700 hover:bg-blue-50'}`;

    const handleExport = () => {
        let data: (CobranzaMetlifeBase | CobranzaSura | CobranzaAarco)[] = [];
        let prefix = '';

        if (insurer === 'Metlife') {
            data = activeTab === 'VIDA' ? visibleVida.map(row => ({ ...row, 'Afecta eficiencia': lifeCollectionIndicators(row, today).efficiency, 'Afecta persistencia': lifeCollectionIndicators(row, today).persistency, 'Hasta cuándo afecta persistencia': lifeCollectionIndicators(row, today).persistencyUntil })) : visibleGmm.map(row =>
                Object.fromEntries(Object.entries(row).filter(([key]) => key !== 'Pagado Hasta'))
            ) as CobranzaMetlifeBase[];
            prefix = `Cobranza_Metlife_${activeTab}`;
        } else if (insurer === 'SURA') {
            data = visibleSura;
            prefix = `Cobranza_SURA`;
        } else if (insurer === 'AARCO_AXA') {
            data = visibleAarco;
            prefix = `Cobranza_AARCO_AXA`;
        }

        const fileName = `${prefix}_${new Date().toISOString().split('T')[0]}.xlsx`;
        exportToExcel(data.map(row => {
            const number = '# de Póliza' in row ? row['# de Póliza'] : 'Póliza' in row ? row['Póliza'] : row.NUM_POL;
            return { ...row, Observaciones: policyObservations[number.trim()]?.text || '' };
        }), fileName);
    };

    const baseColumns: Column<CobranzaMetlifeBase>[] = [
        ...(['# de Póliza', 'Contratante', 'Producto', 'Pagado Hasta', 'Estado',
            'Inicio Vigencia', 'Fin Vigencia', 'Forma de Pago', 'Conducto de Cobro', 'Moneda'] as const)
            .map(key => ({ header: key, accessorKey: key })),
        ...(['Prima Anual', 'Prima Modal'] as const).map(key => ({
            header: key,
            accessorKey: key,
            cell: (row: CobranzaMetlifeBase) => row[key] == null ? '—' :
                new Intl.NumberFormat('es-MX', { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(row[key]),
        })),
        ...(['Clave Agente', 'Agente', 'Promotoría', 'Promotoría KC', 'RFC'] as const)
            .map(key => ({ header: key, accessorKey: key })),
    ];
    const commonMetlifeColumns = [...baseColumns.slice(0, 2), historyColumn<CobranzaMetlifeBase>(row => row['# de Póliza'], row => row.Contratante || ''), ...followUpColumns<CobranzaMetlifeBase>(row => row['# de Póliza'], row => row.Contratante || ''), ...baseColumns.slice(2)];
    const vidaColumns: Column<CobranzaMetlifeBase>[] = [
        ...commonMetlifeColumns.slice(0, 2),
        { header: 'Afecta eficiencia', accessorKey: row => lifeCollectionIndicators(row, today).efficiency },
        { header: 'Afecta persistencia', accessorKey: row => lifeCollectionIndicators(row, today).persistency },
        { header: 'Hasta cuándo afecta persistencia', accessorKey: row => lifeCollectionIndicators(row, today).persistencyUntil },
        ...commonMetlifeColumns.slice(2),
    ];
    const gmmColumns: Column<CobranzaMetlifeBase>[] = commonMetlifeColumns
        .filter(column => column.accessorKey !== 'Prima Modal')
        .flatMap(column => column.accessorKey === 'Pagado Hasta' ? [
            { header: 'Pagado Hasta (base)', accessorKey: 'Pagado Hasta (base)' },
            { header: 'Pagado Hasta (portal)', accessorKey: 'Pagado Hasta (portal)' },
            { header: 'Última consulta al portal (UTC)', accessorKey: 'Última consulta al portal' },
        ] : [column]);

    // 'Póliza', 'Contratante', 'Ramo', 'Prima Total', 'Prima Neta', '% Comisión pagado', 'Monto Comisión Neta', 'Total Comisión pagado' & 'Fecha aplicación de la póliza'
    const suraColumns = [
        ...followUpColumns<CobranzaSura>(row => row['Póliza'], row => row.Contratante),
        historyColumn<CobranzaSura>(row => row['Póliza'], row => row.Contratante),
        { header: 'Póliza', accessorKey: 'Póliza' as keyof CobranzaSura },
        { header: 'Contratante', accessorKey: 'Contratante' as keyof CobranzaSura },
        { header: 'Ramo', accessorKey: 'Ramo' as keyof CobranzaSura },
        {
            header: 'Prima Total',
            accessorKey: (row: CobranzaSura) => {
                if (row['Prima Total'] === undefined || row['Prima Total'] === null) return 'N/A';
                return new Intl.NumberFormat('es-MX', { style: 'currency', currency: 'MXN' }).format(row['Prima Total']);
            }
        },
        {
            header: 'Prima Neta',
            accessorKey: (row: CobranzaSura) => {
                if (row['Prima Neta'] === undefined || row['Prima Neta'] === null) return 'N/A';
                return new Intl.NumberFormat('es-MX', { style: 'currency', currency: 'MXN' }).format(row['Prima Neta']);
            }
        },
        {
            header: '% Comisión',
            accessorKey: (row: CobranzaSura) => {
                if (row['% Comisión pagado'] === undefined || row['% Comisión pagado'] === null) return '-';
                return `${(row['% Comisión pagado'] * 100).toFixed(2)}%`;
            }
        },
        {
            header: 'Monto Comisión',
            accessorKey: (row: CobranzaSura) => {
                if (row['Monto Comisión Neta'] === undefined || row['Monto Comisión Neta'] === null) return 'N/A';
                return new Intl.NumberFormat('es-MX', { style: 'currency', currency: 'MXN' }).format(row['Monto Comisión Neta']);
            }
        },
        {
            header: 'Total Comisión',
            accessorKey: (row: CobranzaSura) => {
                if (row['Total Comisión pagado'] === undefined || row['Total Comisión pagado'] === null) return 'N/A';
                return new Intl.NumberFormat('es-MX', { style: 'currency', currency: 'MXN' }).format(row['Total Comisión pagado']);
            }
        },
        { header: 'Fecha Aplicación', accessorKey: 'Fecha aplicación de la póliza' as keyof CobranzaSura },
    ];

    const aarcoColumns = [
        ...followUpColumns<CobranzaAarco>(row => row.NUM_POL, row => row.CLIENTE),
        historyColumn<CobranzaAarco>(row => row.NUM_POL, row => row.CLIENTE),
        { header: 'CIA', accessorKey: 'CIA' as keyof CobranzaAarco },
        { header: 'Póliza', accessorKey: 'NUM_POL' as keyof CobranzaAarco },
        { header: 'Cliente', accessorKey: 'CLIENTE' as keyof CobranzaAarco },
        { header: 'Prospectador', accessorKey: 'PROSPECTADOR' as keyof CobranzaAarco },
        { header: 'Fecha Cobro', accessorKey: 'F_COBRO' as keyof CobranzaAarco },
        {
            header: 'Prima Neta',
            accessorKey: (row: CobranzaAarco) => {
                if (row['PRIMA_NETA_MN'] === undefined || row['PRIMA_NETA_MN'] === null) return 'N/A';
                return new Intl.NumberFormat('es-MX', { style: 'currency', currency: 'MXN' }).format(row['PRIMA_NETA_MN']);
            }
        },
        {
            header: 'Comisión Apli.',
            accessorKey: (row: CobranzaAarco) => {
                if (row['COM_APL_MN'] === undefined || row['COM_APL_MN'] === null) return 'N/A';
                return new Intl.NumberFormat('es-MX', { style: 'currency', currency: 'MXN' }).format(row['COM_APL_MN']);
            }
        },
        {
            header: '% Com. Prosp.',
            accessorKey: (row: CobranzaAarco) => {
                if (row['% COMISION PROSPECTADOR'] === undefined || row['% COMISION PROSPECTADOR'] === null) return '-';
                return row['% COMISION PROSPECTADOR']; // Assuming it's already a percentage number or we can format if needed. User just said money format for others.
            }
        },
        {
            header: '$ Com. Prosp.',
            accessorKey: (row: CobranzaAarco) => {
                if (row['$ COMISION PROSPECTADOR'] === undefined || row['$ COMISION PROSPECTADOR'] === null) return 'N/A';
                return new Intl.NumberFormat('es-MX', { style: 'currency', currency: 'MXN' }).format(row['$ COMISION PROSPECTADOR']);
            }
        },
    ];

    return (
        <div className="flex flex-col h-full space-y-4">
            <details className="group flex-none rounded-xl bg-white p-3 text-slate-900">
                <summary className="cursor-pointer text-sm font-semibold">Filtros de cobranza <span className="ml-2 font-normal text-slate-500">{filter === 'all' ? 'Todas las pólizas' : filter === 'pending' ? 'Pago pendiente' : filter === 'supervision' ? 'Supervisión Flor' : filter === 'month' ? `Mes de emisión: ${month}` : `Fechas: ${range.start || 'sin límite'} a ${range.end || 'sin límite'}`}</span></summary>
                <div className="mt-3 space-y-3">
                <div className="flex flex-wrap items-end gap-3">
                    <label className="text-sm">{insurer === 'Metlife' ? 'Pagado Hasta desde' : 'Fecha desde'}<input aria-label="Fecha desde" type="date" value={start} onChange={event => setStart(event.target.value)} className="mt-1 block rounded border p-2" /></label>
                    <label className="text-sm">{insurer === 'Metlife' ? 'Pagado Hasta hasta' : 'Fecha hasta'}<input aria-label="Fecha hasta" type="date" value={end} onChange={event => setEnd(event.target.value)} className="mt-1 block rounded border p-2" /></label>
                    <button disabled={Boolean(start && end && start > end)} onClick={() => { setRange({ start, end }); setFilter(start || end ? 'range' : 'all'); }} className={filterButton(filter === 'range')}>Filtrar fechas</button>
                    <label className="text-sm">Mes de emisión<select aria-label="Mes de emisión" value={filter === 'month' ? month : ''} onChange={event => { setMonth(event.target.value); setFilter(event.target.value ? 'month' : 'all'); }} className="mt-1 block rounded border p-2"><option value="">Todos los meses</option>{Array.from({ length: 12 }, (_, i) => <option key={i} value={String(i + 1).padStart(2, '0')}>{new Intl.DateTimeFormat('es-MX', { month: 'long', timeZone: 'UTC' }).format(new Date(Date.UTC(2026, i, 1)))}</option>)}</select></label>
                    {insurer === 'Metlife' && <button aria-pressed={filter === 'pending'} onClick={() => setFilter(filter === 'pending' ? 'all' : 'pending')} className={filterButton(filter === 'pending')}>Pago pendiente</button>}
                    {insurer === 'Metlife' && <button aria-pressed={filter === 'supervision'} disabled={summariesLoading || Boolean(summaryError)} onClick={() => setFilter(filter === 'supervision' ? 'all' : 'supervision')} className={filterButton(filter === 'supervision')}>Supervisión Flor</button>}
                    <button onClick={() => { setFilter('all'); setStart(''); setEnd(''); setMonth(''); setRange({ start: '', end: '' }); }} className={filterButton(filter === 'all')}>Ver todas</button>
                </div>
                {start && end && start > end && <p role="alert" className="text-sm text-red-700">La fecha inicial no puede ser posterior a la final.</p>}
                {filter === 'pending' && activeRows.length > 0 && !activeRows.some(row => paidUntil(row)) && <p role="status" className="text-sm text-amber-800">La base de esta aseguradora no contiene fechas de Pagado Hasta disponibles para este filtro.</p>}
                <p className="text-xs text-slate-600">Los filtros se aplican por separado. Emisión: Inicio de Vigencia. Aniversario: día y mes de emisión en el año actual.</p>
                <div className="flex flex-wrap gap-3 text-xs"><span className="rounded bg-green-100 px-2 py-1 text-green-900">Verde: 30 días o más</span><span className="rounded bg-amber-100 px-2 py-1 text-amber-900">Amarillo: de 0 a 29 días</span><span className="rounded bg-red-100 px-2 py-1 text-red-900">Rojo: aniversario vencido</span><span className="px-2 py-1">Sin fecha: sin color</span></div>
                </div>
            </details>
            <div className="flex flex-wrap items-center justify-between gap-3 border-b pb-2 flex-none">
                <div className="flex min-w-0 space-x-2 sm:space-x-4">
                    {insurer === 'Metlife' && (
                        <>
                            <button
                                className={`px-4 py-2 font-medium ${activeTab === 'VIDA' ? 'border-b-2 border-white text-white' : 'text-white/70 hover:text-white'}`}
                                onClick={() => setActiveTab('VIDA')}
                            >
                                Vida
                            </button>
                            <button
                                className={`px-4 py-2 font-medium ${activeTab === 'GMM' ? 'border-b-2 border-white text-white' : 'text-white/70 hover:text-white'}`}
                                onClick={() => setActiveTab('GMM')}
                            >
                                GMM
                            </button>
                        </>
                    )}
                    {insurer === 'SURA' && (
                        <span className="px-4 py-2 font-medium border-b-2 border-white text-white">
                            SURA Cobranza
                        </span>
                    )}
                    {insurer === 'AARCO_AXA' && (
                        <span className="px-4 py-2 font-medium border-b-2 border-white text-white">
                            AARCO & AXA Cobranza
                        </span>
                    )}
                </div>
                <button
                    onClick={handleExport}
                    className="rounded-md bg-green-600 px-4 py-2 text-sm font-medium text-white hover:bg-green-700"
                >
                    Exportar Excel
                </button>
            </div>

            {summaryError && <div role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-700">No se pudo cargar el resumen de la bitácora. {summaryError} <button type="button" className="underline" onClick={() => setAttempt(value => value + 1)}>Reintentar</button></div>}
            {selected?.key === contextKey && <CollectionHistoryModal key={`${contextKey}:${selected.policy}`} context={context} policy={selected.policy} client={selected.client} onClose={() => setSelected(null)} onObservationsSaved={value => setSummaryState(current => ({ ...current, observations: { ...current.observations, [selected.policy]: value } }))} onSaved={(entry, count) => {
                setSummaryState(current => ({ key: contextKey, data: { ...(current.key === contextKey ? current.data : {}), [entry.policy_number]: { latest: entry, count, follow_up: COLLECTION_STATUSES.some(status => status === entry.outcome) ? entry : current.data[entry.policy_number]?.follow_up } }, observations: current.observations, error: current.error }));
            }} />}
            <div className="flex-1 min-h-0 overflow-hidden">
                {insurer === 'Metlife' ? (
                    activeTab === 'VIDA' ? (
                        <DataTable key={`${contextKey}:${filter}:${month}`} pageSize={100} data={visibleVida} rowClassName={row => collectionRowClass(row, today)} columns={vidaColumns} className="h-full overflow-auto" />
                    ) : (
                        <DataTable key={`${contextKey}:${filter}:${month}`} pageSize={100} data={visibleGmm} rowClassName={row => collectionRowClass(row, today)} columns={gmmColumns} className="h-full overflow-auto" />
                    )
                ) : insurer === 'SURA' ? (
                    <DataTable key={`${contextKey}:${filter}:${month}`} pageSize={100} data={visibleSura} rowClassName={row => collectionRowClass(row, today)} columns={suraColumns} className="h-full overflow-auto" />
                ) : (
                    <DataTable key={`${contextKey}:${filter}:${month}`} pageSize={100} data={visibleAarco} rowClassName={row => collectionRowClass(row, today)} columns={aarcoColumns} className="h-full overflow-auto" />
                )}
            </div>
        </div>
    );
}
