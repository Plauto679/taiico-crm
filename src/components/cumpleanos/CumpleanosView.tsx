'use client';

import { useMemo, useState, useSyncExternalStore } from 'react';
import { CakeSlice, ChevronDown, Download, Search, ShieldAlert } from 'lucide-react';

import { BirthdayDirectory } from '@/lib/types/cumpleanos';

type ColumnFilters = {
    client: string;
    rfc: string;
    policies: string;
    birthDate: string;
    nextBirthday: string;
    agent: string;
    promotoria: string;
};

const EMPTY_FILTERS: ColumnFilters = {
    client: '',
    rfc: '',
    policies: '',
    birthDate: '',
    nextBirthday: '',
    agent: '',
    promotoria: '',
};

const dateFormatter = new Intl.DateTimeFormat('es-MX', {
    day: '2-digit',
    month: 'long',
    year: 'numeric',
    timeZone: 'UTC',
});

function displayDate(value: string) {
    return dateFormatter.format(new Date(`${value}T00:00:00Z`));
}

function normalize(value: string | number) {
    return String(value).trim().toLocaleLowerCase('es-MX').normalize('NFD').replace(/[\u0301\u0308]/g, '').normalize('NFC');
}

function includesFilter(value: string | number, filter: string) {
    const normalizedFilter = normalize(filter);
    return !normalizedFilter || normalize(value).includes(normalizedFilter);
}

const mobileQuery = '(width < 48rem)';

function subscribeToWidth(callback: () => void) {
    const media = window.matchMedia(mobileQuery);
    media.addEventListener('change', callback);
    return () => media.removeEventListener('change', callback);
}

