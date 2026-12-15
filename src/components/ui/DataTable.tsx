'use client';

import React, { useEffect, useState, useMemo } from 'react';
import { clsx } from 'clsx';
import { twMerge } from 'tailwind-merge';
import { ArrowUp, ArrowDown, ArrowUpDown, Check, ChevronDown, ChevronLeft, ChevronRight, Search, X } from 'lucide-react';

export interface Column<T> {
    header: string;
    accessorKey: keyof T | ((row: T) => React.ReactNode);
    cell?: (row: T) => React.ReactNode;
    filterValue?: (row: T) => string | number;
    className?: string;
    enableSorting?: boolean;
    sortValue?: (row: T) => string | number | null;
    omitEmptyFilter?: boolean;
    enableFiltering?: boolean;
    filterChoices?: readonly string[];
}

interface DataTableProps<T> {
    data: T[];
    columns: Column<T>[];
    className?: string;
    rowClassName?: (row: T) => string;
    onRowClick?: (row: T) => void;
    onProcessedDataChange?: (rows: T[]) => void;
    multiFilterState?: [Record<string, string[]>, React.Dispatch<React.SetStateAction<Record<string, string[]>>>];
    onMultiFiltersChange?: (filters: Record<string, string[]>) => void;
    filterMode?: 'text' | 'multi-select';
    pageSize?: number;
    contextualFilterOptions?: boolean;
}

type SortDirection = 'asc' | 'desc' | null;

const EMPTY_FILTER_VALUE = '__TAIICO_EMPTY_FILTER_VALUE__';
const EMPTY_FILTER_LABEL = 'Vacío';

const naturalOrder = new Intl.Collator('es-MX', { numeric: true, sensitivity: 'base' });

interface SortConfig {
    key: string | null;
    direction: SortDirection;
}

function columnKey<T>(column: Column<T>): string {
    return typeof column.accessorKey !== 'function' ? String(column.accessorKey) : column.header;
}

function columnValue<T>(column: Column<T>, row: T): string {
    if (column.filterValue) {
        return String(column.filterValue(row) ?? '');
    }
    const value = typeof column.accessorKey === 'function'
        ? column.accessorKey(row)
        : row[column.accessorKey];
    return typeof value === 'string' || typeof value === 'number' ? String(value) : '';
}

function multiSelectValue(value: string): string {
    return value.trim() ? value : EMPTY_FILTER_VALUE;
}

function multiSelectLabel(value: string): string {
    return value === EMPTY_FILTER_VALUE ? EMPTY_FILTER_LABEL : value;
}

