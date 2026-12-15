const months = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic'];

export function pendingDate(value: string) {
    const text = value.trim().toLowerCase();
    const iso = text.match(/^(\d{4})-(\d{1,2})-(\d{1,2})(?:[ T]|$)/);
    const local = text.match(/^(\d{1,2})[/-](\d{1,2}|[a-z]{3})[/-](\d{2}|\d{4})$/);
    if (!iso && !local) return null;
    const [, year, month, day] = iso || ['', local![3], local![2], local![1]];
    const y = year.length === 2 ? 2000 + Number(year) : Number(year);
    const m = /^\d+$/.test(month) ? Number(month) : months.indexOf(month) + 1;
    const d = Number(day);
    const date = new Date(Date.UTC(y, m - 1, d));
    return date.getUTCFullYear() === y && date.getUTCMonth() === m - 1 && date.getUTCDate() === d ? date.getTime() : null;
}

export function pendingSortValue(header: string, raw = '') {
    const value = raw.trim();
    if (!value || value === '—') return null;
    if (/^(fecha|recordatorio)/i.test(header)) return pendingDate(value);
    if (/^(d[ií]as|monto)/i.test(header)) {
        const number = Number(value.replace(/[$,\s]/g, ''));
        return Number.isFinite(number) ? number : null;
    }
    return value;
}
