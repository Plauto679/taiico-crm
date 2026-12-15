"""Read-only adapter over the same finance services used by the CRM UI."""
from datetime import date

from services import finanzas
from .contracts import CONTRACT_VERSION


def execute_finance(name, args, context):
    common = {'company': args['company']}
    if name in {'get_finance_overview', 'list_finance_movements'}:
        common.update(bank=args['bank'], start_date=date.fromisoformat(args['date_from']),
                      end_date=date.fromisoformat(args['date_to']))
    if name == 'get_finance_overview':
        result = finanzas.overview(**common)
        # Do not expose source errors, filesystem paths or raw bank account data.
        for source in result['sources']:
            source.pop('error', None)
        warnings = ['Los importes son los registrados en el CRM; no hay conversión de divisas. Los saldos son los últimos del periodo, no saldos bancarios en vivo.',
                    'La serie mensual contiene como máximo los últimos 12 meses. future_commitments incluye todas las proyecciones futuras de la empresa, sin filtro de banco ni fecha final.']
        if not result['sources'] or any(not s['available'] for s in result['sources']):
            warnings.append('Hay fuentes ausentes o no disponibles; los datos pueden estar incompletos. No interpretes un cero como ausencia de actividad.')
    elif name == 'list_finance_movements':
        result = finanzas.list_movements(**common, search=args['search'], category=args['category'],
                                        page=args['page'], page_size=args['page_size'],
                                        sort='operation_date', direction='desc')
        result.pop('categories', None)
        for row in result['items']:
            row.pop('archivo_fuente', None)
        result['next_page'] = args['page'] + 1 if args['page'] * args['page_size'] < result['total'] else None
        warnings = ['Abono/cargo e importe_neto conservan el signo de la fuente. Usa moneda por movimiento; no sumes monedas distintas. Sigue next_page para completar la consulta.']
    else:
        result = finanzas.cash_flow(**common, scenario=args['scenario'], days=args['days'])
        # Bound the tool response while preserving the CRM total for all projections.
        items = result['items']
        offset = (args['page'] - 1) * args['page_size']
        result.update(items=items[offset:offset + args['page_size']], total_items=len(items),
                      next_page=args['page'] + 1 if offset + args['page_size'] < len(items) else None)
        warnings = ['Estas son proyecciones activas, no movimientos reales ni pagos realizados. El total incluye todas las páginas.']
    return {'contract_version': CONTRACT_VERSION, 'source': 'CRM · Finanzas',
            'filters': args, 'data': result, 'warnings': warnings}