export function DataTable<T>({ data, columns, className, rowClassName, onRowClick, onProcessedDataChange, multiFilterState, onMultiFiltersChange, filterMode = 'text', pageSize, contextualFilterOptions = false }: DataTableProps<T>) {
    const [sortConfig, setSortConfig] = useState<SortConfig>({ key: null, direction: null });
    const [filters, setFilters] = useState<Record<string, string>>({});
    const localFilters = useState<Record<string, string[]>>({});
    const [multiFilters, setMultiFilters] = multiFilterState ?? localFilters;
    const [pagination, setPagination] = useState<{ page: number; data: T[] }>({ page: 1, data });

    const handleSort = (key: string) => {
        let direction: SortDirection = 'asc';
        if (sortConfig.key === key && sortConfig.direction === 'asc') {
            direction = 'desc';
        } else if (sortConfig.key === key && sortConfig.direction === 'desc') {
            direction = null;
        }
        setSortConfig({ key: direction ? key : null, direction });
        setPagination({ page: 1, data });
    };

    const handleFilterChange = (key: string, value: string) => {
        setFilters(prev => ({ ...prev, [key]: value }));
        setPagination({ page: 1, data });
    };

    const filterOptions = useMemo(() => Object.fromEntries(columns.filter((column) => column.enableFiltering !== false).map((column) => {
        const key = columnKey(column);
        const availableRows = contextualFilterOptions ? data.filter((row) =>
            columns.every((other) => {
                const otherKey = columnKey(other);
                const selected = multiFilters[otherKey];
                return otherKey === key || !selected?.length
                    || selected.includes(multiSelectValue(columnValue(other, row)));
            })
        ) : data;
        // Preserve selected options so users can always remove a filter.
        const values = Array.from(new Set([
            ...availableRows.map((row) => multiSelectValue(columnValue(column, row))),
            ...(contextualFilterOptions ? (multiFilters[key] || []) : (column.filterChoices || []).map(multiSelectValue)),
        ]));
        values.sort((left, right) => {
            if (left === EMPTY_FILTER_VALUE) return -1;
            if (right === EMPTY_FILTER_VALUE) return 1;
            return left.localeCompare(right, 'es-MX', { numeric: true, sensitivity: 'base' });
        });
        return [key, column.omitEmptyFilter ? values.filter(v => v !== EMPTY_FILTER_VALUE) : values];
    })), [columns, data, multiFilters, contextualFilterOptions]);

    const toggleMultiFilter = (key: string, value: string) => {
        setPagination({ page: 1, data });
        setMultiFilters((current) => {
            const selected = current[key] || [];
            const next = selected.includes(value)
                ? selected.filter((item) => item !== value)
                : [...selected, value];
            return { ...current, [key]: next };
        });
    };

    const processedData = useMemo(() => {
        let filtered = [...data];

        Object.keys(filters).forEach(key => {
            const filterValue = filters[key].toLowerCase();
            if (!filterValue) return;

            filtered = filtered.filter(row => {
                const col = columns.find(c => {
                    // Try to match column by header if accessor is function, or by accessor key
                    if (typeof c.accessorKey !== 'function') {
                        return String(c.accessorKey) === key;
                    }
                    // For function accessors, we use the header as the key for filtering state
                    return c.header === key;
                });

                if (!col) return true;

                const cellValue = columnValue(col, row);
                return cellValue.toLowerCase().includes(filterValue);
            });
        });

        Object.entries(multiFilters).forEach(([key, selected]) => {
            if (!selected.length) return;
            const column = columns.find((candidate) => columnKey(candidate) === key);
            if (!column) return;
            filtered = filtered.filter((row) => selected.includes(multiSelectValue(columnValue(column, row))));
        });

        const column = columns.find(c => columnKey(c) === sortConfig.key);
        if (column && sortConfig.direction) {
            const factor = sortConfig.direction === 'asc' ? 1 : -1;
            const sortValue = column.sortValue;
            const key = column.accessorKey;
            if (sortValue) {
                const entries = filtered.map(row => ({ row, value: sortValue(row) }));
                entries.sort(({ value: a }, { value: b }) => {
                    if (a === null || b === null) return Number(a === null) - Number(b === null);
                    return factor * (typeof a === 'number' && typeof b === 'number'
                        ? a - b : naturalOrder.compare(String(a), String(b)));
                });
                filtered = entries.map(entry => entry.row);
            } else if (typeof key !== 'function') {
                filtered.sort((a, b) => factor * (a[key] < b[key] ? -1 : a[key] > b[key] ? 1 : 0));
            }
        }

        return filtered;
    }, [data, filters, multiFilters, sortConfig, columns]);

    useEffect(() => {
        onProcessedDataChange?.(processedData);
    }, [onProcessedDataChange, processedData]);

    useEffect(() => {
        onMultiFiltersChange?.(multiFilters);
    }, [onMultiFiltersChange, multiFilters]);

    const totalPages = pageSize ? Math.max(1, Math.ceil(processedData.length / pageSize)) : 1;
    const page = pagination.data === data ? Math.min(pagination.page, totalPages) : 1;
    const displayedData = pageSize
        ? processedData.slice((page - 1) * pageSize, page * pageSize)
        : processedData;

    return (
        <div className={twMerge("overflow-x-auto rounded-lg border border-gray-200 shadow-sm", className)}>
            <table className="min-w-max md:min-w-full divide-y divide-gray-200 bg-white text-sm">
                <thead className="bg-gray-50 sticky top-0 z-10 shadow-sm">
                    <tr>
                        {columns.map((col, idx) => {
                            const isSortable = col.enableSorting !== false && (typeof col.accessorKey !== 'function' || !!col.sortValue);
                            const filterKey = columnKey(col);

                            return (
                                <th
                                    key={idx}
                                    aria-sort={isSortable ? sortConfig.key === filterKey ? sortConfig.direction === 'asc' ? 'ascending' : 'descending' : 'none' : undefined}
                                    className={twMerge("px-4 py-3 text-left font-medium text-gray-900 bg-gray-50 align-top", col.className)}
                                >
                                    <div className="flex flex-col gap-2">
                                        <div
                                            className={clsx("flex items-center gap-1", isSortable && "cursor-pointer select-none hover:text-blue-600")}
                                            role={isSortable ? 'button' : undefined}
                                            tabIndex={isSortable ? 0 : undefined}
                                            aria-label={isSortable ? 'Ordenar por ' + col.header : undefined}
                                            onClick={() => isSortable && handleSort(filterKey)}
                                            onKeyDown={event => {
                                                if (isSortable && (event.key === 'Enter' || event.key === ' ')) {
                                                    event.preventDefault();
                                                    handleSort(filterKey);
                                                }
                                            }}
                                        >
                                            {col.header}
                                            {isSortable && (
                                                <span className="text-gray-400">
                                                    {sortConfig.key === filterKey ? (
                                                        sortConfig.direction === 'asc' ? <ArrowUp size={14} className="text-blue-600" /> : <ArrowDown size={14} className="text-blue-600" />
                                                    ) : (
                                                        <ArrowUpDown size={14} />
                                                    )}
                                                </span>
                                            )}
                                        </div>
                                        {col.enableFiltering === false ? null : filterMode === 'multi-select' ? (
                                            <MultiSelectFilter
                                                label={col.header}
                                                options={filterOptions[filterKey] || []}
                                                selected={multiFilters[filterKey] || []}
                                                onToggle={(value) => toggleMultiFilter(filterKey, value)}
                                                onClear={() => { setPagination({ page: 1, data }); setMultiFilters((current) => ({ ...current, [filterKey]: [] })); }}
                                            />
                                        ) : (
                                            <input
                                                type="text"
                                                placeholder="Filtrar..."
                                                className="w-full rounded border border-gray-300 px-2 py-1 text-xs font-normal focus:border-blue-500 focus:outline-none"
                                                value={filters[filterKey] || ''}
                                                onChange={(e) => handleFilterChange(filterKey, e.target.value)}
                                                onClick={(e) => e.stopPropagation()}
                                            />
                                        )}
                                    </div>
                                </th>
                            );
                        })}
                    </tr>
                </thead>
                <tbody className="divide-y divide-gray-200">
                    {processedData.length === 0 ? (
                        <tr>
                            <td colSpan={columns.length} className="px-4 py-8 text-center text-gray-500">
                                No hay datos disponibles
                            </td>
                        </tr>
                    ) : (
                        displayedData.map((row, rowIdx) => (
                            <tr
                                key={rowIdx}
                                className={clsx(
                                    "hover:bg-gray-50 transition-colors",
                                    onRowClick && "cursor-pointer hover:bg-blue-50",
                                    rowClassName?.(row)
                                )}
                                onClick={() => onRowClick && onRowClick(row)}
                            >
                                {columns.map((col, colIdx) => (
                                    <td key={colIdx} className="px-4 py-2 text-gray-700 whitespace-nowrap">
                                        {col.cell
                                            ? col.cell(row)
                                            : typeof col.accessorKey === 'function'
                                            ? col.accessorKey(row)
                                            : (row[col.accessorKey] as React.ReactNode)}
                                    </td>
                                ))}
                            </tr>
                        ))
                    )}
                </tbody>
            </table>
            {pageSize && processedData.length > pageSize && (
                <div className="sticky bottom-0 flex items-center justify-between gap-4 border-t border-slate-200 bg-white px-4 py-3 text-sm text-slate-600">
                    <span>
                        Mostrando {(page - 1) * pageSize + 1}–{Math.min(page * pageSize, processedData.length)} de {processedData.length.toLocaleString('es-MX')}
                    </span>
                    <div className="flex items-center gap-2">
                        <button type="button" aria-label="Página anterior" disabled={page === 1} onClick={() => setPagination({ page: Math.max(1, page - 1), data })} className="rounded-md border border-slate-300 p-1.5 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-40"><ChevronLeft className="h-4 w-4" /></button>
                        <span className="font-medium text-slate-700">Página {page} de {totalPages}</span>
                        <button type="button" aria-label="Página siguiente" disabled={page === totalPages} onClick={() => setPagination({ page: Math.min(totalPages, page + 1), data })} className="rounded-md border border-slate-300 p-1.5 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-40"><ChevronRight className="h-4 w-4" /></button>
                    </div>
                </div>
            )}
        </div>
    );
}

