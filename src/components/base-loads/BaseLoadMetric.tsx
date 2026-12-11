const number = new Intl.NumberFormat('es-MX');

export function BaseLoadMetric({ label, value, tone = 'default' }: { label: string; value: number; tone?: 'default' | 'warning' | 'success' }) {
    const styles = tone === 'warning'
        ? 'border-amber-200 bg-amber-50 text-amber-900'
        : tone === 'success'
            ? 'border-emerald-200 bg-emerald-50 text-emerald-900'
            : 'border-slate-200 bg-white text-slate-900';
    return (
        <div className={`rounded-xl border p-4 ${styles}`}>
            <p className="text-xs font-medium uppercase tracking-wide opacity-70">{label}</p>
            <p className="mt-2 text-2xl font-bold">{number.format(value)}</p>
        </div>
    );
}
