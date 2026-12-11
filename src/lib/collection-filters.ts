export interface CollectionDates {
    'Inicio Vigencia'?: string | null;
    'Fin Vigencia'?: string | null;
    'Pagado Hasta'?: string | null;
    'Pagado Hasta (portal)'?: string | null;
}
export type CollectionFilter = 'all' | 'range' | 'month' | 'pending' | 'supervision';

export function mexicoToday(now = new Date()): string {
    return new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Mexico_City', year: 'numeric', month: '2-digit', day: '2-digit' }).format(now);
}
export function validDate(value?: string | null): string | null {
    if (!value || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return null;
    const time = Date.parse(`${value}T00:00:00Z`);
    return Number.isFinite(time) && new Date(time).toISOString().slice(0, 10) === value ? value : null;
}
export function paidUntil(row: CollectionDates): string | null {
    return validDate(row['Pagado Hasta (portal)']) || validDate(row['Pagado Hasta']);
}
export function anniversaryDays(row: CollectionDates, today: string): number | null {
    const start = validDate(row['Inicio Vigencia']);
    if (!start) return null;
    const year = Number(today.slice(0, 4));
    // February 29 anniversaries fall on February 28 in non-leap years.
    const month = Number(start.slice(5, 7));
    const day = Math.min(Number(start.slice(8, 10)), new Date(Date.UTC(year, month, 0)).getUTCDate());
    const anniversary = Date.UTC(year, month - 1, day);
    return Math.round((anniversary - Date.parse(`${today}T00:00:00Z`)) / 86400000);
}
export function collectionRowClass(row: CollectionDates, today: string): string {
    const days = anniversaryDays(row, today);
    if (days === null) return '';
    return days < 0 ? 'bg-red-50 hover:!bg-red-100' : days < 30 ? 'bg-amber-50 hover:!bg-amber-100' : 'bg-green-50 hover:!bg-green-100';
}
export function matchesCollectionFilter(row: CollectionDates, filter: CollectionFilter, today: string, options: { month?: string; start?: string; end?: string; rangeDate?: string | null; followUp?: string } = {}): boolean {
    if (filter === 'month') return Boolean(options.month && validDate(row['Inicio Vigencia'])?.slice(5, 7) === options.month);
    if (filter === 'pending') { const paid = paidUntil(row); return Boolean(paid && paid < today); }
    if (filter === 'supervision') {
        const status = options.followUp;
        return status !== 'Pagado';
    }
    if (filter === 'range') {
        const date = validDate(options.rangeDate);
        return Boolean(date && (!options.start || date >= options.start) && (!options.end || date <= options.end));
    }
    return true;
}
