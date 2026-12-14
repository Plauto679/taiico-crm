import type { LatestBaseLoad } from '@/lib/types/baseLoads';

const format = new Intl.NumberFormat('es-MX');

export function MetlifeLoadDetail({ load }: { load: LatestBaseLoad }) {
    const counts = Object.entries(load.promotorias_kc ?? {}).sort((a, b) => b[1] - a[1]);
    const metrics = [
        ['Pólizas del reporte', load.unique_incoming_policies],
        ['Actualizadas', load.existing_policies_updated],
        ['Nuevas', load.new_policies_added],
        ['Históricas conservadas', load.current_policies_preserved_as_exceptions],
        ['Cambios de estatus', load.statuses_changed],
    ] as const;
    return <>
        {load.sync_failed ? <p role="alert" className="mt-2 text-sm text-amber-900">La base se guardó, pero falló la sincronización de renovaciones.</p>
            : !!load.rows_failed && <p className="mt-2 text-sm text-amber-900">Filas sin sincronizar en Renovaciones: {format.format(load.rows_failed)}</p>}
        <dl className="mt-3 flex flex-wrap gap-x-6 gap-y-2">
            {metrics.map(([label, count]) => count != null && <div key={label}>
                <dt className="text-xs text-slate-600">{label}</dt>
                <dd className="font-semibold tabular-nums">{format.format(count)}</dd>
            </div>)}
        </dl>
        {counts.length > 0 && <div className="mt-3 border-t border-blue-200 pt-3">
            <h3 className="text-sm font-semibold">Filas por promotoría KC</h3>
            <p className="text-xs text-slate-600">Después de filtrar agentes y quitar duplicados. Una póliza puede tener varias vigencias.</p>
            <dl className="mt-2 grid gap-x-6 gap-y-1 text-sm sm:grid-cols-2 lg:grid-cols-3">
                {counts.map(([name, value]) => <div key={name} className="flex justify-between gap-2">
                    <dt>{name}</dt><dd className="font-semibold tabular-nums">{format.format(value)}</dd>
                </div>)}
            </dl>
        </div>}
    </>;
}
