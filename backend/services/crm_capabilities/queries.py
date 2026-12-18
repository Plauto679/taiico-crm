"""Read-only projections over the CRM's canonical, permission-scoped services."""
import base64
import hashlib
import hmac
import json
import secrets
import time
from calendar import monthrange
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from decimal import Decimal

from fastapi import HTTPException

from . import operations

# Pagination is intentionally short-lived and local to a worker. Restarting or
# switching workers invalidates a cursor rather than trusting a stale snapshot.
_CURSOR_KEY = secrets.token_bytes(32)


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def _encode(raw):
    return base64.urlsafe_b64encode(raw).decode().rstrip('=')


def _decode(value):
    return base64.urlsafe_b64decode(value + '=' * (-len(value) % 4))


def _digest(value):
    return hashlib.sha256(_json(value).encode()).hexdigest()


def page(rows, name, args, context, *, source, date_field=None, warnings=()):
    # Sorting and snapshot hashing precede slicing; mutations require a restart.
    rows = sorted(rows, key=_json)
    cursor_key = context.cursor_key or _CURSOR_KEY
    profile = context.profile
    filters = {k: v for k, v in args.items() if k != 'cursor'}
    binding = _digest({'tool': name, 'filters': filters, 'username': profile.username,
                       'role': profile.role, 'promotorias': profile.promotorias,
                       'aseguradoras': profile.aseguradoras, 'rfc': profile.rfc,
                       'permissions': profile.module_permissions, 'channel': context.channel,
                       'scopes': sorted(context.scopes), 'snapshot': _digest(rows)})
    offset = 0
    expires = int(time.time()) + 900
    if args['cursor']:
        try:
            encoded, signature = args['cursor'].split('.')
            expected = hmac.new(cursor_key, encoded.encode(), hashlib.sha256).digest()
            if not hmac.compare_digest(expected, _decode(signature)):
                raise ValueError()
            payload = json.loads(_decode(encoded))
            if payload['binding'] != binding or payload['expires'] <= time.time():
                raise ValueError()
            offset, expires = payload['offset'], payload['expires']
            if type(offset) is not int or offset < 0 or offset >= len(rows):
                raise ValueError()
        except (ValueError, KeyError, TypeError):
            raise HTTPException(409, 'La página expiró o cambiaron los datos, filtros o permisos. Reinicia sin cursor.') from None
    end = offset + args['limit']
    next_cursor = None
    if end < len(rows):
        encoded = _encode(_json({'binding': binding, 'offset': end, 'expires': expires}).encode())
        next_cursor = encoded + '.' + _encode(hmac.new(cursor_key, encoded.encode(), hashlib.sha256).digest())
    return {'data': rows[offset:end], 'meta': {
        'url': {'list_client_birthdays': '/cumpleanos', 'list_policies': '/polizas', 'list_renewals': '/renovaciones', 'list_receivables': '/cobranza', 'list_pending_items': '/pendientes'}[name],
        'contract_version': '1.1', 'source': source, 'source_updated_at': None,
        'filters': filters, 'date_field': date_field, 'timezone': 'America/Mexico_City',
        'partial': next_cursor is not None, 'next_cursor': next_cursor,
        'total_matching': len(rows), 'warnings': list(warnings),
        'scope': {'role': profile.role, 'promotorias': list(profile.promotorias),
                  'aseguradoras': list(profile.aseguradoras), 'record_access_checked': True},
    }}


def _match(row, args):
    return (not args.get('status') or str(row.get('status') or '').casefold() == args['status'].casefold()) and (
        not args.get('policy_number') or row.get('policy_number') == args['policy_number'])


def _date_in_period(value, args):
    if not value:
        return False
    try:
        actual = date.fromisoformat(str(value)[:10])
    except ValueError:
        return False
    return args['date_from'] <= actual.isoformat() <= args['date_to']


def _money(value):
    return str(Decimal(str(value))) if value is not None else None