export function CumpleanosView({ directory }: { directory: BirthdayDirectory }) {
    const [query, setQuery] = useState('');
    const [filters, setFilters] = useState<ColumnFilters>(EMPTY_FILTERS);
    const normalizedQuery = normalize(query);
    const mobile = useSyncExternalStore(subscribeToWidth, () => window.matchMedia(mobileQuery).matches, () => true);
    const [summaryOpen, setSummaryOpen] = useState(false);
    const [limit, setLimit] = useState(50);
    const clients = useMemo(() => {
        return directory.clients.filter((client) => {
            const policyText = client.policies
                .map((policy) => `${policy.branch} ${policy.policy_number}`)
                .join(' ');
            const nextBirthdayText = client.days_until_birthday === 0
                ? 'hoy 0'
                : `en ${client.days_until_birthday} días ${client.days_until_birthday}`;
            const matchesGlobalQuery = !normalizedQuery || [
                client.client_name,
                (client.rfcs || [client.rfc]).join(' '),
                client.agent_label,
                (client.promotorias || [client.promotoria]).join(' '),
                policyText,
            ].some((value) => normalize(value).includes(normalizedQuery));

            return matchesGlobalQuery
                && includesFilter(client.client_name, filters.client)
                && includesFilter((client.rfcs || [client.rfc]).join(' '), filters.rfc)
                && includesFilter(policyText, filters.policies)
                && (
                    includesFilter(client.birth_date, filters.birthDate)
                    || includesFilter(displayDate(client.birth_date), filters.birthDate)
                )
                && includesFilter(nextBirthdayText, filters.nextBirthday)
                && includesFilter(client.agent_label || 'Agente no identificado', filters.agent)
                && includesFilter((client.promotorias || [client.promotoria]).join(' ') || 'Sin asignar', filters.promotoria);
        });
    }, [directory.clients, filters, normalizedQuery]);

    const updateFilter = (field: keyof ColumnFilters, value: string) => {
        setLimit(50);
        setFilters((current) => ({ ...current, [field]: value }));
    };

    const exportToExcel = async () => {
        const XLSX = await import('xlsx');
        const rows = clients.map((client) => ({
            Cliente: client.client_name,
            RFC: (client.rfcs || [client.rfc]).join(', '),
            'Pólizas activas': client.active_policy_count,
            'Detalle de pólizas activas': client.active_policies
                .map((policy) => `${policy.branch} · ${policy.policy_number}`)
                .join(', '),
            'Fecha de cumpleaños': displayDate(client.birth_date),
            'Próximo cumpleaños': client.days_until_birthday === 0
                ? 'Hoy'
                : `En ${client.days_until_birthday} días`,
            'RFC Agente': client.agent_rfc,
            Agente: client.agent_name,
            Promotoría: (client.promotorias || [client.promotoria]).join(', ') || 'Sin asignar',
        }));
        const worksheet = XLSX.utils.json_to_sheet(rows);
        worksheet['!cols'] = [
            { wch: 34 },
            { wch: 16 },
            { wch: 18 },
            { wch: 46 },
            { wch: 24 },
            { wch: 22 },
            { wch: 16 },
            { wch: 38 },
            { wch: 22 },
        ];
        const workbook = XLSX.utils.book_new();
        XLSX.utils.book_append_sheet(workbook, worksheet, 'Cumpleaños de clientes');
        XLSX.writeFile(workbook, `cumpleanos-clientes-${directory.generated_on}.xlsx`);
    };

    const filterInput = (
        field: keyof ColumnFilters,
        label: string,
    ) => (
        <input
            value={filters[field]}
            onChange={(event) => updateFilter(field, event.target.value)}
            onClick={(event) => event.stopPropagation()}
            placeholder={`Filtrar ${label.toLocaleLowerCase('es-MX')}...`}
            aria-label={`Filtrar por ${label}`}
            className="mt-2 w-full min-w-28 rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-base md:text-xs font-normal normal-case tracking-normal text-slate-800 outline-none placeholder:text-slate-400 focus:border-indigo-500 focus:ring-2 focus:ring-indigo-100"
        />
    );

    return (
        <div className="flex h-full min-h-0 flex-col overflow-x-hidden overflow-y-auto md:overflow-hidden rounded-2xl bg-white shadow-xl">
            <button
                type="button"
                aria-expanded={summaryOpen}
                onClick={() => setSummaryOpen(!summaryOpen)}
                className="flex min-h-11 shrink-0 items-center gap-2 border-b border-slate-200 px-3 text-sm font-semibold text-slate-700 md:hidden"
            >
                Resumen y filtros {Object.values(filters).some(Boolean) && '(activos)'}
                {directory.summary.unmatched_agent_rows > 0 && <ShieldAlert aria-label="Aviso de agentes" className="h-4 w-4 text-amber-700" />}
                <ChevronDown className={`ml-auto h-4 w-4 ${summaryOpen ? 'rotate-180' : ''}`} />
            </button>
            <div className={`max-h-[35dvh] shrink-0 overflow-y-auto md:max-h-none border-b border-slate-200 md:flex-none ${summaryOpen ? 'block' : 'hidden md:block'}`}>
                <div className="grid grid-cols-3 gap-1 p-2 md:gap-3 md:p-5">
                    <div className="rounded-xl bg-indigo-50 p-2 md:px-4 md:py-3">
                        <p className="text-[10px] md:text-xs font-semibold uppercase tracking-wide text-indigo-600">Clientes</p>
                        <p className="mt-1 text-lg md:text-2xl font-bold text-slate-900">{directory.summary.total_clients}</p>
                    </div>
                    <div className="rounded-xl bg-pink-50 p-2 md:px-4 md:py-3">
                        <p className="text-[10px] md:text-xs font-semibold uppercase tracking-wide text-pink-600">Este mes</p>
                        <p className="mt-1 text-lg md:text-2xl font-bold text-slate-900">{directory.summary.birthdays_this_month}</p>
                    </div>
                    <div className="rounded-xl bg-amber-50 p-2 md:px-4 md:py-3">
                        <p className="text-[10px] md:text-xs font-semibold uppercase tracking-wide text-amber-700">Próximos 30 días</p>
                        <p className="mt-1 text-lg md:text-2xl font-bold text-slate-900">{directory.summary.birthdays_next_30_days}</p>
                    </div>
                </div>

                {directory.summary.unmatched_agent_rows > 0 && (
                    <div className="mx-2 mb-2 md:mx-5 md:mb-4 flex flex-none items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900">
                        <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" />
                        <span>
                            {directory.summary.unmatched_agent_rows} pólizas no encontraron una clave definitiva en la base de agentes.
                        </span>
                    </div>
                )}

                {mobile && summaryOpen && (
                    <div className="grid grid-cols-2 gap-2 p-3 text-xs text-slate-700">
                        {filterInput('client', 'Cliente')}
                        {filterInput('rfc', 'RFC')}
                        {filterInput('policies', 'Pólizas')}
                        {filterInput('birthDate', 'Fecha')}
                        {filterInput('nextBirthday', 'Próximo cumpleaños')}
                        {filterInput('agent', 'Agente')}
                        {filterInput('promotoria', 'Promotoría')}
                    </div>
                )}
            </div>
            <div className="flex flex-none flex-wrap items-center justify-between gap-2 border-b border-slate-200 p-3 md:flex-col md:items-start md:gap-3 md:p-5 lg:flex-nowrap lg:flex-row lg:items-center">
                <label className="relative block w-full max-w-2xl">
                    <Search className="absolute left-3 top-1/2 h-5 w-5 -translate-y-1/2 text-slate-400" />
                    <input
                        value={query}
                        onChange={(event) => { setQuery(event.target.value); setLimit(50); }}
                        aria-label="Buscar por cliente, RFC, póliza, agente o promotoría"
                        placeholder="Buscar por cliente, RFC, póliza, agente o promotoría..."
                        className="w-full rounded-xl border border-slate-300 py-2.5 pl-10 pr-4 text-base md:text-sm text-slate-900 outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-100"
                    />
                </label>
                <p className="whitespace-nowrap text-xs md:text-sm text-slate-500 lg:ml-auto">
                    {clients.length} de {directory.summary.total_clients} clientes
                </p>
                <button
                    type="button"
                    onClick={exportToExcel}
                    disabled={clients.length === 0}
                    className="inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-xl border border-indigo-200 bg-white px-3 py-2 text-xs md:px-4 md:py-2.5 md:text-sm font-semibold text-indigo-700 transition hover:bg-indigo-50 disabled:cursor-not-allowed disabled:opacity-50"
                >
                    <Download className="h-4 w-4" />
                    <span><span className="hidden md:inline">Exportar a </span>Excel</span>
                </button>
            </div>

            <div className="min-h-32 md:min-h-0 flex-1 overflow-auto px-3 pb-24 md:px-5 md:pb-5">
                {mobile ? (
                    <div className="divide-y divide-slate-200 text-sm text-slate-700">
                        {clients.slice(0, limit).map((client) => (
                            <details key={client.identity_key || client.rfc} className="group py-3 wrap-anywhere">
                                <summary className="flex cursor-pointer items-center gap-2">
                                    <span className="min-w-0 flex-1">
                                        <strong className="block text-slate-900">{client.client_name}</strong>
                                        <span className="mt-1 flex items-center gap-2 font-medium text-pink-700">
                                            <CakeSlice className="h-4 w-4 shrink-0" />
                                            {displayDate(client.birth_date)}
                                        </span>
                                    </span>
                                    <ChevronDown className="h-4 w-4 shrink-0 group-open:rotate-180" />
                                </summary>
                                <div className="mt-2 space-y-1 rounded-lg bg-slate-50 p-3">
                                    <p>Próximo cumpleaños · {client.days_until_birthday === 0 ? 'Hoy' : `En ${client.days_until_birthday} días`}</p>
                                    <p>RFC · {(client.rfcs || [client.rfc]).join(', ')}</p>
                                    <p>Agente · {client.agent_label || 'Agente no identificado'}</p>
                                    <p>Promotoría · {(client.promotorias || [client.promotoria]).join(', ') || 'Sin asignar'}</p>
                                    <p>Pólizas activas · {client.active_policy_count}</p>
                                    {client.active_policies.map((policy) => (
                                        <p key={`${policy.branch}-${policy.policy_number}`}>{policy.branch} · {policy.policy_number}</p>
                                    ))}
                                </div>
                            </details>
                        ))}
                        {clients.length > limit && (
                            <button type="button" onClick={() => setLimit(limit + 50)} className="w-full py-3 font-semibold text-indigo-700">
                                Ver más clientes
                            </button>
                        )}
                    </div>
                ) : (
                <table className="w-full min-w-[1260px] border-separate border-spacing-0 text-left text-sm">
                    <thead className="text-xs uppercase tracking-wide text-slate-600">
                        <tr>
                            <th className="sticky top-0 z-30 min-w-52 rounded-l-lg bg-slate-100 px-4 py-3 shadow-[0_1px_0_0_#cbd5e1]">
                                Cliente
                                {filterInput('client', 'Cliente')}
                            </th>
                            <th className="sticky top-0 z-30 min-w-44 bg-slate-100 px-4 py-3 shadow-[0_1px_0_0_#cbd5e1]">
                                RFC
                                {filterInput('rfc', 'RFC')}
                            </th>
                            <th className="sticky top-0 z-30 min-w-60 bg-slate-100 px-4 py-3 shadow-[0_1px_0_0_#cbd5e1]">
                                Pólizas activas
                                {filterInput('policies', 'Pólizas')}
                            </th>
                            <th className="sticky top-0 z-30 min-w-56 bg-slate-100 px-4 py-3 shadow-[0_1px_0_0_#cbd5e1]">
                                Fecha de cumpleaños
                                {filterInput('birthDate', 'Fecha')}
                            </th>
                            <th className="sticky top-0 z-30 min-w-52 bg-slate-100 px-4 py-3 shadow-[0_1px_0_0_#cbd5e1]">
                                Próximo cumpleaños
                                {filterInput('nextBirthday', 'Próximo cumpleaños')}
                            </th>
                            <th className="sticky top-0 z-30 min-w-80 bg-slate-100 px-4 py-3 shadow-[0_1px_0_0_#cbd5e1]">
                                Agente
                                {filterInput('agent', 'Agente')}
                            </th>
                            <th className="sticky top-0 z-30 min-w-44 rounded-r-lg bg-slate-100 px-4 py-3 shadow-[0_1px_0_0_#cbd5e1]">
                                Promotoría
                                {filterInput('promotoria', 'Promotoría')}
                            </th>
                        </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-200">
                        {clients.map((client) => (
                            <tr key={client.identity_key || client.rfc} className="align-top hover:bg-slate-50">
                                <td className="px-4 py-4 font-semibold text-slate-900">{client.client_name}</td>
                                <td className="px-4 py-4 font-mono text-slate-700">
                                    <div className="flex flex-col gap-1">
                                        {(client.rfcs || [client.rfc]).map((rfc) => (
                                            <span key={rfc} className="whitespace-nowrap">{rfc}</span>
                                        ))}
                                    </div>
                                </td>
                                <td className="px-4 py-4">
                                    <span className={`mb-2 inline-flex rounded-full px-2.5 py-1 text-xs font-bold ${client.active_policy_count > 0
                                        ? 'bg-emerald-50 text-emerald-700'
                                        : 'bg-slate-100 text-slate-500'
                                    }`}>
                                        {client.active_policy_count}
                                    </span>
                                    <div className="flex max-w-xs flex-wrap gap-1.5">
                                        {client.active_policies.map((policy) => (
                                            <span
                                                key={`${policy.branch}-${policy.policy_number}`}
                                                className="whitespace-nowrap rounded-full bg-blue-50 px-2.5 py-1 text-xs font-medium text-blue-700"
                                            >
                                                {policy.branch} · {policy.policy_number}
                                            </span>
                                        ))}
                                    </div>
                                </td>
                                <td className="whitespace-nowrap px-4 py-4 text-slate-700">{displayDate(client.birth_date)}</td>
                                <td className="px-4 py-4">
                                    <span className="inline-flex items-center gap-1.5 whitespace-nowrap font-medium text-pink-700">
                                        <CakeSlice className="h-4 w-4" />
                                        {client.days_until_birthday === 0
                                            ? 'Hoy'
                                            : `En ${client.days_until_birthday} días`}
                                    </span>
                                </td>
                                <td className="min-w-72 px-4 py-4 text-slate-700">
                                    {client.agent_label || 'Agente no identificado'}
                                </td>
                                <td className="whitespace-nowrap px-4 py-4 font-medium text-slate-700">
                                    {(client.promotorias || [client.promotoria]).join(', ') || 'Sin asignar'}
                                </td>
                            </tr>
                        ))}
                    </tbody>
                </table>
                )}
                {clients.length === 0 && (
                    <div className="py-16 text-center text-slate-500">
                        No hay clientes que coincidan con la búsqueda.
                    </div>
                )}
            </div>
        </div>
    );
}
