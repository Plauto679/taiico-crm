"""Isolated reviewer identity and synthetic data; never falls back to live sources.

The reserved account exists only in the external OAuth directory. Its Excel is
separate from CRM users, so it cannot sign in to the normal CRM session.
"""
import os
from pathlib import Path

from fastapi import HTTPException

USERNAME = 'openai-review@demo.taiico.invalid'
MODULES = frozenset({'polizas', 'renovaciones', 'cobranza', 'pendientes'})
TOOLS = frozenset({'get_my_access', 'list_policies', 'list_renewals', 'list_receivables', 'list_pending_items'})
NOTICE = 'DEMOSTRACIÓN: todos los registros son ficticios; no representan clientes, pólizas ni pagos reales.'


def is_reviewer(username):
    return username.strip().casefold() == USERNAME


def directory():
    from services import auth
    raw = os.getenv('MCP_REVIEW_USERS_PATH', '')
    if not raw:
        raise HTTPException(401, 'Cuenta de demostración deshabilitada.')
    try:
        path = Path(raw)
        if not path.is_absolute() or path.stat().st_mode & 0o077:
            raise ValueError('Private absolute path required')
        credentials, profiles = auth._read_user_directory(path.read_bytes())
        if set(credentials) != {USERNAME} or set(profiles) != {USERNAME}:
            raise ValueError('Only the reserved reviewer may be configured')
        validate_profile(profiles[USERNAME])
        return credentials, profiles
    except Exception:
        raise HTTPException(503, 'Directorio de demostración no disponible.') from None


def validate_profile(profile):
    if (not is_reviewer(profile.username) or profile.role != 'agente'
            or profile.promotorias or profile.rfc != 'DEMO-ONLY'
            or profile.aseguradoras != ('METLIFE',)
            or any(v not in {'ninguno', 'lectura'} or
                   (v == 'lectura' and k not in MODULES | {'inicio'})
                   for k, v in profile.module_permissions.items())):
        raise HTTPException(403, 'Perfil de demostración inválido.')


def authorize(name, context):
    validate_profile(context.profile)
    if context.channel != 'mcp' or name not in TOOLS:
        raise HTTPException(403, 'La cuenta de revisión solo admite el MCP de demostración.')


def rows_for(name):
    """Two fictional owners: the second is a sentinel for scope regression tests."""
    rows = []
    for i in range(1, 8):
        owner = USERNAME if i <= 6 else 'other-demo-owner'
        number = f'DEMO-ML-{i:03d}'
        common = {'policy_number': number, 'insurer': 'METLIFE', '_owner': owner}
        if name == 'list_policies':
            row = {**common, 'id': f'demo-policy-{i}', 'client_id': f'demo-client-{i}',
                   'insurer': 'metlife', 'status': 'in_force' if i != 6 else 'cancelled',
                   'effective_start': '2025-12-01', 'effective_end': f'2026-12-{10+i:02d}',
                   'premium_amount': str(1200*i), 'currency': None, 'payment_frequency': 'annual'}
        elif name == 'list_renewals':
            row = {**common, 'client_name': f'Cliente Ficticio {i:03d}',
                   'renewal_deadline': f'2026-12-{10+i:02d}', 'status': 'PENDIENTE',
                   'agent': 'AGENTE DEMO', 'promotoria': 'DEMO', '_branch': 'VIDA' if i <= 3 else 'GMM'}
        elif name == 'list_receivables':
            row = {**common, 'client_name': f'Cliente Ficticio {i:03d}',
                   'branch': 'VIDA' if i <= 3 else 'GMM', 'status': 'VIGENTE',
                   'paid_until': f'2026-12-{i:02d}', 'effective_end': f'2026-12-{10+i:02d}',
                   'annual_premium': str(1200*i), 'modal_premium': str(100*i), 'currency': 'MXN',
                   'agent': 'AGENTE DEMO', 'promotoria': 'DEMO',
                   'portal_paid_until': None, 'portal_checked_at': None}
        elif name == 'list_pending_items':
            row = {'id': f'demo-pending-{i}', '_owner': owner, '_source': 'commercial',
                   'client_name': f'Cliente Ficticio {i:03d}', 'status': 'pendiente',
                   'date': f'2026-12-{10+i:02d}', 'policy_number': None,
                   'priority': 'normal', 'promotoria': 'DEMO'}
        else:
            raise HTTPException(403, 'Fuente de demostración no disponible.')
        rows.append(row)
    return rows


def query(name, args, context):
    from services.crm_capabilities.queries import page, _match, _date_in_period
    authorize(name, context)
    if name == 'list_pending_items' and args['source'] == 'commercial' and args['policy_number']:
        raise HTTPException(422, 'Los pendientes comerciales no tienen vínculo de póliza.')
    if name == 'list_renewals' and args['insurer'] != 'METLIFE' and args['branch'] != 'ALL':
        raise HTTPException(422, 'Ramo únicamente disponible para MetLife.')
    date_field = {'list_policies': None, 'list_renewals': 'renewal_deadline',
                  'list_receivables': 'paid_until', 'list_pending_items': 'date'}[name]
    rows = []
    for row in rows_for(name):
        if row['_owner'] != context.profile.username or not _match(row, args):
            continue
        if args.get('insurer') and row.get('insurer', '').casefold() != args['insurer'].casefold():
            continue
        if args.get('client_id') and row.get('client_id') != args['client_id']:
            continue
        if args.get('branch') not in (None, 'ALL') and row.get('branch', row.get('_branch')) != args['branch']:
            continue
        if args.get('source') and row.get('_source') != args['source']:
            continue
        if date_field and not _date_in_period(row[date_field], args):
            continue
        rows.append({k: v for k, v in row.items() if not k.startswith('_')})
    warnings = {
        'list_policies': ['La moneda no está definida en este registro; no sumar importes entre pólizas.'],
        'list_renewals': ['Estados copiados de la fuente; un estado vacío no significa renovación completada.'],
        'list_receivables': ['El periodo filtra Pagado Hasta de la base, no vencimiento de recibos ni fecha de pago.',
                             'Las primas no representan deuda confirmada. Esta consulta no incluye evidencia de pagos ni cobranza SURA/AARCO.'],
        'list_pending_items': ['El periodo excluye registros sin fecha interpretable. No incluye documentos ni historial libre.'],
    }
    result = page(rows, name, args, context, source='TAIICO · Datos sintéticos de revisión',
                  date_field='due_date' if name == 'list_pending_items' else date_field,
                  warnings=[NOTICE, *warnings[name]])
    result['meta']['demo'] = True
    result['meta']['url'] = '/api/external/about'
    return result