def list_policies(args, context):
    from services.polizas import scoped
    from services.agent_scope import profile_allows_insurer
    from database import Policy
    with operations.SessionLocal() as db:
        query = scoped(db, context.profile)
        if args['client_id']:
            query = query.filter(Policy.client_id == args['client_id'])
        if args['policy_number']:
            query = query.filter(Policy.policy_number == args['policy_number'])
        if args['status']:
            query = query.filter(Policy.status == args['status'])
        if args['insurer']:
            # Exact source ID, not a substring match or an authorization override.
            query = query.filter(Policy.insurer_id == args['insurer'].lower())
        rows = [{'id': p.id, 'client_id': p.client_id, 'policy_number': p.policy_number,
                 'insurer': p.insurer_id, 'status': p.status,
                 'effective_start': str(p.effective_start_date), 'effective_end': str(p.effective_end_date),
                 'premium_amount': _money(p.premium_amount), 'currency': None,
                 'payment_frequency': p.payment_frequency}
                for p in query.all() if profile_allows_insurer(context.profile, p.insurer_id)]
    return page(rows, 'list_policies', args, context, source='CRM · Registro de Pólizas',
                warnings=['La moneda no está definida en este registro; no sumar importes entre pólizas.'])


def list_renewals(args, context):
    from services.renovaciones import load_upcoming_renewals
    if args['insurer'] != 'METLIFE' and args['branch'] != 'ALL':
        raise HTTPException(422, 'El filtro de ramo está disponible únicamente para renovaciones MetLife; usa ALL.')
    raw = load_upcoming_renewals(args['date_from'], args['date_to'], None,
                                args['insurer'], args['branch'], context.profile, strict=True)
    rows = []
    for r in raw:
        rows.append({'policy_number': r.get('POLIZA_ACTUAL') or r.get('NPOLIZA') or r.get('POLIZA') or r.get('PÓLIZA'),
                     'client_name': r.get('CONTRATANTE') or r.get('NOMBRE'),
                     'insurer': r.get('ASEGURADORA') or args['insurer'],
                     'renewal_deadline': r.get('FIN_VIG') or r.get('FFINVIG') or r.get('FIN VIGENCIA'),
                     'status': r.get('ESTATUS_DE_RENOVACION'),
                     'agent': r.get('AGENTE'), 'promotoria': r.get('PROMOTORIA') or r.get('PROMOTOR')})
    rows = [r for r in rows if _match(r, args)]
    warnings = ['Estados copiados de la fuente; un estado vacío no significa renovación completada.']
    return page(rows, 'list_renewals', args, context, source='CRM · Renovaciones upcoming · ' + args['insurer'],
                date_field='renewal_deadline', warnings=warnings)


def list_receivables(args, context):
    from services.metlife_collection_base import collection_base
    raw = collection_base(args['branch'], args['date_from'], args['date_to'], context.profile)
    rows = [{'policy_number': r.get('# de Póliza'), 'client_name': r.get('Contratante'),
             'insurer': 'METLIFE', 'branch': args['branch'], 'status': r.get('Estado'),
             'paid_until': r.get('Pagado Hasta'), 'effective_end': r.get('Fin Vigencia'),
             'annual_premium': _money(r.get('Prima Anual')), 'modal_premium': _money(r.get('Prima Modal')),
             'currency': r.get('Moneda'), 'agent': r.get('Clave Agente'), 'promotoria': r.get('Promotoría'),
             'portal_paid_until': r.get('Pagado Hasta (portal)'), 'portal_checked_at': r.get('Última consulta al portal')}
            for r in raw]
    return page([r for r in rows if _match(r, args)], 'list_receivables', args, context,
                source='CRM · Cobranza · Base canónica MetLife ' + args['branch'], date_field='paid_until',
                warnings=['El periodo filtra Pagado Hasta de la base, no vencimiento de recibos ni fecha de pago.',
                          'Las primas no representan deuda confirmada. Esta consulta no incluye evidencia de pagos ni cobranza SURA/AARCO.'])


