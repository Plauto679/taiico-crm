import type { CarteraRecord } from '@/lib/types/cartera';

const number = new Intl.NumberFormat('es-MX');
const date = new Intl.DateTimeFormat('es-MX', {
    day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit', timeZone: 'America/Mexico_City',
});

export function MetlifeBreakdown({ rows, updatedAt }: { rows: CarteraRecord[]; updatedAt?: string | null }) {
    const counts = new Map<string, number>();
    for (const row of rows) {
        const name = row.promotoria_kc || 'Sin promotoría KC';
        counts.set(name, (counts.get(name) ?? 0) + 1);
    }
    return <details className="rounded-xl border border-blue-100 bg-blue-50 px-4 py-2 text-sm text-slate-800">
        <summary className="cursor-pointer font-semibold">
            Pólizas por promotoría KC ({number.format(rows.length)})
            <span className="ml-3 inline-block text-xs font-normal text-slate-600">
                {updatedAt ? 'Última actualización de la base: ' + date.format(new Date(updatedAt)) + ' (CDMX)' : 'Sin fecha de carga registrada'}
            </span>
        </summary>
        <dl className="mt-2 grid max-h-32 gap-x-6 gap-y-1 overflow-auto border-t border-blue-200 pt-2 sm:grid-cols-2 lg:grid-cols-4">
            {[...counts].sort((a, b) => b[1] - a[1]).map(([name, value]) => <div key={name} className="flex justify-between gap-2">
                <dt>{name}</dt><dd className="font-semibold tabular-nums">{number.format(value)}</dd>
            </div>)}
        </dl>
    </details>;
}
