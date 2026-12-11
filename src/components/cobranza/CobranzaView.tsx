'use client';

import { useEffect, useState } from 'react';
import { DataTable, type Column } from '@/components/ui/DataTable';
import { CobranzaMetlifeBase, CobranzaSura, CobranzaAarco } from '@/lib/types/cobranza';
import { CollectionFollowUpContext, CollectionFollowUpSummary } from '@/lib/types/cobranza';
import { getCollectionFollowUpSummaries } from '@/modules/cobranza/service';
import { CollectionHistoryModal, formatCollectionDate } from './CollectionHistoryModal';
import { exportToExcel } from '@/lib/utils/export';

interface CobranzaViewProps {
    vidaData?: CobranzaMetlifeBase[];
    gmmData?: CobranzaMetlifeBase[];
    suraData?: CobranzaSura[];
    aarcoData?: CobranzaAarco[];
    insurer?: string;
}

export function CobranzaView({ vidaData = [], gmmData = [], suraData = [], aarcoData = [], insurer = 'Metlife' }: CobranzaViewProps) {
    const [activeTab, setActiveTab] = useState<'VIDA' | 'GMM'>('VIDA');

    const branch = insurer === 'Metlife' ? activeTab : 'GENERAL';
    const context: CollectionFollowUpContext = { insurer, branch };
    const contextKey = `${insurer}:${branch}`;
    const [summaryState, setSummaryState] = useState<{ key: string; data: Record<string, CollectionFollowUpSummary>; error?: string }>({ key: '', data: {} });
    const [selected, setSelected] = useState<{ policy: string; client: string; key: string } | null>(null);
    const [attempt, setAttempt] = useState(0);
    const summaries = summaryState.key === contextKey ? summaryState.data : {};
    const summaryError = summaryState.key === contextKey ? summaryState.error : undefined;
    const summariesLoading = summaryState.key !== contextKey;

    useEffect(() => {
        let active = true;
        getCollectionFollowUpSummaries({ insurer, branch }).then(response => {
            if (active) setSummaryState({ key: `${insurer}:${branch}`, data: response.summaries });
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

    const handleExport = () => {
        let data: (CobranzaMetlifeBase | CobranzaSura | CobranzaAarco)[] = [];
        let prefix = '';

        if (insurer === 'Metlife') {
            data = activeTab === 'VIDA' ? vidaData : gmmData.map(row =>
                Object.fromEntries(Object.entries(row).filter(([key]) => key !== 'Pagado Hasta'))
            ) as CobranzaMetlifeBase[];
            prefix = `Cobranza_Metlife_${activeTab}`;
        } else if (insurer === 'SURA') {
            data = suraData;
            prefix = `Cobranza_SURA`;
        } else if (insurer === 'AARCO_AXA') {
            data = aarcoData;
            prefix = `Cobranza_AARCO_AXA`;
        }

        const fileName = `${prefix}_${new Date().toISOString().split('T')[0]}.xlsx`;
        exportToExcel(data, fileName);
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
        ...(['Clave Agente', 'Agente', 'Promotoría', 'RFC'] as const)
            .map(key => ({ header: key, accessorKey: key })),
    ];
    const vidaColumns = [...baseColumns.slice(0, 2), historyColumn<CobranzaMetlifeBase>(row => row['# de Póliza'], row => row.Contratante || ''), ...baseColumns.slice(2)];
    const gmmColumns: Column<CobranzaMetlifeBase>[] = vidaColumns
        .filter(column => column.accessorKey !== 'Prima Modal')
        .flatMap(column => column.accessorKey === 'Pagado Hasta' ? [
            { header: 'Pagado Hasta (base)', accessorKey: 'Pagado Hasta (base)' },
            { header: 'Pagado Hasta (portal)', accessorKey: 'Pagado Hasta (portal)' },
            { header: 'Última consulta al portal (UTC)', accessorKey: 'Última consulta al portal' },
        ] : [column]);

    // 'Póliza', 'Contratante', 'Ramo', 'Prima Total', 'Prima Neta', '% Comisión pagado', 'Monto Comisión Neta', 'Total Comisión pagado' & 'Fecha aplicación de la póliza'
    const suraColumns = [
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
            {selected?.key === contextKey && <CollectionHistoryModal key={`${contextKey}:${selected.policy}`} context={context} policy={selected.policy} client={selected.client} onClose={() => setSelected(null)} onSaved={(entry, count) => {
                setSummaryState(current => ({ key: contextKey, data: { ...(current.key === contextKey ? current.data : {}), [entry.policy_number]: { latest: entry, count } }, error: current.error }));
            }} />}
            <div className="flex-1 min-h-0 overflow-hidden">
                {insurer === 'Metlife' ? (
                    activeTab === 'VIDA' ? (
                        <DataTable data={vidaData} columns={vidaColumns} className="h-full overflow-auto" />
                    ) : (
                        <DataTable data={gmmData} columns={gmmColumns} className="h-full overflow-auto" />
                    )
                ) : insurer === 'SURA' ? (
                    <DataTable data={suraData} columns={suraColumns} className="h-full overflow-auto" />
                ) : (
                    <DataTable data={aarcoData} columns={aarcoColumns} className="h-full overflow-auto" />
                )}
            </div>
        </div>
    );
}