def list_pending_items(args, context):
    from services import pendientes
    if args['source'] == 'commercial':
        if args['policy_number']:
            raise HTTPException(422, 'Los pendientes comerciales no tienen un vínculo de póliza verificable; omite policy_number.')
        raw = pendientes.list_commercial_pending(context.profile)['rows']
        rows = [{'id': r['id'], 'client_name': r.get('client_name'), 'status': r.get('status'),
                 'date': r.get('due_date'), 'policy_number': None,
                 'priority': r.get('priority'), 'promotoria': r.get('owner_promotoria')}
                for r in raw]
        date_field = 'due_date'
    else:
        raw = pendientes.scope_pending_rows(pendientes.load_pending_source(pendientes.SOURCES[args['source']])['rows'], context.profile)
        rows = []
        for r in raw:
            summary = r['summary']
            get = lambda label: pendientes._summary_value(summary, label)
            value = pendientes._parse_pending_date(get(pendientes.AUTOMATIC_START_DATE_HEADERS[args['source']]))
            rows.append({'id': r['id'], 'policy_number': get('Poliza') or get('Póliza'),
                         'client_name': get('Contratante') or get('Asegurado'),
                         'status': get('Estatus actual') or get('Estatus'),
                         'date': value.isoformat() if value else None,
                         'promotoria': get('Promotoria'), 'responsible': get('Responsable'),
                         'request_type': get('Solicitud de') or get('Trámite')})
        date_field = pendientes.AUTOMATIC_START_DATE_HEADERS[args['source']]
    rows = [r for r in rows if _date_in_period(r['date'], args) and _match(r, args)]
    return page(rows, 'list_pending_items', args, context, source='CRM · Pendientes · ' + args['source'],
                date_field=date_field, warnings=['El periodo excluye registros sin fecha interpretable. No incluye documentos ni historial libre.'])


def _birthday_period(period, today):
    if period == 'week':
        monday = today - timedelta(days=today.weekday())
        return monday, monday + timedelta(days=6)
    if period == 'month':
        return today.replace(day=1), today.replace(day=monthrange(today.year, today.month)[1])
    return today, today


def list_client_birthdays(args, context):
    from services import cumpleanos
    from database import Client
    from services.client_promotorias import scope_client_query

    today = datetime.now(ZoneInfo('America/Mexico_City')).date()
    start, end = _birthday_period(args['period'], today)
    directory = cumpleanos.birthday_clients(profile=context.profile)
    matches = []
    for person in directory['clients']:
        birthday = cumpleanos.next_birthday_for(date.fromisoformat(person['birth_date']), today=start)
        if birthday <= end:
            matches.append((birthday.isoformat(), person))

    # A merged birthday can span several client records. Only disclose a name
    # from an active record visible to this connection with the same birth date.
    ids = {key for _, person in matches for key in person['client_ids']}
    visible = {}
    if ids:
        with operations.SessionLocal() as db:
            clients = scope_client_query(db.query(Client), context.profile).filter(
                Client.status != 'inactive', Client.id.in_(ids))
            for client in clients:
                born = cumpleanos.parse_birth_date_from_rfc(client.rfc, today=today)
                if born:
                    visible[client.id] = (born.isoformat(), client.full_name)
    rows = []
    for birthday, person in matches:
        for key in person['client_ids']:
            if key in visible and visible[key][0] == person['birth_date']:
                rows.append({'birthday': birthday, 'client_name': visible[key][1]})
                break
    filters = {**args, 'date_from': start.isoformat(), 'date_to': end.isoformat()}
    return page(rows, 'list_client_birthdays', filters, context,
                source='CRM · Cumpleaños de clientes (RFC)', date_field='birthday',
                warnings=['Solo personas con fecha válida en el RFC. El 29 de febrero se celebra el 28 en años no bisiestos.'])


HANDLERS = {f.__name__: f for f in (list_client_birthdays, list_policies, list_renewals, list_receivables, list_pending_items)}
