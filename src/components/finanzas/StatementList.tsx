import type { FinanceSource } from '@/modules/finanzas/service';

const monthFormat = new Intl.DateTimeFormat('es-MX', { month: 'long', year: 'numeric', timeZone: 'UTC' });
const dayFormat = new Intl.DateTimeFormat('es-MX', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' });
const localDate = new Intl.DateTimeFormat('es-MX', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'America/Mexico_City' });

export function StatementList({ sources }: { sources: FinanceSource[] }) {
  return <ul className="space-y-2">
    {sources.map(source => {
      const period = source.statement_period;
      const last = source.last_operation_date;
      const sync = source.last_synced_at;
      return <li key={source.key} className="rounded-lg bg-slate-50 p-3 text-xs leading-5 text-slate-600">
        <div className="flex flex-wrap items-center justify-between gap-x-2 text-sm font-semibold">
          <span className="text-slate-900">{source.company} · {source.bank}</span>
          <span className="text-[#093b5b]">{period ? monthFormat.format(new Date(period + '-01')) : last ? 'Periodo sin registrar' : 'Sin movimientos'}</span>
        </div>
        {last && <p>Último movimiento · {dayFormat.format(new Date(last))}</p>}
        {last && <p>Carga en CRM · {source.statement_published_at ? localDate.format(new Date(source.statement_published_at)) : 'Sin fecha registrada'}</p>}
        {sync && <p>{source.row_count.toLocaleString('es-MX')} movimientos · Sincronización {localDate.format(new Date(sync + 'Z'))}</p>}
        {!source.available && <p className="font-medium text-amber-800">{source.error || (sync ? 'Fuente no disponible' : 'Sin sincronización confirmada')}</p>}
      </li>;
    })}
  </ul>;
}