function MultiSelectFilter({
    label,
    options,
    selected,
    onToggle,
    onClear,
}: {
    label: string;
    options: string[];
    selected: string[];
    onToggle: (value: string) => void;
    onClear: () => void;
}) {
    const [search, setSearch] = useState('');
    const visibleOptions = options.filter((option) => multiSelectLabel(option).toLocaleLowerCase('es-MX').includes(search.toLocaleLowerCase('es-MX')));
    return (
        <details className="group/filter relative font-normal" onClick={(event) => event.stopPropagation()}>
            <summary className={clsx(
                'flex min-w-32 cursor-pointer list-none items-center justify-between gap-2 rounded border px-2 py-1 text-xs',
                selected.length ? 'border-blue-500 bg-blue-50 text-blue-700' : 'border-gray-300 bg-white text-gray-500',
            )}>
                <span className="truncate">{selected.length ? `${selected.length} seleccionados` : 'Seleccionar valores'}</span>
                <ChevronDown className="h-3.5 w-3.5 transition-transform group-open/filter:rotate-180" />
            </summary>
            <div className="absolute left-0 top-full z-30 mt-1 w-72 rounded-lg border border-slate-200 bg-white p-3 shadow-xl">
                <div className="mb-2 flex items-center justify-between gap-2">
                    <p className="truncate text-xs font-semibold text-slate-700">Filtrar {label}</p>
                    {!!selected.length && <button type="button" onClick={onClear} className="inline-flex items-center gap-1 text-xs font-semibold text-blue-600 hover:text-blue-800"><X className="h-3 w-3" /> Limpiar</button>}
                </div>
                <div className="relative mb-2">
                    <Search className="absolute left-2 top-2 h-3.5 w-3.5 text-slate-400" />
                    <input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Buscar valor..." className="w-full rounded border border-slate-300 py-1.5 pl-7 pr-2 text-xs text-slate-800 outline-none focus:border-blue-500" />
                </div>
                <div className="max-h-56 space-y-0.5 overflow-y-auto overscroll-contain">
                    {visibleOptions.map((option) => {
                        const checked = selected.includes(option);
                        return <button key={option} type="button" onClick={() => onToggle(option)} className={clsx('flex w-full items-start gap-2 rounded px-2 py-1.5 text-left text-xs hover:bg-blue-50', checked && 'bg-blue-50 text-blue-800')}><span className={clsx('mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded border', checked ? 'border-blue-600 bg-blue-600 text-white' : 'border-slate-300 bg-white')}>{checked && <Check className="h-3 w-3" />}</span><span className="break-words">{multiSelectLabel(option)}</span></button>;
                    })}
                    {!visibleOptions.length && <p className="px-2 py-4 text-center text-xs text-slate-400">Sin coincidencias</p>}
                </div>
            </div>
        </details>
    );
}
