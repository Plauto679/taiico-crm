"""MCP service requests. Only the canonical Pendientes writer modifies Drive."""
import json

from fastapi import HTTPException

from database import Policy
from services import pendientes as pending
from services.external_mcp import store
from services.metlife_agent_directory import load_agent_directory, normalize_agent_match_key
from . import operations


def policy_data(number, profile):
    from services.polizas import scoped
    from services.renovaciones import metlife_policy_agent_key

    with operations.SessionLocal() as db:
        policy = scoped(db, profile).filter(Policy.policy_number == number, Policy.insurer_id == 'metlife').first()
        if not policy or not policy.client or policy.client.status == 'inactive':
            raise HTTPException(403)
        branch = {'GMM': 'GMM', 'VIDA': 'Vida'}.get(policy.product.branch.upper())
        if not branch:
            raise HTTPException(422)
        key = normalize_agent_match_key(metlife_policy_agent_key(policy, branch))
        data = dict(client_id=policy.client_id, asegurado=policy.client.full_name,
                    poliza=number, casificacion=branch)
    matches = [a for a in load_agent_directory() if key and key in {
        normalize_agent_match_key(a.get('definitive_key')), normalize_agent_match_key(a.get('start_key'))}]
    if len(matches) != 1 or not matches[0]['rfc']:
        raise HTTPException(422)
    agent = matches[0]
    office = agent['promotoria'].strip().upper()
    if office not in profile.promotorias or (profile.is_agent and agent['rfc'] != profile.rfc):
        raise HTTPException(403)
    return dict(data, promotoria=office, rfc_agente=agent['rfc'])


def reserve(key, fingerprint):
    # Commit before Drive I/O. An interrupted upload must not be repeated blindly.
    with store.transaction() as db:
        row = db.execute('SELECT * FROM pending_requests WHERE id=?', (key,)).fetchone()
        if row:
            if row['fingerprint'] != fingerprint or row['source_row'] is None:
                raise HTTPException(409)
            return row['source_row']
        db.execute('INSERT INTO pending_requests(id,fingerprint) VALUES (?,?)', (key, fingerprint))


def execute_pending(name, args, context):
    profile = context.profile
    data = policy_data(args['policy_number'], profile)
    options = pending.GMM_REQUEST_OPTIONS if data['casificacion'] == 'GMM' else pending.VIDA_REQUEST_OPTIONS
    options = sorted(option for option in options if not option.upper().startswith('EMISION '))
    if name == 'get_pending_options':
        term = args['responsible_query'].strip().casefold()
        admins = [a['email'] for a in pending._admin_responsible_options() if term in a['email'].casefold()]
        return dict(branch=data['casificacion'], responsible_emails=admins[:12], partial=len(admins)>12,
                    request_types=options)
    if args['request_type'] not in options:
        raise HTTPException(422)
    admin = pending._assigned_responsible(args['responsible_email'])
    request = pending.EmisionServiciosCreateRequest(**data, tipo_tramite='Servicios',
        solicitud_de=args['request_type'], responsable=admin)
    key = store.digest(json.dumps([profile.username, args['request_id'].lower()]))
    fingerprint = store.digest(request.model_dump_json())
    row = reserve(key, fingerprint)
    if row is None:
        result = pending.register_service_pending(request, profile, None, notify=False)
        created = result['row']
        summary = created['summary']
        if (summary.get('Responsable', '').casefold() != admin or
                str(summary.get('Póliza', '')).lstrip('0') != data['poliza'].lstrip('0') or
                summary.get('Solicitud de') != args['request_type']):
            raise HTTPException(502)
        row = created['source_row']
        with store.transaction() as db:
            db.execute('UPDATE pending_requests SET source_row=? WHERE id=?', (row, key))
    return dict(created=True, source='emision-servicios', source_row=row, policy_number=data['poliza'],
                responsible_email=admin, request_type=args['request_type'], request_id=args['request_id'].lower())
